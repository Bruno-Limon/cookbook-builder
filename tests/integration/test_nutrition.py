import json
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.models.nutrition import CalorieAmount, FoodCatalog, FoodEntry
from src.services.recipe_calories import food_amounts
from src.repositories.files import read_json
from src.repositories.workspaces import create_space, initialize_space
from src.web.app import PROJECT, create_app


def test_food_catalog_crud_preserves_sources_and_rejects_stale_writes(workspace):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        assert client.get("/api/nutrition").json() == {"items": []}
        fields = client.get("/api/nutrition/fields").json()
        assert fields["basis"] == {"mass_g": 100, "edible_portion": True}
        assert sum(map(len, fields["groups"].values())) == 62
        draft = {
            "name": "Fève d’essai", "form": "Raw", "grams_per_ml": .9,
            "nutrients": {
                "energy_kcal": 25, "protein_g": 2.4, "total_fat_g": 0, "total_carbohydrate_g": 5,
                "fatty_acids": {"dpa_g": 0.007, "omega_3_total_g": 0.01, "omega_6_total_g": 0.04}, "caffeine_mg": 0,
            },
            "references": [{"name": "Food composition reference", "url": "https://example.test/food"}],
        }
        added = client.post("/api/nutrition", json=draft)
        assert added.status_code == 201
        first = added.json()
        record = first["record"]
        path = "/api/nutrition/" + record["id"]
        assert record["match"] == "manual"
        assert record["grams_per_ml"] == .9
        assert record["nutrients"]["caffeine_mg"] == 0
        assert record["nutrients"]["vitamins"]["biotin_b7_mcg"] is None
        assert client.get(path).json() == first
        assert client.get("/api/nutrition").json() == {"items": [{
            "id": record["id"], "name": record["name"], "form": "Raw", "food_group": None, "match": "manual",
            "energy_kcal": 25, "protein_g": 2.4, "total_fat_g": 0, "total_carbohydrate_g": 5,
            "dietary_fiber_g": None, "omega_3_total_g": 0.01, "omega_6_total_g": 0.04,
        }]}
        full = client.get("/api/nutrition", params={"include_nutrients": True}).json()["items"][0]
        assert full["nutrient_amounts"] == FoodEntry.model_validate(record).nutrients.amounts()
        assert len(full["nutrient_amounts"]) == 62
        assert full["nutrient_amounts"]["fatty_acids.dpa_g"] == 0.007
        assert full["nutrient_amounts"]["caffeine_mg"] == 0
        assert full["nutrient_amounts"]["vitamins.biotin_b7_mcg"] is None
        assert client.post("/api/nutrition", json={**draft, "name": "FÈVE  D’ESSAI"}).status_code == 409
        assert client.post("/api/nutrition", json={**draft, "form": "Cooked"}).status_code == 201

        updated = {**draft, "name": "Fève renommée", "nutrients": {
            **draft["nutrients"], "energy_kcal": 30, "fatty_acids": {"omega_3_total_g": 0.01, "omega_6_total_g": 0.04},
        }}
        del updated["grams_per_ml"]
        reply = client.put(path, json={"record": updated, "token": first["token"]})
        assert reply.status_code == 200
        assert reply.json()["record"]["id"] == record["id"]
        assert reply.json()["record"]["grams_per_ml"] == .9
        assert reply.json()["record"]["references"] == record["references"]
        assert reply.json()["record"]["edited_nutrients"] == ["energy_kcal", "fatty_acids.dpa_g"]
        assert client.put(path, json={"record": draft, "token": first["token"]}).status_code == 409
        assert client.request("DELETE", path, json={"token": first["token"]}).status_code == 409

        native = read_json(workspace.root / "data/nutrition-catalog.json")
        contract = json.loads((PROJECT / "schemas/nutrition-catalog.schema.json").read_text(encoding="utf-8"))
        assert contract == {"$schema": "https://json-schema.org/draft/2020-12/schema", **FoodCatalog.model_json_schema()}
        Draft202012Validator(contract).validate(native)
        assert client.request("DELETE", path, json={"token": reply.json()["token"]}).status_code == 204
        assert client.get(path).status_code == 404
        assert [item["form"] for item in client.get("/api/nutrition").json()["items"]] == ["Cooked"]


def test_food_catalog_rejects_invalid_values_and_failed_save(workspace, monkeypatch):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        for nutrients in ({"energy_kcal": -1}, {"energy_kcal": True}, {"unrecognized": 2}):
            assert client.post("/api/nutrition", json={"name": "Example", "nutrients": nutrients}).status_code == 422
        for density in (-1, 0, "0.9", True):
            assert client.post("/api/nutrition", json={"name": "Example", "grams_per_ml": density}).status_code == 422
        assert client.post("/api/nutrition", json={
            "name": "Example", "references": [{"name": "Invalid", "url": "javascript:alert(1)"}],
        }).status_code == 422

        entry = client.post("/api/nutrition", json={"name": "Example"}).json()
        catalog = workspace.root / "data/nutrition-catalog.json"
        original = catalog.read_bytes()

        def fail(*args, **kwargs):
            raise OSError("simulated write failure")

        monkeypatch.setattr("src.repositories.nutrition.atomic_write", fail)
        path = "/api/nutrition/" + entry["record"]["id"]
        failure = client.put(path, json={"record": {"name": "Example revision"}, "token": entry["token"]})
        assert failure.status_code == 422
        assert catalog.read_bytes() == original
        assert client.get(path).json() == entry


def test_food_catalog_bulk_delete_validates_every_version_before_writing(workspace, sample, monkeypatch):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        url = "/api/nutrition"
        selected = [client.post(url, json={"name": name}).json() for name in ("Apple", "Bean", "Carrot")]
        remaining = client.post(url, json={"name": "Date"}).json()
        ids = [entry["record"]["id"] for entry in selected]
        tokens = {entry["record"]["id"]: entry["token"] for entry in selected}
        sample["ingredients"][0]["food_id"] = ids[0]
        recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
        catalog = workspace.root / "data/nutrition-catalog.json"
        original = catalog.read_bytes()

        assert client.post(url + "/versions", json={"ids": ids}).json() == {"items": selected}
        assert client.post(url + "/versions", json={"ids": []}).status_code == 422
        assert client.post(url + "/versions", json={"ids": [*ids, str(uuid4())]}).status_code == 404
        assert client.post(url + "/bulk-delete", json={"tokens": {}}).status_code == 422
        assert client.post(url + "/bulk-delete", json={"tokens": {ids[0]: "invalid"}}).status_code == 422
        missing = {**tokens, str(uuid4()): selected[0]["token"]}
        assert client.post(url + "/bulk-delete", json={"tokens": missing}).status_code == 404
        assert catalog.read_bytes() == original

        changed = client.put(url + "/" + ids[1], json={"record": {"name": "Renamed bean"}, "token": tokens[ids[1]]})
        assert changed.status_code == 200
        original = catalog.read_bytes()
        assert client.post(url + "/bulk-delete", json={"tokens": tokens}).status_code == 409
        assert catalog.read_bytes() == original
        tokens[ids[1]] = changed.json()["token"]

        def fail(*args, **kwargs):
            raise OSError("simulated write failure")

        with monkeypatch.context() as patch:
            patch.setattr("src.repositories.nutrition.atomic_write", fail)
            assert client.post(url + "/bulk-delete", json={"tokens": tokens}).status_code == 422
            assert catalog.read_bytes() == original

        assert client.post(url + "/bulk-delete", json={"tokens": tokens}).status_code == 204
        assert [item["id"] for item in client.get(url).json()["items"]] == [remaining["record"]["id"]]
        assert workspace.recipes.get(recipe.id).ingredients[0].food_id == ids[0]


def test_food_unit_weights_are_editable_and_older_updates_preserve_the_mapping(workspace):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        url = "/api/nutrition"
        for invalid in ({"clove": 0}, {"clove": -5}, {"clove": True}, {"clove": "5"}, {"Clove": 5}, {"ml": 5}):
            assert client.post(url, json={"name": "Garlic", "grams_per_unit": invalid}).status_code == 422
        added = client.post(url, json={"name": "Garlic", "grams_per_unit": {"clove": 5, "head": 40}})
        assert added.status_code == 201, added.text
        saved = added.json()
        path = url + "/" + saved["record"]["id"]
        weights = {"clove": 5, "head": 40}
        assert saved["record"]["grams_per_unit"] == weights
        assert client.get(url).json()["items"][0]["grams_per_unit"] == weights
        updated = client.put(path, json={"token": saved["token"], "record": {"name": "Garlic revised"}}).json()
        assert updated["record"]["grams_per_unit"] == weights
        cleared = client.put(path, json={"token": updated["token"], "record": {"name": "Garlic revised", "grams_per_unit": {}}})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["record"]["grams_per_unit"] == {}
        assert "grams_per_unit" not in client.get(url).json()["items"][0]


def test_shell_on_food_preserves_purchase_weight_basis(workspace):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        url = "/api/nutrition"
        shell_on = {
            "name": "Pistachios", "form": "With Shell", "as_purchased": True,
            "nutrients": {"energy_kcal": 300, "protein_g": 10},
        }
        added = client.post(url, json=shell_on)
        assert added.status_code == 201
        saved = added.json()
        path = url + "/" + saved["record"]["id"]
        assert saved["record"]["as_purchased"] is True
        assert client.get(url).json()["items"][0]["as_purchased"] is True
        # Older clients omit the optional flag on updates.
        updated = client.put(path, json={
            "token": saved["token"], "record": {key: value for key, value in shell_on.items() if key != "as_purchased"},
        })
        assert updated.status_code == 200
        record = client.get(path).json()["record"]
        assert record["as_purchased"] is True
        assert updated.json()["token"] == saved["token"]
        amounts = food_amounts(FoodEntry.model_validate(record), CalorieAmount(50, 50))
        assert amounts == {"energy_kcal": CalorieAmount(150, 150), "protein_g": CalorieAmount(5, 5)}
        shelled = client.post(url, json={"name": "Pistachios", "form": "Without Shell"})
        assert shelled.status_code == 201
        assert "as_purchased" not in shelled.json()["record"]
        assert client.post(url, json={"name": "Example", "as_purchased": "true"}).status_code == 422


def test_food_recipe_usage_api_returns_current_links(workspace, sample):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as client:
        raw = client.post("/api/nutrition", json={"name": "Flour", "form": "Raw"}).json()
        unused = client.post("/api/nutrition", json={"name": "Unused"}).json()
        raw_id = raw["record"]["id"]
        sample["ingredients"][0]["food_id"] = raw_id
        recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
        usage = f"/api/nutrition/{raw_id}/recipes"
        assert client.get(usage).json() == {"items": [{"id": str(recipe.id), "name": recipe.name}]}
        assert client.get(f"/api/nutrition/{unused['record']['id']}/recipes").json() == {"items": []}
        assert client.get(f"/api/nutrition/{uuid4()}/recipes").status_code == 404
        assert client.get("/api/nutrition/INVALID/recipes").status_code == 422
        workspace.recipes.delete(recipe.id)
        assert client.get(usage).json() == {"items": []}


def test_food_catalog_follows_default_space_and_stays_private_to_it(workspace):
    root = workspace.root
    with TestClient(create_app(root), base_url="http://127.0.0.1") as client:
        saved = client.post("/api/nutrition", json={"name": "Legacy ingredient"}).json()
    paths = initialize_space(root, "default")
    separate = create_space(root, "Separate cook")
    assert (paths.data / "nutrition-catalog.json").read_bytes() == (root / "data/nutrition-catalog.json").read_bytes()
    with TestClient(create_app(root), base_url="http://127.0.0.1") as client:
        assert client.get("/api/nutrition/" + saved["record"]["id"]).json() == saved
        assert client.get(f"/spaces/{separate.id}/api/nutrition").json() == {"items": []}
        assert client.get(f"/spaces/{separate.id}/api/nutrition/{saved['record']['id']}/recipes").status_code == 404
        assert client.post(f"/spaces/{separate.id}/api/nutrition/bulk-delete", json={
            "tokens": {saved["record"]["id"]: saved["token"]},
        }).status_code == 404
        assert client.get("/api/nutrition/" + saved["record"]["id"]).json() == saved
