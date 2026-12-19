from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

from src.cli import PROJECT
from src.models.diet_planner import IngredientPortion, RecipePortion
from src.models.nutrition import FoodEntry
from src.models.shopping_list import ShoppingList
from src.repositories.files import read_json
from src.services.shopping_list import build_shopping_list


def test_shopping_list_scales_groups_and_preserves_unresolved_amounts(contracts, sample):
    grain = FoodEntry(id="dry-grain", name="Grain", form="Dry", food_group="Grains", match="manual")
    cooked = FoodEntry(id="cooked-grain", name="Grain", form="Cooked", food_group="Grains", match="manual")
    oil = FoodEntry(id="oil", name="Oil", food_group="Oils", grams_per_ml=.8, match="manual")
    foods = {food.id: food for food in (grain, cooked, oil)}
    original = sample["ingredients"][0]

    def line(name, quantity, unit="g", food_id=None, original_text=None):
        return {**original, "name": name, "quantity": quantity, "unit": unit, "food_id": food_id,
                "original_text": original_text or name}

    first = contracts.recipe({
        **sample, "servings": 2, "ingredients": [
            line("Dry grain", {"min": 100, "max": 150}, food_id=grain.id),
            line("Oil", 25, "ml", oil.id),
            line("Lemon", 2, "piece"),
            line("Salt", 1),
            line("Dry grain", None, food_id=grain.id, original_text="Extra grain to taste"),
        ],
    })
    second = contracts.recipe({
        **sample, "id": str(uuid4()), "slug": None, "name": "Second dish", "servings": 1,
        "ingredients": [line("Dry grain", 50, food_id=grain.id), line("salt", .5)],
    })
    recipes = {first.id: first, second.id: second}
    portions = [
        RecipePortion(recipe_id=first.id, servings=3),
        RecipePortion(recipe_id=second.id, servings=2),
        IngredientPortion(food_id=grain.id, grams=25),
        IngredientPortion(food_id=cooked.id, grams=30),
        RecipePortion(recipe_id=uuid4(), servings=1),
    ]
    result = build_shopping_list("Groceries", portions, recipes, foods)
    assert [source.portion for source in result.sources] == portions
    by_food = {item.food_id: item for item in result.items if item.food_id}
    by_name = {item.name.casefold(): item for item in result.items if item.name and not item.food_id}

    def amounts(item):
        return [(amount.unit, amount.quantity.min, amount.quantity.max) for amount in item.amounts]

    assert by_food[grain.id].name == "Grain (Dry)"
    assert by_food[grain.id].food_group == "Grains"
    assert amounts(by_food[grain.id]) == [("g", 275, 350)]
    assert by_food[grain.id].unmeasured == ("Extra grain to taste",)
    assert amounts(by_food[cooked.id]) == [("g", 30, 30)]
    assert amounts(by_food[oil.id]) == [("g", 30, 30)]
    assert amounts(by_name["lemon"]) == [("piece", 3, 3)]
    assert amounts(by_name["salt"]) == [("g", 2.5, 2.5)]
    missing = next(item for item in result.items if item.missing_recipe)
    assert missing.name is None and not missing.amounts

    schema = read_json(PROJECT / "schemas/shopping-list.schema.json")
    Draft202012Validator.check_schema(schema)
    saved = result.model_dump(mode="json")
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(saved)
    assert ShoppingList.model_validate(saved) == result

    checked = result.model_copy(update={"items": tuple(item.model_copy(update={"checked": True}) for item in result.items)})
    repeated = build_shopping_list(result.name, portions, recipes, foods, previous=checked)
    assert repeated == checked
    portions[2] = IngredientPortion(food_id=grain.id, grams=50)
    updated = build_shopping_list(result.name, portions, recipes, foods, previous=checked)
    changed = next(item for item in updated.items if item.food_id == grain.id)
    assert changed.id == by_food[grain.id].id and amounts(changed) == [("g", 300, 375)]
    assert not changed.checked
    assert all(item.checked for item in updated.items if item.id != changed.id)
