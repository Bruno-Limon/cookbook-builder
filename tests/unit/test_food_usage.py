from copy import deepcopy
from uuid import uuid4

from src.models.nutrition import FoodInput
from src.repositories.nutrition import food_token
from src.services.food_usage import matching_food_ids, recipe_food_usage


def test_food_recipe_usage_matches_exact_ids_across_libraries(workspace, sample):
    raw = workspace.foods.create(FoodInput(name="Flour", form="Raw"))
    cooked = workspace.foods.create(FoodInput(name="Flour", form="Cooked"))
    unused = workspace.foods.create(FoodInput(name="Unused"))
    recipes = workspace.recipes
    folder = recipes.directory / "Test library"
    folder.mkdir(parents=True)

    def add(name, food_ids, *, destination=None):
        record = deepcopy(sample)
        record.update(id=str(uuid4()), name=name, slug=None)
        record["ingredients"] = [{**sample["ingredients"][0], "food_id": food_id} for food_id in food_ids]
        return recipes.create(recipes.contracts.recipe(record), folder=destination)

    both = add("Zebra recipe", [raw.id, raw.id, cooked.id])
    only_raw = add("Apple recipe", [raw.id], destination=folder)
    add("Unlinked recipe", [None])
    expected_both = {"id": str(both.id), "name": both.name}
    expected_raw = {"id": str(only_raw.id), "name": only_raw.name}
    assert recipe_food_usage(raw.id, recipes) == [expected_raw, expected_both]
    assert recipe_food_usage(cooked.id, recipes) == [expected_both]
    assert recipe_food_usage(unused.id, recipes) == []

    workspace.foods.update(raw.id, FoodInput(name="Renamed flour", form="Raw"), token=food_token(raw))
    assert recipe_food_usage(raw.id, recipes) == [expected_raw, expected_both]
    record = only_raw.document()
    record["ingredients"][0]["food_id"] = cooked.id
    recipes.update(recipes.contracts.recipe(record))
    assert recipe_food_usage(raw.id, recipes) == [expected_both]
    assert recipe_food_usage(cooked.id, recipes) == [expected_raw, expected_both]
    recipes.delete(both.id)
    assert recipe_food_usage(raw.id, recipes) == []


def test_food_group_filters_resolve_current_catalog_ids(workspace, sample):
    foods = workspace.foods
    raw = foods.create(FoodInput(name="Apple", form="Raw", food_group="Produce"))
    cooked = foods.create(FoodInput(name="Apple", form="Cooked", food_group="Produce"))
    milk = foods.create(FoodInput(name="Milk", food_group="Dairy"))
    uncategorized = foods.create(FoodInput(name="Salt"))
    named_missing = foods.create(FoodInput(name="Other", food_group="missing"))

    def selected(group=None, food=None):
        return matching_food_ids(foods, group, food)

    assert selected() is None
    assert selected("value:Produce") == {raw.id, cooked.id}
    assert selected("value:Produce", raw.id) == {raw.id}
    assert selected(food=raw.id) == {raw.id}
    assert selected("value:Dairy", raw.id) == set()
    assert selected("missing") == {uncategorized.id}
    assert selected("value:missing") == {named_missing.id}
    assert selected("value:Absent") == set()

    sample["ingredients"][0]["food_id"] = raw.id
    sample["ingredients"][1]["food_id"] = milk.id
    sample["ingredients"][2]["name"] = "Apple"
    workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
    candidate = next(workspace.recipes.browse_candidates("", ids=None))
    assert candidate.matches_foods(selected())
    assert candidate.matches_foods(selected("value:Produce"))
    assert candidate.matches_foods(selected("value:Dairy", milk.id))
    assert not candidate.matches_foods(selected("value:Produce", cooked.id))
    assert not candidate.matches_foods(selected("value:Dairy", raw.id))
    assert not candidate.matches_foods(selected("missing"))

    foods.update(raw.id, FoodInput(name="Apple", form="Raw", food_group="Dairy"), token=food_token(raw))
    assert not candidate.matches_foods(selected("value:Produce"))
    assert candidate.matches_foods(selected("value:Dairy", raw.id))
    assert selected(food=str(uuid4())) == set()
