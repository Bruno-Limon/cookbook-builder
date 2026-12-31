from base64 import b64encode
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from shutil import copytree
from uuid import uuid4

import pytest
from PIL import Image

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from src.models.card_design import CardDesign
from src.models.nutrition import FoodInput, Nutrients, Vitamins
from src.renderers.classic import ClassicRenderer
from src.repositories.assets import PORTRAIT, AssetStore
from src.repositories.files import atomic_write, json_bytes, read_json
from src.repositories.nutrition import food_token
from src.web.app import PROJECT, create_app


@pytest.fixture
def client(workspace):
    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as session:
        yield session


def test_legacy_photo_thumbnails_skip_the_flag_and_icon_catalog(client, workspace, saved, monkeypatch):
    asset = workspace.assets.get(saved.images[0].asset_id)
    legacy_id = Path(asset.variants[PORTRAIT].path).stem

    def unexpected_scan(*args, **kwargs):
        pytest.fail("A legacy photo thumbnail scanned the artwork catalog.")

    monkeypatch.setattr(AssetStore, "_include_local_artwork", unexpected_scan)
    result = client.get(f"/api/assets/{legacy_id}/image", params={"size": 96})
    assert result.status_code == 200
    with Image.open(BytesIO(result.content)) as thumbnail:
        assert max(thumbnail.size) == 96


def test_recipe_editor_round_trips_hidden_fields_and_detects_external_edit(client, workspace, sample):
    sample["translations"] = {"it": {"name": "Frittelle"}}
    sample["ingredients"][0]["translations"] = {"it": {"display_text": "50 g di farina"}}
    sample["instructions"][0]["timers"] = [{"name": "Cooking session timer", "duration_seconds": 90}]
    sample["notes"] = ["Private note for the editor"]
    response = client.post("/api/recipes", json=sample)
    assert response.status_code == 201, response.text
    initial = response.json()
    url = f"/api/recipes/{sample['id']}"
    assert client.get(url).json() == initial
    changed = deepcopy(initial["record"])
    changed["name"] = "Pancakes & café"
    changed["ingredients"].reverse()
    changed["instructions"].reverse()
    response = client.put(url, json={"record": changed, "token": initial["token"]})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["record"]["ingredients"][-1]["translations"] == sample["ingredients"][0]["translations"]
    assert saved["record"]["instructions"][-1]["timers"] == sample["instructions"][0]["timers"]
    assert saved["record"]["translations"] == sample["translations"]
    assert saved["record"]["notes"] == sample["notes"]

    content = client.get(url + "/json").json()
    assert content == saved["record"]
    assert len(list(workspace.recipes.directory.glob("*.json"))) == 1
    assert str(workspace.recipes.get(sample["id"]).id) == sample["id"]
    preview = client.get(url + "/preview").json()
    assert "Pancakes" in preview["html"] and "&amp; café" in preview["html"]
    assert "Private note for the editor" not in preview["html"]
    assert "Cooking session timer" not in preview["html"]
    assert preview["warnings"]

    invalid = deepcopy(content)
    invalid["instructions"][-1]["timers"][0]["duration_seconds"] = 0
    rejected = client.put(url, json={"record": invalid, "token": saved["token"]})
    assert rejected.status_code == 422
    assert rejected.json()["issues"][0]["path"] == ["instructions", 1, "timers", 0, "duration_seconds"]
    assert client.get(url).json() == saved

    # Simulate a manual JSON edit that preserves the on-disk timestamp field.
    atomic_write(workspace.recipes.path(sample["id"]), json_bytes({**content, "name": "External edit"}))
    stale = client.put(url, json={"record": changed, "token": saved["token"]})
    assert stale.status_code == 409
    assert client.get(url).json()["record"]["name"] == "External edit"


def test_recipe_calories_use_the_catalog_in_drafts_and_saved_card_previews(client, sample):
    grain = client.post("/api/nutrition", json={
        "name": "Grain", "nutrients": {"energy_kcal": 240, "protein_g": 10, "minerals": {"iron_mg": 8}},
    }).json()
    oil = client.post("/api/nutrition", json={
        "name": "Oil", "grams_per_ml": .9, "nutrients": {"energy_kcal": 800, "protein_g": 0},
    }).json()["record"]
    portions = [
        {"food_id": grain["record"]["id"], "quantity": {"min": 50, "max": 70}, "unit": "g"},
        {"food_id": oil["id"], "quantity": 20, "unit": "ml"},
    ]
    endpoint = "/api/previews/calories"
    draft = client.post(endpoint, json={"ingredients": portions}).json()
    assert draft == {
        "total": {"min": 264, "max": 312}, "card_text": "264–312 kcal",
        "ingredients": [
            {"amount": {"min": 120, "max": 168}, "issue": None, "grams": {"min": 50, "max": 70}},
            {"amount": {"min": 144, "max": 144}, "issue": None, "grams": {"min": 18, "max": 18}},
        ],
    }
    nutrition_params = {"include_nutrition": True}
    response = client.post(endpoint, params=nutrition_params, json={"ingredients": portions})
    assert response.status_code == 200, response.text
    preview = response.json()
    overview = preview.pop("nutrition")
    assert preview == draft
    assert not overview["manual_energy"]
    assert overview["totals"]["energy_kcal"] == {"amount": {"min": 264, "max": 312}, "missing_entries": 0}
    assert overview["totals"]["protein_g"] == {"amount": {"min": 5, "max": 7}, "missing_entries": 0}
    assert overview["ingredient_amounts"] == [
        {"protein_g": {"min": 5, "max": 7}}, {"protein_g": {"min": 0, "max": 0}},
    ]
    assert overview["totals"]["minerals.iron_mg"] == {"amount": {"min": 4, "max": 5.6}, "missing_entries": 1}
    assert overview["totals"]["vitamins.vitamin_c_mg"] == {"amount": None, "missing_entries": 1}
    fractional = client.post(endpoint, params=nutrition_params, json={
        "ingredients": [{**portions[0], "quantity": {"min": 3.4375, "max": 3.7}}],
    }).json()
    assert fractional["total"] == fractional["ingredients"][0]["amount"] == {"min": 8, "max": 8}
    assert fractional["card_text"] == "8 kcal"
    assert fractional["nutrition"]["totals"]["energy_kcal"]["amount"] == pytest.approx({"min": 8.25, "max": 8.88})
    small_portion = {**portions[0], "quantity": .4}
    summed = client.post(endpoint, json={"ingredients": [small_portion, small_portion]}).json()
    assert [row["amount"] for row in summed["ingredients"]] == [{"min": 0, "max": 0}] * 2
    assert summed["total"] == {"min": 1, "max": 1}
    manual = client.post(endpoint, params=nutrition_params, json={"ingredients": portions, "calories": 123.95}).json()
    assert manual["card_text"] == "123 kcal"
    assert manual["nutrition"]["totals"]["energy_kcal"]["amount"] == {"min": 123.95, "max": 123.95}
    incomplete = {**portions[0], "quantity": {"min": None, "max": 70}}
    assert client.post(endpoint, json={"ingredients": [incomplete, portions[1]]}).json()["card_text"] == "Calories pending"
    override = client.post(endpoint, params=nutrition_params, json={
        "ingredients": [incomplete, portions[1]], "calories": 0,
    }).json()
    assert override["card_text"] == "0 kcal"
    assert override["nutrition"]["manual_energy"]
    assert override["nutrition"]["totals"]["energy_kcal"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    assert override["nutrition"]["totals"]["protein_g"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 1}
    sample.update(language="en", calories=None, ingredients=[
        {**sample["ingredients"][index], **portion} for index, portion in enumerate(portions)
    ])
    url = f"/api/recipes/{sample['id']}"
    assert '<span class="calories">264–312 kcal</span>' in client.post("/api/previews/card", json=sample).json()["html"]
    assert client.post("/api/recipes", json=sample).status_code == 201
    assert client.get(url + "/json").json()["calories"] is None
    assert '<span class="calories">264–312 kcal</span>' in client.get(url + "/preview").json()["html"]

    food_path = f"/api/nutrition/{grain['record']['id']}"
    edit = client.put(food_path, json={"record": {
        "name": "Grain", "nutrients": {"energy_kcal": 300},
    }, "token": grain["token"]})
    assert edit.status_code == 200
    assert '<span class="calories">294–354 kcal</span>' in client.get(url + "/preview").json()["html"]
    assert client.request("DELETE", food_path, json={"token": edit.json()["token"]}).status_code == 204
    assert '<span class="calories">Calories pending</span>' in client.get(url + "/preview").json()["html"]


def test_counted_recipes_share_weights_across_preview_rankings_planning_and_shopping(client, sample):
    garlic = client.post("/api/nutrition", json={
        "name": "Garlic", "grams_per_unit": {"clove": 5}, "nutrients": {"energy_kcal": 200, "protein_g": 10},
    }).json()["record"]
    line = {**sample["ingredients"][0], "name": garlic["name"], "food_id": garlic["id"],
            "quantity": 1, "unit": "clove", "original_text": "1 garlic clove"}
    sample.update(servings=1, calories=None, ingredients=[line, {**line, "grams_override": 10}])
    portions = [{key: row.get(key) for key in ("food_id", "quantity", "unit", "grams_override")} for row in sample["ingredients"]]
    preview = client.post("/api/previews/calories?include_nutrition=true", json={"ingredients": portions}).json()
    assert [row["grams"] for row in preview["ingredients"]] == [{"min": 5, "max": 5}, {"min": 10, "max": 10}]
    assert preview["nutrition"]["totals"]["protein_g"]["amount"] == {"min": 1.5, "max": 1.5}

    created = client.post("/api/recipes", json=sample)
    assert created.status_code == 201, created.text
    recipe_url = f"/api/recipes/{sample['id']}"
    assert client.get(recipe_url + "/json").json()["ingredients"][1]["grams_override"] == 10
    card = client.get(recipe_url + "/preview").json()["html"]
    assert '<span class="calories">30 kcal</span>' in card and "1 garlic clove" in card
    ranked = client.get("/api/recipes", params={"nutrient": "protein_g"}).json()["items"]
    assert ranked[0]["nutrient_total"] == {"amount": {"min": 1.5, "max": 1.5}, "missing_entries": 0}

    day = "2026-12-19"
    plan = client.put("/api/diet-planner", json={"token": None, "record": {"entries": [
        {"id": str(uuid4()), "date": day, "recipe_id": sample["id"], "servings": 2},
    ]}})
    assert plan.status_code == 200, plan.text
    report = client.get("/api/diet-planner/report", params={"date": day, "period": "daily"}).json()
    assert report["totals"]["energy_kcal"]["amount"] == {"min": 60, "max": 60}
    assert report["totals"]["protein_g"]["amount"] == {"min": 3, "max": 3}
    groceries = client.post("/api/shopping-lists/from-plan", json={
        "name": "Garlic", "date": day, "period": "daily", "token": plan.json()["token"],
    })
    assert groceries.status_code == 201, groceries.text
    assert groceries.json()["record"]["items"][0]["amounts"] == [
        {"unit": "clove", "quantity": {"min": 4, "max": 4}, "counted": True, "estimated": False},
    ]


def test_shopping_lists_saved_checkoffs_and_plan_generation(client, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Shopping grain", form="Dry", food_group="Grains"))
    oil = workspace.foods.create(FoodInput(name="Shopping oil", food_group="Oils"))
    line = sample["ingredients"][0]
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 2, "ingredients": [
            {**line, "name": grain.name, "food_id": grain.id, "quantity": 100},
            {**line, "name": oil.name, "food_id": oil.id, "quantity": 40},
        ],
    }))
    url = "/api/shopping-lists"
    recipe_portion = {"recipe_id": str(recipe.id), "servings": 3}
    grain_portion = {"food_id": grain.id, "grams": 25}

    def totals(saved):
        return {item["food_id"]: item["amounts"][0]["quantity"]["min"] for item in saved["record"]["items"]}

    assert client.get(url).json() == {"items": []}
    assert client.post(url, json={"name": "Empty", "portions": []}).status_code == 422
    response = client.post(url, json={"name": "Manual groceries", "portions": [recipe_portion, grain_portion]})
    assert response.status_code == 201, response.text
    manual = response.json()
    manual_url = url + "/" + manual["record"]["id"]
    assert totals(manual) == {grain.id: 175, oil.id: 60}
    assert [item["food_group"] for item in manual["record"]["items"]] == ["Grains", "Oils"]
    assert client.get(manual_url).json() == manual
    assert read_json(workspace.root / "data/shopping-lists" / (manual["record"]["id"] + ".json")) == manual["record"]
    grain_item, oil_item = manual["record"]["items"]

    def check(saved, item):
        response = client.patch(manual_url + "/items/" + item["id"], json={"checked": True, "token": saved["token"]})
        assert response.status_code == 200, response.text
        return response.json()

    checked = check(manual, grain_item)
    assert client.patch(manual_url + "/items/" + oil_item["id"],
                        json={"checked": True, "token": manual["token"]}).status_code == 409
    checked = check(checked, oil_item)
    assert client.get(manual_url).json() == checked
    assert client.get(url).json()["items"][0]["checked_count"] == 2
    edited = client.put(manual_url, json={
        "name": "Updated groceries", "portions": [recipe_portion, {**grain_portion, "grams": 35}], "token": checked["token"],
    }).json()
    assert totals(edited) == {grain.id: 185, oil.id: 60}
    assert [item["checked"] for item in edited["record"]["items"]] == [False, True]
    assert [item["id"] for item in edited["record"]["items"]] == [grain_item["id"], oil_item["id"]]

    entries = [
        {"id": str(uuid4()), "date": day, **portion} for day, portion in (
            ("2026-12-15", {"food_id": grain.id, "grams": 99}),
            ("2026-12-16", {"recipe_id": str(recipe.id), "servings": 1}),
            ("2026-12-19", {"recipe_id": str(recipe.id), "servings": 2}),
            ("2026-12-19", grain_portion),
            ("2026-12-22", {"food_id": oil.id, "grams": 60}),
            ("2026-12-23", {"food_id": grain.id, "grams": 999}),
        )
    ]
    plan_url = "/api/diet-planner"
    saved_plan = client.put(plan_url, json={"record": {"entries": entries}, "token": None}).json()
    query = {"name": "Day groceries", "date": "2026-12-19", "period": "daily", "token": saved_plan["token"]}
    assert client.post(url + "/from-plan", json={**query, "token": None}).status_code == 409
    assert client.post(url + "/from-plan", json={**query, "date": "2026-12-24"}).status_code == 422
    response = client.post(url + "/from-plan", json=query)
    assert response.status_code == 201, response.text
    day = response.json()
    assert day["record"]["start"] == day["record"]["end"] == "2026-12-19"
    assert totals(day) == {grain.id: 125, oil.id: 40}
    response = client.post(url + "/from-plan", json={**query, "name": "Week groceries", "period": "weekly",
                                                      "week_start": "2026-12-16"})
    assert response.status_code == 201, response.text
    week = response.json()
    assert (week["record"]["start"], week["record"]["end"]) == ("2026-12-16", "2026-12-22")
    assert len(week["record"]["sources"]) == 4
    assert totals(week) == {grain.id: 175, oil.id: 120}
    assert all(not item["checked"] for item in week["record"]["items"])
    assert client.get(plan_url).json() == saved_plan
    assert len(client.get(url).json()["items"]) == 3
    week_url = url + "/" + week["record"]["id"]
    assert client.request("DELETE", week_url, json={"token": manual["token"]}).status_code == 409
    assert client.request("DELETE", week_url, json={"token": week["token"]}).status_code == 204
    assert client.get(week_url).status_code == 404
    assert client.get(manual_url).json() == edited


def test_shopping_pantry_preferences_and_appended_recipe_snapshots(client, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Shopping grain", food_group="Grains"))
    tomato = workspace.foods.create(FoodInput(name="Tomato", food_group="Vegetables"))
    salt = workspace.foods.create(FoodInput(name="Sea Salt", food_group="Spices and Herbs"))
    oil = workspace.foods.create(FoodInput(name="Extra Virgin Olive Oil", food_group="Fats and Oils"))
    cumin = workspace.foods.create(FoodInput(name="Cumin", food_group="Spices and Herbs"))
    line = sample["ingredients"][0]

    def ingredient(food, quantity):
        return {**line, "name": food.name, "food_id": food.id, "quantity": quantity, "unit": "g"}

    first = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 1, "ingredients": [ingredient(grain, 80), ingredient(tomato, 20), ingredient(salt, 2)],
    }))
    second = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "id": str(uuid4()), "slug": None, "name": "Second list recipe", "servings": 1,
        "ingredients": [ingredient(grain, 30), ingredient(oil, 5), ingredient(cumin, 1)],
    }))
    url = "/api/shopping-lists"
    pantry_url = url + "/pantry-staples"
    initial = client.get(pantry_url).json()
    assert initial["token"] is None
    assert [item["name"] for item in initial["record"]["items"]] == ["Salt", "Pepper", "Olive oil"]
    change = {**initial, "record": {"items": [*initial["record"]["items"], {"food_id": cumin.id, "name": cumin.name}]}}
    response = client.put(pantry_url, json=change)
    assert response.status_code == 200, response.text
    pantry = response.json()
    assert client.get(pantry_url).json() == pantry
    assert read_json(workspace.root / "data/pantry-staples.json") == pantry["record"]
    assert client.put(pantry_url, json=change).status_code == 409
    assert client.put(pantry_url, json={**pantry, "record": {"items": [{"food_id": "missing", "name": "Missing food"}]}}).status_code == 422

    response = client.post(url, json={"name": "Groceries", "portions": [
        {"recipe_id": str(first.id), "servings": 1}, {"food_id": salt.id, "grams": 10},
    ]})
    assert response.status_code == 201, response.text
    saved = response.json()
    list_url = url + "/" + saved["record"]["id"]
    assert {item["food_id"] for item in saved["record"]["items"]} == {grain.id, tomato.id}
    for item in saved["record"]["items"]:
        response = client.patch(list_url + "/items/" + item["id"], json={"token": saved["token"], "checked": True})
        assert response.status_code == 200, response.text
        saved = response.json()
    summary = client.get(url).json()["items"][0]
    assert summary["token"] == saved["token"] and summary["checked_count"] == 2

    # Appending adds the new recipe without recalculating the previously saved quantities.
    workspace.recipes.update(workspace.recipes.contracts.recipe({
        **first.document(), "ingredients": [ingredient(grain, 999), ingredient(tomato, 999)],
    }))
    append = {"token": summary["token"], "portions": [{"recipe_id": str(second.id), "servings": 2}]}
    response = client.post(list_url + "/portions", json=append)
    assert response.status_code == 200, response.text
    appended = response.json()
    by_food = {item["food_id"]: item for item in appended["record"]["items"]}
    assert set(by_food) == {grain.id, tomato.id}
    assert by_food[grain.id]["amounts"][0]["quantity"] == {"min": 140, "max": 140}
    assert by_food[tomato.id]["amounts"][0]["quantity"] == {"min": 20, "max": 20}
    assert not by_food[grain.id]["checked"] and by_food[tomato.id]["checked"]
    assert appended["record"]["sources"][:2] == saved["record"]["sources"]
    assert len(appended["record"]["sources"]) == 3
    assert client.post(list_url + "/portions", json=append).status_code == 409
    assert client.get(list_url).json() == appended

    plan = client.put("/api/diet-planner", json={"token": None, "record": {"entries": [
        {"id": str(uuid4()), "date": "2026-12-19", "recipe_id": str(second.id), "servings": 2},
        {"id": str(uuid4()), "date": "2026-12-20", "food_id": salt.id, "grams": 10},
    ]}}).json()
    generated = client.post(url + "/from-plan", json={
        "name": "Week with staples", "date": "2026-12-19", "period": "weekly",
        "week_start": "2026-12-16", "token": plan["token"],
    })
    assert generated.status_code == 201, generated.text
    assert [item["food_id"] for item in generated.json()["record"]["items"]] == [grain.id]
    cleared = client.put(pantry_url, json={**pantry, "record": {"items": []}})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["record"]["items"] == []
    assert client.get(list_url).json() == appended
    new_list = client.post(url, json={"name": "Buy salt", "portions": [{"food_id": salt.id, "grams": 10}]}).json()
    assert [item["food_id"] for item in new_list["record"]["items"]] == [salt.id]


def test_diet_plan_profiles_entries_periods_and_concurrent_saves(client, workspace, sample):
    food = client.post("/api/nutrition", json={
        "name": "Planning grain", "nutrients": {"energy_kcal": 300, "protein_g": 10, "total_fat_g": 0},
    }).json()["record"]
    ingredient = {**sample["ingredients"][0], "food_id": food["id"], "quantity": 120}
    ingredient.pop("unit")
    ingredient.pop("preparation")
    sample.update(servings=2, ingredients=[ingredient])
    assert client.post("/api/recipes", json=sample).status_code == 201

    url = "/api/diet-planner"
    initial = client.get(url).json()
    assert initial == {"record": {"profile": None, "entries": [], "hotbar": []}, "token": None, "names": {}}
    meal = {"id": str(uuid4()), "recipe_id": sample["id"], "date": "2024-02-29", "servings": 1.5}
    custom = {
        "energy_kcal": {"low": 1850, "high": None},
        "total_carbohydrate_g": {"low": 200, "high": 250},
        "total_fat_g": {"low": 35, "high": 60},
        "fatty_acids.omega_3_total_g": {"low": 1.5, "high": None},
        "vitamins.niacin_b3_mg": {"low": 15, "high": None},
    }
    profile = {"age": 46, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
               "custom_references": custom}
    update = {"record": {"profile": profile, "entries": [meal]}, "token": None}
    duplicate = {**update, "record": {"profile": profile, "entries": [meal, meal]}}
    assert client.put(url, json=duplicate).status_code == 422
    unknown = {**update, "record": {"profile": profile, "entries": [{**meal, "recipe_id": str(uuid4())}]}}
    assert client.put(url, json=unknown).status_code == 404
    assert client.get(url).json() == initial

    response = client.put(url, json=update)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert client.get(url).json() == saved
    assert client.put(url, json=update).status_code == 409
    assert read_json(workspace.root / "data/diet-planner.json")["profile"]["custom_references"] == custom
    assert client.get(url + "/sources").json()["usda"].startswith("https://www.nal.usda.gov/")

    report = client.get(url + "/report", params={"date": "2024-02-01", "period": "monthly"}).json()
    assert (report["start"], report["end"], report["days"], report["planned_days"]) == ("2024-02-01", "2024-02-29", 29, 1)
    assert report["totals"]["energy_kcal"] == {"amount": {"min": 270, "max": 270}, "missing_entries": 0}
    assert report["totals"]["protein_g"] == {"amount": {"min": 9, "max": 9}, "missing_entries": 0}
    assert report["totals"]["total_fat_g"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    assert report["totals"]["dietary_fiber_g"] == {"amount": None, "missing_entries": 1}
    assert report["contributions"] == {meal["id"]: report["totals"]}
    for nutrient in custom:
        assert report["daily_references"][nutrient] == {**custom[nutrient], "kind": "custom", "source": None}
    assert report["daily_references"]["protein_g"] == {"low": 60, "high": None, "kind": "rda", "source": None}
    assert report["daily_references"]["vitamins.folate_total_b9_mcg"] == {
        "low": 400, "high": None, "kind": "approximate",
        "source": {"name": "NIH", "url": "https://ods.od.nih.gov/factsheets/Folate-HealthProfessional/"},
    }
    caffeine = report["daily_references"]["caffeine_mg"]
    assert caffeine == {"low": 0, "high": 400, "kind": "limit",
                        "source": {"name": "EFSA", "url": "https://www.efsa.europa.eu/en/topics/topic/caffeine"}}
    limits = report["daily_upper_limits"]
    niacin_limit = limits["vitamins.niacin_b3_mg"]
    assert (niacin_limit["amount"], niacin_limit["scope"]) == (35, "synthetic_niacin")
    assert niacin_limit["source"]["name"] == "Health Canada"
    assert niacin_limit["source"]["url"].endswith("/tables/reference-values-vitamins.html")
    assert limits["minerals.calcium_mg"]["amount"] == 2500
    assert limits["minerals.calcium_mg"]["scope"] == "total"
    assert client.get(url + "/report", params={"date": "2024-02-30"}).status_code == 422
    assert client.get(url + "/report", params={"date": "2024-02-28"}).json()["entries"] == []
    # An explicit weekly range can start on any day, including across month boundaries.
    params = {"date": "2024-02-29", "period": "weekly", "week_start": "2024-02-27"}
    rolling = client.get(url + "/report", params=params)
    assert rolling.status_code == 200, rolling.text
    result = rolling.json()
    assert (result["start"], result["end"], result["days"]) == ("2024-02-27", "2024-03-04", 7)
    assert result["totals"] == report["totals"]
    assert list(result["daily_totals"]) == [
        "2024-02-27", "2024-02-28", "2024-02-29", "2024-03-01", "2024-03-02", "2024-03-03", "2024-03-04",
    ]
    assert result["daily_totals"]["2024-02-29"] == report["totals"]
    assert result["daily_totals"]["2024-03-04"]["protein_g"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    shifted = client.get(url + "/report", params={**params, "date": "2024-03-01", "week_start": "2024-03-01"}).json()
    assert shifted["end"] == "2024-03-07" and shifted["entries"] == []
    for invalid in (
        {**params, "period": "daily"},
        {**params, "week_start": "2024-02-22"},
        {**params, "date": "9999-12-31", "week_start": "9999-12-30"},
    ):
        response = client.get(url + "/report", params=invalid)
        assert response.status_code == 422
        assert response.json()["issues"][0]["path"] == ["week_start"]

    breakdown_url = url + "/breakdown"
    response = client.get(breakdown_url, params={"date": meal["date"], "nutrient": "protein_g"})
    assert response.status_code == 200, response.text
    breakdown = response.json()
    assert breakdown["total"] == report["totals"]["protein_g"]
    assert breakdown["recipes"] == [{
        "meal_id": meal["id"], "name": sample["name"], "servings": 1.5, "amount": {"min": 9, "max": 9},
        "ingredients": [{"name": ingredient["name"], "amount": {"min": 9, "max": 9}, "grams": {"min": 90, "max": 90}}],
        "manual_energy": False,
    }]
    empty = client.get(breakdown_url, params={"date": "2024-02-28", "nutrient": "protein_g"}).json()
    assert empty == {"total": {"amount": {"min": 0, "max": 0}, "missing_entries": 0}, "recipes": []}
    assert client.get(breakdown_url, params={"date": meal["date"], "nutrient": "unknown"}).status_code == 422

    workspace.recipes.delete(sample["id"])
    report = client.get(url + "/report", params={"date": meal["date"]}).json()
    assert report["entries"] == [{"meal": meal, "name": None, "incomplete": True, "food_name": None, "food_group": None}]
    assert report["totals"]["energy_kcal"] == {"amount": None, "missing_entries": 1}
    assert report["contributions"] == {meal["id"]: report["totals"]}
    deleted = client.get(breakdown_url, params={"date": meal["date"], "nutrient": "energy_kcal"}).json()
    assert deleted["total"] == report["totals"]["energy_kcal"]
    assert deleted["recipes"][0]["ingredients"] == []
    saved["record"]["entries"] = []
    assert client.put(url, json=saved).status_code == 200


def test_diet_plan_tracks_standalone_ingredients_in_grams(client, workspace):
    created = client.post("/api/nutrition", json={
        "name": "Planning beans", "form": "Cooked", "food_group": "Legumes",
        "nutrients": {"energy_kcal": 120, "protein_g": 8, "total_fat_g": 0},
    }).json()
    food_id = created["record"]["id"]
    ingredient = {"id": str(uuid4()), "food_id": food_id, "date": "2024-02-29", "grams": 62.5}
    update = {"record": {"profile": None, "entries": [ingredient]}, "token": None}
    url = "/api/diet-planner"
    for fields, status in (({"grams": 0}, 422), ({"food_id": "missing-food"}, 404)):
        invalid = {**update, "record": {"entries": [{**ingredient, **fields}]}}
        assert client.put(url, json=invalid).status_code == status

    response = client.put(url, json=update)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert client.get(url).json() == saved
    assert read_json(workspace.root / "data/diet-planner.json")["entries"] == [ingredient]
    report = client.get(url + "/report", params={"date": ingredient["date"]}).json()
    assert report["entries"] == [{"meal": ingredient, "name": "Planning beans (Cooked)", "incomplete": False,
                                  "food_name": "Planning beans", "food_group": "Legumes"}]
    assert report["totals"]["energy_kcal"] == {"amount": {"min": 75, "max": 75}, "missing_entries": 0}
    assert report["totals"]["total_fat_g"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    assert report["totals"]["dietary_fiber_g"] == {"amount": None, "missing_entries": 1}
    assert report["contributions"] == {ingredient["id"]: report["totals"]}
    assert not report["daily_upper_limits"]
    breakdown = client.get(url + "/breakdown", params={"date": ingredient["date"], "nutrient": "protein_g"}).json()
    assert breakdown["total"] == report["totals"]["protein_g"]
    assert breakdown["recipes"] == [{
        "meal_id": ingredient["id"], "name": "Planning beans (Cooked)", "grams": 62.5, "amount": {"min": 5, "max": 5},
    }]

    ingredient.update(date="2024-03-01", grams=125)
    saved["record"]["entries"] = [ingredient]
    response = client.put(url, json=saved)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert client.get(url + "/report", params={"date": "2024-02-29"}).json()["entries"] == []
    weekly = client.get(url + "/report", params={"date": "2024-02-29", "period": "weekly"}).json()
    assert weekly["entries"][0]["meal"] == ingredient
    assert weekly["totals"]["energy_kcal"]["amount"] == {"min": 150, "max": 150}

    workspace.foods.delete(food_id, token=created["token"])
    report = client.get(url + "/report", params={"date": ingredient["date"]}).json()
    assert report["entries"] == [{"meal": ingredient, "name": None, "incomplete": True, "food_name": None, "food_group": None}]
    assert report["totals"]["energy_kcal"] == {"amount": None, "missing_entries": 1}
    saved["record"]["entries"][0]["grams"] = 50
    response = client.put(url, json=saved)
    assert response.status_code == 200, response.text
    saved = response.json()
    saved["record"]["entries"] = []
    assert client.put(url, json=saved).status_code == 200


def test_diet_plan_records_unit_quantity_and_validates_its_weight(client, workspace):
    food = workspace.foods.create(FoodInput(
        name="Planning bananas", grams_per_unit={"piece": 118}, nutrients=Nutrients(energy_kcal=100),
    ))
    day = "2026-12-15"
    url = "/api/diet-planner"
    measurement = {"unit": "piece", "quantity": 1.5, "grams_per_unit": 118}
    portion = {"food_id": food.id, "grams": 177, "measurement": measurement}
    entry = {**portion, "id": str(uuid4()), "date": day}
    for fields in ({"quantity": 0}, {"grams_per_unit": -1}, {"unit": "g"}, {"unit": "ml"}, {"quantity": 2}):
        invalid = {**entry, "measurement": {**measurement, **fields}}
        assert client.put(url, json={"token": None, "record": {"entries": [invalid]}}).status_code == 422

    saved = client.put(url, json={"token": None, "record": {"entries": [entry], "hotbar": [portion]}})
    assert saved.status_code == 200, saved.text
    stored = saved.json()
    assert read_json(workspace.root / "data/diet-planner.json")["entries"] == [entry]
    assert client.get(url).json() == stored
    report = client.get(url + "/report", params={"date": day}).json()
    assert report["entries"][0]["meal"] == entry
    assert report["totals"]["energy_kcal"]["amount"] == {"min": 177, "max": 177}
    preview = client.post(url + "/preview", json={"token": stored["token"], "date": day, "portions": [portion]})
    assert preview.status_code == 200, preview.text
    assert preview.json()["projected"]["energy_kcal"]["amount"] == {"min": 354, "max": 354}

    # A recorded unit weight continues to describe that portion after a catalog edit.
    workspace.foods.update(food.id, FoodInput(name=food.name, grams_per_unit={"piece": 100}, nutrients=food.nutrients),
                           token=food_token(food))
    edited = {**entry, "grams": 236, "measurement": {**measurement, "quantity": 2}}
    stored["record"]["entries"] = [edited]
    updated = client.put(url, json=stored)
    assert updated.status_code == 200, updated.text
    assert updated.json()["record"]["entries"] == [edited]
    assert client.get(url + "/report", params={"date": day}).json()["totals"]["energy_kcal"]["amount"] == {"min": 236, "max": 236}


def test_diet_nutrition_preview_matches_confirmed_portions_and_never_saves(client, workspace, sample, monkeypatch):
    from src.services import diet_planner

    calculate = diet_planner.recipe_nutrition
    calls = []

    def counted(*args, **kwargs):
        calls.append(True)
        return calculate(*args, **kwargs)

    monkeypatch.setattr(diet_planner, "recipe_nutrition", counted)
    food = workspace.foods.create(FoodInput(name="Preview food", nutrients=Nutrients(
        energy_kcal=200, protein_g=10, vitamins=Vitamins(vitamin_k_phylloquinone_mcg=40),
    )))
    ingredient = {**sample["ingredients"][0], "food_id": food.id, "quantity": {"min": 50, "max": 100}}
    ingredient.pop("unit")
    recipe = {**sample, "servings": 2, "calories": 300, "ingredients": [
        ingredient, {**ingredient, "food_id": None, "quantity": None, "original_text": "Seasoning"},
    ]}
    assert client.post("/api/recipes", json=recipe).status_code == 201
    url = "/api/diet-planner"
    day = "2024-02-29"
    portions = [{"recipe_id": recipe["id"], "servings": 1.5}, {"food_id": food.id, "grams": 25}]
    empty = client.post(url + "/preview", json={"date": day, "token": None, "portions": portions})
    assert empty.status_code == 200, empty.text
    assert len(calls) == 1
    assert empty.json()["current"]["energy_kcal"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    assert empty.json()["projected"] == empty.json()["added"]
    assert client.get(url).json()["token"] is None
    baseline = [{"id": str(uuid4()), "food_id": food.id, "date": date, "grams": grams}
                for date, grams in ((day, 100), ("2024-03-01", 50), ("2024-03-11", 200))]
    response = client.put(url, json={"token": None, "record": {"entries": baseline}})
    assert response.status_code == 200, response.text
    saved = response.json()
    request = {"date": day, "period": "weekly", "token": saved["token"], "portions": portions}
    calls.clear()
    response = client.post(url + "/preview", json=request)
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    preview = response.json()
    protein = "protein_g"
    vitamin = "vitamins.vitamin_k_phylloquinone_mcg"
    assert preview["current"] == client.get(url + "/report", params={"date": day, "period": "weekly"}).json()["totals"]
    assert preview["added"][protein] == {"amount": {"min": 6.25, "max": 10}, "missing_entries": 1}
    assert preview["added"][vitamin] == {"amount": {"min": 25, "max": 40}, "missing_entries": 1}
    assert preview["projected"][vitamin] == {"amount": {"min": 85, "max": 100}, "missing_entries": 1}
    assert preview["projected"]["energy_kcal"] == {"amount": {"min": 575, "max": 575}, "missing_entries": 0}
    assert preview["added"]["dietary_fiber_g"] == {"amount": None, "missing_entries": 2}
    recipe_part, food_part = preview["contributions"]
    assert recipe_part[protein] == {"amount": {"min": 3.75, "max": 7.5}, "missing_entries": 1}
    assert recipe_part["energy_kcal"] == {"amount": {"min": 225, "max": 225}, "missing_entries": 0}
    assert food_part[protein] == {"amount": {"min": 2.5, "max": 2.5}, "missing_entries": 0}
    assert food_part["dietary_fiber_g"] == {"amount": None, "missing_entries": 1}
    assert recipe_part.keys() == food_part.keys() == preview["added"].keys()
    repeated = client.post(url + "/preview", json={**request, "portions": [
        portions[1], portions[0], {"food_id": food.id, "grams": 75},
    ]})
    assert repeated.status_code == 200, repeated.text
    contributions = repeated.json()["contributions"]
    assert contributions[:2] == [food_part, recipe_part]
    assert contributions[2]["energy_kcal"] == {"amount": {"min": 150, "max": 150}, "missing_entries": 0}
    for changes, status in (
        ({"token": None}, 409), ({"portions": []}, 422),
        ({"portions": [{"food_id": food.id, "grams": 0}]}, 422),
        ({"portions": [{"food_id": "missing-food", "grams": 10}]}, 404),
        ({"portions": [{"recipe_id": str(uuid4()), "servings": 1}]}, 404),
    ):
        assert client.post(url + "/preview", json={**request, **changes}).status_code == status
    assert client.get(url).json() == saved
    additions = [{**portion, "id": str(uuid4()), "date": day} for portion in portions]
    response = client.put(url, json={"token": saved["token"], "record": {"entries": baseline + additions}})
    assert response.status_code == 200, response.text
    assert client.get(url + "/report", params={"date": day, "period": "weekly"}).json()["totals"] == preview["projected"]


def test_diet_planner_hotbar_persists_portions_and_validates_references(client, workspace, saved):
    food = workspace.foods.create(FoodInput(name="Shortcut beans", form="Cooked"))
    url = "/api/diet-planner"
    recipe_id = str(saved.id)
    recipe = {"recipe_id": recipe_id, "servings": 1}
    ingredient = {"food_id": food.id, "grams": 62.5}
    hotbar = [recipe, ingredient]

    for missing in ({**recipe, "recipe_id": str(uuid4())}, {**ingredient, "food_id": "missing-food"}):
        assert client.put(url, json={"record": {"hotbar": [missing]}, "token": None}).status_code == 404
    assert not (workspace.root / "data/diet-planner.json").exists()

    response = client.put(url, json={"record": {"hotbar": hotbar}, "token": None})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["record"] == {"profile": None, "entries": [], "hotbar": hotbar}
    assert result["names"] == {f"recipe:{recipe_id}": saved.name, f"food:{food.id}": "Shortcut beans (Cooked)"}
    assert client.get(url).json() == result
    assert read_json(workspace.root / "data/diet-planner.json")["hotbar"] == hotbar
    assert client.get(url + "/report", params={"date": "2026-12-15"}).json()["entries"] == []

    workspace.foods.update(food.id, FoodInput(name="Renamed beans", form="Cooked"), token=food_token(food))
    assert client.get(url).json()["names"][f"food:{food.id}"] == "Renamed beans (Cooked)"

    separate = client.post("/api/spaces", json={"name": "Another planner"})
    assert separate.status_code == 201, separate.text
    assert client.get(separate.json()["path"] + "api/diet-planner").json()["record"]["hotbar"] == []

    meal = {**ingredient, "id": str(uuid4()), "date": "2026-12-15"}
    response = client.put(url, json={"record": {"entries": [meal]}, "token": result["token"]})
    assert response.status_code == 200, response.text
    assert response.json()["record"]["hotbar"] == hotbar
    assert client.put(url, json=result).status_code == 409

    workspace.recipes.delete(saved.id)
    current = client.get(url).json()
    assert current["names"][f"recipe:{recipe_id}"] is None
    current["record"]["hotbar"].remove(recipe)
    response = client.put(url, json=current)
    assert response.status_code == 200, response.text
    assert response.json()["record"] == {"profile": None, "entries": [meal], "hotbar": [ingredient]}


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


def test_card_settings_preview_validation_and_persistence(client, workspace, sample):
    sample["classification"]["course"] = ["main"]
    sample["name"] = "Oil & Olive Oil"
    flour = workspace.foods.create(FoodInput(name="Flour", form="Buckwheat"))
    sample["ingredients"][0]["food_id"] = flour.id
    assert client.post("/api/recipes", json=sample).status_code == 201
    recipe_url = f"/api/recipes/{sample['id']}"
    design_url = recipe_url + "/card-design"
    original = client.get(recipe_url).json()
    initial = client.get(design_url).json()
    assert initial["record"] == {
        "image_side": "auto", "layout": "auto", "accent_color": None,
        "title_accent": "auto", "show_ingredient_forms": True,
    }

    colors_url = "/api/course-colors"
    palette = client.get(colors_url).json()
    for invalid in ({"main": "orange"}, {"unconfigured": "#123456"}):
        assert client.put(colors_url, json={"record": invalid, "token": palette["token"]}).status_code == 422
    updated = client.put(colors_url, json={"record": {"main": "#1a755d"}, "token": palette["token"]})
    assert updated.status_code == 200 and updated.json()["record"]["main"] == "#1A755D"
    assert client.put(colors_url, json={"record": {}, "token": palette["token"]}).status_code == 409
    assert "--accent: #1A755D" in client.get(recipe_url + "/preview").json()["html"]
    ingredient_form = '<span class="ingredient-form">(Buckwheat)</span>'
    assert ingredient_form in client.get(recipe_url + "/preview").json()["html"]

    selection = {"start": len("Oil "), "text": "& Olive"}
    draft = {"image_side": "right", "layout": "double", "accent_color": "#653483", "title_accent": selection,
             "show_ingredient_forms": False}
    preview = client.post("/api/previews/card", params={**draft, "title_accent": json_bytes(selection).decode()}, json=sample)
    assert preview.status_code == 200, preview.text
    assert preview.json()["height_mm"] == 198
    assert 'class="card double image-right course-color"' in preview.json()["html"]
    assert "--accent: #653483" in preview.json()["html"]
    assert '<h1 class="title">Oil <span class="accent">&amp; Olive</span> Oil</h1>' in preview.json()["html"]
    assert ingredient_form not in preview.json()["html"]
    for accent, title in (
        ("auto", 'Oil <span class="accent">&amp; Olive Oil</span>'),
        ("none", "Oil &amp; Olive Oil"),
        ('{"start":0,"text":"Oil"}', '<span class="accent">Oil</span> &amp; Olive Oil'),
        ('{"start":12,"text":"Oil"}', 'Oil &amp; Olive <span class="accent">Oil</span>'),
        ('{"start":12,"text":"missing"}', 'Oil <span class="accent">&amp; Olive Oil</span>'),
    ):
        response = client.get(recipe_url + "/preview", params={"title_accent": accent})
        assert response.status_code == 200, response.text
        assert f'<h1 class="title">{title}</h1>' in response.json()["html"]
    assert client.get(recipe_url + "/preview", params={"accent_color": "invalid"}).status_code == 422
    assert client.get(recipe_url + "/preview", params={"title_accent": '{"start":-1,"text":"Oil"}'}).status_code == 422
    assert client.get(design_url).json() == initial

    changed = client.put(design_url, json={"record": draft, "token": initial["token"]})
    assert changed.status_code == 200 and changed.json()["record"] == draft
    assert client.put(design_url, json=initial).status_code == 409
    assert client.put(design_url, json={"record": {**draft, "layout": "wide"}, "token": changed.json()["token"]}).status_code == 422
    assert client.get(f"/api/recipes/{uuid4()}/card-design").status_code == 404
    assert client.get(recipe_url).json() == original
    assert read_json(workspace.settings.path)["course_colors"] == {"main": "#1A755D"}

    with TestClient(create_app(workspace.root), base_url="http://127.0.0.1") as restarted:
        assert restarted.get(design_url).json() == changed.json()
        assert ingredient_form not in restarted.get(recipe_url + "/preview").json()["html"]
        proof = restarted.get(recipe_url + "/preview").json()
        assert proof["height_mm"] == 198
        assert '<h1 class="title">Oil <span class="accent">&amp; Olive</span> Oil</h1>' in proof["html"]
        assert restarted.get(colors_url).json() == updated.json()


def test_photo_import_and_reframing_keep_the_same_two_files(client, workspace, sample, photo):
    original = photo.read_bytes()
    left = {"left": 0.02, "top": 0.05, "right": 0.42, "bottom": 0.95}
    upload = client.post("/api/assets/import", params={"kind": "photo", "framing": json_bytes(left).decode()},
                         content=original)
    assert upload.status_code == 201, upload.text
    asset = upload.json()
    original_path = workspace.assets.root / asset["path"]
    portrait = asset["variants"]["portrait-v1"]
    portrait_path = workspace.assets.root / portrait["path"]
    before = portrait_path.read_bytes()
    sample["images"] = [{"asset_id": asset["id"]}]
    assert client.post("/api/recipes", json=sample).status_code == 201

    url = f"/api/assets/{asset['id']}/portrait"
    assert client.put(url, json={**left, "right": 0}).status_code == 422
    assert portrait_path.read_bytes() == before
    files = set((workspace.assets.root / "img/optimized").rglob("*"))
    right = {"left": 0.6, "top": 0, "right": 1, "bottom": 1}
    revised = client.put(url, json=right)
    assert revised.status_code == 200, revised.text
    assert revised.json()["id"] == asset["id"]
    assert revised.json()["variants"]["portrait-v1"]["path"] == portrait["path"]
    assert original_path.read_bytes() == original
    assert set((workspace.assets.root / "img/optimized").rglob("*")) == files
    after = portrait_path.read_bytes()
    assert after != before
    with Image.open(BytesIO(after)) as image:
        assert image.width * 33 == image.height * 20
        assert image.getpixel((image.width // 2, image.height // 2)) == (202, 64, 48)
    preview = client.get(f"/api/recipes/{sample['id']}/preview").json()
    assert b64encode(after).decode() in preview["html"]


def test_book_preview_returns_sheet_numbers_and_reuses_the_layout(client, workspace, sample, monkeypatch):
    nutrition = workspace.foods.create(FoodInput(name="Test grain", nutrients=Nutrients(energy_kcal=200)))
    a, b, c = [
        workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "id": str(uuid4()), "name": name,
        }))
        for name in ("Short card", "Double card", "Last card")
    ]
    grain = {**sample["ingredients"][0], "food_id": nutrition.id, "quantity": 50, "unit": "g"}
    c = workspace.recipes.update(workspace.recipes.contracts.recipe({**c.document(), "ingredients": [grain], "calories": None}))
    token = workspace.settings.set_design(b.id, CardDesign(layout="double"), token=None)
    entries = [a.id, a.id, b.id, c.id, a.id, b.id, c.id]
    book = {"id": str(uuid4()), "title": "Mixed menu", "entries": [str(entry) for entry in entries]}
    layouts = 0
    plan = ClassicRenderer.book_layout

    def count_layouts(renderer, title, cards):
        nonlocal layouts
        layouts += 1
        return plan(renderer, title, cards)

    monkeypatch.setattr(ClassicRenderer, "book_layout", count_layouts)
    url = "/api/previews/book"
    response = client.post(url, params={"sheet": 4}, json=book)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["sheet_count"] == preview["sheet"] == 4
    assert preview["placement_sheets"] == [1, 1, 2, 2, 3, 3, 4]
    assert not preview["has_next"]
    assert preview["html"].count('data-recipe="') == 1
    assert f'data-recipe="{c.id}"' in preview["html"]
    assert '<span class="calories">100 kcal</span>' in preview["html"]

    first = client.post(url, json=book).json()
    assert first["sheet"] == 1 and first["has_next"]
    assert first["html"].count(f'data-recipe="{a.id}"') == 2
    assert client.post(url, params={"sheet": 5}, json=book).status_code == 404
    assert layouts == 1

    workspace.settings.set_design(b.id, CardDesign(layout="single"), token=token)
    changed = client.post(url, params={"sheet": 4, "clamp": True}, json=book).json()
    assert changed["sheet_count"] == changed["sheet"] == 3
    assert changed["placement_sheets"] == [1, 1, 1, 2, 2, 2, 3]
    assert layouts == 2

    workspace.recipes.update(workspace.recipes.contracts.recipe({**c.document(), "name": "Renamed"}))
    changed_recipe = client.post(url, params={"sheet": 3}, json=book).json()
    assert "Renamed</h1>" in changed_recipe["html"]
    assert layouts == 3

    workspace.foods.update(nutrition.id, FoodInput(name="Test grain", nutrients=Nutrients(energy_kcal=300)),
                           token=food_token(nutrition))
    changed_food = client.post(url, params={"sheet": 3}, json=book).json()
    assert '<span class="calories">150 kcal</span>' in changed_food["html"]
    assert layouts == 4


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


def test_editor_categories_follow_saved_recipes_across_libraries(client, sample):
    assert client.get("/api/options").json()["categories"] == []
    library_id = str(uuid4())
    assert client.post("/api/libraries", json={"id": library_id, "name": "Custom recipes", "recipe_ids": []}).status_code == 201
    recipe = {**sample, "classification": {**sample["classification"], "category": "test"}}
    response = client.post(f"/api/libraries/{library_id}/recipes", json=recipe)
    assert response.status_code == 201, response.text
    assert client.get("/api/options").json()["categories"] == ["test"]

    second = {**recipe, "id": str(uuid4()), "name": "Second test recipe"}
    assert client.post("/api/recipes", json=second).status_code == 201
    assert client.get("/api/options").json()["categories"] == ["test"]
    saved = response.json()
    updated = saved["record"]
    updated["classification"]["category"] = "weeknight"
    assert client.put(f"/api/recipes/{recipe['id']}", json={"record": updated, "token": saved["token"]}).status_code == 200
    assert client.get("/api/options").json()["categories"] == ["test", "weeknight"]


def test_recipe_list_sorts_numeric_columns_before_paging(client, workspace, sample):
    for key, calories, difficulty in (("a", 120.5, 4), ("b", None, None), ("c", 0, 5), ("d", 90, 2), ("e", 90, 2)):
        recipe = {
            **sample, "id": str(uuid4()), "name": f"Sort recipe {key}", "slug": f"sort-recipe-{key}",
            "calories": calories, "difficulty": difficulty,
        }
        response = client.post("/api/recipes", json=recipe)
        assert response.status_code == 201, response.text
        if key == "b":
            # Earlier files can omit calories or contain an invalid rating.
            legacy = response.json()["record"]
            legacy.pop("calories")
            legacy["difficulty"] = True
            atomic_write(workspace.recipes.path(recipe["id"]), json_bytes(legacy))

    url = "/api/recipes"
    ascending = client.get(url, params={"sort": "calories", "limit": 2}).json()
    assert ascending["total"] == 5
    assert [(row["name"], row["calories"], row["difficulty"]) for row in ascending["items"]] == [
        ("Sort recipe c", 0, 5), ("Sort recipe d", 90, 2),
    ]
    next_page = client.get(url, params={"sort": "calories", "limit": 2, "offset": 2}).json()
    assert [row["name"] for row in next_page["items"]] == ["Sort recipe e", "Sort recipe a"]
    descending = client.get(url, params={"sort": "calories", "direction": "desc"}).json()["items"]
    assert [row["calories"] for row in descending] == [120.5, 90, 90, 0, None]
    assert descending[-1]["difficulty"] is None
    ratings = client.get(url, params={"sort": "difficulty", "direction": "desc", "calories_lt": 100}).json()["items"]
    assert [row["difficulty"] for row in ratings] == [5, 2, 2]
    assert client.get(url, params={"sort": "nonexistent"}).status_code == 422
    assert client.get(url, params={"sort": "difficulty", "direction": "sideways"}).status_code == 422


def test_nutrient_order_uses_recipe_amounts_and_preserves_filters(client, workspace, sample):
    foods = {name: workspace.foods.create(FoodInput(name=name, nutrients=Nutrients(
        vitamins=Vitamins(vitamin_k_phylloquinone_mcg=amount),
    ))) for name, amount in (("Rich food", 40), ("Lower food", 10), ("Zero food", 0), ("Unknown food", None))}
    nutrient = "vitamins.vitamin_k_phylloquinone_mcg"

    def add(name, course, food, quantity, partial=False):
        ingredient = {**sample["ingredients"][0], "food_id": foods[food].id, "quantity": quantity}
        ingredient.pop("unit")
        ingredients = [ingredient]
        if partial:
            ingredients.append({**ingredient, "food_id": None, "quantity": None, "original_text": "Seasoning"})
        return workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "name": name, "id": str(uuid4()), "slug": None, "ingredients": ingredients,
            "classification": {**sample["classification"], "course": [course]},
        }))

    add("Range appetizer", "appetizer", "Rich food", {"min": 50, "max": 200}, partial=True)
    large = add("Large appetizer", "appetizer", "Lower food", 500)
    legacy = {**large.document(), "difficulty": True}
    atomic_write(workspace.recipes.path(large.id), json_bytes(legacy))
    add("Zero appetizer", "appetizer", "Zero food", 100)
    add("Unknown appetizer", "appetizer", "Unknown food", 100)
    add("Main dish", "main", "Rich food", 1000)
    params = {"course": "appetizer", "nutrient": nutrient, "limit": 2}
    response = client.get("/api/recipes", params=params)
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["total"] == 4
    assert [row["name"] for row in page["items"]] == ["Range appetizer", "Large appetizer"]
    assert page["items"][0]["nutrient_total"] == {"amount": {"min": 20, "max": 80}, "missing_entries": 1}
    assert page["items"][1]["nutrient_total"] == {"amount": {"min": 50, "max": 50}, "missing_entries": 0}
    page = client.get("/api/recipes", params={**params, "offset": 2}).json()
    assert [row["name"] for row in page["items"]] == ["Zero appetizer", "Unknown appetizer"]
    assert page["items"][0]["nutrient_total"] == {"amount": {"min": 0, "max": 0}, "missing_entries": 0}
    assert page["items"][1]["nutrient_total"] == {"amount": None, "missing_entries": 1}
    ascending = {**params, "direction": "asc"}
    assert [row["name"] for row in client.get("/api/recipes", params=ascending).json()["items"]] == ["Zero appetizer", "Large appetizer"]
    assert [row["name"] for row in client.get("/api/recipes", params={**ascending, "offset": 2}).json()["items"]] == ["Range appetizer", "Unknown appetizer"]
    assert client.get("/api/recipes", params={"nutrient": "unknown"}).status_code == 422
    ranked = client.get("/api/nutrition", params={"nutrient": nutrient}).json()["items"]
    assert [(row["name"], row["nutrient_amount"]) for row in ranked] == [
        ("Rich food", 40), ("Lower food", 10), ("Zero food", 0), ("Unknown food", None),
    ]
    ascending_food = client.get("/api/nutrition", params={"nutrient": nutrient, "direction": "asc"}).json()["items"]
    assert [row["name"] for row in ascending_food] == ["Zero food", "Lower food", "Rich food", "Unknown food"]
    assert client.get("/api/nutrition", params={"nutrient": "unknown"}).status_code == 422
    lower = foods["Lower food"]
    workspace.foods.update(lower.id, FoodInput(name=lower.name, nutrients=Nutrients(
        vitamins=Vitamins(vitamin_k_phylloquinone_mcg=20),
    )), token=food_token(lower))
    refreshed = client.get("/api/recipes", params=params).json()["items"]
    assert refreshed[0]["name"] == large.name
    assert refreshed[0]["nutrient_total"]["amount"] == {"min": 100, "max": 100}


def test_recipe_list_filters_linked_food_groups_and_ingredients(client, workspace, sample):
    raw = workspace.foods.create(FoodInput(name="Apple", form="Raw", food_group="Produce"))
    cooked = workspace.foods.create(FoodInput(name="Apple", form="Cooked", food_group="Produce"))
    milk = workspace.foods.create(FoodInput(name="Milk", food_group="Dairy"))
    salt = workspace.foods.create(FoodInput(name="Salt"))

    def add(name, food_ids, course):
        record = {
            **sample, "id": str(uuid4()), "name": name, "slug": None,
            "classification": {**sample["classification"], "course": [course]},
            "ingredients": [{**sample["ingredients"][0], "name": "Apple", "food_id": food_id} for food_id in food_ids],
        }
        return workspace.recipes.create(workspace.recipes.contracts.recipe(record))

    a = add("Apple raw", [raw.id, raw.id, milk.id], "appetizer")
    b = add("Apple cooked", [cooked.id], "dessert")
    add("Dairy only", [milk.id], "main")
    add("Salt only", [salt.id], "main")
    add("Unlinked apple", [None], "main")

    def names(**filters):
        result = client.get("/api/recipes", params={"sort": "name", **filters})
        assert result.status_code == 200, result.text
        return [row["name"] for row in result.json()["items"]]

    assert names() == ["Apple cooked", "Apple raw", "Dairy only", "Salt only", "Unlinked apple"]
    assert names(food_group="value:Produce") == ["Apple cooked", "Apple raw"]
    assert names(food_group="value:Produce", food_id=raw.id) == ["Apple raw"]
    assert names(food_id=cooked.id) == ["Apple cooked"]
    assert names(food_group="value:Dairy", food_id=raw.id) == []
    assert names(food_group="missing") == ["Salt only"]
    assert names(food_group="value:Produce", course="dessert") == ["Apple cooked"]
    assert names(food_group="value:Produce", q="raw") == ["Apple raw"]
    assert names(food_id=str(uuid4())) == []
    assert client.get("/api/recipes", params={"food_id": "INVALID"}).status_code == 422

    page = client.get("/api/recipes", params={"food_group": "value:Produce", "sort": "name", "limit": 1}).json()
    assert page["total"] == 2 and [row["id"] for row in page["items"]] == [str(b.id)]
    options = client.get("/api/options/recipes", params={"food_group": "value:Produce", "food_id": raw.id}).json()
    assert options["courses"] == ["appetizer"]
    library_id = str(uuid4())
    assert client.post("/api/libraries", json={"id": library_id, "name": "Food filter library", "recipe_ids": [str(a.id)]}).status_code == 201
    assert names(library=library_id, food_group="value:Produce") == ["Apple raw"]
    assert names(library=library_id, food_group="value:Produce", food_id=cooked.id) == []


def test_filter_choices_follow_the_library_and_other_filters(client, workspace, sample):
    a = {**sample, "name": "Pasta proof", "difficulty": 2, "origins": [
        {"country": "IT", "region": "Piemonte"}, {"country": "FR", "region": "Normandy"},
    ], "classification": {"category": "first-course", "course": ["first-course"], "tags": ["pasta", "quick"]}}
    b = {**sample, "id": str(uuid4()), "name": "Salad proof", "difficulty": 3, "time": 30, "origins": [
        {"country": "IT", "region": "Veneto"}, {"country": None, "region": "West coast"},
    ], "classification": {"category": "salad", "course": ["appetizer"], "tags": ["pasta-salad", "quick"]}}
    c = {**sample, "id": str(uuid4()), "name": "Rice proof", "origins": [
        {"country": "JP", "region": "Kanto"},
    ], "classification": {**sample["classification"], "tags": ["rice"]}}
    d = {**sample, "id": str(uuid4()), "name": "Sandwich proof", "origins": [
        {"country": "AR", "region": "Buenos Aires"},
    ], "status": "reviewed", "dietary": {**sample["dietary"], "vegetarian": False},
        "classification": {"category": "sandwich", "course": ["appetizer"], "tags": []}}
    for recipe in (a, b, c, d):
        assert client.post("/api/recipes", json=recipe).status_code == 201
    library_id, empty_id = str(uuid4()), str(uuid4())
    assert client.post("/api/libraries", json={
        "id": library_id, "name": "Weeknights", "recipe_ids": [a["id"], b["id"], d["id"]],
    }).status_code == 201
    assert client.post("/api/libraries", json={
        "id": empty_id, "name": "Empty library", "recipe_ids": [],
    }).status_code == 201

    url = "/api/options/recipes"
    assert client.get(url, params={"library": library_id}).json() == {
        "countries": [{"code": "AR", "name": "Argentina"}, {"code": "FR", "name": "France"},
                      {"code": "IT", "name": "Italy"}],
        "regions": ["Buenos Aires", "Normandy", "Piemonte", "Veneto", "West coast"],
        "regions_by_country": {"AR": ["Buenos Aires"], "FR": ["Normandy"], "IT": ["Piemonte", "Veneto"]},
        "tags": ["pasta", "pasta-salad", "quick"],
        "categories": ["first-course", "salad", "sandwich"],
        "difficulties": [1, 2, 3],
        "courses": ["appetizer", "first-course"],
        "statuses": ["draft", "reviewed"],
        "dietary": {"vegetarian": [True, False], "vegan": [False], "gluten_free": [], "dairy_free": [False]},
    }
    assert client.get(url, params={"library": empty_id}).json() == {
        "countries": [], "regions": [], "regions_by_country": {}, "tags": [],
        "categories": [], "difficulties": [], "courses": [], "statuses": [],
        "dietary": {"vegetarian": [], "vegan": [], "gluten_free": [], "dairy_free": []},
    }
    all_choices = client.get(url).json()
    assert {country["code"] for country in all_choices["countries"]} == {"AR", "FR", "IT", "JP"}
    assert all_choices["regions_by_country"]["JP"] == ["Kanto"]
    assert all_choices["tags"] == ["pasta", "pasta-salad", "quick", "rice"]

    argentine = client.get(url, params={"library": library_id, "country": "AR"}).json()
    assert argentine["tags"] == []
    assert argentine["difficulties"] == [1]
    assert argentine["categories"] == ["sandwich"]
    assert argentine["courses"] == ["appetizer"] and argentine["statuses"] == ["reviewed"]
    assert argentine["dietary"]["vegetarian"] == [False]
    assert argentine["dietary"]["gluten_free"] == []

    choices = client.get(url, params={"library": library_id, "country": "IT", "category": "salad"}).json()
    assert choices["categories"] == ["first-course", "salad"]
    assert choices["tags"] == ["pasta-salad", "quick"] and choices["difficulties"] == [3]
    assert choices["regions"] == ["Veneto"]
    choices = client.get(url, params={"country": "IT", "region": "normandy", "tag": "pasta"}).json()
    assert choices["countries"] == [{"code": "FR", "name": "France"}]
    assert choices["regions"] == ["Piemonte"]
    assert choices["tags"] == [] and choices["difficulties"] == []
    choices = client.get(url, params={"q": "proof", "time_gt": 20, "vegetarian": True}).json()
    assert choices["categories"] == ["salad"] and choices["difficulties"] == [3]
    choices = client.get(url, params={"ingredient": "  flour  ", "language": c["language"]}).json()
    assert choices["tags"] == all_choices["tags"]
    assert client.get(url, params={"ingredient": "missing ingredient"}).json()["categories"] == []
    assert client.get(url, params={"time_gt": 20, "time_lt": 10}).status_code == 422

    filters = {"library": library_id, "tag": "pasta", "region": "Normandy", "limit": 1}
    matching = client.get("/api/recipes", params={**filters, "country": "FR"}).json()
    assert matching["total"] == 1 and matching["items"][0]["id"] == a["id"]
    assert client.get("/api/recipes", params={**filters, "country": "IT"}).json()["total"] == 0
    matching = client.get("/api/recipes", params={"library": library_id, "tag": "pasta"}).json()
    assert {row["id"] for row in matching["items"]} == {a["id"]}

    new_recipe = {**c, "id": str(uuid4()), "name": "New library rice"}
    assert client.post(f"/api/libraries/{library_id}/recipes", json=new_recipe).status_code == 201
    updated = client.get(url, params={"library": library_id}).json()
    assert updated["regions_by_country"]["JP"] == ["Kanto"] and "rice" in updated["tags"]

    legacy_file = workspace.recipes.path(b["id"])
    legacy = {**b, "classification": {**b["classification"], "category": "Salad"}}
    atomic_write(legacy_file, json_bytes(legacy))
    legacy_choices = client.get(url, params={"library": library_id, "country": "IT"}).json()
    assert legacy_choices["categories"] == ["first-course", "Salad"]
    assert client.get("/api/recipes", params={"library": library_id, "category": "salad"}).json()["total"] == 1
    assert "Salad" not in client.get("/api/options").json()["categories"]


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


@pytest.mark.parametrize("upload_format, mode, stored_format, extension", [
    ("AVIF", "RGB", "JPEG", "jpg"),
    ("WEBP", "RGBA", "PNG", "png"),
])
def test_photo_upload_converts_new_formats(client, sample, upload_format, mode, stored_format, extension):
    color = (150, 100, 50, 80) if mode == "RGBA" else (150, 100, 50)
    exif = Image.Exif()
    exif[274] = 6
    buffer = BytesIO()
    Image.new(mode, (120, 80), color).save(buffer, format=upload_format, exif=exif)
    original = buffer.getvalue()
    assert client.post("/api/assets/preview", content=original).status_code == 200
    framing = {"left": 0, "top": 0, "right": 1, "bottom": 1}
    params = {"kind": "photo", "framing": json_bytes(framing).decode()}
    result = client.post("/api/assets/import", params=params, content=original, headers={"Content-Type": "image/png"})
    assert result.status_code == 201, result.text
    asset = result.json()
    assert asset["path"].endswith(f".{extension}")
    assert client.post("/api/assets/import", params=params, content=original).json()["id"] == asset["id"]
    image_url = f"/api/assets/{asset['id']}/image"
    saved_upload = client.get(image_url, params={"variant": "original"})
    assert saved_upload.headers["content-type"] == f"image/{stored_format.lower()}"
    with Image.open(BytesIO(saved_upload.content)) as image:
        assert image.format == stored_format
        assert image.size == (80, 120)
        if mode == "RGBA":
            assert image.getpixel((0, 0))[3] == 80
    portrait = client.get(image_url, params={"variant": "portrait"})
    sample["images"] = [{"asset_id": asset["id"]}]
    assert client.post("/api/recipes", json=sample).status_code == 201
    preview = client.get(f"/api/recipes/{sample['id']}/preview").json()
    assert b64encode(portrait.content).decode() in preview["html"]
    assert client.post("/api/assets/import?kind=icon", content=original).status_code == 422


def test_photo_upload_rejects_animation_and_oversized_photos(client, monkeypatch):
    buffer = BytesIO()
    first = Image.new("RGB", (80, 120), "red")
    second = Image.new("RGB", first.size, "blue")
    first.save(buffer, format="WEBP", save_all=True, append_images=[second])
    result = client.post("/api/assets/import?kind=photo", content=buffer.getvalue())
    assert result.status_code == 422
    assert "Choose a still photo" in result.json()["message"]

    monkeypatch.setattr("src.repositories.assets.MAX_PIXELS", 9_000)
    buffer = BytesIO()
    first.save(buffer, format="AVIF")
    result = client.post("/api/assets/import?kind=photo", content=buffer.getvalue())
    assert result.status_code == 422
    assert "9,000-pixel limit" in result.json()["message"]
    assert client.get("/api/assets?kind=photo").json()["total"] == 0


def test_asset_dimension_sorting_precedes_pagination_and_thumbnails_are_sized(client, workspace):
    directory = workspace.assets.root / "img/optimized/icons"
    directory.mkdir(parents=True)
    for label, dimensions in (("tall", (10, 120)), ("square", (70, 70)), ("wide", (480, 240))):
        Image.new("RGB", dimensions, "#516943").save(directory / f"{label}.png")

    url = "/api/assets"
    first = client.get(url, params={"kind": "icon", "sort": "width", "limit": 2}).json()
    assert first["total"] == 3
    assert [item["width"] for item in first["items"]] == [10, 70]
    later = client.get(url, params={"kind": "icon", "sort": "width", "offset": 2, "limit": 2}).json()
    wide = later["items"][0]
    assert wide["width"] == 480
    tall_first = client.get(url, params={"kind": "icon", "sort": "height", "direction": "desc"}).json()
    assert [item["height"] for item in tall_first["items"]] == [240, 120, 70]
    assert client.get(url, params={"sort": "unknown"}).status_code == 422

    image_url = f"/api/assets/{wide['id']}/image"
    thumb = client.get(image_url, params={"size": 96})
    assert thumb.status_code == 200
    with Image.open(BytesIO(thumb.content)) as image:
        assert image.size == (96, 48)
    original = client.get(image_url, params={"variant": "original"})
    assert original.content == (directory / "wide.png").read_bytes()
    assert client.get(image_url, params={"size": 321}).status_code == 422


def test_replace_icon_keeps_current_and_legacy_recipe_links(client, workspace, sample, photo):
    original = (PROJECT / "examples/demo-pancakes.jpg").read_bytes()
    replacement = photo.read_bytes()
    upload = "/api/assets/import?kind=icon&label=Spicy&attribution=Original"
    response = client.post(upload, content=original)
    assert response.status_code == 201
    icon = response.json()
    icon_id = icon["id"]
    sample.update(icons=[icon_id])
    assert client.post("/api/recipes", json=sample).status_code == 201
    current_path = workspace.recipes.path(sample["id"])
    legacy = {**sample, "id": str(uuid4()), "name": "Older recipe using spicy"}
    legacy_path = workspace.recipes.path(legacy["id"])
    legacy.pop("icons")
    legacy["source"] = {**legacy["source"], "symbols": [icon_id]}
    atomic_write(legacy_path, json_bytes(legacy))
    snapshots = {path: path.read_bytes() for path in (current_path, legacy_path)}

    url = f"/api/assets/{icon_id}/image"
    params = {"expected_sha256": icon["sha256"], "attribution": "Revised"}
    assert client.put(url, params=params, content=b"invalid image").status_code == 422
    assert client.get(url, params={"variant": "original"}).content == original
    response = client.put(url, params=params, content=replacement)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["id"] == icon_id and updated["label"] == "Spicy"
    assert updated["attribution"] == "Revised" and updated["path"].endswith(".png")
    assert not (workspace.assets.root / icon["path"]).exists()
    assert client.put(url, params=params, content=replacement).json() == updated
    assert client.put(url, params=params, content=original).status_code == 409
    loaded = client.get(url, params={"variant": "original"})
    assert loaded.content == replacement
    assert "no-cache" in loaded.headers["Cache-Control"]
    assert len(client.get(f"/api/assets/{icon_id}").json()["uses"]) == 2
    assert client.get("/api/assets?kind=icon").json()["items"] == [updated]

    # Importing the old image again creates an independent icon.
    imported_again = client.post(upload, content=original)
    assert imported_again.status_code == 201
    assert imported_again.json()["id"] != icon_id
    assert client.get(url, params={"variant": "original"}).content == replacement
    assert all(path.read_bytes() == before for path, before in snapshots.items())
    for recipe_id in (sample["id"], legacy["id"]):
        preview = client.get(f"/api/recipes/{recipe_id}/preview").json()
        assert b64encode(replacement).decode("ascii") in preview["html"]


def test_replace_folder_badge_keeps_its_id_and_dietary_association(client, workspace, photo):
    path = workspace.assets.root / "img/optimized/icons/vegetarian.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(photo.read_bytes())
    icon = client.get("/api/assets?kind=icon").json()["items"][0]
    assert not workspace.assets.registered_inventory()

    replaced = client.put(
        f"/api/assets/{icon['id']}/image",
        params={"expected_sha256": icon["sha256"]},
        content=(PROJECT / "examples/demo-pancakes.jpg").read_bytes(),
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["dietary_field"] == "vegetarian"
    assert replaced.json()["media_type"] == "image/png"
    assert client.get("/api/options/artwork").json()["dietary_icons"] == {"vegetarian": icon["id"]}
    assert workspace.assets.registered_inventory()[icon["id"]].path.endswith("vegetarian.png")


def test_delete_assets_removes_files_and_registrations(client, workspace, sample, photo):
    assets = workspace.assets
    upload = "/api/assets/import"
    content = photo.read_bytes()
    imported = []
    for params in ({"kind": "photo", "label": "Lunch"}, {"kind": "icon", "label": "Variations"},
                   {"kind": "flag", "country": "IT", "region": "Piemonte"}):
        response = client.post(upload, params=params, content=content)
        assert response.status_code == 201, response.text
        imported.append(response.json())
    picture, icon, flag = imported
    assert set(assets.registered_inventory()) == {asset["id"] for asset in imported}

    sample.update(images=[{"asset_id": picture["id"]}], icons=[icon["id"]],
                  origins=[{"country": "IT", "region": "Piemonte"}])
    assert client.post("/api/recipes", json=sample).status_code == 201
    recipe_path = workspace.recipes.path(sample["id"])
    saved_content = read_json(recipe_path)

    for asset in (picture, icon, flag):
        url = "/api/assets/" + asset["id"]
        response = client.delete(url)
        assert response.status_code == 204, response.text
        assert asset["id"] not in assets.registered_inventory()
        for image in (asset, *asset["variants"].values()):
            assert not (assets.root / image["path"]).exists()
        assert client.get(url).status_code == 404
        assert client.get(url + "/image").status_code == 404
        assert client.get("/api/assets", params={"kind": asset["kind"]}).json()["total"] == 0
    assert read_json(recipe_path) == {**saved_content, "icons": []}
    assert client.get("/api/options/artwork").json()["regions"] == {}
    assert client.get(f"/api/recipes/{sample['id']}").json()["warnings"]
    assert client.get(f"/api/recipes/{sample['id']}/preview").status_code == 200

    added_again = client.post(upload, params={"kind": "icon", "label": "Variations"}, content=content)
    assert added_again.status_code == 201
    assert added_again.json()["id"] == icon["id"]
    assert icon["id"] in assets.registered_inventory()


def test_delete_asset_detaches_legacy_symbols_in_named_libraries(client, workspace, sample, photo):
    imported = client.post("/api/assets/import?kind=icon&label=Variations", content=photo.read_bytes())
    assert imported.status_code == 201
    target = imported.json()["id"]
    library_id = str(uuid4())
    library = {"id": library_id, "name": "Older recipes", "recipe_ids": []}
    assert client.post("/api/libraries", json=library).status_code == 201
    assert client.post(f"/api/libraries/{library_id}/recipes", json=sample).status_code == 201
    path = workspace.recipes.path(sample["id"])
    assert path.parent.name == "Older recipes"

    older = read_json(path)
    older["icons"] = ["before", target, "after"]
    older["source"]["symbols"] = ["old-first", target, "old-last"]
    older["classification"]["category"] = "Salad"
    atomic_write(path, json_bytes(older).replace(b"\n", b"\r\n"))
    assert client.delete(f"/api/assets/{target}").status_code == 204
    expected = {**older, "icons": ["before", "after"],
                "source": {**older["source"], "symbols": ["old-first", "old-last"]}}
    assert path.read_bytes() == json_bytes(expected).replace(b"\n", b"\r\n")


def test_catalog_refresh_tracks_registered_and_folder_artwork(client, workspace, photo):
    assets = workspace.assets
    original = photo.read_bytes()
    icon = client.post("/api/assets/import", params={"kind": "icon", "label": "Variations"}, content=original).json()
    flag_query = {"kind": "flag", "country": "IT", "region": "Piemonte"}
    flag = client.post("/api/assets/import", params=flag_query, content=original).json()
    manifest = assets.manifest_path.read_bytes()
    icon_list = "/api/assets?kind=icon"
    flag_list = "/api/assets?kind=flag"
    assert client.get(icon_list).json()["items"][0]["id"] == icon["id"]
    icon_path = assets.root / icon["path"]
    flag_path = assets.root / flag["path"]
    icon_path.unlink()
    flag_path.unlink()
    assert client.get(icon_list).json()["total"] == 0
    assert client.get(flag_list).json()["total"] == 0
    assert client.get("/api/options/artwork").json()["regions"] == {}
    assert assets.manifest_path.read_bytes() == manifest

    replacement = (PROJECT / "examples/demo-pancakes.jpg").read_bytes()
    icon_path.write_bytes(replacement)
    current_icon = client.get(icon_list).json()["items"][0]
    assert current_icon["id"] != icon["id"]
    assert client.get(f"/api/assets/{current_icon['id']}/image?variant=original").content == replacement
    assert client.get(f"/api/assets/{icon['id']}/image").status_code == 404
    assert assets.manifest_path.read_bytes() == manifest
    assert client.delete(f"/api/assets/{current_icon['id']}").status_code == 204
    assert not icon_path.exists()
    assert assets.manifest_path.read_bytes() == manifest

    icon_path.write_bytes(original)
    assert client.get(icon_list).json()["items"][0]["id"] == icon["id"]
    icon_path.write_bytes(replacement)
    assert client.delete(f"/api/assets/{icon['id']}").status_code == 204
    assert icon_path.read_bytes() == replacement
    assert client.get(icon_list).json()["items"][0]["id"] == current_icon["id"]
    replacement_flag = client.post("/api/assets/import", params=flag_query, content=replacement)
    assert replacement_flag.status_code == 201, replacement_flag.text
    assert client.get(flag_list).json()["items"] == [replacement_flag.json()]


def test_photo_catalog_requires_an_original_or_portrait_file(client, workspace, photo):
    imported = client.post("/api/assets/import?kind=photo", content=photo.read_bytes()).json()
    root = workspace.assets.root
    (root / imported["path"]).unlink()
    assert client.get("/api/assets?kind=photo").json()["total"] == 1
    (root / imported["variants"]["portrait-v1"]["path"]).unlink()
    assert client.get("/api/assets?kind=photo").json()["total"] == 0
    assert client.delete(f"/api/assets/{imported['id']}").status_code == 204
    assert imported["id"] not in workspace.assets.registered_inventory()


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
