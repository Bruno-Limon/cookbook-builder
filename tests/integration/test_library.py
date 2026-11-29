import pytest

from src.models.recipe import Conflict, CookbookError
from src.repositories.assets import PORTRAIT
from src.repositories.files import json_bytes, read_json


def test_manifest_path_hash_and_pixel_checks(workspace, saved, monkeypatch):
    from src.repositories import assets
    store = workspace.assets
    portrait = store.resolve(saved.primary.asset_id, PORTRAIT)
    good = read_json(store.manifest_path)
    changed = read_json(store.manifest_path)
    record = next(a for a in changed["assets"] if a["id"] == saved.primary.asset_id)
    record["variants"][PORTRAIT]["path"] = "img/optimized/../../../private.png"
    store.manifest_path.write_bytes(json_bytes(changed))
    with pytest.raises(CookbookError, match="unsafe|escapes"):
        store.resolve(saved.primary.asset_id, PORTRAIT)
    store.manifest_path.write_bytes(json_bytes(good))
    monkeypatch.setattr(assets, "MAX_PIXELS", 1)
    with pytest.raises(CookbookError, match="pixels"):
        store.resolve(saved.primary.asset_id, PORTRAIT)
    monkeypatch.undo()
    optimized = store.root / portrait.metadata.path
    with optimized.open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(Conflict, match="changed"):
        store.resolve(saved.primary.asset_id, PORTRAIT)


def test_unresolved_refs_reported_and_block_review(contracts, workspace, sample):
    sample["images"] = [{"asset_id": "missing", "role": "primary"}]
    draft = contracts.recipe(sample)
    assert "missing" in workspace.library.asset_issues(draft)[0]
    for status in ("reviewed", "published"):
        with pytest.raises(CookbookError):
            workspace.library.save(contracts.recipe({**sample, "status": status}))


def test_repair_missing_portrait(workspace, saved, photo):
    original = workspace.assets.resolve(saved.primary.asset_id, PORTRAIT)
    (workspace.assets.root / original.metadata.path).unlink()
    relative = photo.relative_to(workspace.assets.root).as_posix()
    assert workspace.assets.optimize_photo(relative, "right") == saved.primary.asset_id
    assert workspace.assets.resolve(saved.primary.asset_id, PORTRAIT).content == original.content


def test_publication_uses_saved_reviewed_content(workspace, contracts, saved):
    def change(recipe, **fields):
        return contracts.recipe({**recipe.document(), **fields})
    with pytest.raises(CookbookError, match="review"):
        workspace.library.save(change(saved, status="published"), update=True)
    reviewed = workspace.library.save(change(saved, status="reviewed"), update=True)
    with pytest.raises(CookbookError, match="changed content"):
        workspace.library.save(change(reviewed, status="published", name="Different dish"), update=True)
    published = workspace.library.save(change(reviewed, status="published"), update=True)
    assert published.status == "published" and workspace.recipes.get(saved.id) == published
