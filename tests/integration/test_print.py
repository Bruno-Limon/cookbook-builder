from io import BytesIO
import re
from uuid import uuid4

import pdfplumber
import pytest
from PIL import Image, ImageColor
from pypdf import PdfReader

from src.cli import PROJECT, main
from src.course_settings import COURSE_COLORS
from src.models.card_design import CardDesign, TitleAccentSelection
from src.models.nutrition import FoodInput, Nutrients
from src.models.recipe import CookbookError
from src.renderers import classic
from src.renderers.classic import ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, ResolvedImage, inspect_image


def assert_trim(reader, w, h):
    for page in reader.pages:
        assert float(page.mediabox.width) * 25.4 / 72 == pytest.approx(w, abs=.01)
        assert float(page.mediabox.height) * 25.4 / 72 == pytest.approx(h, abs=.01)


@pytest.fixture
def long_recipe(workspace, contracts, saved):
    record = saved.document()
    record.update(
        id=str(uuid4()), name="Long recipe",
        ingredients=[
            {**record["ingredients"][0], "original_text": f"Ingredient {n}",
             "group": "Sauce" if n <= 12 else "Marinade"}
            for n in range(1, 26)
        ],
        instructions=[
            {"group": "Mixing", "text": "Combine the ingredients."},
            {"group": "Mixing", "text": "Mix until smooth."},
            {"group": "Serving", "text": "Finish the sauce."},
        ],
    )
    return workspace.library.save(contracts.recipe(record))


def test_prints_vector_text_markers_portraits_and_stable_pdf(workspace, contracts, saved, monkeypatch):
    monkeypatch.setattr(classic, "MAX_BATCH_CARDS", 4)
    notes = ["https://example.com/" + "a" * 140, "A short editorial note."]
    record = saved.document()
    record["instructions"][0]["timers"] = [{"name": "Cooking session timer", "duration_seconds": 90}]
    workspace.recipes.update(contracts.recipe({
        **record, "notes": notes, "time": 20, "calories": 650,
        "origins": [{"country": "FR", "region": "Occitania"}],
    }))
    book = workspace.builder.define("Synthetic proof", [str(saved.id)], 7)
    # Only optimized files are available to the renderer.
    original_path = workspace.assets.resolve(saved.images[0].asset_id).metadata.path
    (workspace.assets.root / original_path).unlink()
    renderer = ClassicRenderer(PROJECT / "templates")
    output = workspace.builder.build(book, renderer)
    repeat = workspace.builder.build(book, renderer)
    assert output == repeat
    single = PdfReader(BytesIO(workspace.builder.build_card(str(saved.id), renderer)))
    full = PdfReader(BytesIO(output))
    assert len(single.pages) == 1 and len(full.pages) == 3
    assert_trim(single, 210, 99)
    assert_trim(full, 210, 297)
    assert "DEMO CAFÉ" in single.pages[0].extract_text()
    for pdf in (single, full):
        for page in pdf.pages:
            text = page.extract_text()
            assert "https://example.com/" not in text
            assert "A short editorial note." not in text
            assert "Cooking session timer" not in text
    assert all(p.extract_text().count("Café leaves") == n for p, n in zip(full.pages, (3, 3, 1), strict=True))
    with pdfplumber.open(BytesIO(output)) as pdf:
        for page, photo_x in zip(pdf.pages, ((0, 150, 0), (150, 0, 150), (0,)), strict=True):
            expected = len(photo_x)
            # A masked photo can be reported twice at the same position in the PDF.
            mm = 25.4 / 72
            photos = {(i["x0"], i["top"]): i for i in page.images if i["height"] * mm > 90}
            assert len(photos) == expected
            for position, im in enumerate(sorted(photos.values(), key=lambda image: image["top"])):
                assert im["width"] * mm == pytest.approx(60, abs=.5)
                assert im["height"] * mm == pytest.approx(99, abs=.35)
                assert im["top"] * mm == pytest.approx(99 * position, abs=.35)
                assert im["x0"] * mm == pytest.approx(photo_x[position], abs=.35)
            ratings = [image for image in page.images if image["srcsize"] == (450, 80)]
            assert len(ratings) == expected
            assert all(image["width"] / image["height"] == pytest.approx(450 / 80, abs=.01) for image in ratings)
            clocks = [image for image in page.images if image["srcsize"] == (128, 128)]
            assert len(clocks) == expected
            assert all(image["width"] == pytest.approx(image["height"], abs=.01) for image in clocks)
            bullets = [char for char in page.chars if char["text"] == "•"]
            assert len(bullets) == (len(saved.ingredients) + len(saved.instructions)) * expected
            first_step = next(char for char in page.chars if char["text"] == "W")
            step_bullet = next(bullet for bullet in bullets if 0 < first_step["x0"] - bullet["x0"] < 20)
            assert step_bullet["matrix"][5] == pytest.approx(first_step["matrix"][5], abs=.01)
            separators = [r for r in page.rects if 0 < r["width"] < 2 and 3 < r["height"] < 15]
            assert len(separators) == 3 * expected
            assert all(r["height"] == pytest.approx(separators[0]["height"], abs=.05) for r in separators)


def test_book_prints_with_a_missing_derivative(workspace, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 3)
    image = workspace.assets.resolve(saved.images[0].asset_id, PORTRAIT)
    (workspace.assets.root / image.metadata.path).unlink()
    renderer = ClassicRenderer(PROJECT / "templates")
    with pytest.raises(CookbookError, match="missing asset file"):
        workspace.builder.build_card(str(saved.id), renderer)

    output = workspace.builder.build(book, renderer)
    pdf = PdfReader(BytesIO(output))
    assert len(pdf.pages) == 1
    assert_trim(pdf, 210, 297)
    assert pdf.pages[0].extract_text().count("DEMO CAFÉ") == 3
    with pdfplumber.open(BytesIO(output)) as printed:
        assert all(image["height"] * 25.4 / 72 < 50 for image in printed.pages[0].images)


def test_pdfs_print_calculated_calories_or_pending_for_each_card(workspace, contracts, saved):
    food = workspace.foods.create(FoodInput(name="Test grain", nutrients=Nutrients(energy_kcal=240)))
    record = saved.document()
    ingredient = {**record["ingredients"][0], "food_id": food.id, "quantity": {"min": 50.3, "max": 80.3}, "unit": "g"}
    ready = workspace.recipes.update(contracts.recipe({**record, "calories": None, "ingredients": [ingredient]}))
    pending = workspace.recipes.create(contracts.recipe({
        **record, "id": str(uuid4()), "name": "Pending energy", "calories": None,
        "ingredients": [{**ingredient, "quantity": None}],
    }))
    renderer = ClassicRenderer(PROJECT / "templates")

    single = PdfReader(BytesIO(workspace.builder.build_card(str(ready.id), renderer)))
    assert_trim(single, 210, 99)
    assert "120–192 kcal" in single.pages[0].extract_text()

    book = workspace.builder.define("Energy proof", [str(ready.id), str(pending.id)], 1)
    output = PdfReader(BytesIO(workspace.builder.build(book, renderer)))
    assert_trim(output, 210, 297)
    text = output.pages[0].extract_text()
    assert "120–192 kcal" in text
    assert "Calories pending" in text


def test_pdfs_include_linked_ingredient_forms_and_household_fractions(workspace, contracts, saved):
    milk = workspace.foods.create(FoodInput(name="Milk", form="Whole"))
    record = saved.document()
    line = record["ingredients"][0]
    recipe = workspace.recipes.update(contracts.recipe({
        **record, "ingredients": [
            {**line, "name": milk.name, "food_id": milk.id, "quantity": 150, "original_text": "150 g milk", "group": "Batter"},
            {**line, "name": "Salt", "quantity": 0.5, "unit": "teaspoon", "original_text": "0.5 teaspoons salt", "group": "Seasoning"},
        ],
        "instructions": [{"text": "Mix thoroughly.", "group": "Mixing"}],
    }))
    renderer = ClassicRenderer(PROJECT / "templates")
    book = workspace.builder.define("Ingredient wording proof", [str(recipe.id)], 1)

    card = workspace.builder.build_card(str(recipe.id), renderer)
    token = workspace.settings.set_design(recipe.id, CardDesign(layout="double"), token=None)
    cookbook = workspace.builder.build(book, renderer)
    for output in (card, cookbook):
        with PdfReader(BytesIO(output)) as pdf:
            text = pdf.pages[0].extract_text()
        assert "150 g milk (Whole)" in text
        assert "1/2 teaspoon salt" in text
        assert text.index("Batter") < text.index("150 g milk") < text.index("Seasoning") < text.index("1/2 teaspoon salt")
        assert text.index("Mixing") < text.index("Mix thoroughly.")
        with pdfplumber.open(BytesIO(output)) as pdf:
            page = pdf.pages[0]
            ingredient = page.search("150 g milk", regex=False)[0]["chars"][0]
            variety = page.search("(Whole)", regex=False)[0]["chars"][0]
            assert variety["size"] < ingredient["size"]
            assert all(light > dark for light, dark in zip(variety["non_stroking_color"], ingredient["non_stroking_color"], strict=True))

    workspace.settings.set_design(recipe.id, CardDesign(layout="double", show_ingredient_forms=False), token=token)
    with PdfReader(BytesIO(workspace.builder.build(book, renderer))) as pdf:
        text = pdf.pages[0].extract_text()
    assert "150 g milk" in text and "(Whole)" not in text
    assert "1/2 teaspoon salt" in text
    stored = workspace.recipes.get(recipe.id).ingredients
    assert [row.original_text for row in stored] == ["150 g milk", "0.5 teaspoons salt"]
    assert stored[1].quantity == 0.5


def test_course_accent_and_strip_follow_the_text_side(workspace, contracts, saved, long_recipe, monkeypatch):
    monkeypatch.setattr(classic, "MAX_BATCH_CARDS", 3)
    starter = workspace.recipes.update(contracts.recipe({
        **saved.document(),
        "classification": {"category": "main", "course": ["appetizer", "side"], "tags": []},
    }))
    chowder = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Chowder",
        "classification": {"category": "soup", "course": ["first-course"], "tags": []},
    }))
    legacy = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Legacy dish",
        "classification": {"category": "main", "course": [], "tags": []},
    }))
    side = workspace.recipes.update(contracts.recipe({
        **long_recipe.document(),
        "classification": {"category": "side", "course": ["side"], "tags": []},
    }))
    ids = [str(recipe.id) for recipe in (starter, chowder, legacy, side, starter, side)]
    book = workspace.builder.define("Course colors", ids, 1)
    output = workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))
    assert_trim(PdfReader(BytesIO(output)), 210, 297)

    def color_of(item):
        return tuple(round(component * 255) for component in item["non_stroking_color"])

    with pdfplumber.open(BytesIO(output)) as proof:
        mm = 25.4 / 72
        expected = (
            [(207.6, 0, 99, "appetizer"), (0, 99, 99, "first-course")],
            [(0, 0, 198, "side"), (207.6, 198, 99, "appetizer")],
            [(207.6, 0, 198, "side")],
        )
        for page, strips in zip(proof.pages, expected, strict=True):
            marks = [r for r in page.rects if 2 < r["width"] * mm < 3 and r["height"] * mm > 95]
            for mark, (left, top, height, course) in zip(marks, strips, strict=True):
                assert (mark["x0"] * mm, mark["top"] * mm, mark["height"] * mm) == pytest.approx(
                    (left, top, height), abs=.4,
                )
                assert color_of(mark) == ImageColor.getrgb(COURSE_COLORS[course])

        title = proof.pages[0].search("CHOWDER")[0]
        assert {color_of(char) for char in title["chars"]} == {ImageColor.getrgb(COURSE_COLORS["first-course"])}


def test_saved_card_designs_control_print_size_side_and_accent(workspace, contracts, saved, long_recipe):
    saved = workspace.recipes.update(contracts.recipe({**saved.document(), "name": "Lemon Oil Soup"}))
    mapped = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Mapped appetizer",
        "classification": {"category": "appetizer", "course": ["appetizer"], "tags": []},
    }))
    _, colors_token = workspace.settings.colors()
    workspace.settings.set_colors({"appetizer": "#207160"}, token=colors_token)
    workspace.settings.set_design(saved.id, CardDesign(
        image_side="right", layout="double", accent_color="#694082",
        title_accent=TitleAccentSelection(start=len("Lemon "), text="Oil"),
    ), token=None)
    renderer = ClassicRenderer(PROJECT / "templates")

    standalone = workspace.builder.build_card(str(saved.id), renderer)
    assert_trim(PdfReader(BytesIO(standalone)), 210, 198)
    book = workspace.builder.define("Configured print", [str(saved.id), str(mapped.id)], 1)
    output = workspace.builder.build(book, renderer)
    assert_trim(PdfReader(BytesIO(output)), 210, 297)

    mm = 25.4 / 72
    with pdfplumber.open(BytesIO(standalone)) as card_pdf, pdfplumber.open(BytesIO(output)) as book_pdf:
        assert len(book_pdf.pages) == len(card_pdf.pages) == 1
        for document, expected in (
            (card_pdf, [(0, 0, 198, "#694082")]),
            (book_pdf, [(0, 0, 198, "#694082"), (0, 198, 99, "#207160")]),
        ):
            page = document.pages[0]
            title = page.search("LEMON OIL SOUP")[0]
            accent = ImageColor.getrgb("#694082")
            accented_text = "".join(char["text"] for char in title["chars"]
                                    if tuple(round(value * 255) for value in char["non_stroking_color"]) == accent)
            assert accented_text.strip() == "OIL"
            portrait = next(image for image in page.images if image["width"] * mm > 50)
            assert portrait["x0"] * mm == pytest.approx(150, abs=.5)
            marks = [r for r in page.rects if 2 < r["width"] * mm < 3 and r["height"] * mm > 95]
            for mark, (left, top, height, color) in zip(marks, expected, strict=True):
                assert (mark["x0"] * mm, mark["top"] * mm, mark["height"] * mm) == pytest.approx(
                    (left, top, height), abs=.5,
                )
                assert tuple(round(component * 255) for component in mark["non_stroking_color"]) == ImageColor.getrgb(color)

    workspace.settings.set_design(long_recipe.id, CardDesign(layout="single"), token=None)
    with pytest.raises(CookbookError, match="on the single card"):
        workspace.builder.build_card(str(long_recipe.id), renderer)


def test_book_keeps_available_photos_and_prints_regular_and_double_cards_without_them(
    workspace, contracts, saved, long_recipe,
):
    without_photo = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Photo-free dish", "images": [],
        "description": "A longer description that wraps across multiple lines. " * 4,
    }))
    workspace.recipes.update(contracts.recipe({
        **long_recipe.document(), "images": [{"asset_id": "unregistered-photo"}],
    }))
    ids = [str(recipe.id) for recipe in (saved, without_photo, long_recipe)]
    book = workspace.builder.define("Mixed photos", ids, 1)
    output = workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))

    pdf = PdfReader(BytesIO(output))
    assert len(pdf.pages) == 2
    assert_trim(pdf, 210, 297)
    text = pdf.pages[0].extract_text()
    assert text.index("DEMO CAFÉ") < text.index("PHOTO-FREE DISH")
    assert "LONG RECIPE" in pdf.pages[1].extract_text()
    assert pdf.pages[1].extract_text().count("Ingredient ") == 25
    with pdfplumber.open(BytesIO(output)) as printed:
        mm = 25.4 / 72
        titles = printed.pages[0].search(r"DEMO CAF.|PHOTO-FREE DISH")
        title_offsets = [title["top"] * mm - 99 * slot for slot, title in enumerate(titles)]
        assert title_offsets == pytest.approx([title_offsets[0]] * 2, abs=.35)
        photo_positions = {
            (image["x0"] * mm, image["top"] * mm)
            for image in printed.pages[0].images if image["height"] * mm > 50
        }
        assert len(photo_positions) == 1
        assert next(iter(photo_positions)) == pytest.approx((0, 0), abs=.35)
        assert all(image["height"] * mm < 50 for image in printed.pages[1].images)


def test_book_reports_a_changed_portrait(workspace, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 1)
    portrait = workspace.assets.resolve(saved.images[0].asset_id, PORTRAIT)
    original = workspace.assets.resolve(saved.images[0].asset_id)
    (workspace.assets.root / portrait.metadata.path).write_bytes(original.content)
    with pytest.raises(CookbookError, match="asset bytes or dimensions changed"):
        workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))


def test_export_quality_applies_at_native_size_when_photo_is_below_the_resolution_cap(workspace, saved):
    photo = workspace.assets.resolve(saved.images[0].asset_id, PORTRAIT)
    card = PrintCard(workspace.recipes.get_for_print(saved.id), photo, None)
    size_cap = 720
    renderer = ClassicRenderer(PROJECT / "templates", max_photo_height=size_cap)
    assert renderer._prepare_card(card) is card

    quantization = []
    for quality in (85, 88):
        renderer = ClassicRenderer(PROJECT / "templates", max_photo_height=size_cap, jpeg_quality=quality)
        prepared = renderer._prepare_card(card).portrait
        assert prepared is not None
        with Image.open(BytesIO(prepared.content)) as encoded:
            assert encoded.size == (photo.metadata.width, photo.metadata.height)
            quantization.append(sum(encoded.quantization[0]))
    assert quantization[0] > quantization[1]


def test_export_resolution_preserves_png_transparency(workspace, saved):
    with Image.new("RGBA", (10, 15), (10, 20, 30, 128)) as original, BytesIO() as buffer:
        original.save(buffer, format="PNG")
        content = buffer.getvalue()
    photo = ResolvedImage(inspect_image(content, "portrait.png"), content)
    card = PrintCard(workspace.recipes.get_for_print(saved.id), photo, None)
    renderer = ClassicRenderer(PROJECT / "templates", max_photo_height=10, jpeg_quality=85)
    prepared = renderer._prepare_card(card).portrait
    assert prepared is not None
    with Image.open(BytesIO(prepared.content)) as encoded:
        assert encoded.format == "PNG" and encoded.size == (6, 9)
        assert encoded.getpixel((0, 0))[3] == 128


def test_saved_book_uses_current_recipe(workspace, contracts, saved):
    book = workspace.builder.define("Proof", [str(saved.id)], 1)
    edited = contracts.recipe({**saved.document(), "description": "Updated cookbook text."})
    workspace.recipes.update(edited)
    output = workspace.builder.build(workspace.books.get(str(book.id)), ClassicRenderer(PROJECT / "templates"))
    assert "Updated cookbook text." in PdfReader(BytesIO(output)).pages[0].extract_text()


def test_overflow_switches_to_double_card_with_fixed_font_sizes(workspace, contracts, saved):
    record = saved.document()
    ingredient = record["ingredients"][0]
    dense = workspace.recipes.create(contracts.recipe({
        **record, "id": str(uuid4()), "name": "Dense recipe",
        "ingredients": [{**ingredient, "original_text": f"Dense ingredient {n}"} for n in range(1, 15)],
    }))
    book = workspace.builder.define("Fixed print sizes", [str(recipe.id) for recipe in (saved, dense, saved)], 1)
    output = workspace.builder.build(book, ClassicRenderer(PROJECT / "templates"))

    with pdfplumber.open(BytesIO(output)) as printed:
        assert len(printed.pages) == 2
        first = printed.pages[0]
        card_height = 99 * 72 / 25.4
        regular = first.crop((0, 0, first.width, card_height))
        double = first.crop((0, card_height, first.width, first.height))
        for regular_text, double_text, size in (
            ("DEMO CAFÉ", "DENSE RECIPE", 40),
            ("10 min", "10 min", 9.75),
            ("Synthetic recipe", "Synthetic recipe", 11),
            ("50 g flour", "Dense ingredient 14", 11),
        ):
            regular_char = regular.search(regular_text)[0]["chars"][0]
            double_char = double.search(double_text)[0]["chars"][0]
            assert (regular_char["size"], double_char["size"]) == pytest.approx((size, size), abs=.05)

        regular_title = regular.search("DEMO CAFÉ")[0]["chars"][0]
        double_title = double.search("DENSE RECIPE")[0]["chars"][0]
        assert double_title["matrix"][5] + card_height == pytest.approx(regular_title["matrix"][5], abs=.5)


def test_overflow_uses_a_double_card_with_ordered_groups(workspace, long_recipe):
    output = workspace.builder.build_card(str(long_recipe.id), ClassicRenderer(PROJECT / "templates"))
    pdf = PdfReader(BytesIO(output))
    assert len(pdf.pages) == 1
    assert_trim(pdf, 210, 198)
    text = pdf.pages[0].extract_text()
    assert text.index("Sauce") < text.index("Ingredient 12") < text.index("Marinade") < text.index("Ingredient 25")
    assert text.count("Ingredient ") == 25
    assert text.index("Mixing") < text.index("Combine the ingredients.") < text.index("Mix until smooth.")
    assert text.index("Mix until smooth.") < text.index("Serving") < text.index("Finish the sauce.")
    with pdfplumber.open(BytesIO(output)) as printed:
        bullets = [char for char in printed.pages[0].chars if char["text"] == "•"]
    left, right = sorted({bullet["x0"] for bullet in bullets})
    ingredient_rows = sorted(bullet["top"] for bullet in bullets if bullet["x0"] == left)
    method_rows = sorted(bullet["top"] for bullet in bullets if bullet["x0"] == right)
    assert len(ingredient_rows) == len(long_recipe.ingredients)
    assert len(method_rows) == len(long_recipe.instructions)
    assert method_rows[1] - method_rows[0] == pytest.approx(ingredient_rows[1] - ingredient_rows[0], abs=.3)


@pytest.mark.parametrize("batch_limit", [3, 18], ids=["multiple-batches", "single-batch"])
def test_mixed_sizes_keep_book_order_and_cut_lines(workspace, saved, long_recipe, monkeypatch, batch_limit):
    monkeypatch.setattr(classic, "MAX_BATCH_CARDS", batch_limit)
    short, long = str(saved.id), str(long_recipe.id)
    book = workspace.builder.define("Mixed sizes", [short, short, long, short, short, long, short, long], 1)
    renderer = ClassicRenderer(PROJECT / "templates")
    output = workspace.builder.build(book, renderer)
    pdf = PdfReader(BytesIO(output))
    assert_trim(pdf, 210, 297)
    assert [re.findall(r"DEMO CAFÉ|LONG RECIPE", page.extract_text()) for page in pdf.pages] == [
        ["DEMO CAFÉ", "DEMO CAFÉ"], ["LONG RECIPE", "DEMO CAFÉ"], ["DEMO CAFÉ", "LONG RECIPE"],
        ["DEMO CAFÉ", "LONG RECIPE"],
    ]
    preview = workspace.builder.preview_book(book, renderer, sheet=4)
    assert preview.sheet_count == len(pdf.pages)
    assert preview.placement_sheets == (1, 1, 2, 2, 3, 3, 4, 4)
    assert re.findall(r'data-recipe="([^"]+)"', preview.html) == [short, long]
    assert 'aria-label="Page 4"' in preview.html
    assert re.search(fr'class="card double[^"]*"[^>]+data-recipe="{long}"', preview.html)
    assert 'data:image/jpeg;base64,' in preview.html
    with pdfplumber.open(BytesIO(output)) as proof:
        mm = 25.4 / 72
        for page, expected in zip(proof.pages, ([99], [198], [99], [99]), strict=True):
            cuts = [rect["top"] * mm for rect in page.rects if rect["width"] * mm > 205 and rect["height"] * mm < 1]
            assert cuts == pytest.approx(expected, abs=.4)

        # Check that the divider meets the bottom of the square photo.
        for page, top in ((proof.pages[1], 0), (proof.pages[2], 99), (proof.pages[3], 99)):
            dividers = [rect["top"] * mm for rect in page.rects
                        if 190 < rect["width"] * mm < 205 and rect["height"] * mm < 1]
            assert dividers == pytest.approx([top + 60], abs=.4)

        # Check both directions on regular and double cards.
        for page, edge, top, inward, height in (
            (proof.pages[0], 0, 0, 1, 99),
            (proof.pages[0], 210, 99, -1, 99),
            (proof.pages[1], 210, 0, -1, 60),
            (proof.pages[2], 210, 99, -1, 60),
            (proof.pages[3], 0, 99, 1, 60),
        ):
            image = page.to_image(resolution=127).original  # 5 pixels per mm
            x = (edge + inward * 30) * 5
            center = image.getpixel((x, (top + 30) * 5))
            paper = image.getpixel(((edge + inward * 63) * 5, (top + 30) * 5))
            rows = range((top + 1) * 5, (top + height - 1) * 5)
            torn_side = (edge + inward * 57) * 5
            frame_edge = round((edge + inward * 59.8) * 5)
            assert {center, paper} <= {image.getpixel((torn_side, y)) for y in rows}
            assert all(image.getpixel((frame_edge, y)) == paper for y in rows)
            assert image.getpixel((x, top * 5 + 2)) == center
            assert image.getpixel((x, (top + height) * 5 - 2)) == center


@pytest.mark.parametrize("field", ["name", "instructions"])
def test_unprintable_content_has_no_partial_pdf(workspace, contracts, saved, field, capsys, monkeypatch):
    monkeypatch.setattr(classic, "MAX_BATCH_CARDS", 3)
    record = saved.document()
    record.update(id=str(uuid4()), name="Long method")
    record[field] = "Long dish " * 200 if field == "name" else [{"text": "Stir gently. " * 1000, "group": None}]
    unprintable = workspace.recipes.create(contracts.recipe(record))
    # The first batches render successfully before the final recipe fails preflight.
    book = workspace.builder.define("Long content", [str(saved.id)] * 6 + [str(unprintable.id)], 1)
    out = workspace.root / "proof.pdf"
    assert main(["--workspace", str(workspace.root), "build", str(book.id), "--out", str(out)]) == 2
    error = capsys.readouterr().err
    assert "Print overflow" in error and "double card" in error and not out.exists()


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
    page = PdfReader(BytesIO(output)).pages[0]
    text = page.extract_text()
    assert "<script>test</script> & crème" in text
    assert text.index("DEMO CAFÉ") < text.index("LEVEL 4") < text.index("LEVEL 5")
    ratings = [image.image.convert("RGBA") for image in page.images if image.image.size == (450, 80)]
    assert sorted(sum(image.getpixel((41 + 92 * n, 40))[3] > 127 for n in range(5))
                  for image in ratings) == [0, 4, 5]
