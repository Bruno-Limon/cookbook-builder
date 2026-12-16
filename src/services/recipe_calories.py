"""Calculate recipe energy from the measured portions and their catalog entries."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import fsum, isfinite
from sys import float_info
from typing import Literal

from src.models.nutrition import CalorieAmount, CaloriePortion, FoodBasis, FoodEntry
from src.models.recipe import Ingredient, QuantityRange


type PortionIssue = Literal["quantity", "unit", "density"]
type CalorieIssue = Literal["unlinked", "missing_food", "missing_energy"] | PortionIssue


@dataclass(frozen=True)
class IngredientCalories:
    amount: CalorieAmount | None = None
    issue: CalorieIssue | None = None
    grams: QuantityRange | None = None


@dataclass(frozen=True)
class RecipeCalories:
    total: CalorieAmount | None
    ingredients: tuple[IngredientCalories, ...]


_GRAMS = {"mg": 0.001, "g": 1, "kg": 1000}
_MILLILITERS = {"ml": 1, "l": 1000}
_BASIS_G = FoodBasis().mass_g


def ingredient_grams(
    ingredient: Ingredient | CaloriePortion, food: FoodEntry | None,
) -> tuple[QuantityRange | None, PortionIssue | None]:
    """Return both weight bounds. Unitless amounts are recipe grams."""
    quantity = ingredient.quantity
    lower, upper = ((quantity, quantity) if quantity is None or isinstance(quantity, (int, float))
                    else (quantity.min, quantity.max))
    if lower is None or upper is None or not 0 < lower <= upper <= float_info.max:
        return None, "quantity"

    unit = ingredient.unit.strip().lower() if ingredient.unit else "g"
    grams = _GRAMS.get(unit)
    if grams is None:
        milliliters = _MILLILITERS.get(unit)
        if milliliters is None:
            return None, "unit"
        if food is None or food.grams_per_ml is None:
            return None, "density"
        grams = milliliters * food.grams_per_ml

    minimum, maximum = lower * grams, upper * grams
    if not 0 < minimum <= maximum <= float_info.max:
        return None, "quantity"
    return QuantityRange(min=minimum, max=maximum), None


def _ingredient_calories(
    ingredient: Ingredient | CaloriePortion, foods: Mapping[str, FoodEntry],
) -> IngredientCalories:
    food = foods.get(ingredient.food_id) if ingredient.food_id else None
    grams, issue = ingredient_grams(ingredient, food)
    if food is None:
        return IngredientCalories(issue="missing_food" if ingredient.food_id else "unlinked", grams=grams)
    energy = food.nutrients.energy_kcal
    if energy is None:
        return IngredientCalories(issue="missing_energy", grams=grams)
    if grams is None:
        return IngredientCalories(issue=issue)

    kcal_per_gram = energy / _BASIS_G
    maximum = grams.max * kcal_per_gram
    if not isfinite(maximum):
        return IngredientCalories(issue="quantity", grams=grams)
    return IngredientCalories(amount=CalorieAmount(grams.min * kcal_per_gram, maximum), grams=grams)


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
