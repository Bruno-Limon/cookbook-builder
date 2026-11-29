import json

from src.cli import main
from src.repositories.files import json_bytes, read_json


def test_first_run_via_cli_and_preview_bundle_integrity(workspace, make_pdf, photo, capsys):
    def command(*args):
        assert main(["--workspace", str(workspace.root), *args]) == 0
        return json.loads(capsys.readouterr().out)
    source = str(make_pdf())
    report = command("stage-pdf", source, "--language", "en", "--focus", "right")
    created = command("commit", report["stage_key"])
    assert command("validate", created["file"])["asset_issues"] == []
    assert command("get", created["id"]) == read_json(workspace.recipes.path(created["id"]))
    exported = workspace.root / "export.json"
    command("get", created["id"], "--out", str(exported))
    assert read_json(exported) == read_json(workspace.recipes.path(created["id"]))
    assert command("list", "--query", "café")[0]["id"] == created["id"]
    book = command("make-book", "--title", "Test book", "--recipe", created["id"], "--copies", "3")
    out = workspace.root / "proof"
    result = command("build", book["id"], "--out", str(out))
    assert set(result["files"]) == {p.name for p in out.iterdir()}
    assert len(read_json(out / "edition.json")["layout"]) == 3
    before = (out / "cookbook.pdf").read_bytes()
    assert main(["--workspace", str(workspace.root), "build", book["id"], "--out", str(out)]) == 2
    assert "new proof directory" in capsys.readouterr().err and (out / "cookbook.pdf").read_bytes() == before


def test_cli_migration_preserves_input_and_refuses_overwrite(tmp_path, sample, capsys):
    old, new = tmp_path / "old.json", tmp_path / "new.json"
    sample.update(schema_version=1, difficulty=3, revision=6)
    original = json_bytes(sample)
    old.write_bytes(original)
    assert main(["migrate-v1", str(old), "--out", str(new)]) == 0
    assert read_json(new)["difficulty"] == 5 and read_json(new)["revision"] == 6
    assert main(["migrate-v1", str(old), "--out", str(old)]) == 2
    assert old.read_bytes() == original
