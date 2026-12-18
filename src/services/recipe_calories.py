"""Calculate nutrient amounts and calorie previews from measured catalog portions."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import fsum, isfinite
from sys import float_info
from typing import Literal

from src.models.nutrition import CalorieAmount, CaloriePortion, FoodBasis, FoodEntry, NUTRIENT_KEYS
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


@dataclass(frozen=True)
class NutrientTotal:
    amount: CalorieAmount | None
    missing_entries: int


@dataclass(frozen=True)
class IngredientNutrition:
    grams: QuantityRange | None
    amounts: dict[str, CalorieAmount]
    calorie_issue: CalorieIssue | None
    incomplete: bool


@dataclass(frozen=True)
class RecipeNutrition:
    nutrients: dict[str, NutrientTotal]
    incomplete: bool
    ingredients: tuple[IngredientNutrition, ...]

    def calorie_preview(self) -> RecipeCalories:
        return _calories_from_rows(self.ingredients)


_GRAMS = {"mg": 0.001, "g": 1, "kg": 1000}
_MILLILITERS = {"ml": 1, "l": 1000}
_BASIS_G = FoodBasis().mass_g
_KEYS = tuple(sorted(NUTRIENT_KEYS))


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


def scale_amount(amount: CalorieAmount | QuantityRange | None, multiplier: float) -> CalorieAmount | None:
    if amount is None:
        return None
    upper = amount.max * multiplier
    if not isfinite(upper):
        return None
    return CalorieAmount(amount.min * multiplier, upper)


def sum_amounts(amounts: Sequence[CalorieAmount]) -> CalorieAmount | None:
    if amounts:
        try:
            return CalorieAmount(fsum(amount.min for amount in amounts), fsum(amount.max for amount in amounts))
        except OverflowError:
            return None
    return None


def food_amounts(food: FoodEntry, grams: CalorieAmount | QuantityRange, nutrient: str | None = None) -> dict[str, CalorieAmount]:
    portion = CalorieAmount(grams.min / _BASIS_G, grams.max / _BASIS_G)
    values = food.nutrients.amounts() if nutrient is None else {nutrient: food.nutrients.amount(nutrient)}
    return {key: amount for key, value in values.items()
            if value is not None and (amount := scale_amount(portion, value)) is not None}


def _ingredient_nutrition(
    ingredient: Ingredient | CaloriePortion, foods: Mapping[str, FoodEntry], nutrient: str | None,
) -> IngredientNutrition:
    food = foods.get(ingredient.food_id) if ingredient.food_id else None
    grams, issue = ingredient_grams(ingredient, food)
    amounts = food_amounts(food, grams, nutrient) if food is not None and grams is not None else {}
    calorie_issue: CalorieIssue | None = issue
    if food is None:
        calorie_issue = "missing_food" if ingredient.food_id else "unlinked"
    elif food.nutrients.energy_kcal is None:
        calorie_issue = "missing_energy"
    elif grams is not None and nutrient in (None, "energy_kcal") and "energy_kcal" not in amounts:
        calorie_issue = "quantity"
    return IngredientNutrition(grams, amounts, calorie_issue, food is None or grams is None)


def _calories_from_rows(ingredients: Iterable[IngredientNutrition]) -> RecipeCalories:
    rows = tuple(IngredientCalories(row.amounts.get("energy_kcal"), row.calorie_issue, row.grams) for row in ingredients)
    amounts = [row.amount for row in rows if row.amount is not None]
    return RecipeCalories(sum_amounts(amounts) if len(amounts) == len(rows) else None, rows)


def calculate_calories(
    ingredients: Iterable[Ingredient | CaloriePortion], foods: Mapping[str, FoodEntry],
) -> RecipeCalories:
    return _calories_from_rows(_ingredient_nutrition(ingredient, foods, "energy_kcal") for ingredient in ingredients)


def recipe_nutrition(
    ingredients: Iterable[Ingredient | CaloriePortion], foods: Mapping[str, FoodEntry], *,
    calories: int | float | None = None, nutrient: str | None = None,
) -> RecipeNutrition:
    """Sum nutrients for the ingredient quantities in a saved or draft recipe."""
    rows = tuple(_ingredient_nutrition(ingredient, foods, nutrient) for ingredient in ingredients)
    amounts: dict[str, list[CalorieAmount]] = {key: [] for key in (_KEYS if nutrient is None else (nutrient,))}
    for row in rows:
        for key, amount in row.amounts.items():
            amounts[key].append(amount)
    totals = {}
    for key, values in amounts.items():
        amount = sum_amounts(values)
        totals[key] = NutrientTotal(amount, int(amount is None or len(values) < len(rows)))
    if calories is not None and "energy_kcal" in totals:
        totals["energy_kcal"] = NutrientTotal(CalorieAmount(calories, calories), 0)
    return RecipeNutrition(totals, not rows or any(row.incomplete for row in rows), rows)
