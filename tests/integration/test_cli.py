import json
from uuid import uuid4

import pytest
from PIL import Image
from pypdf import PdfReader

from src.cli import main
from src.course_settings import COURSE_BY_CATEGORY
from src.repositories.assets import PORTRAIT
from src.repositories.files import json_bytes, read_json


@pytest.fixture
def recipe_catalog(workspace, sample):
    flags = tuple(sample["dietary"])
    sample.pop("time", None)
    sample.pop("calories", None)
    records = [
        {"name": "Apricot bites", "origins": [{"country": "IT", "region": "Sicily"}],
         "category": "Appetizer", "difficulty": 2, "dietary": dict.fromkeys(flags, True),
         "time": 20, "calories": 300.5},
        {"name": "Garden bites", "origins": [{"country": "IT", "region": "Tuscany"},
                                              {"country": "FR", "region": "Sicily"}],
         "category": "appetizer", "difficulty": 4, "dietary": dict.fromkeys(flags, False),
         "time": 30, "calories": 450},
        {"name": "Side dish", "origins": [{"country": "IT", "region": "Sicily"}],
         "category": "main", "difficulty": None, "dietary": dict.fromkeys(flags)},
        {"name": "Brioche bites", "origins": [{"country": "FR", "region": "Brittany"}],
         "category": "appetizer", "difficulty": 2,
         "dietary": {"vegetarian": True, "vegan": False, "gluten_free": False, "dairy_free": None},
         "time": 0, "calories": 0},
    ]
    directory = workspace.recipes.directory
    directory.mkdir(parents=True)
    ids = []
    for index, fields in enumerate(records):
        recipe_id = str(uuid4())
        category = fields.pop("category")
        document = {**sample, **fields, "id": recipe_id,
                    "classification": {**sample["classification"], "category": category}}
        (directory / f"recipe-{index}--{recipe_id}.json").write_bytes(json_bytes(document))
        ids.append(recipe_id)
    return ids


@pytest.mark.parametrize(("filters", "matching"), [
    (["--country", "it"], [0, 1, 2]),
    (["--region", "sicily"], [0, 1, 2]),
    (["--country", "IT", "--region", "Sicily"], [0, 2]),
    (["--country", "IT", "--region", "Sicily", "--category", "appetizer"], [0]),
    (["--difficulty", "2"], [0, 3]),
    (["--vegetarian"], [0, 3]),
    (["--vegetarian", "false"], [1]),
    (["--vegan", "TRUE"], [0]),
    (["--vegan", "false"], [1, 3]),
    (["--gluten-free", "true"], [0]),
    (["--gluten-free", "false"], [1, 3]),
    (["--dairy-free", "true"], [0]),
    (["--dairy-free", "false"], [1]),
    (["--time-lt", "30"], [0, 3]),
    (["--time-gt", "20"], [1]),
    (["--calories-lt", "450"], [0, 3]),
    (["--calories-gt", "300.5"], [1]),
    (["--time-gt", "0", "--time-lt", "30", "--calories-gt", "0", "--calories-lt", "450"], [0]),
    (["--query", "BITES", "--country", "IT", "--category", "appetizer"], [0, 1]),
])
def test_list_and_make_book_use_the_same_filters(workspace, recipe_catalog, capsys, filters, matching):
    prefix = ["--workspace", str(workspace.root)]
    expected = [recipe_catalog[index] for index in matching]

    assert main([*prefix, "list", *filters]) == 0
    summaries = json.loads(capsys.readouterr().out)
    assert [row["id"] for row in summaries] == expected
    assert all(set(row) == {"id", "name", "status"} for row in summaries)

    assert main([*prefix, "make-book", "--title", "Selection", "--copies", "2", *filters]) == 0
    book = json.loads(capsys.readouterr().out)
    assert book["entries"] == expected * 2
    assert read_json(workspace.books.directory / f"selection--{book['id']}.json") == book
    assert workspace.books.get(book["id"]).document() == book


def test_list_paginates_after_filtering(workspace, recipe_catalog, capsys):
    assert main(["--workspace", str(workspace.root), "list", "--difficulty", "2", "--offset", "1", "--limit", "1"]) == 0
    assert [row["id"] for row in json.loads(capsys.readouterr().out)] == [recipe_catalog[3]]


def test_make_book_selects_all_recipes_in_a_library_larger_than_300(workspace, sample, capsys):
    directory = workspace.recipes.directory
    directory.mkdir(parents=True)
    ids = []
    for index in range(301):
        recipe_id = str(uuid4())
        (directory / f"recipe-{index:03d}--{recipe_id}.json").write_bytes(json_bytes({**sample, "id": recipe_id}))
        ids.append(recipe_id)
    prefix = ["--workspace", str(workspace.root)]

    assert main([*prefix, "list", "--all"]) == 0
    assert [row["id"] for row in json.loads(capsys.readouterr().out)] == ids
    assert main([*prefix, "make-book", "--title", "All recipes", "--all"]) == 0
    book = json.loads(capsys.readouterr().out)
    assert book["entries"] == ids
    assert workspace.books.get(book["id"]).document() == book


@pytest.mark.parametrize(("selection", "message"), [
    ([], "choose --recipe, --all"),
    (["--all", "--country", "IT"], "choose --recipe, --all"),
    (["--recipe", "550e8400-e29b-41d4-a716-446655440000", "--category", "appetizer"], "choose --recipe, --all"),
    (["--country", "JP"], "no recipes match"),
    (["--all", "--copies", "0"], "copies must be at least 1"),
    (["--all", "--copies", "1000000000"], "JSON size limit"),
    (["--difficulty", "6"], "difficulty"),
    (["--time-gt", "30", "--time-lt", "20"], "time lower bound"),
    (["--calories-lt", "nan"], "finite number"),
])
def test_make_book_reports_invalid_or_empty_selections(workspace, recipe_catalog, capsys, selection, message):
    assert main(["--workspace", str(workspace.root), "make-book", "--title", "Selection", *selection]) == 2
    assert message in json.loads(capsys.readouterr().err)["error"]
    assert not list(workspace.books.directory.glob("*.json"))


def test_assign_courses_uses_the_configured_mapping(workspace, sample, capsys, monkeypatch):
    directory = workspace.recipes.directory
    directory.mkdir(parents=True)
    sample["classification"] = {"category": "soup", "course": ["first-course"], "tags": ["beans"]}
    recipe = directory / f'{sample["id"]}.json'
    original = json_bytes(sample)
    recipe.write_bytes(original)
    pastry = {**sample, "id": str(uuid4()), "classification": {"category": "pastry", "course": [], "tags": []}}
    unmapped = directory / f'{pastry["id"]}.json'
    unmapped.write_bytes(json_bytes(pastry))

    monkeypatch.setitem(COURSE_BY_CATEGORY, "soup", "main")
    command = ["--workspace", str(workspace.root), "assign-courses"]
    assert main([*command, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out) == {"would_update": 1, "unmapped": {"pastry": 1}}
    assert recipe.read_bytes() == original

    assert main(command) == 0
    assert json.loads(capsys.readouterr().out) == {"updated": 1, "unmapped": {"pastry": 1}}
    sample["classification"]["course"] = ["main"]
    assert read_json(recipe) == sample
    assert read_json(unmapped) == pastry
    assert main(command) == 0
    assert json.loads(capsys.readouterr().out) == {"updated": 0, "unmapped": {"pastry": 1}}


def test_list_shows_recipe_summaries_even_with_an_invalid_category(workspace, sample, capsys):
    recipes = workspace.recipes.directory
    recipes.mkdir(parents=True)
    other = {**sample, "id": str(uuid4()), "name": "Demo pancakes"}
    sample.update(name="Garden salad", classification={**sample["classification"], "category": "Salad"})
    salad_path = recipes / f'a-garden-salad--{sample["id"]}.json'
    salad_path.write_bytes(json_bytes(sample))
    (recipes / f'b-demo-pancakes--{other["id"]}.json').write_bytes(json_bytes(other))
    prefix = ["--workspace", str(workspace.root)]

    assert main([*prefix, "list", "--query", "GARDEN", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "id": sample["id"], "name": "Garden salad", "status": "draft",
    }]
    assert main([*prefix, "list", "--offset", "1", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out) == [{
        "id": other["id"], "name": "Demo pancakes", "status": "draft",
    }]

    for args in (["validate", str(salad_path)], ["validate", sample["id"]], ["get", sample["id"]]):
        assert main([*prefix, *args]) == 2
        assert "$.classification.category" in capsys.readouterr().err


@pytest.mark.parametrize("by_id", [False, True], ids=["path", "id"])
def test_build_reads_an_edited_book_file_and_uses_print_fields(workspace, contracts, saved, capsys, by_id):
    recipe = saved.document()
    recipe["classification"]["category"] = "Salad"
    recipe.update(time=20, calories=650)
    recipe_file = workspace.recipes.path(saved.id)
    original_recipe = json_bytes(recipe)
    recipe_file.write_bytes(original_recipe)
    second = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Second dish",
    }))
    prefix = ["--workspace", str(workspace.root)]
    assert main([*prefix, "validate", str(recipe_file)]) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    assert recipe_file.name in error and "lowercase category" in error

    book = {"id": str(uuid4()), "title": "Kitchen favorites", "entries": [str(second.id), str(saved.id)]}
    book_file = workspace.books.directory / "Kitchen Favorites.json"
    book_file.parent.mkdir(parents=True)
    book_file.write_bytes(json_bytes(book))
    (book_file.parent / "unfinished.json").write_text("{", encoding="utf-8")
    book_reference = book["id"] if by_id else str(book_file)

    out = workspace.root / "output" / "books" / "favorites.pdf"
    assert main([*prefix, "build", book_reference, "--out", str(out)]) == 0
    capsys.readouterr()
    pdf = PdfReader(out)
    assert pdf.metadata.title == book["title"]
    assert len(pdf.pages) == 1
    text = pdf.pages[0].extract_text()
    assert text.index("SECOND DISH") < text.index("DEMO CAFÉ")
    assert "20 min" in text and "650 kcal" in text
    assert recipe_file.read_bytes() == original_recipe

    original_pdf = out.read_bytes()
    recipe_file.write_bytes(json_bytes({**recipe, "difficulty": 6}))
    assert main([*prefix, "build", book_reference, "--out", str(out)]) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    assert recipe_file.name in error and "$.difficulty" in error
    assert out.read_bytes() == original_pdf


def test_prints_translated_card_and_book(workspace, contracts, saved, capsys):
    record = saved.document()
    record.update(
        translations={"it": {
            "name": "Frittelle al caffè",
            "description": "Un esempio di frittelle.",
            "group_labels": {"Batter": "Pastella"},
            "region_labels": {"Tuscany": "Toscana"},
        }},
        origins=[{"country": "IT", "region": "Tuscany"}],
        time=20,
        calories=123.5,
    )
    record["ingredients"][0]["group"] = "Batter"
    for row, text in zip(
        record["ingredients"], ["50 g di farina", "75 ml di latte", "1/2 uovo grande", "Foglie di caffè"], strict=True
    ):
        row["translations"] = {"it": {"display_text": text}}
    for row, text in zip(
        record["instructions"], ["Mescola fino a ottenere una pastella liscia.", "Cuoci finché sono dorate."], strict=True
    ):
        row["translations"] = {"it": {"text": text}}
    workspace.recipes.update(contracts.recipe(record))
    assert workspace.recipes.get(saved.id).translations["it"].name == "Frittelle al caffè"
    book = workspace.builder.define("Colazione", [str(saved.id)], 2)

    prefix = ["--workspace", str(workspace.root)]
    for command, reference, copies in (("card", saved.id, 1), ("build", book.id, 2)):
        out = workspace.root / f"{command}.pdf"
        assert main([*prefix, command, str(reference), "--language", "it", "--out", str(out)]) == 0
        capsys.readouterr()
        pdf = PdfReader(out)
        assert pdf.metadata.title == ("Frittelle al caffè" if command == "card" else "Colazione")
        text = " ".join(pdf.pages[0].extract_text().split())
        assert text.count("FRITTELLE AL CAFFÈ") == copies
        assert all(phrase in text for phrase in (
            "Un esempio di frittelle.", "Pastella", "Toscana", "50 g di farina", "Foglie di caffè",
            "Cuoci finché sono dorate.", "20 min", "123.5 kcal",
        ))
        assert "DEMO CAFÉ" not in text and "Whisk ingredients" not in text
    assert workspace.recipes.get(saved.id).name == saved.name


def test_reports_missing_card_and_book_translations_before_rendering(workspace, contracts, saved, capsys, monkeypatch):
    def unexpected_render(*args, **kwargs):
        pytest.fail("render started with missing translations")

    monkeypatch.setattr("src.cli.ClassicRenderer.render", unexpected_render)
    partial = saved.document()
    partial["translations"] = {"it": {"name": "Frittelle"}}
    partial["ingredients"][0]["group"] = "Batter"
    partial["origins"] = [{"country": "IT", "region": "Piedmont"}]
    workspace.recipes.update(contracts.recipe(partial))
    second = workspace.recipes.create(contracts.recipe({
        **saved.document(), "id": str(uuid4()), "slug": "other-dish", "name": "Other dish",
    }))
    book = workspace.builder.define("Two recipes", [str(saved.id), str(second.id), str(saved.id)], 1)

    prefix = ["--workspace", str(workspace.root)]
    out = workspace.root / "existing.pdf"
    out.write_bytes(b"existing output")
    for command, reference, missing_count in (("card", saved.id, 1), ("build", book.id, 2)):
        assert main([*prefix, command, str(reference), "--language", "it", "--out", str(out)]) == 2
        error = json.loads(capsys.readouterr().err)
        assert "missing 'it' translation" in error["error"]
        assert len(error["recipes"]) == missing_count
        first = error["recipes"][0]
        assert workspace.recipes.path(saved.id).name in first
        assert "translations.it.description" in first
        assert "ingredients[0].translations.it.display_text" in first
        assert "instructions[0].translations.it.text" in first
        assert "translations.it.group_labels['Batter']" in first
        assert "translations.it.region_labels['Piedmont']" in first
        assert "translations.it.name" not in first
        if command == "build":
            assert workspace.recipes.path(second.id).name in error["recipes"][1]
            assert "translations.it.name" in error["recipes"][1]
        assert out.read_bytes() == b"existing output"


def test_validate_reports_unknown_recipe_id(workspace, sample, capsys):
    recipe_id = sample["id"]
    assert main(["--workspace", str(workspace.root), "validate", recipe_id]) == 2
    assert json.loads(capsys.readouterr().err)["error"] == f"recipe {recipe_id} not found"


def test_build_reports_unknown_and_duplicate_cookbook_ids(workspace, sample, capsys):
    book_id = str(uuid4())
    out = workspace.root / "cookbook.pdf"
    command = ["--workspace", str(workspace.root), "build", book_id, "--out", str(out)]
    assert main(command) == 2
    assert json.loads(capsys.readouterr().err)["error"] == f"cookbook {book_id} not found"

    book = {"id": book_id, "title": "Favorites", "entries": [sample["id"]]}
    directory = workspace.books.directory
    directory.mkdir(parents=True)
    for filename in ("favorites.json", "backup.json"):
        (directory / filename).write_bytes(json_bytes(book))
    assert main(command) == 2
    assert json.loads(capsys.readouterr().err)["error"] == f"multiple cookbook files for {book_id}"
    assert not out.exists()


def test_photo_controls_apply_to_card_and_book_pdfs(workspace, contracts, sample, photo, capsys):
    with Image.open(photo) as source:
        large = source.resize((800, 1200))
    with large:
        large.save(photo)
    asset_id = workspace.assets.optimize_photo(photo.relative_to(workspace.assets.root).as_posix())
    portrait = workspace.assets.resolve(asset_id, PORTRAIT)
    manifest = workspace.assets.manifest_path.read_bytes()
    sample["images"] = [{"role": "primary", "asset_id": asset_id}]
    recipe = workspace.recipes.create(contracts.recipe(sample))
    book = workspace.builder.define("Photo size test", [str(recipe.id)], 1)
    prefix = ["--workspace", str(workspace.root)]

    for command, record_id, options, size, height_mm in (
        ("card", recipe.id, ["--photo-resolution", "low", "--jpeg-quality", "85"], (480, 720), 99),
        ("build", book.id, ["--ppi", "200", "--jpeg-quality", "88"], (518, 777), 297),
    ):
        out = workspace.root / f"{command}.pdf"
        assert main([*prefix, command, str(record_id), "--out", str(out), *options]) == 0
        assert json.loads(capsys.readouterr().out)["file"] == str(out.resolve())
        with PdfReader(out) as pdf:
            page = pdf.pages[0]
            assert float(page.mediabox.height) * 25.4 / 72 == pytest.approx(height_mm, abs=.01)
            assert sample["name"].upper() in page.extract_text()
            assert {image.image.size for image in page.images if image.image.height > 450} == {size}

    assert workspace.assets.manifest_path.read_bytes() == manifest
    assert (workspace.assets.root / portrait.metadata.path).read_bytes() == portrait.content


@pytest.mark.parametrize(("options", "message"), [
    (["--ppi", "0"], "PPI must be a positive integer"),
    (["--jpeg-quality", "96"], "JPEG quality must be between 1 and 95"),
])
def test_pdf_commands_reject_invalid_photo_options(workspace, sample, capsys, options, message):
    out = workspace.root / "card.pdf"
    assert main(["--workspace", str(workspace.root), "card", sample["id"], "--out", str(out), *options]) == 2
    assert message in json.loads(capsys.readouterr().err)["error"]
    assert not out.exists()


def test_first_run_via_cli_exports_only_requested_pdf(workspace, sample, photo, capsys):
    def command(*args):
        assert main(["--workspace", str(workspace.root), *args]) == 0
        return json.loads(capsys.readouterr().out)
    relative = photo.relative_to(workspace.assets.root).as_posix()
    asset = command("optimize", relative, "--focus", "right")
    assert asset["asset_id"].startswith("demo-cafe--img-")
    assert asset["file"] == f'img/optimized/{asset["asset_id"]}.jpg'
    sample.update(name="Demo café", images=[{"asset_id": asset["asset_id"], "role": "primary"}])
    source = workspace.root / "recipe.json"
    source.write_bytes(json_bytes(sample))
    validation = command("validate", str(source))
    assert validation["asset_issues"] == []
    created = command("create", str(source))
    assert command("validate", created["id"]) == validation
    assert command("get", created["id"]) == read_json(workspace.recipes.path(created["id"]))
    exported = workspace.root / "export.json"
    command("get", created["id"], "--out", str(exported))
    assert read_json(exported) == read_json(workspace.recipes.path(created["id"]))
    assert command("list", "--query", "café")[0]["id"] == created["id"]
    sample["description"] = "Updated from JSON."
    source.write_bytes(json_bytes(sample))
    assert command("update", str(source))["description"] == "Updated from JSON."
    manual = command("make-book", "--title", "Manual book", "--recipe", created["id"], "--copies", "3")
    assert manual["entries"] == [created["id"]] * 3
    book = command("make-book", "--title", "Test book", "--query", "café", "--time-lt", "11", "--copies", "3")
    assert book["entries"] == [created["id"]] * 3
    folder = workspace.root / "proof"
    out = folder / "cookbook.pdf"
    assert command("build", book["id"], "--out", str(out)) == {"file": str(out.resolve())}
    assert PdfReader(out).pages[0].extract_text().count("DEMO CAFÉ") == 3
    assert list(folder.iterdir()) == [out]
    card = folder / "card.pdf"
    card.write_bytes(out.read_bytes())
    assert command("card", created["id"], "--out", str(card)) == {"file": str(card.resolve())}
    assert PdfReader(card).pages[0].extract_text().count("DEMO CAFÉ") == 1
    out.write_bytes(card.read_bytes())
    assert command("build", book["id"], "--out", str(out)) == {"file": str(out.resolve())}
    assert PdfReader(out).pages[0].extract_text().count("DEMO CAFÉ") == 3
    assert set(folder.iterdir()) == {out, card}
