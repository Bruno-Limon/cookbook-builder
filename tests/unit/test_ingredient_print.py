import pytest

from src.models.nutrition import FoodEntry
from src.models.recipe import Ingredient
from src.services.ingredient_print import IngredientPrintLine, format_ingredient_line


@pytest.mark.parametrize(("wording", "expected"), [
    ("0.5 teaspoons salt", "1/2 teaspoon salt"),
    ("0.25 tablespoons oil", "1/4 tablespoon oil"),
    ("0,75 cucchiaino di sale", "3/4 cucchiaino di sale"),
    ("0.33 teaspoons salt", "1/3 teaspoon salt"),
    ("0.8 teaspoons salt", "4/5 teaspoon salt"),
    ("1.5 teaspoons salt", "1 1/2 teaspoons salt"),
    ("0.125–0.75 teaspoons salt", "1/8–3/4 teaspoons salt"),
    ("0.3334 teaspoons salt", "0.3334 teaspoons salt"),
    ("3.5 g salt", "3.5 g salt"),
    ("1/2 teaspoon salt", "1/2 teaspoon salt"),
    ("0.5% milk", "0.5% milk"),
])
def test_card_uses_readable_fractions_for_household_measurements(wording, expected):
    ingredient = Ingredient(name=None, quantity=None, original_text=wording, group=None, optional=None)
    assert format_ingredient_line(wording, ingredient, None) == IngredientPrintLine(expected)


@pytest.mark.parametrize(("wording", "expected"), [
    ("150 g milk, warmed", IngredientPrintLine("150 g milk", "Whole", ", warmed")),
    ("150 g milk (whole)", IngredientPrintLine("150 g milk (whole)")),
    ("150 g whole milk", IngredientPrintLine("150 g whole milk")),
    ("150 g lait", IngredientPrintLine("150 g lait", "Whole")),
    ("", IngredientPrintLine("")),
])
def test_card_includes_linked_food_form_without_repeating_authored_wording(wording, expected):
    food = FoodEntry(id="milk-whole", name="Milk", form="Whole", match="manual")
    ingredient = Ingredient(name=food.name, food_id=food.id, quantity=150, original_text=wording, group=None, optional=None)
    assert format_ingredient_line(wording, ingredient, food) == expected
