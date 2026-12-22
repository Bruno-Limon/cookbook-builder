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
        {"food_id": "grain", "quantity": {"min": 50, "max": 70}},
        {"food_id": "oil", "quantity": 20, "unit": "mL"},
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


def test_counts_use_catalog_unit_weights_or_the_total_measured_override():
    garlic = FoodEntry(id="garlic", name="Garlic", match="manual", grams_per_unit={"clove": 5, "head": 40},
                       nutrients=Nutrients(energy_kcal=200))
    portions = [CaloriePortion(food_id=garlic.id, **values) for values in (
        {"quantity": 2, "unit": "clove"},
        {"quantity": {"min": .5, "max": 2}, "unit": "clove"},
        {"quantity": 1, "unit": "head"},
        {"quantity": 2, "unit": "clove", "grams_override": 15},
        {"quantity": 1, "unit": "piece", "grams_override": {"min": 7, "max": 9}},
    )]
    result = calculate_calories(portions, {garlic.id: garlic})
    assert [(row.grams.min, row.grams.max) for row in result.ingredients] == [(10, 10), (2.5, 10), (40, 40), (15, 15), (7, 9)]
    assert result.total == CalorieAmount(149, 168)

    for fields, issue in (({"unit": "slice"}, "unit"),
                          ({"grams_override": {"min": None, "max": 5}}, "quantity")):
        draft = CaloriePortion.model_validate({"food_id": garlic.id, "quantity": 1, "unit": "clove", **fields})
        row = calculate_calories([draft], {garlic.id: garlic}).ingredients[0]
        assert row.grams is None and row.issue == issue


def test_spoon_volumes_use_the_existing_density_conversion(foods):
    result = calculate_calories([CaloriePortion(food_id="oil", quantity=2, unit="tablespoon")], foods)
    assert result.ingredients[0].grams.min == 27
    assert result.total == CalorieAmount(216, 216)
