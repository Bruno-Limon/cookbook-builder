import json
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.models.nutrition import FoodCatalog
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
