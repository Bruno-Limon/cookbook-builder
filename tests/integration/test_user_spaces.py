from base64 import b64encode
from io import BytesIO
from time import monotonic, sleep
from uuid import uuid4

import pytest
from PIL import Image

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.cli import main
from src.models.recipe import CookbookError, NotFound, Origin
from src.repositories import workspaces
from src.repositories.assets import EFFECTS_DIRECTORY, PORTRAIT, PRINT_EFFECTS, AssetStore
from src.repositories.files import atomic_write, json_bytes, read_json
from src.repositories.workspaces import initialize_space, open_workspace
from src.services.cookbooks import CookbookBuilder
from src.web.app import create_app


def png(color: str) -> bytes:
    with BytesIO() as data:
        Image.new("RGB", (40, 60), color).save(data, "PNG")
        return data.getvalue()


def test_default_import_preserves_ids_and_photo_bytes_after_an_interrupted_copy(workspace, saved, monkeypatch, capsys):
    photo_id = saved.images[0].asset_id
    original = workspace.assets.resolve(photo_id)
    portrait = workspace.assets.resolve(photo_id, PORTRAIT)
    flag = workspace.assets.import_symbol(png("green"), "flag", "Italy", origin=Origin(country="IT", region=None),
                                           rights=None, attribution="Example credit")
    book = workspace.builder.define("Saved cookbook", [str(saved.id)], 1)
    root = workspace.root
    recipe_path = workspace.recipes.path(saved.id)
    recipe_bytes = recipe_path.read_bytes()
    write = workspaces.atomic_write

    def interrupt(target, contents, **kwargs):
        if target.name == "manifest.json":
            raise OSError("simulated interruption")
        write(target, contents, **kwargs)

    with monkeypatch.context() as changes:
        changes.setattr(workspaces, "atomic_write", interrupt)
        with pytest.raises(OSError, match="simulated interruption"):
            initialize_space(root, "default")
    assert open_workspace(root).data == root / "data"
    with pytest.raises(NotFound):
        open_workspace(root, "default")

    command = ["--workspace", str(root)]
    assert main([*command, "init-space", "default"]) == 0
    capsys.readouterr()
    assert main([*command, "get", str(saved.id)]) == 0
    assert str(saved.id) in capsys.readouterr().out
    paths = open_workspace(root)
    assert paths.data == root / "data/spaces/default"
    assert (paths.data / "recipes" / recipe_path.name).read_bytes() == recipe_bytes == recipe_path.read_bytes()
    assert (paths.data / "cookbooks" / workspace.books.path(str(book.id)).name).is_file()
    assets = AssetStore(paths.assets)
    assert assets.resolve(photo_id) == original
    assert assets.resolve(photo_id, PORTRAIT) == portrait
    assert assets.get(flag.id) == flag
    assert assets.resolve(flag.id).content == png("green")
    assert initialize_space(root, "default") == paths


@pytest.mark.parametrize("space", ["../existing", "CON", "con", "with spaces", "x" * 33])
def test_invalid_space_ids_leave_storage_untouched(workspace, space):
    with pytest.raises(CookbookError, match="space ID"):
        initialize_space(workspace.root, space)
    assert not (workspace.root / "data/spaces").exists()


def test_created_space_scopes_api_records_assets_settings_and_exports(workspace, saved, sample, monkeypatch):
    starter = AssetStore(workspace.root / "assets/shared")
    icon = starter.import_symbol(png("green"), "icon", "Base leaf", origin=None, rights=None, attribution=None)
    # Even a starter with a stray regional flag supplies only national flags to new spaces.
    starter.import_symbol(png("red"), "flag", "Tuscany", origin=Origin(country="IT", region="Tuscany"),
                          rights=None, attribution=None)
    clock = png("purple")
    atomic_write(starter.root / EFFECTS_DIRECTORY / "clock.png", clock)
    initialize_space(workspace.root, "default")
    monkeypatch.setattr(CookbookBuilder, "build_card", lambda self, *args, **kwargs: b"export test bytes")
    app = create_app(workspace.root)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/spaces").json() == {
            "current": "default", "items": [{"id": "default", "name": "Default", "path": "/spaces/default/"}],
        }
        assert client.post("/api/spaces", json={"name": " "}).status_code == 422
        response = client.post("/api/spaces", json={"name": "  Sòfia  "})
        assert response.status_code == 201, response.text
        profile = response.json()
        assert profile["name"] == "Sòfia"
        assert len(profile["id"]) == 32 and profile["path"] == f"/spaces/{profile['id']}/"
        scoped = profile["path"] + "api"
        default = "/spaces/default/api"
        paths = open_workspace(workspace.root, profile["id"])
        assert client.get(scoped + "/spaces").json()["current"] == profile["id"]
        assert client.get(scoped + "/recipes").json()["total"] == 0
        assert client.get(f"{scoped}/recipes/{saved.id}").status_code == 404
        assert client.get(f"{scoped}/assets/{saved.images[0].asset_id}/image").status_code == 404
        assert client.get("/spaces/unknown/api/recipes").status_code == 404
        assert client.get(f"{default}/recipes/{saved.id}").status_code == 200
        assert client.get(f"{default}/assets/{saved.images[0].asset_id}/image").status_code == 200
        assert client.post(scoped + "/spaces", json={"name": "Blocked"},
                           headers={"Origin": "http://example.test"}).status_code == 403

        codes = {country["code"] for country in client.get(scoped + "/options").json()["countries"]}
        flags = [asset.flag_place for asset in AssetStore(paths.assets).inventory().values() if asset.kind == "flag"]
        assert sorted(flags) == [(code, "") for code in sorted(codes)]
        assert all((paths.assets / EFFECTS_DIRECTORY / name).is_file() for name in PRINT_EFFECTS)

        copied_url = f"{scoped}/assets/{icon.id}"
        assert client.get(copied_url + "/image?variant=original").content == png("green")
        replaced = client.put(copied_url + "/image", params={"expected_sha256": icon.sha256}, content=png("red"))
        assert replaced.status_code == 200 and replaced.json()["id"] == icon.id
        assert client.get(f"{default}/assets/{icon.id}/image?variant=original").content == png("green")
        assert starter.resolve(icon.id).content == png("green")
        added = client.post(scoped + "/assets/import?kind=icon&label=Personal", content=png("orange"))
        assert added.status_code == 201, added.text
        private_id = added.json()["id"]
        assert client.get(f"{default}/assets/{private_id}/image").status_code == 404

        record = {**sample, "id": str(saved.id), "name": "Private test recipe", "images": [], "icons": [private_id],
                  "time": 5}
        assert client.post(scoped + "/recipes", json=record).status_code == 201
        preview = client.get(f"{scoped}/recipes/{saved.id}/preview")
        assert preview.status_code == 200 and b64encode(clock).decode() in preview.json()["html"]
        cookbook = {"id": str(uuid4()), "title": "Private book", "entries": [str(saved.id)]}
        assert client.post(scoped + "/cookbooks", json=cookbook).status_code == 201
        assert client.get(f"{default}/cookbooks/{cookbook['id']}").status_code == 404
        assert client.get(f"{default}/recipes/{saved.id}").json()["record"]["name"] == saved.name

        shopping = client.post(scoped + "/shopping-lists", json={
            "name": "Private groceries", "portions": [{"recipe_id": str(saved.id), "servings": 2}],
        })
        assert shopping.status_code == 201, shopping.text
        shopping_id = shopping.json()["record"]["id"]
        assert client.get(scoped + f"/shopping-lists/{shopping_id}").json() == shopping.json()
        assert client.get(default + f"/shopping-lists/{shopping_id}").status_code == 404
        assert client.get(default + "/shopping-lists").json() == {"items": []}
        pantry_url = "/shopping-lists/pantry-staples"
        default_pantry = client.get(default + pantry_url).json()
        scoped_pantry = client.get(scoped + pantry_url).json()
        assert scoped_pantry == default_pantry
        edited_pantry = client.put(scoped + pantry_url, json={"record": {"items": []}, "token": scoped_pantry["token"]})
        assert edited_pantry.status_code == 200 and not edited_pantry.json()["record"]["items"]
        assert client.get(scoped + pantry_url).json() == edited_pantry.json()
        assert client.get(default + pantry_url).json() == default_pantry

        colors = client.get(scoped + "/course-colors").json()
        change = {"record": {**colors["record"], "main": "#654321"}, "token": colors["token"]}
        assert client.put(scoped + "/course-colors", json=change).status_code == 200
        assert client.get(default + "/course-colors").json()["record"] == colors["record"]
        assert client.get(scoped + "/course-colors").json()["record"]["main"] == "#654321"

        response = client.post(f"{scoped}/exports/card/{saved.id}", json={})
        assert response.status_code == 202, response.text
        job_url = "/exports/" + response.json()["id"]
        deadline = monotonic() + 5
        while client.get(scoped + job_url).json()["status"] == "rendering" and monotonic() < deadline:
            sleep(.025)
        export = client.get(scoped + job_url + "/file")
        assert export.status_code == 200 and export.content == b"export test bytes"
        assert client.get(default + job_url + "/file").status_code == 404

    assert read_json(paths.data / ".space.json") == {
        "id": profile["id"], "name": profile["name"], "artwork_seeded": True,
    }
    assert len(list(paths.output.glob("*.pdf"))) == 1
    assert not list(open_workspace(workspace.root).output.glob("*.pdf"))
    starter.root.rename(workspace.root / "assets/unused-starter")
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(scoped + "/spaces").json()["current"] == profile["id"]
        assert restarted.get(f"{scoped}/recipes/{saved.id}").json()["record"]["name"] == record["name"]
        assert restarted.get(copied_url + "/image?variant=original").content == png("red")


def test_existing_space_gets_starter_once_and_keeps_custom_artwork(workspace):
    root = workspace.root
    data = root / "data/spaces/existing"
    atomic_write(data / ".space.json", json_bytes({"id": "existing", "name": "Existing"}))
    local = AssetStore(root / "assets/spaces/existing")
    starter = AssetStore(root / "assets/shared")
    for store, color in ((local, "red"), (starter, "green")):
        atomic_write(store.root / "img/optimized/icons/leaf.png", png(color))
    local_icon, = local.inventory().values()
    base_icon, = starter.inventory().values()
    region = local.import_symbol(png("orange"), "flag", "Tuscany", origin=Origin(country="IT", region="Tuscany"),
                                 rights=None, attribution=None)

    assert open_workspace(root, "existing").assets == local.root
    assert local.resolve(local_icon.id).content == png("red")
    assert local.resolve(base_icon.id).content == png("green")
    assert local.get(region.id) == region
    local.delete(base_icon.id)
    initialize_space(root, "existing")
    with pytest.raises(NotFound):
        local.get(base_icon.id)
