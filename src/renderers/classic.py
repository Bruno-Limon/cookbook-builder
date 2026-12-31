from base64 import b64encode
from collections.abc import Iterable, Iterator, Mapping, Set
from contextlib import ExitStack, closing, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from io import BytesIO
from itertools import chain, groupby
from json import dumps
from math import floor
from pathlib import Path
from uuid import UUID

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from PIL import Image
from playwright.sync_api import Browser, Error as BrowserError, Page, sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

from src.course_settings import COURSE_COLORS, DEFAULT_CARD_ACCENT
from src.models.card_design import CardDesign, TitleAccent, TitleAccentSelection
from src.models.nutrition import CalorieAmount
from src.models.recipe import CookbookError, PrintableRecipe, RecipePrintText
from src.repositories.assets import (
    CARD_PORTRAIT_RATIO, EFFECTS_DIRECTORY, MAX_IMAGE_BYTES, LabeledImage, ResolvedImage, inspect_image, is_card_portrait,
)
from src.repositories.files import read_bytes
from src.services.ingredient_print import IngredientPrintLine, IngredientPrintLines


CARD_HEIGHT_MM = 99
SLOTS_PER_SHEET = 3
PHOTO_RESOLUTION_HEIGHTS = {"low": 720, "medium": 960, "high": 1200}
DEFAULT_EXPORT_JPEG_QUALITY = 88
MAX_BATCH_CARDS = 18
MAX_BATCH_IMAGE_BYTES = 12 * 1024 * 1024
MAX_BATCH_IMAGE_PIXELS = 24_000_000


def card_calorie_text(
    override: int | float | None, calculated: CalorieAmount | None, language: str | None,
) -> str:
    if override is not None:
        return f"{floor(override)} kcal"
    base_language = (language or "").lower().partition("-")[0]
    if calculated is None:
        return {"it": "Calorie da calcolare", "es": "Calorías pendientes"}.get(base_language, "Calories pending")
    shown = calculated.floored()
    lower = str(shown.min)
    upper = str(shown.max)
    value = lower if lower == upper else f"{lower}–{upper}"
    return f"{value} kcal"


def _groups[T](lines: tuple[tuple[str | None, T], ...]) -> list[tuple[str | None, list[T]]]:
    return [(group, [text for _, text in run]) for group, run in groupby(lines, key=lambda line: line[0])]


def _title_parts(name: str, accent: TitleAccent, card_color: str | None) -> tuple[str, str, str]:
    if accent == "none":
        return name, "", ""
    if isinstance(accent, TitleAccentSelection) and name.startswith(accent.text, accent.start):
        return name[:accent.start], accent.text, name[accent.start + len(accent.text):]
    first, space, rest = name.partition(" ")
    if rest:
        return first + space, rest, ""
    return ("", name, "") if card_color else (name, "", "")


def _paginate(cards: list[dict], double_cards: set[str]) -> tuple[list[list[dict]], int]:
    sheets = []
    remaining = 0
    for card in cards:
        slots = 2 if card["id"] in double_cards else 1
        if slots > remaining:
            sheets.append([])
            remaining = SLOTS_PER_SHEET
        sheets[-1].append(card)
        remaining -= slots
    return sheets, remaining


@dataclass(frozen=True)
class PrintCard:
    recipe: PrintableRecipe
    portrait: ResolvedImage | None
    photo_alt: str | None
    flags: tuple[LabeledImage, ...] = ()
    icons: tuple[LabeledImage, ...] = ()
    text: RecipePrintText | None = None
    design: CardDesign = field(default_factory=CardDesign)
    course_colors: Mapping[str, str] = field(default_factory=lambda: COURSE_COLORS)
    calculated_calories: CalorieAmount | None = None
    ingredient_lines: IngredientPrintLines | None = None

    def view(self) -> dict:
        def uri(image: ResolvedImage) -> str:
            return f"data:{image.metadata.media_type};base64," + b64encode(image.content).decode("ascii")

        def labeled(artwork: LabeledImage) -> dict:
            return {"label": artwork.label, "src": uri(artwork.image) if artwork.image else None}

        text = self.text or self.recipe.print_text()
        ingredients = self.ingredient_lines
        if ingredients is None:
            ingredients = tuple((group, IngredientPrintLine(line)) for group, line in text.ingredients)
        courses = self.recipe.classification.course
        card_color = self.design.accent_color or (self.course_colors.get(courses[0]) if courses else None)
        before, accent, after = _title_parts(text.name, self.design.title_accent, card_color)
        return {"id": str(self.recipe.id), "language": text.language, "name": text.name,
                "title_before": before, "title_accent": accent, "title_after": after,
                "photo": uri(self.portrait) if self.portrait else None,
                "alt": self.photo_alt or text.name,
                "difficulty": self.recipe.difficulty,
                "card_color": card_color,
                "image_side": self.design.image_side, "layout": self.design.layout,
                "time": self.recipe.time,
                "calories": card_calorie_text(self.recipe.calories, self.calculated_calories, text.language),
                "flags": [labeled(flag) for flag in self.flags], "icons": [labeled(icon) for icon in self.icons],
                "description": text.description, "group_labels": text.group_labels,
                "show_ingredient_forms": self.design.show_ingredient_forms,
                "ingredient_groups": _groups(ingredients), "step_groups": _groups(text.instructions)}


def _card_batches(cards: Iterable[PrintCard]) -> Iterator[tuple[list[PrintCard], bool]]:
    batch = []
    image_bytes = image_pixels = 0
    for card in cards:
        images = (card.portrait, *(item.image for item in (*card.flags, *card.icons)))
        card_bytes = sum(len(image.content) for image in images if image is not None)
        card_pixels = sum(image.metadata.width * image.metadata.height for image in images if image is not None)
        if batch and (
            len(batch) >= MAX_BATCH_CARDS
            or image_bytes + card_bytes > MAX_BATCH_IMAGE_BYTES
            or image_pixels + card_pixels > MAX_BATCH_IMAGE_PIXELS
        ):
            yield batch, False
            batch = []
            image_bytes = image_pixels = 0
        batch.append(card)
        image_bytes += card_bytes
        image_pixels += card_pixels
    if batch:
        yield batch, True


def _append_checked_pages(writer: PdfWriter, raw: bytes, expected_pages: int, height_mm: int) -> None:
    with BytesIO(raw) as stream, PdfReader(stream) as reader:
        if len(reader.pages) != expected_pages:
            raise CookbookError(f"expected {expected_pages} PDF pages, got {len(reader.pages)}")
        for page in reader.pages:
            sizes = (float(page.mediabox.width), float(page.mediabox.height))
            if any(abs(pt * 25.4 / 72 - mm) > 0.5 for pt, mm in zip(sizes, (210, height_mm))):
                raise CookbookError(f"unexpected PDF MediaBox {sizes}")
            # Chromium rounds up to device pixels. Record the actual nominal trim in points.
            page.mediabox = RectangleObject([0, 0, 210 * 72 / 25.4, height_mm * 72 / 25.4])
            writer.add_page(page)
        writer.reset_translation(reader)


@dataclass(frozen=True)
class BookLayout:
    sheets: tuple[tuple[UUID, ...], ...]
    double_cards: frozenset[str]

    @property
    def placement_sheets(self) -> tuple[int, ...]:
        return tuple(number for number, sheet in enumerate(self.sheets, 1) for _ in sheet)


@dataclass(frozen=True)
class _Layout:
    page: Page
    sheets: list[list[dict]]
    page_offset: int
    height: int
    double_cards: set[str]
    has_more: bool


class ClassicRenderer:
    def __init__(
        self, templates: Path, channel: str | None = None, *, max_photo_height: int | None = None,
        jpeg_quality: int | None = None, asset_root: Path | None = None,
    ):
        if max_photo_height is not None and max_photo_height < 3:
            raise CookbookError("photo height must be at least 3 pixels")
        if jpeg_quality is not None and not 1 <= jpeg_quality <= 95:
            raise CookbookError("JPEG quality must be between 1 and 95")
        self.max_photo_height = max_photo_height
        self.jpeg_quality = jpeg_quality
        self.env = Environment(loader=FileSystemLoader(templates), autoescape=select_autoescape(["html"]),
                               undefined=StrictUndefined)
        self.template = self.env.get_template("books/classic.html")
        self.css = (templates / "cards/classic.css").read_text(encoding="utf-8")
        self.preflight = Path(__file__).with_name("preflight.js").read_text(encoding="utf-8")
        self.card_preview = Path(__file__).with_name("card_preview.js").read_text(encoding="utf-8")
        self.channel = channel

        def png_uri(path: Path) -> str:
            return "data:image/png;base64," + b64encode(read_bytes(path, MAX_IMAGE_BYTES)).decode("ascii")

        effects = (asset_root if asset_root is not None else templates.parent / "assets/shared") / EFFECTS_DIRECTORY
        self.photo_mask = png_uri(effects / "torn-paper.png")
        self.clock_icon = png_uri(effects / "clock.png")
        masks = []
        for score in range(6):
            source = read_bytes(effects / f"difficulty-{score}.png", MAX_IMAGE_BYTES)
            with Image.open(BytesIO(source)) as icon:
                masks.append(icon.convert("RGBA").getchannel("A"))
        self.difficulty_masks = tuple(masks)

    def _difficulty_icon(self, color: str, score: int) -> str:
        alpha = self.difficulty_masks[score]
        with Image.new("RGBA", alpha.size, color) as colored, BytesIO() as data:
            colored.putalpha(alpha)
            colored.save(data, format="PNG")
            return "data:image/png;base64," + b64encode(data.getvalue()).decode("ascii")

    def _prepare_card(self, card: PrintCard) -> PrintCard:
        photo = card.portrait
        if photo is None or (self.max_photo_height is None and self.jpeg_quality is None):
            return card
        original_width, original_height = photo.metadata.width, photo.metadata.height
        height = min(original_height, self.max_photo_height or original_height)
        across, down = CARD_PORTRAIT_RATIO if is_card_portrait(photo.metadata) else (2, 3)
        unit = max(1, height // down)
        size = (across * unit, down * unit)
        jpeg = photo.metadata.media_type == "image/jpeg"
        if size == (original_width, original_height) and (self.jpeg_quality is None or not jpeg):
            return card

        with Image.open(BytesIO(photo.content)) as source, BytesIO() as data:
            image = source.convert("RGB" if jpeg else "RGBA")
            if image.size != size:
                image = image.resize(size, Image.Resampling.LANCZOS)
            if jpeg:
                image.save(data, format="JPEG", quality=self.jpeg_quality or DEFAULT_EXPORT_JPEG_QUALITY,
                           subsampling=2, optimize=True)
            else:
                image.save(data, format="PNG", optimize=True)
            content = data.getvalue()
        return replace(card, portrait=ResolvedImage(inspect_image(content, photo.metadata.path), content))

    def _markup(
        self, title: str, sheets: list[list[dict]], double_cards: Set[str], height: int, page_offset: int,
        *, preview_script: str = "", auto_preview: bool = False,
    ) -> str:
        ratings = {(card["card_color"] or DEFAULT_CARD_ACCENT, card["difficulty"] or 0)
                   for sheet in sheets for card in sheet}
        return self.template.render(
            title=title, language=sheets[0][0]["language"] or "und", css=self.css, height_mm=height,
            sheets=sheets, double_cards=double_cards, page_offset=page_offset, clock_icon=self.clock_icon,
            difficulty_icons={rating: self._difficulty_icon(*rating) for rating in ratings},
            accent=DEFAULT_CARD_ACCENT, photo_mask=self.photo_mask,
            preview_script=preview_script, auto_preview=auto_preview,
        )

    def preview_card(self, card: PrintCard) -> tuple[str, int]:
        """Check the selected layout and supply a double fallback for automatic fit."""
        layout = card.design.layout
        double_cards = {str(card.recipe.id)} if layout == "double" else set()
        height = CARD_HEIGHT_MM * (2 if double_cards else 1)
        script = self.card_preview + "\npreviewCard(" + self.preflight + ", " + dumps(layout) + ");"
        html = self._markup(card.recipe.name, [[card.view()]], double_cards, height, 0,
                            preview_script=script, auto_preview=layout == "auto")
        return html, height

    def book_layout(self, title: str, cards: Iterable[PrintCard]) -> BookLayout:
        """Record the exact sheet assignments from the print layout."""
        sheets = []
        double_cards: set[str] = set()
        with closing(self._layouts(title, cards, single=False, reuse_page=True)) as layouts:
            for layout in layouts:
                sheets.extend(tuple(UUID(card["id"]) for card in sheet) for sheet in layout.sheets)
                double_cards = layout.double_cards
        return BookLayout(tuple(sheets), frozenset(double_cards))

    def preview_sheet(
        self, title: str, cards: Iterable[PrintCard], *, sheet: int, double_cards: Set[str],
    ) -> str:
        return self._markup(title, [[card.view() for card in cards]], double_cards,
                            CARD_HEIGHT_MM * SLOTS_PER_SHEET, sheet - 1)

    def render(self, title: str, cards: Iterable[PrintCard], *, single: bool = False) -> bytes:
        source = iter(cards)
        first = next(source, None)
        if first is None:
            raise CookbookError("a cookbook needs at least one card")
        if single and next(source, None) is not None:
            raise CookbookError("a card export requires exactly one recipe")
        writer = PdfWriter()
        with closing(self._layouts(title, chain((first,), source), single=single)) as layouts:
            for layout in layouts:
                page_count = len(layout.sheets)
                try:
                    raw = layout.page.pdf(
                        prefer_css_page_size=True, print_background=True, display_header_footer=False,
                        page_ranges=f"1-{page_count}" if layout.has_more else "",
                    )
                except BrowserError as exc:
                    raise CookbookError(f"Chromium could not write the PDF: {exc}") from exc
                _append_checked_pages(writer, raw, page_count, layout.height)

        writer.add_metadata({"/Title": title, "/Creator": "Cookbook Builder", "/Producer": "Cookbook Builder"})
        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    def _layouts(
        self, title: str, cards: Iterable[PrintCard], *, single: bool, reuse_page: bool = False,
    ) -> Iterator[_Layout]:
        carry: list[PrintCard] = []
        double_cards: set[str] = set()
        page_offset = 0
        with self._browser() as browser, ExitStack() as stack:
            shared = stack.enter_context(self._print_page(browser)) if reuse_page else None
            for batch, final in _card_batches(self._prepare_card(card) for card in cards):
                group = carry + batch
                with (nullcontext(shared) if shared is not None else self._print_page(browser)) as page:
                    sheets, remaining, height = self._fit(page, title, group, double_cards, page_offset, single)
                    # The next batch may fill the last sheet. All earlier sheets have final placements.
                    carry = group[-len(sheets[-1]):] if not final and remaining else []
                    ready = sheets[:-1] if carry else sheets
                    if ready:
                        yield _Layout(page, ready, page_offset, height, double_cards, not final)
                        page_offset += len(ready)

    @contextmanager
    def _print_page(self, browser: Browser) -> Iterator[Page]:
        context = browser.new_context(offline=True, service_workers="block", locale="en-US", timezone_id="UTC")
        try:
            page = context.new_page()
            page.route("**/*", lambda route: route.abort())
            page.emulate_media(media="print")
            yield page
        finally:
            context.close()

    @contextmanager
    def _browser(self) -> Iterator[Browser]:
        with sync_playwright() as playwright:
            browser = None
            last_error = None
            channels = [self.channel] if self.channel else [None, "chrome", "msedge"]
            for channel in channels:
                try:
                    browser = playwright.chromium.launch(channel=channel, headless=True, timeout=10000)
                    break
                except BrowserError as exc:
                    last_error = exc
            if browser is None:
                raise CookbookError(f"cannot start Chromium; install it with playwright install chromium "
                                    f"or select --browser-channel chrome/msedge. {last_error}")
            try:
                yield browser
            except BrowserError as exc:
                raise CookbookError(f"Chromium could not render the cards: {exc}") from exc
            finally:
                browser.close()

    def _fit(
        self, page: Page, title: str, cards: list[PrintCard], double_cards: set[str], page_offset: int, single: bool,
    ) -> tuple[list[list[dict]], int, int]:
        views = {}
        for card in cards:
            key = str(card.recipe.id)
            if key not in views:
                views[key] = card.view()
        ordered = [views[str(card.recipe.id)] for card in cards]
        double_cards.update(key for key, view in views.items() if view["layout"] == "double")
        while True:
            sheets, remaining = _paginate(ordered, double_cards)
            page_slots = SLOTS_PER_SHEET if not single else (2 if double_cards else 1)
            height = CARD_HEIGHT_MM * page_slots
            page.set_content(self._markup(title, sheets, double_cards, height, page_offset))
            try:
                overflows = page.evaluate(self.preflight)
            except BrowserError as exc:
                raise CookbookError(f"print preflight failed: {exc}") from exc
            if not overflows:
                return sheets, remaining, height
            for overflow in overflows:
                card = views[overflow["id"]]
                if overflow["id"] in double_cards or card["layout"] == "single":
                    areas = ", ".join(overflow["areas"])
                    name = card["name"]
                    size = "double" if overflow["id"] in double_cards else "single"
                    raise CookbookError(f"Print overflow for {overflow['id']} ({name}) in {areas} on the {size} card")
            double_cards.update(overflow["id"] for overflow in overflows)
