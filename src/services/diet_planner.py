"""Total planned recipes and ingredients using the current food catalog and recipe records."""
from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import fsum, isfinite
from uuid import UUID, uuid4

from src.models.diet_planner import DietPeriod, DietPlan, PlannedIngredient, PlannedMeal, Portion, RecipePortion
from src.models.nutrition import CalorieAmount, CaloriePortion, FoodBasis, FoodEntry, NUTRIENT_KEYS
from src.models.recipe import Ingredient, InvalidField, NotFound, QuantityRange, Recipe
from src.services.diet_references import DailyReference, DailyUpperLimit, adult_upper_limits, profile_references
from src.services.recipe_calories import ingredient_grams


@dataclass(frozen=True)
class NutrientTotal:
    amount: CalorieAmount | None
    missing_entries: int


@dataclass(frozen=True)
class IngredientContribution:
    name: str
    amount: CalorieAmount | None
    grams: CalorieAmount | None


@dataclass(frozen=True)
class RecipeContribution:
    meal_id: UUID
    name: str | None
    servings: float
    amount: CalorieAmount | None
    ingredients: tuple[IngredientContribution, ...] = ()
    manual_energy: bool = False


@dataclass(frozen=True)
class FoodContribution:
    meal_id: UUID
    name: str | None
    grams: float
    amount: CalorieAmount | None


@dataclass(frozen=True)
class NutrientBreakdown:
    total: NutrientTotal
    # Keep the established API field name for the ordered list of contributions.
    recipes: tuple[RecipeContribution | FoodContribution, ...]


@dataclass(frozen=True)
class ReportEntry:
    meal: PlannedMeal | PlannedIngredient
    name: str | None
    incomplete: bool


@dataclass(frozen=True)
class DietReport:
    start: date
    end: date
    days: int
    planned_days: int
    entries: tuple[ReportEntry, ...]
    totals: dict[str, NutrientTotal]
    daily_references: dict[str, DailyReference]
    daily_upper_limits: dict[str, DailyUpperLimit]


@dataclass(frozen=True)
class DietNutritionPreview:
    current: dict[str, NutrientTotal]
    added: dict[str, NutrientTotal]
    projected: dict[str, NutrientTotal]


@dataclass(frozen=True)
class RecipeNutrition:
    nutrients: dict[str, NutrientTotal]
    incomplete: bool
    ingredients: tuple[IngredientContribution, ...]


_GRAM_BASIS = FoodBasis().mass_g
_KEYS = tuple(sorted(NUTRIENT_KEYS))


def _period_dates(day: date, period: DietPeriod) -> tuple[date, date]:
    if period == "weekly":
        monday = day.toordinal() - day.weekday()
        return date.fromordinal(monday), date.fromordinal(min(monday + 6, date.max.toordinal()))
    if period == "monthly":
        return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])
    return day, day


def _scale(amount: CalorieAmount | None, multiplier: float) -> CalorieAmount | None:
    if amount is None:
        return None
    upper = amount.max * multiplier
    if not isfinite(upper):
        return None
    return CalorieAmount(amount.min * multiplier, upper)


def _sum_amounts(amounts: list[CalorieAmount]) -> CalorieAmount | None:
    if amounts:
        try:
            return CalorieAmount(fsum(amount.min for amount in amounts), fsum(amount.max for amount in amounts))
        except OverflowError:
            return None
    return None


def _food_amounts(food: FoodEntry, grams: CalorieAmount | QuantityRange, nutrient: str | None) -> dict[str, CalorieAmount]:
    portion = CalorieAmount(grams.min / _GRAM_BASIS, grams.max / _GRAM_BASIS)
    values = food.nutrients.amounts()
    if nutrient is not None:
        values = {nutrient: values[nutrient]}
    return {key: amount for key, value in values.items()
            if value is not None and (amount := _scale(portion, value)) is not None}


def _planned_food(
    meal: PlannedIngredient, foods: Mapping[str, FoodEntry], nutrient: str | None = None,
) -> tuple[str | None, dict[str, CalorieAmount]]:
    food = foods.get(meal.food_id)
    if food is None:
        return None, {}
    return food.display_name, _food_amounts(food, CalorieAmount(meal.grams, meal.grams), nutrient)


def recipe_nutrition(
    ingredients: Sequence[Ingredient | CaloriePortion], foods: Mapping[str, FoodEntry], *,
    calories: int | float | None = None, nutrient: str | None = None,
) -> RecipeNutrition:
    """Sum nutrients for the ingredient quantities in a saved or draft recipe."""
    amounts: dict[str, list[CalorieAmount]] = {key: [] for key in (_KEYS if nutrient is None else (nutrient,))}
    contributions = []
    incomplete = not ingredients
    for ingredient in ingredients:
        food = foods.get(ingredient.food_id) if ingredient.food_id else None
        grams, _ = ingredient_grams(ingredient, food)
        if food is None or grams is None:
            incomplete = True
            values = {}
        else:
            values = _food_amounts(food, grams, nutrient)
        for key, amount in values.items():
            amounts[key].append(amount)
        if nutrient is not None and isinstance(ingredient, Ingredient):
            weight = CalorieAmount(grams.min, grams.max) if grams is not None else None
            contributions.append(IngredientContribution(
                ingredient.name or ingredient.original_text, values.get(nutrient), weight,
            ))

    totals = {}
    for key, values in amounts.items():
        amount = _sum_amounts(values)
        missing = amount is None or len(values) < len(ingredients)
        totals[key] = NutrientTotal(amount, int(missing))
    if calories is not None and "energy_kcal" in totals:
        totals["energy_kcal"] = NutrientTotal(CalorieAmount(calories, calories), 0)
    return RecipeNutrition(totals, incomplete, tuple(contributions))


def _period_total(amounts: list[CalorieAmount], entries: int, complete_entries: int) -> NutrientTotal:
    amount = _sum_amounts(amounts) if entries else CalorieAmount(0, 0)
    return NutrientTotal(amount, entries - complete_entries if amount is not None else entries)


def report_nutrition(
    plan: DietPlan,
    day: date,
    period: DietPeriod,
    load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
    foods: Mapping[str, FoodEntry],
) -> DietReport:
    start, end = _period_dates(day, period)
    meals = sorted((meal for meal in plan.entries if start <= meal.date <= end), key=lambda meal: meal.date)
    recipes = load_recipes({meal.recipe_id for meal in meals if isinstance(meal, PlannedMeal)})
    recipe_totals = {
        recipe_id: recipe_nutrition(recipe.ingredients, foods, calories=recipe.calories)
        for recipe_id, recipe in recipes.items()
    }
    entries = []
    amounts: dict[str, list[CalorieAmount]] = {key: [] for key in _KEYS}
    complete_entries = dict.fromkeys(_KEYS, 0)
    for meal in meals:
        if isinstance(meal, PlannedIngredient):
            name, values = _planned_food(meal, foods)
            entries.append(ReportEntry(meal, name, name is None))
            for key, amount in values.items():
                amounts[key].append(amount)
                complete_entries[key] += 1
            continue
        recipe = recipes.get(meal.recipe_id)
        if recipe is None:
            entries.append(ReportEntry(meal, None, True))
            continue
        nutrition = recipe_totals[meal.recipe_id]
        entries.append(ReportEntry(meal, recipe.name, nutrition.incomplete))
        portions = meal.servings / (recipe.servings or 1)
        for key, total in nutrition.nutrients.items():
            if (scaled := _scale(total.amount, portions)) is not None:
                amounts[key].append(scaled)
                complete_entries[key] += int(total.missing_entries == 0)

    totals = {key: _period_total(values, len(meals), complete_entries[key]) for key, values in amounts.items()}
    return DietReport(
        start, end, (end - start).days + 1, len({meal.date for meal in meals}), tuple(entries), totals,
        profile_references(plan.profile), adult_upper_limits(plan.profile),
    )


def preview_nutrition(
    plan: DietPlan,
    day: date,
    period: DietPeriod,
    portions: Sequence[Portion],
    load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
    foods: Mapping[str, FoodEntry],
) -> DietNutritionPreview:
    """Calculate an unsaved addition and its effect using one recipe and food snapshot."""
    added = tuple(
        PlannedMeal(id=uuid4(), date=day, recipe_id=portion.recipe_id, servings=portion.servings)
        if isinstance(portion, RecipePortion)
        else PlannedIngredient(id=uuid4(), date=day, food_id=portion.food_id, grams=portion.grams)
        for portion in portions
    )
    entries = plan.entries + added
    start, end = _period_dates(day, period)
    recipes = load_recipes({meal.recipe_id for meal in entries
                            if isinstance(meal, PlannedMeal) and start <= meal.date <= end})
    for meal in added:
        if isinstance(meal, PlannedMeal) and meal.recipe_id not in recipes:
            raise NotFound(f"recipe {meal.recipe_id} not found")
        if isinstance(meal, PlannedIngredient) and meal.food_id not in foods:
            raise NotFound(f"food {meal.food_id} not found")

    def selected(ids: set[UUID]) -> Mapping[UUID, Recipe]:
        return {key: recipe for key, recipe in recipes.items() if key in ids}

    current = report_nutrition(plan, day, period, selected, foods)
    addition = report_nutrition(DietPlan(entries=added), day, period, selected, foods)
    projected = report_nutrition(plan.model_copy(update={"entries": entries}), day, period, selected, foods)
    return DietNutritionPreview(current.totals, addition.totals, projected.totals)


def nutrient_breakdown(
    plan: DietPlan,
    day: date,
    nutrient: str,
    load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
    foods: Mapping[str, FoodEntry],
) -> NutrientBreakdown:
    if nutrient not in NUTRIENT_KEYS:
        raise InvalidField("Choose a nutrient from the catalog.", ("nutrient",))
    meals = [meal for meal in plan.entries if meal.date == day]
    recipes = load_recipes({meal.recipe_id for meal in meals if isinstance(meal, PlannedMeal)})
    recipe_totals = {
        key: recipe_nutrition(recipe.ingredients, foods, calories=recipe.calories, nutrient=nutrient)
        for key, recipe in recipes.items()
    }
    contributions = []
    amounts = []
    complete_entries = 0
    for meal in meals:
        if isinstance(meal, PlannedIngredient):
            name, values = _planned_food(meal, foods, nutrient)
            amount = values.get(nutrient)
            if amount is not None:
                amounts.append(amount)
                complete_entries += 1
            contributions.append(FoodContribution(meal.id, name, meal.grams, amount))
            continue
        recipe = recipes.get(meal.recipe_id)
        if recipe is None:
            contributions.append(RecipeContribution(meal.id, None, meal.servings, None))
            continue
        nutrition = recipe_totals[meal.recipe_id]
        portions = meal.servings / (recipe.servings or 1)
        total = nutrition.nutrients[nutrient]
        amount = _scale(total.amount, portions)
        if amount is not None:
            amounts.append(amount)
            complete_entries += int(total.missing_entries == 0)
        contributions.append(RecipeContribution(
            meal.id, recipe.name, meal.servings, amount,
            tuple(IngredientContribution(row.name, _scale(row.amount, portions), _scale(row.grams, portions))
                  for row in nutrition.ingredients),
            manual_energy=nutrient == "energy_kcal" and recipe.calories is not None,
        ))
    return NutrientBreakdown(_period_total(amounts, len(meals), complete_entries), tuple(contributions))
