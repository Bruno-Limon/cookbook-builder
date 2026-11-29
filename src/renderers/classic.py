from base64 import b64encode
from dataclasses import dataclass
from importlib.metadata import version
from io import BytesIO
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from playwright.sync_api import Error as BrowserError, sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject

from src.models.recipe import CookbookError, Recipe
from src.repositories.assets import ResolvedImage
from src.repositories.files import digest


@dataclass(frozen=True)
class PrintCard:
    recipe: Recipe
    portrait: ResolvedImage
    marks: tuple[ResolvedImage, ...]

    def view(self) -> dict:
        def uri(image: ResolvedImage) -> str:
            return f"data:{image.metadata.media_type};base64," + b64encode(image.content).decode("ascii")

        first, _, rest = self.recipe.name.partition(" ")
        return {"id": str(self.recipe.id), "language": self.recipe.language, "first": first,
                "rest": rest, "photo": uri(self.portrait), "alt": self.recipe.primary.alt_text or self.recipe.name,
                "symbols": [uri(im) for im in self.marks], "difficulty": self.recipe.difficulty,
                "origins": [", ".join(v for v in (o.region, o.country) if v) for o in self.recipe.origins],
                "description": self.recipe.description, "ingredients": self.recipe.ingredients,
                "instructions": self.recipe.instructions, "notes": self.recipe.notes}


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
    writer.add_metadata({"/Title": title, "/Creator": "Cookbook Builder classic-v1", "/Producer": "Cookbook Builder"})
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def used_fonts(context, page) -> list[str]:
    session = context.new_cdp_session(page)
    try:
        session.send("DOM.enable")
        session.send("CSS.enable")
        root = session.send("DOM.getDocument")["root"]["nodeId"]
        names = set()
        for selector in (".title", ".ingredients li", ".steps li"):
            node = session.send("DOM.querySelector", {"nodeId": root, "selector": selector})["nodeId"]
            if node:
                usage = session.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
                names.update(font["postScriptName"] for font in usage if font["glyphCount"])
        return sorted(names)
    finally:
        session.detach()


class ClassicRenderer:
    def __init__(self, templates: Path, channel: str | None = None):
        self.env = Environment(loader=FileSystemLoader(templates), autoescape=select_autoescape(["html"]),
                               undefined=StrictUndefined)
        self.template = self.env.get_template("books/classic.html")
        self.css = (templates / "cards/classic.css").read_text(encoding="utf-8")
        self.preflight = Path(__file__).with_name("preflight.js").read_text(encoding="utf-8")
        self.template_hash = digest((self.css + self.preflight +
                                    (templates / "books/classic.html").read_text(encoding="utf-8")).encode())
        self.channel = channel

    def render(self, title: str, cards: list[PrintCard]) -> tuple[dict[str, bytes], dict]:
        if not cards:
            raise CookbookError("a cookbook needs at least one card")
        views = {}
        for card in cards:
            if card.recipe.id not in views:
                views[card.recipe.id] = card.view()
        ordered = [views[card.recipe.id] for card in cards]
        content = {}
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
                for single in (True, False):
                    sheets = [[ordered[0]]] if single else [ordered[i:i + 3] for i in range(0, len(ordered), 3)]
                    page.set_content(self.template.render(title=title, language=cards[0].recipe.language or "und",
                                                          css=self.css, single=single, sheets=sheets))
                    try:
                        layout = page.evaluate(self.preflight)
                    except BrowserError as exc:
                        raise CookbookError(f"print preflight failed: {exc}") from exc
                    raw = page.pdf(prefer_css_page_size=True, print_background=True, display_header_footer=False)
                    filename = "first-card.pdf" if single else "cookbook.pdf"
                    content[filename] = checked_pdf(raw, title, len(sheets), 99 if single else 297)
                content["preview.html"] = page.content().encode("utf-8")
                details = {"template": "classic-v1", "template_sha256": self.template_hash,
                           "renderer_version": "0.1.0",
                           "packages": {name: version(name) for name in ("playwright", "pypdf", "Pillow", "Jinja2")},
                           "chromium": browser.version, "fonts": used_fonts(context, page), "pages": len(sheets),
                           "layout": layout}
                return content, details
            finally:
                browser.close()
