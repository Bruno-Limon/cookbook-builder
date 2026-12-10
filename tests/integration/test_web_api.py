from copy import deepcopy
from pathlib import Path
from shutil import copytree
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.repositories.files import atomic_write, json_bytes
from src.web.app import PROJECT, create_app


@pytest.fixture
def client(workspace):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as session:
        yield session


def test_recipe_editor_round_trips_hidden_fields_and_detects_external_edit(client, workspace, sample):
    sample["translations"] = {"it": {"name": "Frittelle"}}
    sample["ingredients"][0]["translations"] = {"it": {"display_text": "50 g di farina"}}
    sample["notes"] = ["Private note for the editor"]
    response = client.post("/api/recipes", json=sample)
    assert response.status_code == 201, response.text
    initial = response.json()
    url = f"/api/recipes/{sample['id']}"
    assert client.get(url).json() == initial
    changed = deepcopy(initial["record"])
    changed["name"] = "Pancakes & café"
    changed["ingredients"].reverse()
    response = client.put(url, json={"record": changed, "token": initial["token"]})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["record"]["ingredients"][-1]["translations"] == sample["ingredients"][0]["translations"]
    assert saved["record"]["translations"] == sample["translations"]
    assert saved["record"]["notes"] == sample["notes"]

    content = client.get(url + "/json").json()
    assert content == saved["record"]
    assert len(list(workspace.recipes.directory.glob("*.json"))) == 1
    assert str(workspace.recipes.get(sample["id"]).id) == sample["id"]
    preview = client.get(url + "/preview").json()
    assert "Pancakes" in preview["html"] and "&amp; café" in preview["html"]
    assert "Private note for the editor" not in preview["html"]
    assert preview["warnings"]

    # Simulate a manual JSON edit that preserves the on-disk timestamp field.
    atomic_write(workspace.recipes.path(sample["id"]), json_bytes({**content, "name": "External edit"}))
    stale = client.put(url, json={"record": changed, "token": saved["token"]})
    assert stale.status_code == 409
    assert client.get(url).json()["record"]["name"] == "External edit"


def test_invalid_fields_and_import_preserve_contract(client, sample):
    sample["ingredients"][0]["quantity"] = {"min": 8, "max": 7}
    bad = client.post("/api/recipes", json=sample)
    assert bad.status_code == 422
    assert any(issue["path"][:2] == ["ingredients", 0] for issue in bad.json()["issues"])
    sample["ingredients"][0]["quantity"] = 50
    bad = client.post("/api/recipes/import", content=b'{"name":"one","name":"two"}')
    assert bad.status_code == 422 and "duplicate JSON key" in bad.json()["message"]
    assert client.post("/api/recipes/import", content=json_bytes(sample)).status_code == 201
    assert client.post("/api/recipes/import", content=json_bytes(sample)).status_code == 409
    assert client.post("/api/recipes", json=sample, headers={"Origin": "https://example.test"}).status_code == 403


def test_named_library_selection_and_cookbook_order(client, workspace, sample):
    another = deepcopy(sample)
    another.update(id=str(uuid4()), name="Second recipe", time=35)
    assert client.post("/api/recipes", json=sample).status_code == 201
    assert client.post("/api/recipes", json=another).status_code == 201
    collection = {"id": str(uuid4()), "name": "Breakfast", "recipe_ids": [sample["id"]]}
    response = client.post("/api/libraries", json=collection)
    assert response.status_code == 201, response.text
    assert workspace.recipes.path(sample["id"]).parent.name == "Breakfast"
    assert workspace.recipes.path(another["id"]).parent == workspace.recipes.directory
    library_url = "/api/libraries/" + collection["id"]
    library = response.json()
    assert client.get("/api/recipes", params={"library": collection["id"], "time_lt": 20}).json()["total"] == 1
    assert client.get("/api/recipes", params={"library": collection["id"], "time_gt": 20}).json()["total"] == 0
    assert client.get("/api/analytics", params={"library": collection["id"]}).json()["recipe_count"] == 1
    assert client.get("/api/analytics", params={"vegetarian": True}).json()["recipe_count"] == 2
    missing = {**collection, "recipe_ids": [str(uuid4())]}
    assert client.put(library_url, json={"record": missing, "token": library["token"]}).status_code == 404
    assert client.get(library_url).json()["record"] == collection
    assert client.put(library_url, json={"record": {**collection, "recipe_ids": []}, "token": library["token"]}).status_code == 200
    assert workspace.recipes.path(sample["id"]).parent == workspace.recipes.directory
    assert client.get("/api/recipes").json()["total"] == 2

    book = {"id": str(uuid4()), "title": "Breakfast to print", "entries": [another["id"], sample["id"], another["id"]]}
    result = client.post("/api/cookbooks", json=book)
    assert result.status_code == 201, result.text
    url = "/api/cookbooks/" + book["id"]
    reordered = {**book, "entries": [sample["id"], another["id"], another["id"]]}
    assert client.put(url, json={"record": reordered, "token": result.json()["token"]}).status_code == 200
    assert client.get(url).json()["record"] == reordered
    assert client.put(url, json={"record": book, "token": result.json()["token"]}).status_code == 409


def test_delete_cookbook_keeps_recipes_and_exported_files(client, workspace, sample):
    assert client.post("/api/recipes", json=sample).status_code == 201
    kept = {"id": str(uuid4()), "title": "Keep this book", "entries": [sample["id"]]}
    removed = {**kept, "id": str(uuid4()), "title": "Remove this book"}
    assert client.post("/api/cookbooks", json=kept).status_code == 201
    assert client.post("/api/cookbooks", json=removed).status_code == 201
    pdf = workspace.root / "output" / "already-printed.pdf"
    atomic_write(pdf, b"saved print output")

    url = "/api/cookbooks/" + removed["id"]
    response = client.delete(url)
    assert response.status_code == 204 and not response.content
    assert client.get(url).status_code == 404
    assert client.delete(url).status_code == 404
    assert [row["id"] for row in client.get("/api/cookbooks").json()] == [kept["id"]]
    assert client.get(f"/api/recipes/{sample['id']}").status_code == 200
    assert pdf.read_bytes() == b"saved print output"


def test_unique_names_are_checked_on_create_import_and_rename(client, sample):
    sample["name"] = "Crème de Café"
    other = {**sample, "id": str(uuid4()), "name": "Afternoon coffee"}
    duplicate = {**sample, "id": str(uuid4()), "name": "  CRE\u0300ME   DE CAFE\u0301 "}
    assert client.post("/api/recipes", json=sample).status_code == 201
    assert client.post("/api/recipes", json=duplicate).status_code == 409
    assert client.post("/api/recipes/import", content=json_bytes(duplicate)).status_code == 409
    saved = client.post("/api/recipes", json=other).json()
    url = "/api/recipes/" + other["id"]
    response = client.put(url, json={"record": {**saved["record"], "name": duplicate["name"]}, "token": saved["token"]})
    assert response.status_code == 409 and "already exists" in response.json()["message"]
    assert client.get(url).json() == saved
    same = {**saved["record"], "name": "AFTERNOON COFFEE"}
    assert client.put(url, json={"record": same, "token": saved["token"]}).status_code == 200

    book = {"id": str(uuid4()), "title": sample["name"], "entries": [sample["id"]]}
    assert client.post("/api/cookbooks", json=book).status_code == 201
    assert client.post("/api/cookbooks", json={**book, "id": str(uuid4()), "title": duplicate["name"]}).status_code == 409
    another_book = {**book, "id": str(uuid4()), "title": "Coffee favorites"}
    saved_book = client.post("/api/cookbooks", json=another_book).json()
    book_url = "/api/cookbooks/" + another_book["id"]
    result = client.put(book_url, json={
        "record": {**another_book, "title": duplicate["name"]}, "token": saved_book["token"],
    })
    assert result.status_code == 409
    assert client.get(book_url).json()["record"] == another_book


def test_bulk_recipe_deletion_prunes_references_and_keeps_empty_books(client, workspace, sample):
    removed = [{**sample, "id": str(uuid4()), "name": f"Selection {index}"} for index in range(3)]
    for record in [sample, *removed]:
        assert client.post("/api/recipes", json=record).status_code == 201
    ids = [row["id"] for row in removed]
    keep = sample["id"]
    book = {"id": str(uuid4()), "title": "Mixed book", "entries": [ids[0], keep, ids[1], keep, ids[0]]}
    empty_book = {"id": str(uuid4()), "title": "Selected recipes", "entries": [ids[2], ids[1]]}
    library = {"id": str(uuid4()), "name": "Recipes to test", "recipe_ids": [keep, *ids]}
    assert client.post("/api/cookbooks", json=book).status_code == 201
    assert client.post("/api/cookbooks", json=empty_book).status_code == 201
    saved_library = client.post("/api/libraries", json=library).json()
    pdf = workspace.root / "output" / "existing.pdf"
    atomic_write(pdf, b"saved print output")

    assert client.post("/api/recipes/bulk-delete", json={"ids": [*ids, str(uuid4())]}).status_code == 404
    assert client.get("/api/recipes").json()["total"] == 4
    assert client.get(f"/api/cookbooks/{book['id']}").json()["record"] == book
    assert client.get(f"/api/libraries/{library['id']}").json() == saved_library

    response = client.post("/api/recipes/bulk-delete", json={"ids": ids})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["deleted_ids"] == ids
    assert client.get(f"/api/cookbooks/{book['id']}").json()["record"]["entries"] == [keep, keep]
    assert client.get(f"/api/cookbooks/{empty_book['id']}").json()["record"]["entries"] == []
    current_library = client.get(f"/api/libraries/{library['id']}").json()
    assert current_library["record"]["recipe_ids"] == [keep]
    assert result["libraries"] == [{
        "id": library["id"], "previous_token": saved_library["token"], "token": current_library["token"],
    }]
    assert pdf.read_bytes() == b"saved print output"
    assert client.post("/api/previews/book", json={**empty_book, "entries": []}).status_code == 422
    assert client.post("/api/cookbooks", json={**empty_book, "id": str(uuid4()), "entries": []}).status_code == 422
    assert client.delete("/api/recipes/" + keep).json()["deleted_ids"] == [keep]
    assert client.get("/api/recipes").json()["total"] == 0


def test_failed_recipe_deletion_restores_files(client, workspace, sample, monkeypatch):
    second = {**sample, "id": str(uuid4()), "name": "Second recipe"}
    assert client.post("/api/recipes", json=sample).status_code == 201
    assert client.post("/api/recipes", json=second).status_code == 201
    ids = [sample["id"], second["id"]]
    book = {"id": str(uuid4()), "title": "Pair", "entries": ids}
    library = {"id": str(uuid4()), "name": "Pair", "recipe_ids": ids}
    assert client.post("/api/cookbooks", json=book).status_code == 201
    assert client.post("/api/libraries", json=library).status_code == 201
    blocked = workspace.recipes.path(second["id"])
    paths = [workspace.recipes.path(sample["id"]), blocked, workspace.books.path(book["id"]),
             blocked.parent / ".library.json"]
    originals = [path.read_bytes() for path in paths]
    unlink = Path.unlink

    def fail_on_second_recipe(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("simulated denied deletion")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_on_second_recipe)
    response = client.post("/api/recipes/bulk-delete", json={"ids": ids})
    assert response.status_code == 422 and "simulated denied deletion" in response.json()["message"]
    assert [path.read_bytes() for path in paths] == originals


def test_asset_import_and_recipe_references(client, workspace, sample, photo):
    original = photo.read_bytes()
    assert client.post("/api/assets/preview?focus=left", content=original).status_code == 200
    assert client.post("/api/assets/import?kind=photo", content=b"not an image").status_code == 422
    result = client.post("/api/assets/import", params={"kind": "photo", "label": "Browser image"}, content=original)
    assert result.status_code == 201, result.text
    imported = result.json()
    assert (workspace.assets.root / imported["path"]).read_bytes() == original
    assert imported["variants"]["portrait-v1"]["width"] * 3 == imported["variants"]["portrait-v1"]["height"] * 2
    assert client.post("/api/assets/import?kind=photo", content=original).json()["id"] == imported["id"]

    icon = client.post("/api/assets/import?kind=icon&label=Kitchen", content=original).json()
    flag = client.post("/api/assets/import?kind=flag&country=IT&region=Piemonte", content=original).json()
    assert Path(flag["path"]).stem == "IT_piemonte"
    assert client.get("/api/assets/" + icon["id"] + "/image").headers["Content-Type"] == "image/png"
    sample.update(icons=[icon["id"]], origins=[{"country": "IT", "region": "Piemonte"}],
                  images=[{"asset_id": imported["id"]}])
    assert client.post("/api/recipes", json=sample).status_code == 201
    preview = client.get(f"/api/recipes/{sample['id']}/preview").json()
    assert 'alt="Piemonte"' in preview["html"] and 'alt="Kitchen"' in preview["html"]
    assert not preview["warnings"]
    detail = client.get("/api/assets/" + flag["id"]).json()
    assert detail["uses"] == [{"id": sample["id"], "name": sample["name"], "references": ["origin flag"]}]


def test_folder_artwork_is_discovered_without_restarting_or_writing_the_manifest(client, workspace, sample, photo):
    assets = workspace.assets
    assert client.get("/api/assets?kind=icon").json()["total"] == 0
    assert client.get("/api/assets?kind=flag").json()["total"] == 0
    assert client.get("/api/options/artwork").json() == {"dietary_icons": {}, "regions": {}}
    original = photo.read_bytes()
    for relative in ("icons/gluten-free.png", "icons/dairy-free.png", "flags/IT_Piemonte.png",
                     "flags/IT_Friuli-VeneziaGiulia.png", "flags/IT.png", "flags/US_NewYork.png"):
        path = assets.root / "img/optimized" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(original)
    (assets.root / "img/optimized/icons/copying.png").write_bytes(b"partial image")

    icons = client.get("/api/assets?kind=icon").json()["items"]
    by_label = {icon["label"]: icon["id"] for icon in icons}
    assert set(by_label) == {"Gluten free", "Dairy free"}
    assert len(set(by_label.values())) == 2
    assert client.get("/api/assets?kind=icon").json()["items"] == icons
    assert {icon["label"]: icon["dietary_field"] for icon in icons} == {
        "Gluten free": "gluten_free", "Dairy free": "dairy_free",
    }
    assert client.get("/api/options/artwork").json() == {
        "dietary_icons": {"gluten_free": by_label["Gluten free"], "dairy_free": by_label["Dairy free"]},
        "regions": {"IT": ["Friuli Venezia Giulia", "Piemonte"], "US": ["New York"]},
    }
    for asset_id in by_label.values():
        assert client.get(f"/api/assets/{asset_id}/image?variant=original").content == original

    sample.update(icons=list(by_label.values()), origins=[{"country": "IT", "region": "Piemonte"}])
    sample["dietary"].update(gluten_free=True, dairy_free=None)
    saved = client.post("/api/recipes", json=sample)
    assert saved.status_code == 201 and not saved.json()["warnings"]
    preview = client.get(f"/api/recipes/{sample['id']}/preview").json()["html"]
    assert all(f'alt="{label}"' in preview for label in ("Gluten free", "Dairy free", "Piemonte"))
    assert not assets.manifest_path.exists()
    assert client.post("/api/assets/import?kind=flag&country=IT&region=Piemonte",
                       content=(PROJECT / "examples/demo-pancakes.jpg").read_bytes()).status_code == 409


def test_legacy_recipe_uses_the_same_photo_and_icon_editor(client, workspace, sample, photo):
    asset_url = "/api/assets/import"
    original = photo.read_bytes()
    card_photo = client.post(asset_url, params={"kind": "photo"}, content=original).json()["id"]
    other_photo = client.post(asset_url, params={"kind": "photo"},
                              content=(PROJECT / "examples/demo-pancakes.jpg").read_bytes()).json()["id"]
    old_icon = client.post(asset_url, params={"kind": "icon", "label": "Kitchen"}, content=original).json()["id"]
    new_icon = client.post(asset_url, params={"kind": "icon", "label": "Seasonal"},
                           content=(PROJECT / "examples/demo-pancakes.jpg").read_bytes()).json()["id"]
    flag = client.post(asset_url, params={"kind": "flag", "country": "IT"}, content=original).json()["id"]
    sample.update(
        origins=[{"country": "IT", "region": None}],
        images=[{"asset_id": other_photo, "alt_text": "Other photo", "role": "step"},
                {"asset_id": card_photo, "alt_text": "Card photo", "role": "primary"}],
        icons=[old_icon],
    )
    sample["source"].update(file="old.pdf", symbols=[flag, old_icon, "missing-icon"])
    path = workspace.recipes.path(sample["id"])
    legacy = json_bytes(sample)
    atomic_write(path, legacy)

    url = f"/api/recipes/{sample['id']}"
    opened = client.get(url).json()
    record = opened["record"]
    assert record["images"] == [{"asset_id": card_photo, "alt_text": "Card photo"}]
    assert record["icons"] == [old_icon, "missing-icon"]
    assert record["source"]["file"] == "old.pdf" and "symbols" not in record["source"]
    assert any("missing-icon" in warning for warning in opened["warnings"])
    assert client.get("/api/recipes").json()["items"][0]["photo"] == card_photo
    preview = client.get(url + "/preview").json()["html"]
    assert all(f'alt="{label}"' in preview for label in ("Card photo", "Kitchen", "IT"))
    assert path.read_bytes() == legacy

    extra_photo = {"asset_id": other_photo, "alt_text": "Other photo"}
    rejected = {**record, "images": [*record["images"], extra_photo]}
    assert client.post("/api/recipes", json=rejected).status_code == 422
    assert client.post("/api/previews/card", json=rejected).status_code == 422
    response = client.put(url, json={"record": rejected, "token": opened["token"]})
    assert response.status_code == 422 and response.json()["issues"][0]["path"] == ["images"]
    assert path.read_bytes() == legacy

    record["images"] = [extra_photo]
    record["icons"] = [new_icon]
    response = client.put(url, json={"record": record, "token": opened["token"]})
    assert response.status_code == 200 and not response.json()["warnings"]
    persisted = client.get(url).json()["record"]
    assert persisted["images"] == [extra_photo]
    assert persisted["icons"] == [new_icon] and "symbols" not in persisted["source"]
    assert client.get("/api/recipes").json()["items"][0]["photo"] == other_photo
    preview = client.get(url + "/preview").json()["html"]
    assert 'alt="Other photo"' in preview and 'alt="Seasonal"' in preview
    assert 'alt="Kitchen"' not in preview
    assert client.get(f"/api/assets/{card_photo}/image").status_code == 200


def test_workspace_backup_reopens_recipes_libraries_and_assets(client, workspace, sample, photo):
    imported = client.post("/api/assets/import?kind=photo", content=photo.read_bytes()).json()
    sample["images"] = [{"asset_id": imported["id"]}]
    assert client.post("/api/recipes", json=sample).status_code == 201
    collection = {"id": str(uuid4()), "name": "Restorable recipes", "recipe_ids": [sample["id"]]}
    assert client.post("/api/libraries", json=collection).status_code == 201
    backup = workspace.root / "backup"
    copytree(workspace.root / "data", backup / "data")
    copytree(workspace.root / "assets", backup / "assets")
    with TestClient(create_app(backup), base_url="http://127.0.0.1") as restored:
        assert restored.get(f"/api/libraries/{collection['id']}").json()["record"] == collection
        url = f"/api/recipes/{sample['id']}"
        assert restored.get(url).json()["record"] == client.get(url).json()["record"]
        response = restored.get(url + "/preview")
        assert response.status_code == 200 and not response.json()["warnings"]
def test_recipe_creation_in_folder_and_folder_rename(client, workspace, sample):
    library = {"id": str(uuid4()), "name": "Weeknight meals", "recipe_ids": []}
    root = workspace.recipes.directory
    assert client.post("/api/libraries", json=library).status_code == 201
    assert client.post(f"/api/libraries/{uuid4()}/recipes", json=sample).status_code == 404
    assert client.get("/api/recipes").json()["total"] == 0
    url = f"/api/libraries/{library['id']}"
    saved = client.post(url + "/recipes", json=sample)
    assert saved.status_code == 201, saved.text

    original = workspace.recipes.path(sample["id"])
    assert original.parent == root / "Weeknight meals"
    token = saved.json()["token"]
    opened = client.get(url).json()
    renamed = {**opened["record"], "name": "Easy dinners"}
    response = client.put(url, json={"record": renamed, "token": opened["token"]})
    assert response.status_code == 200, response.text
    assert not original.exists()
    assert workspace.recipes.path(sample["id"]).parent == root / "Easy dinners"
    assert client.get(f"/api/recipes/{sample['id']}").json()["token"] == token

    other_library = {"id": str(uuid4()), "name": "Favorites", "recipe_ids": [sample["id"]]}
    assert client.post("/api/libraries", json=other_library).status_code == 201
    assert workspace.recipes.path(sample["id"]).parent == root / "Favorites"
    assert client.get(url).json()["record"]["recipe_ids"] == []
    assert client.get("/api/recipes").json()["total"] == 1
