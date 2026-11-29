import json

from src.cli import main
from src.repositories.files import json_bytes, read_json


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
