from io import BytesIO
import json
from uuid import uuid4

import pdfplumber
import pytest
from pypdf import PdfReader

from src.cli import PROJECT, main
from src.models.recipe import Conflict, CookbookError
from src.renderers.classic import ClassicRenderer
from src.repositories.assets import PORTRAIT
from src.repositories.files import digest


def assert_trim(reader, w, h):
    for page in reader.pages:
        assert float(page.mediabox.width) * 25.4 / 72 == pytest.approx(w, abs=.01)
        assert float(page.mediabox.height) * 25.4 / 72 == pytest.approx(h, abs=.01)


def test_prints_vector_text_five_circles_portraits_and_stable_pdf(workspace, saved):
    book = workspace.builder.define("Synthetic proof", [str(saved.id)], 4)
    # Only optimized files are available to the renderer.
    original_path = workspace.assets.resolve(saved.primary.asset_id).metadata.path
    (workspace.assets.root / original_path).unlink()
    renderer = ClassicRenderer(PROJECT / "templates")
    output = workspace.builder.build(book, renderer)
    repeat = workspace.builder.build(book, renderer)
    assert {k: digest(v) for k, v in output.items()} == {k: digest(v) for k, v in repeat.items()}
    single = PdfReader(BytesIO(output["first-card.pdf"]))
    full = PdfReader(BytesIO(output["cookbook.pdf"]))
    assert len(single.pages) == 1 and len(full.pages) == 2
    assert_trim(single, 210, 99)
    assert_trim(full, 210, 297)
    assert "DEMO CAFÉ" in single.pages[0].extract_text()
    assert all(p.extract_text().count("Café leaves") == n for p, n in zip(full.pages, (3, 1)))
    with pdfplumber.open(BytesIO(output["cookbook.pdf"])) as pdf:
        for page, expected in zip(pdf.pages, (3, 1)):
            photos = [i for i in page.images if i["srcsize"] == (120, 180)]
            assert len(photos) == expected
            for position, im in enumerate(photos):
                mm = 25.4 / 72
                assert im["width"] * mm == pytest.approx(66, abs=.35)
                assert im["height"] * mm == pytest.approx(99, abs=.35)
                assert im["top"] * mm == pytest.approx(99 * position, abs=.35)
                assert im["x0"] * mm == pytest.approx(144 if position == 1 else 0, abs=.35)
            circles = [c for c in page.curves if 13 < c["height"] < 17 and abs(c["width"] - c["height"]) < 1]
            assert sum(c["stroke"] for c in circles) == 5 * expected
            assert sum(c["fill"] for c in circles) == expected
    edition = json.loads(output["edition.json"])
    assert edition["pages"] == 2 and edition["fonts"]
    assert all(c["body_pt"] >= 9 and c["photo_mm"] == [66, 99] for c in edition["layout"])
    assert edition["files"]["cookbook.pdf"] == digest(output["cookbook.pdf"])


def test_revision_pins_and_missing_derivative(workspace, contracts, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 3)
    image = workspace.assets.resolve(saved.primary.asset_id, PORTRAIT)
    (workspace.assets.root / image.metadata.path).unlink()
    with pytest.raises(CookbookError, match="missing asset file"):
        workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))
    workspace.recipes.update(contracts.recipe({**saved.document(), "description": "Updated"}), 1)
    with pytest.raises(CookbookError):
        workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))


def test_stale_book_is_rejected(workspace, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 1)
    workspace.recipes.update(saved, 1)
    with pytest.raises(Conflict, match="pins revision 1"):
        workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))


@pytest.mark.parametrize("field", ["name", "instructions"])
def test_unprintable_content_has_no_partial_bundle(workspace, contracts, saved, field, capsys):
    record = saved.document()
    record[field] = "Long dish " * 200 if field == "name" else [{"text": "Stir gently. " * 140, "group": None}]
    workspace.recipes.update(contracts.recipe(record), 1)
    book = workspace.builder.define("Long content", [str(saved.id)], 3)
    out = workspace.root / "proof"
    assert main(["--workspace", str(workspace.root), "build", str(book.id), "--out", str(out)]) == 2
    assert "Print overflow" in capsys.readouterr().err and not out.exists()


def test_mixed_book_order_escaped_text_and_unknown_four_five_ratings(workspace, contracts, saved):
    record = saved.document()
    record.update(difficulty=None, description="<script>test</script> & crème")
    workspace.recipes.update(contracts.recipe(record), 1)
    ids = [str(saved.id)]
    for difficulty in (4, 5):
        another = contracts.recipe({**record, "id": str(uuid4()), "name": f"Level {difficulty}",
                                    "difficulty": difficulty, "source": {**record["source"], "card": difficulty - 2}})
        ids.append(str(workspace.library.save(another).id))
    book = workspace.builder.define("Proof", ids, 1)
    output = workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))
    html = output["preview.html"].decode()
    assert "&lt;script&gt;test&lt;/script&gt;" in html and 'aria-label="Difficulty unknown"' in html
    for section, recipe_id, filled in zip(html.split("<article ")[1:], ids, (0, 4, 5), strict=True):
        assert f'data-recipe="{recipe_id}"' in section
        assert section.count('class="circle"') == 5 - filled and section.count('class="circle filled"') == filled
    with pdfplumber.open(BytesIO(output["cookbook.pdf"])) as pdf:
        circles = [c for c in pdf.pages[0].curves if c["fill"] and 13 < c["height"] < 17]
        assert [sum(int(c["top"] * 3 / pdf.pages[0].height) == i for c in circles) for i in range(3)] == [0, 4, 5]
