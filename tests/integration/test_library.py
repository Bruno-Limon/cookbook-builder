from random import Random

import pytest
from PIL import Image

from src.models.recipe import Conflict, CookbookError, Dietary
from src.repositories.assets import PORTRAIT, inspect_image
from src.repositories.files import json_bytes, read_json
from src.repositories.removal import remove_asset


def test_manifest_path_hash_and_pixel_checks(workspace, saved, monkeypatch):
    from src.repositories import assets
    store = workspace.assets
    asset_id = saved.images[0].asset_id
    portrait = store.resolve(asset_id, PORTRAIT)
    good = read_json(store.manifest_path)
    changed = read_json(store.manifest_path)
    record = next(a for a in changed["assets"] if a["id"] == asset_id)
    record["variants"][PORTRAIT]["path"] = "img/optimized/../../../private.png"
    store.manifest_path.write_bytes(json_bytes(changed))
    with pytest.raises(CookbookError, match="unsafe|escapes"):
        store.resolve(asset_id, PORTRAIT)
    store.manifest_path.write_bytes(json_bytes(good))
    monkeypatch.setattr(assets, "MAX_PIXELS", 1)
    with pytest.raises(CookbookError, match="pixels"):
        store.resolve(asset_id, PORTRAIT)
    monkeypatch.undo()
    optimized = store.root / portrait.metadata.path
    with optimized.open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(Conflict, match="changed"):
        store.resolve(asset_id, PORTRAIT)


def test_card_icons_keep_attachment_order_and_add_true_dietary_icons_once(workspace):
    store = workspace.assets
    directory = store.root / "img/optimized/icons"
    directory.mkdir(parents=True)
    entries = []
    for index, name in enumerate(("spicy", "vegetarian", "vegan", "gluten-free", "dairy-free"), start=1):
        path = directory / f"{name}.png"
        Image.new("RGBA", (16, 16), (index * 40, 100, 60, 255)).save(path)
        metadata = inspect_image(path.read_bytes(), path.relative_to(store.root).as_posix())
        entries.append({**metadata.document(), "id": name, "rights": None, "attribution": None, "variants": {}})
    store.manifest_path.write_bytes(json_bytes({"schema_version": 1, "assets": entries}))
    inventory = store.inventory()

    _, icons = store.card_artwork((), ("spicy", "vegan"), inventory=inventory,
                                  dietary=Dietary(vegetarian=True, vegan=True, gluten_free=True, dairy_free=True))
    assert [icon.label for icon in icons] == ["Spicy", "Vegan", "Vegetarian", "Gluten free", "Dairy free"]

    _, icons = store.card_artwork(
        (), ("vegetarian", "vegan", "gluten-free", "dairy-free", "spicy"), inventory=inventory,
        dietary=Dietary(vegetarian=None, vegan=False, gluten_free=None, dairy_free=False),
    )
    assert [icon.label for icon in icons] == ["Vegetarian", "Gluten free", "Spicy"]


def test_unresolved_refs_reported_and_block_review(contracts, workspace, sample):
    sample["images"] = [{"asset_id": "missing"}]
    draft = contracts.recipe(sample)
    assert "missing" in workspace.library.asset_issues(draft)[0]
    for status in ("reviewed", "published"):
        with pytest.raises(CookbookError):
            workspace.library.save(contracts.recipe({**sample, "status": status}))


def test_repair_missing_portrait(workspace, saved, photo):
    asset_id = saved.images[0].asset_id
    original = workspace.assets.resolve(asset_id, PORTRAIT)
    (workspace.assets.root / original.metadata.path).unlink()
    relative = photo.relative_to(workspace.assets.root).as_posix()
    assert workspace.assets.optimize_photo(relative, "right") == asset_id
    assert workspace.assets.resolve(asset_id, PORTRAIT).content == original.content
    portrait_id = (workspace.assets.root / original.metadata.path).stem
    assert workspace.assets.resolve(portrait_id, PORTRAIT) == original


def test_registered_photo_lookup_skips_scanning_icons_and_flags(workspace, saved, monkeypatch):
    store = workspace.assets
    asset_id = saved.images[0].asset_id
    asset = store.registered_inventory()[asset_id]

    def unexpected_scan(_):
        pytest.fail("A thumbnail for a registered photo should not scan artwork folders.")

    monkeypatch.setattr(store, "_include_local_artwork", unexpected_scan)
    assert store.get(asset_id) == asset
    thumb = store.thumbnail(asset, inventory={asset_id: asset}, size=96)
    assert thumb


def test_asset_delete_restores_files_if_manifest_write_fails(workspace, saved, monkeypatch):
    store = workspace.assets
    asset = store.registered_inventory()[saved.images[0].asset_id]
    paths = [store.root / image.path for image in (asset, *asset.variants.values())]
    originals = [path.read_bytes() for path in paths]
    manifest = store.manifest_path.read_bytes()

    def fail_write(_):
        raise OSError("manifest write failed")

    monkeypatch.setattr(store, "_write_inventory", fail_write)
    with pytest.raises(OSError, match="manifest write failed"):
        store.delete(asset.id)
    assert [path.read_bytes() for path in paths] == originals
    assert store.manifest_path.read_bytes() == manifest


@pytest.mark.parametrize("extension", ["png", "jpg"])
def test_replace_icon_restores_the_original_if_manifest_write_fails(workspace, photo, monkeypatch, extension):
    store = workspace.assets
    original_image = workspace.root / f"original.{extension}"
    Image.new("RGB", (20, 32), "#2c4a31").save(original_image)
    original = original_image.read_bytes()
    icon = store.import_symbol(original, "icon", "Spicy", origin=None, rights=None, attribution=None)
    manifest = store.manifest_path.read_bytes()

    def fail_write(_):
        raise OSError("manifest write failed")

    monkeypatch.setattr(store, "_write_inventory", fail_write)
    with pytest.raises(OSError, match="manifest write failed"):
        store.replace_icon(
            icon.id, photo.read_bytes(), expected_sha256=icon.sha256, rights=None, attribution=None,
        )
    assert store.manifest_path.read_bytes() == manifest
    assert store.resolve(icon.id).content == original
    assert {asset.id for asset in store.inventory().values()} == {icon.id}


def test_asset_delete_restores_recipe_symbols_if_manifest_write_fails(workspace, saved, photo, monkeypatch):
    store = workspace.assets
    icon = store.import_symbol(photo.read_bytes(), "icon", "Variations", origin=None, rights=None, attribution=None)
    recipe_path = workspace.recipes.path(saved.id)
    recipe = {**read_json(recipe_path), "icons": [icon.id]}
    recipe["source"]["symbols"] = [icon.id]
    original = json_bytes(recipe)
    recipe_path.write_bytes(original)
    manifest = store.manifest_path.read_bytes()

    def fail_write(_):
        assert read_json(recipe_path)["icons"] == []
        assert read_json(recipe_path)["source"]["symbols"] == []
        raise OSError("manifest write failed")

    monkeypatch.setattr(store, "_write_inventory", fail_write)
    with pytest.raises(OSError, match="manifest write failed"):
        remove_asset(workspace.recipes, store, icon.id)
    assert recipe_path.read_bytes() == original
    assert store.manifest_path.read_bytes() == manifest
    assert store.resolve(icon.id).content == photo.read_bytes()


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


def test_recompresses_jpeg_when_full_chroma_would_grow_the_file(workspace):
    relative = "img/original/noise.jpg"
    path = workspace.assets.root / relative
    path.parent.mkdir(parents=True)
    pixels = Random(734).randbytes(800 * 1200 * 3)
    Image.frombytes("RGB", (800, 1200), pixels).save(path, quality=85, optimize=True)

    asset_id = workspace.assets.optimize_photo(relative)
    portrait = workspace.assets.resolve(asset_id, PORTRAIT)
    assert portrait.metadata.byte_size < path.stat().st_size
    assert (portrait.metadata.width, portrait.metadata.height) == (800, 1200)
