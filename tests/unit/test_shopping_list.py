from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

from src.cli import PROJECT
from src.models.diet_planner import IngredientPortion, RecipePortion
from src.models.nutrition import FoodEntry
from src.models.shopping_list import PantryStaple, PantryStaples, ShoppingList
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
            line("Flour", 1),
            line("Dry grain", None, food_id=grain.id, original_text="Extra grain to taste"),
        ],
    })
    second = contracts.recipe({
        **sample, "id": str(uuid4()), "slug": None, "name": "Second dish", "servings": 1,
        "ingredients": [line("Dry grain", 50, food_id=grain.id), line("flour", .5)],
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
    assert amounts(by_name["flour"]) == [("g", 2.5, 2.5)]
    missing = next(item for item in result.items if item.missing_recipe)
    assert missing.name is None and not missing.amounts

    schema = read_json(PROJECT / "schemas/shopping-list.schema.json")
    Draft202012Validator.check_schema(schema)
    assert schema == {"$schema": "https://json-schema.org/draft/2020-12/schema", **ShoppingList.model_json_schema()}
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


def test_pantry_staples_exclude_common_types_and_selected_foods(contracts, sample):
    def food(food_id, name, form=None, food_group=None):
        return FoodEntry(id=food_id, name=name, form=form, food_group=food_group, match="manual")

    salt = food("sea-salt", "Sea Salt", food_group="Spices and Herbs")
    pepper = food("black-pepper", "Black Pepper", "Ground", "Spices and Herbs")
    vegetable = food("vegetable-pepper", "Pepper", food_group="Vegetables")
    olive_oil = food("extra-virgin-olive-oil", "Extra Virgin Olive Oil", food_group="Fats and Oils")
    rice = food("rice-dry", "Rice", "Dry", "Grains")
    cooked = food("rice-cooked", "Rice", "Cooked", "Grains")
    foods = {entry.id: entry for entry in (salt, pepper, vegetable, olive_oil, rice, cooked)}
    original = sample["ingredients"][0]
    lines = [{**original, "name": item.name, "food_id": item.id, "quantity": 10, "unit": "g"} for item in foods.values()]
    lines += [{**original, "name": name, "food_id": None, "quantity": 10, "unit": "g"} for name in (
        "Ground black pepper", "Extra virgin olive oil (for frying)", "  SALT  ", "Salt cod", "Cumin", "Rice (Dry)",
    )]
    recipe = contracts.recipe({**sample, "servings": 1, "ingredients": lines})
    portions = [RecipePortion(recipe_id=recipe.id, servings=2), IngredientPortion(food_id=salt.id, grams=10)]
    recipes = {recipe.id: recipe}

    defaults = PantryStaples()
    result = build_shopping_list("Groceries", portions, recipes, foods)
    assert {item.name for item in result.items} == {
        "Pepper", "Rice (Dry)", "Rice (Cooked)", "Salt cod", "Cumin",
    }
    assert tuple(source.portion for source in result.sources) == tuple(portions)

    pantry = PantryStaples(items=(*defaults.items, PantryStaple(name=rice.display_name, food_id=rice.id),
                                  PantryStaple(name="Cumin")))
    result = build_shopping_list("Groceries", portions, recipes, foods, pantry=pantry)
    assert {item.name for item in result.items} == {"Pepper", "Rice (Cooked)", "Salt cod"}
    empty = build_shopping_list("Groceries", [IngredientPortion(food_id=salt.id, grams=10)], {}, foods)
    assert not empty.items
    unfiltered = build_shopping_list("Groceries", portions, recipes, foods, pantry=PantryStaples(items=()))
    assert {item.food_id for item in unfiltered.items if item.food_id} == set(foods)
    assert "Ground black pepper" in {item.name for item in unfiltered.items}

    schema = read_json(PROJECT / "schemas/pantry-staples.schema.json")
    assert schema == {"$schema": "https://json-schema.org/draft/2020-12/schema", **PantryStaples.model_json_schema()}
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(pantry.model_dump(mode="json"))


def test_counted_shopping_amounts_merge_before_rounding_and_keep_measured_overrides_out_of_counts(contracts, sample):
    garlic = FoodEntry(id="garlic", name="Garlic", match="manual", grams_per_unit={"clove": 5, "head": 40})
    potato = FoodEntry(id="potato", name="Potato", match="manual", grams_per_unit={"piece": 150})
    foods = {food.id: food for food in (garlic, potato)}
    original = sample["ingredients"][0]
    recipe = contracts.recipe({**sample, "servings": 1, "ingredients": [
        {**original, "food_id": garlic.id, "quantity": .5, "unit": "clove", "grams_override": 8},
        {**original, "food_id": potato.id, "quantity": 150, "unit": "g"},
    ]})
    recipes = {recipe.id: recipe}
    portions = [RecipePortion(recipe_id=recipe.id, servings=3), IngredientPortion(food_id=garlic.id, grams=5)]
    result = build_shopping_list("Groceries", portions, recipes, foods)
    garlic_amount, potato_amount = [item.amounts[0] for item in result.items]
    assert (garlic_amount.unit, garlic_amount.quantity.min, garlic_amount.quantity.max) == ("clove", 2.5, 2.5)
    assert garlic_amount.counted and garlic_amount.estimated
    assert (potato_amount.unit, potato_amount.quantity.min) == ("piece", 3)
    assert potato_amount.counted and potato_amount.estimated

    reopened = ShoppingList.model_validate(result.model_dump(mode="json"))
    appended = build_shopping_list("Groceries", [RecipePortion(recipe_id=recipe.id, servings=1)], recipes, foods,
                                   previous=reopened, append=True)
    assert [(item.amounts[0].quantity.min, item.amounts[0].estimated) for item in appended.items] == [(3, True), (4, True)]

    pure_count = build_shopping_list("Garlic", [RecipePortion(recipe_id=recipe.id, servings=1)], recipes, foods)
    assert pure_count.items[0].amounts[0].quantity.min == .5
    assert pure_count.items[0].amounts[0].counted and not pure_count.items[0].amounts[0].estimated

    ambiguous = build_shopping_list("Garlic by weight", [IngredientPortion(food_id=garlic.id, grams=10)], {}, foods)
    assert ambiguous.items[0].amounts[0].unit == "g"
    assert ambiguous.items[0].amounts[0].quantity.min == 10

    counted = IngredientPortion(food_id=garlic.id, grams=10, measurement={"unit": "clove", "quantity": 2, "grams_per_unit": 5})
    explicit = build_shopping_list("Garlic by clove", [counted], {}, foods)
    amount = explicit.items[0].amounts[0]
    assert (amount.unit, amount.quantity.min, amount.counted, amount.estimated) == ("clove", 2, True, False)
    assert explicit.sources[0].portion == counted
