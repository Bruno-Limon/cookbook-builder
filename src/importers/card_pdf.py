"""Native text and vector extraction for portrait, three-card reference PDFs."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata

import pdfplumber
from pypdf import PdfReader

from src.models.recipe import CookbookError, SourceRating
from src.repositories.files import digest, read_bytes
from src.repositories.assets import MAX_PIXELS

MAX_PDF_BYTES = 24 * 1024 * 1024
MAX_PAGES = 30
BULLETS = {"●", "•", "▪"}


@dataclass(frozen=True)
class ExtractedCard:
    name: str
    description: str | None
    ingredients: list[str]
    instructions: list[str]
    rating: SourceRating | None
    raw_text: str
    source_name: str
    fingerprint: str
    page: int
    slot: int
    symbols: list[bytes]
    diagnostics: list[str]
    skipped: list[dict]


def slugify(name: str) -> str:
    latin = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", latin.lower()).strip("-")


def lines(words: list[dict], tolerance: float) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if not rows or abs(word["top"] - rows[-1][0]["top"]) > tolerance:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def words_text(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words)


def bullet_list(words: list[dict], tolerance: float) -> tuple[list[str], list[str]]:
    items, raw = [], []
    for row in lines(words, tolerance):
        raw.append(words_text(row))
        if row[0]["text"] in BULLETS:
            items.append(words_text(row[1:]))
        elif items:
            items[-1] += " " + words_text(row)
        else:
            raise CookbookError("text before first column bullet; review the source layout")
    if not all(items):
        raise CookbookError("empty or ambiguously wrapped bullet")
    return items, raw


def orange(color) -> bool:
    return (isinstance(color, (tuple, list)) and len(color) == 3 and
            all(abs(a - b) < 0.08 for a, b in zip(color, (1.0, 0.6, 0.0))))


def read_rating(page, low: float, high: float, scale: float) -> SourceRating | None:
    shapes = [c for c in page.curves if low <= c["top"] < high and
              7 * scale <= c["height"] <= 24 * scale and c["width"] <= 26 * scale and
              ((c["stroke"] and orange(c["stroking_color"])) or
               (c["fill"] and orange(c["non_stroking_color"])))]
    # The source exporter sometimes splits one filled circle into adjacent paths.
    groups = []
    for c in sorted(shapes, key=lambda s: s["x0"]):
        filled = bool(c["fill"] and orange(c["non_stroking_color"]))
        if groups and c["x0"] <= groups[-1][0] + scale:
            groups[-1] = (max(groups[-1][0], c["x1"]), groups[-1][1] or filled)
        else:
            groups.append((c["x1"], filled))
    flags = [filled for _, filled in groups]
    if len(flags) in (3, 5) and any(flags) and flags == sorted(flags, reverse=True):
        return SourceRating(filled=sum(flags), total=len(flags))
    return None


def read_symbols(page, pdf: bytes, page_number: int, low: float, high: float) -> list[bytes]:
    candidates = sorted((im for im in page.images if low <= im["top"] < high and
                         im["height"] < page.height / 20 and im["width"] < page.width / 8),
                        key=lambda im: im["x0"])
    if len(candidates) > 4:
        raise CookbookError("too many source symbols in the rating row; review the PDF")
    if not candidates:
        return []
    objects = PdfReader(BytesIO(pdf)).pages[page_number - 1].images
    result = []
    for candidate in candidates:
        w, h = candidate["srcsize"]
        if w * h > min(MAX_PIXELS, 4_000_000):
            raise CookbookError("source symbol exceeds the pixel limit")
        try:
            im = objects["/" + candidate["name"]].image
        except (KeyError, IndexError) as exc:
            raise CookbookError("cannot resolve inline or nested source symbol") from exc
        if im is None:
            raise CookbookError("cannot decode source symbol")
        out = BytesIO()
        with im:
            clean = im.convert("RGBA")
            clean.info.clear()
            clean.save(out, format="PNG")
        result.append(out.getvalue())
    return result


def extract_card(path: Path, page_number: int, slot: int) -> ExtractedCard:
    pdf = read_bytes(path, MAX_PDF_BYTES)
    if not pdf.startswith(b"%PDF-") or slot not in (1, 2, 3):
        raise CookbookError("expected a PDF and a card position from 1 to 3")
    with pdfplumber.open(BytesIO(pdf)) as document:
        if not 1 <= page_number <= len(document.pages) <= MAX_PAGES:
            raise CookbookError(f"page outside input range or PDF exceeds {MAX_PAGES} pages")
        page = document.pages[page_number - 1]
        if not 0.68 <= page.width / page.height <= 0.73 or len(page.chars) > 80_000:
            raise CookbookError("expected a portrait A4 three-card PDF with bounded selectable text")
        scale = page.width / 595
        band = page.height / 3
        start, stop = band * (slot - 1), band * slot
        words = page.extract_words(x_tolerance=1.5 * scale, y_tolerance=2 * scale,
                                   extra_attrs=["size"])
        heading = [w for w in words if w["size"] >= 24 * scale and start <= w["top"] < start + band / 4]
        if not heading:
            raise CookbookError("skipped card: no native recipe heading (empty, separator or raster page)")
        following = [w["top"] for w in words if w["size"] >= 24 * scale and stop <= w["top"] < stop + band / 4]
        # A last bullet can start below the nominal trim in a presentation export.
        # Keep the entire column up to the next heading when that boundary is known.
        end = min(following) if following else stop
        head_top = min(w["top"] for w in heading)
        selected = [w for w in words if head_top <= w["top"] < end and
                    not (w["text"].isdigit() and w["top"] > page.height - 18 * scale
                         and abs(w["x0"] - page.width / 2) < 15 * scale)]
        if any(re.search(r"\(cid:\d+\)", w["text"]) for w in selected):
            raise CookbookError("unmapped PDF glyphs in selected card; review a native-text source")
        name = " ".join(words_text(row) for row in lines(heading, 2 * scale))
        bullet_words = [w for w in selected if w["text"] in BULLETS]
        anchors = []
        for x in sorted(w["x0"] for w in bullet_words):
            if not anchors or x - anchors[-1] > 3 * scale:
                anchors.append(x)
        if len(anchors) != 2 or anchors[1] - anchors[0] < page.width * 0.16:
            raise CookbookError("skipped card: expected two distinct bulleted columns")
        first_bullet = min(w["top"] for w in bullet_words)
        head_bottom = max(w["bottom"] for w in heading)
        description_rows = lines([w for w in selected if head_bottom <= w["top"] < first_bullet - 2 * scale],
                                 2 * scale)
        description = [words_text(row) for row in description_rows]
        high = description_rows[0][0]["top"] if description_rows else first_bullet
        low = head_top + 0.65 * max(w["size"] for w in heading)
        rating = read_rating(page, low, high, scale)
        symbols = read_symbols(page, pdf, page_number, low, high)
        body = [w for w in selected if w["top"] >= first_bullet - 2 * scale]
        split = anchors[1] - 2 * scale
        ingredients, raw_left = bullet_list([w for w in body if w["x0"] < split], 2.4 * scale)
        instructions, raw_right = bullet_list([w for w in body if w["x0"] >= split], 2.4 * scale)
        warnings = ["Text, artwork rights and attribution require review."]
        if not rating:
            warnings.append("Difficulty marks are missing or ambiguous; difficulty is unknown.")
        if symbols:
            warnings.append(f"{len(symbols)} source symbols retained as artwork; their meanings are unverified.")
        if any(w["bottom"] > stop for w in body):
            warnings.append("Source text crosses the nominal trim; the complete final line was retained.")
        skipped = [{"page": page_number, "card": n, "reason": "outside selected card"} for n in (1, 2, 3) if n != slot]
        skipped.extend({"page": n, "reason": "outside selected page"} for n in range(1, len(document.pages) + 1)
                       if n != page_number)
        return ExtractedCard(name, " ".join(description) or None, ingredients, instructions, rating,
                             "\n".join([name, *description, *raw_left, *raw_right]),
                             path.name, digest(pdf), page_number, slot, symbols, warnings, skipped)
