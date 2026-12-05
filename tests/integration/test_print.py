from io import BytesIO
from uuid import uuid4

import pdfplumber
import pytest
from pypdf import PdfReader

from src.cli import PROJECT, main
from src.models.recipe import CookbookError
from src.renderers.classic import ClassicRenderer
from src.repositories.assets import PORTRAIT


def assert_trim(reader, w, h):
    for page in reader.pages:
        assert float(page.mediabox.width) * 25.4 / 72 == pytest.approx(w, abs=.01)
        assert float(page.mediabox.height) * 25.4 / 72 == pytest.approx(h, abs=.01)


def test_prints_vector_text_five_circles_portraits_and_stable_pdf(workspace, contracts, saved):
    notes = ["https://example.com/" + "a" * 140, "A short editorial note."]
    workspace.recipes.update(contracts.recipe({**saved.document(), "notes": notes}))
    book = workspace.builder.define("Synthetic proof", [str(saved.id)], 4)
    # Only optimized files are available to the renderer.
    original_path = workspace.assets.resolve(saved.primary.asset_id).metadata.path
    (workspace.assets.root / original_path).unlink()
    renderer = ClassicRenderer(PROJECT / "templates")
    output = workspace.builder.build(book, renderer)
    repeat = workspace.builder.build(book, renderer)
    assert output == repeat
    single = PdfReader(BytesIO(workspace.builder.build_card(str(saved.id), renderer)))
    full = PdfReader(BytesIO(output))
    assert len(single.pages) == 1 and len(full.pages) == 2
    assert_trim(single, 210, 99)
    assert_trim(full, 210, 297)
    assert "DEMO CAFÉ" in single.pages[0].extract_text()
    for pdf in (single, full):
        for page in pdf.pages:
            text = page.extract_text()
            assert "https://example.com/" not in text
            assert "A short editorial note." not in text
    assert all(p.extract_text().count("Café leaves") == n for p, n in zip(full.pages, (3, 1)))
    with pdfplumber.open(BytesIO(output)) as pdf:
        for page, expected in zip(pdf.pages, (3, 1)):
            # A masked photo can be reported twice at the same position in the PDF.
            photos = {(i["x0"], i["top"]): i for i in page.images if i["srcsize"] == (120, 180)}
            assert len(photos) == expected
            for position, im in enumerate(sorted(photos.values(), key=lambda image: image["top"])):
                mm = 25.4 / 72
                assert im["width"] * mm == pytest.approx(66, abs=.35)
                assert im["height"] * mm == pytest.approx(99, abs=.35)
                assert im["top"] * mm == pytest.approx(99 * position, abs=.35)
                assert im["x0"] * mm == pytest.approx(144 if position == 1 else 0, abs=.35)
            circles = [c for c in page.curves if 13 < c["height"] < 17 and abs(c["width"] - c["height"]) < 1]
            assert sum(c["stroke"] for c in circles) == 5 * expected
            assert sum(c["fill"] for c in circles) == expected


def test_missing_derivative(workspace, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 3)
    image = workspace.assets.resolve(saved.primary.asset_id, PORTRAIT)
    (workspace.assets.root / image.metadata.path).unlink()
    with pytest.raises(CookbookError, match="missing asset file"):
        workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))


def test_saved_book_uses_current_recipe(workspace, contracts, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 1)
    edited = contracts.recipe({**saved.document(), "description": "Updated cookbook text."})
    workspace.recipes.update(edited)
    output = workspace.builder.build(workspace.books.get(str(book.id)), ClassicRenderer(PROJECT / "templates"))
    assert "Updated cookbook text." in PdfReader(BytesIO(output)).pages[0].extract_text()


@pytest.mark.parametrize("field", ["name", "instructions"])
def test_unprintable_content_has_no_partial_pdf(workspace, contracts, saved, field, capsys):
    record = saved.document()
    record[field] = "Long dish " * 200 if field == "name" else [{"text": "Stir gently. " * 140, "group": None}]
    workspace.recipes.update(contracts.recipe(record))
    book = workspace.builder.define("Long content", [str(saved.id)], 3)
    out = workspace.root / "proof.pdf"
    assert main(["--workspace", str(workspace.root), "build", str(book.id), "--out", str(out)]) == 2
    assert "Print overflow" in capsys.readouterr().err and not out.exists()


def test_mixed_book_order_escaped_text_and_unknown_four_five_ratings(workspace, contracts, saved):
    record = saved.document()
    record.update(difficulty=None, description="<script>test</script> & crème")
    workspace.recipes.update(contracts.recipe(record))
    ids = [str(saved.id)]
    for difficulty in (4, 5):
        another = contracts.recipe({**record, "id": str(uuid4()), "name": f"Level {difficulty}",
                                    "difficulty": difficulty})
        ids.append(str(workspace.library.save(another).id))
    book = workspace.builder.define("Proof", ids, 1)
    output = workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))
    text = PdfReader(BytesIO(output)).pages[0].extract_text()
    assert "<script>test</script> & crème" in text and "Unrated" in text
    assert text.index("DEMO CAFÉ") < text.index("LEVEL 4") < text.index("LEVEL 5")
    with pdfplumber.open(BytesIO(output)) as pdf:
        page = pdf.pages[0]
        circles = [c for c in page.curves if 13 < c["height"] < 17 and abs(c["width"] - c["height"]) < 1]
        rows = [[c for c in circles if int(c["top"] * 3 / page.height) == i] for i in range(3)]
        assert [sum(c["stroke"] for c in row) for row in rows] == [5, 5, 5]
        assert [sum(c["fill"] for c in row) for row in rows] == [0, 4, 5]
