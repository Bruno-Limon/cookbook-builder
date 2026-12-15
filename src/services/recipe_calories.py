"""Calculate recipe energy from the measured portions and their catalog entries."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import fsum, isfinite
from sys import float_info
from typing import Literal

from src.models.nutrition import CalorieAmount, CaloriePortion, FoodBasis, FoodEntry
from src.models.recipe import Ingredient


type CalorieIssue = Literal["unlinked", "missing_food", "missing_energy", "quantity", "unit", "density"]


@dataclass(frozen=True)
class IngredientCalories:
    amount: CalorieAmount | None = None
    issue: CalorieIssue | None = None


@dataclass(frozen=True)
class RecipeCalories:
    total: CalorieAmount | None
    ingredients: tuple[IngredientCalories, ...]


_GRAMS = {"mg": 0.001, "g": 1, "kg": 1000}
_MILLILITERS = {"ml": 1, "l": 1000}
_BASIS_G = FoodBasis().mass_g


def _ingredient_calories(
    ingredient: Ingredient | CaloriePortion, foods: Mapping[str, FoodEntry],
) -> IngredientCalories:
    if ingredient.food_id is None:
        return IngredientCalories(issue="unlinked")
    food = foods.get(ingredient.food_id)
    if food is None:
        return IngredientCalories(issue="missing_food")
    energy = food.nutrients.energy_kcal
    if energy is None:
        return IngredientCalories(issue="missing_energy")

    quantity = ingredient.quantity
    lower, upper = ((quantity, quantity) if quantity is None or isinstance(quantity, (int, float))
                    else (quantity.min, quantity.max))
    if lower is None or upper is None or not 0 < lower <= upper <= float_info.max:
        return IngredientCalories(issue="quantity")

    unit = ingredient.unit or ""
    grams = _GRAMS.get(unit)
    if grams is None:
        milliliters = _MILLILITERS.get(unit)
        if milliliters is None:
            return IngredientCalories(issue="unit")
        if food.grams_per_ml is None:
            return IngredientCalories(issue="density")
        grams = milliliters * food.grams_per_ml

    kcal_per_gram = energy / _BASIS_G
    maximum = (upper * grams) * kcal_per_gram
    if not isfinite(maximum):
        return IngredientCalories(issue="quantity")
    return IngredientCalories(amount=CalorieAmount((lower * grams) * kcal_per_gram, maximum))


def calculate_calories(
    ingredients: Iterable[Ingredient | CaloriePortion], foods: Mapping[str, FoodEntry],
) -> RecipeCalories:
    rows = tuple(_ingredient_calories(ingredient, foods) for ingredient in ingredients)
    amounts = [row.amount for row in rows if row.amount is not None]
    if not rows or len(amounts) != len(rows):
        return RecipeCalories(None, rows)
    try:
        total = CalorieAmount(fsum(amount.min for amount in amounts), fsum(amount.max for amount in amounts))
    except OverflowError:
        total = None
    return RecipeCalories(total, rows)
