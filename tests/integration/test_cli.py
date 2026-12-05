import json
from uuid import uuid4

from pypdf import PdfReader

from src.cli import main
from src.repositories.files import json_bytes, read_json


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

    for args in (["validate", str(salad_path)], ["get", sample["id"]]):
        assert main([*prefix, *args]) == 2
        assert "$.classification.category" in capsys.readouterr().err


def test_build_reads_an_edited_book_file_and_uses_print_fields(workspace, contracts, saved, capsys):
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
    book_file = workspace.books.directory / f"Kitchen Favorites--{book['id']}.json"
    book_file.parent.mkdir(parents=True)
    book_file.write_bytes(json_bytes(book))
    assert workspace.books.get(book["id"]).document() == book

    out = workspace.root / "output" / "books" / "favorites.pdf"
    assert main([*prefix, "build", str(book_file), "--out", str(out)]) == 0
    capsys.readouterr()
    pdf = PdfReader(out)
    assert pdf.metadata.title == book["title"]
    assert len(pdf.pages) == 1
    text = pdf.pages[0].extract_text()
    assert text.index("Second dish") < text.index("Demo café")
    assert "20 min" in text and "650 kcal" in text
    assert recipe_file.read_bytes() == original_recipe

    recipe_file.write_bytes(json_bytes({**recipe, "difficulty": 6}))
    invalid_out = workspace.root / "invalid.pdf"
    assert main([*prefix, "build", str(book_file), "--out", str(invalid_out)]) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    assert recipe_file.name in error and "$.difficulty" in error and not invalid_out.exists()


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
    assert command("validate", str(source))["asset_issues"] == []
    created = command("create", str(source))
    assert command("get", created["id"]) == read_json(workspace.recipes.path(created["id"]))
    exported = workspace.root / "export.json"
    command("get", created["id"], "--out", str(exported))
    assert read_json(exported) == read_json(workspace.recipes.path(created["id"]))
    assert command("list", "--query", "café")[0]["id"] == created["id"]
    sample["description"] = "Updated from JSON."
    source.write_bytes(json_bytes(sample))
    assert command("update", str(source))["description"] == "Updated from JSON."
    book = command("make-book", "--title", "Test book", "--recipe", created["id"], "--copies", "3")
    assert book["entries"] == [created["id"]] * 3
    folder = workspace.root / "proof"
    out = folder / "cookbook.pdf"
    assert command("build", book["id"], "--out", str(out)) == {"file": str(out.resolve())}
    assert list(folder.iterdir()) == [out]
    card = folder / "card.pdf"
    assert command("card", created["id"], "--out", str(card)) == {"file": str(card.resolve())}
    assert set(folder.iterdir()) == {out, card}
    before = out.read_bytes()
    assert main(["--workspace", str(workspace.root), "build", book["id"], "--out", str(out)]) == 2
    assert "new PDF file" in capsys.readouterr().err and out.read_bytes() == before
