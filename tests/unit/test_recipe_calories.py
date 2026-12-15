import pytest

from src.models.nutrition import CalorieAmount, CaloriePortion, FoodEntry, Nutrients
from src.services.recipe_calories import calculate_calories


@pytest.fixture
def foods():
    return {
        "grain": FoodEntry(id="grain", name="Grain", match="manual", nutrients=Nutrients(energy_kcal=240)),
        "oil": FoodEntry(id="oil", name="Oil", match="manual", grams_per_ml=0.9, nutrients=Nutrients(energy_kcal=800)),
        "water": FoodEntry(id="water", name="Water", match="manual", nutrients=Nutrients(energy_kcal=0)),
        "unknown": FoodEntry(id="unknown", name="Unknown energy", match="manual"),
    }


def test_sums_known_portions_and_ranges_in_their_entered_order(foods):
    portions = [CaloriePortion.model_validate(portion) for portion in (
        {"food_id": "grain", "quantity": {"min": 50, "max": 70}, "unit": "g"},
        {"food_id": "oil", "quantity": 20, "unit": "ml"},
        {"food_id": "water", "quantity": 30, "unit": "g"},
        {"food_id": "grain", "quantity": 5000, "unit": "mg"},
    )]
    result = calculate_calories(portions, foods)
    assert tuple(row.amount for row in result.ingredients) == (
        CalorieAmount(120, 168), CalorieAmount(144, 144), CalorieAmount(0, 0), CalorieAmount(12, 12),
    )
    assert result.total == CalorieAmount(276, 324)
    assert calculate_calories([], foods).total is None


@pytest.mark.parametrize(("change", "issue"), [
    ({"food_id": None}, "unlinked"),
    ({"food_id": "deleted"}, "missing_food"),
    ({"food_id": "unknown"}, "missing_energy"),
    ({"quantity": None}, "quantity"),
    ({"quantity": 0}, "quantity"),
    ({"quantity": {"min": None, "max": 12}}, "quantity"),
    ({"quantity": {"min": 20, "max": 12}}, "quantity"),
    ({"unit": "piece"}, "unit"),
    ({"unit": "ml"}, "density"),
])
def test_pending_total_keeps_the_calorie_amounts_that_are_known(foods, change, issue):
    complete = {"food_id": "grain", "quantity": 50, "unit": "g"}
    result = calculate_calories([
        CaloriePortion.model_validate(complete), CaloriePortion.model_validate({**complete, **change}),
    ], foods)
    assert result.total is None
    assert result.ingredients[0].amount == CalorieAmount(120, 120)
    assert result.ingredients[1].amount is None
    assert result.ingredients[1].issue == issue
