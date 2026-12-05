from base64 import b64encode
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from playwright.sync_api import Error as BrowserError, sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

from src.models.recipe import CookbookError, PrintableRecipe
from src.repositories.assets import MAX_IMAGE_BYTES, LabeledImage, ResolvedImage
from src.repositories.files import read_bytes


@dataclass(frozen=True)
class PrintCard:
    recipe: PrintableRecipe
    portrait: ResolvedImage
    photo_alt: str | None
    flags: tuple[LabeledImage, ...] = ()
    icons: tuple[LabeledImage, ...] = ()

    def view(self) -> dict:
        def uri(image: ResolvedImage) -> str:
            return f"data:{image.metadata.media_type};base64," + b64encode(image.content).decode("ascii")

        def labeled(artwork: LabeledImage) -> dict:
            return {"label": artwork.label, "src": uri(artwork.image) if artwork.image else None}

        first, _, rest = self.recipe.name.partition(" ")
        return {"id": str(self.recipe.id), "language": self.recipe.language, "first": first,
                "rest": rest, "photo": uri(self.portrait), "alt": self.photo_alt or self.recipe.name,
                "difficulty": self.recipe.difficulty,
                "time": self.recipe.time, "calories": self.recipe.calories,
                "flags": [labeled(flag) for flag in self.flags], "icons": [labeled(icon) for icon in self.icons],
                "description": self.recipe.description, "ingredients": self.recipe.ingredients,
                "instructions": self.recipe.instructions}


def checked_pdf(raw: bytes, title: str, expected_pages: int, height_mm: int) -> bytes:
    reader = PdfReader(BytesIO(raw))
    if len(reader.pages) != expected_pages:
        raise CookbookError(f"expected {expected_pages} PDF pages, got {len(reader.pages)}")
    writer = PdfWriter()
    for page in reader.pages:
        sizes = (float(page.mediabox.width), float(page.mediabox.height))
        if any(abs(pt * 25.4 / 72 - mm) > 0.5 for pt, mm in zip(sizes, (210, height_mm))):
            raise CookbookError(f"unexpected PDF MediaBox {sizes}")
        # Chromium rounds up to device pixels. Record the actual nominal trim in points.
        page.mediabox = RectangleObject([0, 0, 210 * 72 / 25.4, height_mm * 72 / 25.4])
        writer.add_page(page)
    writer.add_metadata({"/Title": title, "/Creator": "Cookbook Builder", "/Producer": "Cookbook Builder"})
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


class ClassicRenderer:
    def __init__(self, templates: Path, channel: str | None = None):
        self.env = Environment(loader=FileSystemLoader(templates), autoescape=select_autoescape(["html"]),
                               undefined=StrictUndefined)
        self.template = self.env.get_template("books/classic.html")
        self.css = (templates / "cards/classic.css").read_text(encoding="utf-8")
        self.preflight = Path(__file__).with_name("preflight.js").read_text(encoding="utf-8")
        self.channel = channel
        icons = templates.parent / "assets/img/optimized/icons"

        def icon_uri(name: str) -> str:
            return "data:image/png;base64," + b64encode(read_bytes(icons / name, MAX_IMAGE_BYTES)).decode("ascii")

        self.clock_icon = icon_uri("clock.png")
        self.difficulty_icons = tuple(icon_uri(f"difficulty-{score}.png") for score in range(6))

    def render(self, title: str, cards: list[PrintCard], *, single: bool = False) -> bytes:
        if not cards:
            raise CookbookError("a cookbook needs at least one card")
        if single and len(cards) != 1:
            raise CookbookError("a card export requires exactly one recipe")
        views = {}
        for card in cards:
            if card.recipe.id not in views:
                views[card.recipe.id] = card.view()
        ordered = [views[card.recipe.id] for card in cards]
        sheets = [ordered[i:i + 3] for i in range(0, len(ordered), 3)]
        with sync_playwright() as playwright:
            browser = None
            last_error = None
            channels = [self.channel] if self.channel else [None, "chrome", "msedge"]
            for channel in channels:
                try:
                    browser = playwright.chromium.launch(channel=channel, headless=True)
                    break
                except BrowserError as exc:
                    last_error = exc
            if browser is None:
                raise CookbookError(f"cannot start Chromium; install it with playwright install chromium "
                                    f"or select --browser-channel chrome/msedge. {last_error}")
            try:
                context = browser.new_context(offline=True, service_workers="block", locale="en-US", timezone_id="UTC")
                page = context.new_page()
                page.route("**/*", lambda route: route.abort())
                page.emulate_media(media="print")
                page.set_content(self.template.render(title=title, language=cards[0].recipe.language or "und",
                                                      css=self.css, single=single, sheets=sheets,
                                                      clock_icon=self.clock_icon, difficulty_icons=self.difficulty_icons))
                try:
                    page.evaluate(self.preflight)
                except BrowserError as exc:
                    raise CookbookError(f"print preflight failed: {exc}") from exc
                raw = page.pdf(prefer_css_page_size=True, print_background=True, display_header_footer=False)
                return checked_pdf(raw, title, len(sheets), 99 if single else 297)
            finally:
                browser.close()
