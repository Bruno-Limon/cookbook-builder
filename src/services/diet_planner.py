"""Total planned recipes and ingredients using the current food catalog and recipe records."""
from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from src.models.diet_planner import DietPeriod, DietPlan, IngredientPortion, PlannedIngredient, PlannedMeal, Portion, RecipePortion
from src.models.nutrition import CalorieAmount, FoodEntry, NUTRIENT_KEYS
from src.models.recipe import InvalidField, NotFound, Recipe
from src.services.diet_references import DailyReference, DailyUpperLimit, adult_upper_limits, profile_references
from src.services.recipe_calories import NutrientTotal, RecipeNutrition, food_amounts, recipe_nutrition, scale_amount, sum_amounts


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
    food_name: str | None = None
    food_group: str | None = None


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
    contributions: dict[UUID, dict[str, NutrientTotal]]
    daily_totals: dict[date, dict[str, NutrientTotal]]


@dataclass(frozen=True)
class DietNutritionPreview:
    current: dict[str, NutrientTotal]
    added: dict[str, NutrientTotal]
    projected: dict[str, NutrientTotal]
    contributions: tuple[dict[str, NutrientTotal], ...]


@dataclass(frozen=True)
class _MealNutrition:
    entry: ReportEntry
    nutrients: dict[str, NutrientTotal]
    ingredients: tuple[IngredientContribution, ...] = ()
    manual_energy: bool = False


_KEYS = tuple(sorted(NUTRIENT_KEYS))


def period_dates(day: date, period: DietPeriod, week_start: date | None = None) -> tuple[date, date]:
    if week_start is not None:
        if period != "weekly":
            raise InvalidField("A week start requires the weekly period.", ("week_start",))
        end = week_start.toordinal() + 6
        if end > date.max.toordinal() or not week_start.toordinal() <= day.toordinal() <= end:
            raise InvalidField("Choose a seven-day interval containing the report date.", ("week_start",))
        return week_start, date.fromordinal(end)
    if period == "weekly":
        monday = day.toordinal() - day.weekday()
        return date.fromordinal(monday), date.fromordinal(min(monday + 6, date.max.toordinal()))
    if period == "monthly":
        return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])
    return day, day


def _period_meals(plan: DietPlan, start: date, end: date) -> tuple[PlannedMeal | PlannedIngredient, ...]:
    return tuple(sorted((meal for meal in plan.entries if start <= meal.date <= end), key=lambda meal: meal.date))


def planned_portions(plan: DietPlan, start: date, end: date) -> tuple[Portion, ...]:
    return tuple(
        RecipePortion(recipe_id=meal.recipe_id, servings=meal.servings) if isinstance(meal, PlannedMeal)
        else IngredientPortion(food_id=meal.food_id, grams=meal.grams, measurement=meal.measurement)
        for meal in _period_meals(plan, start, end)
    )


def _recipes_for(
    meals: Sequence[PlannedMeal | PlannedIngredient], load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
) -> Mapping[UUID, Recipe]:
    return load_recipes({meal.recipe_id for meal in meals if isinstance(meal, PlannedMeal)})


def _evaluate_meals(
    meals: Sequence[PlannedMeal | PlannedIngredient], recipes: Mapping[UUID, Recipe], foods: Mapping[str, FoodEntry],
    nutrient: str | None = None,
) -> tuple[_MealNutrition, ...]:
    recipe_totals: dict[UUID, RecipeNutrition] = {
        key: recipe_nutrition(recipe.ingredients, foods, calories=recipe.calories, nutrient=nutrient)
        for key, recipe in recipes.items()
    }
    evaluated = []
    for meal in meals:
        if isinstance(meal, PlannedIngredient):
            food = foods.get(meal.food_id)
            values = food_amounts(food, CalorieAmount(meal.grams, meal.grams), nutrient) if food is not None else {}
            entry = ReportEntry(meal, food.display_name if food is not None else None, food is None,
                                food.name if food is not None else None, food.food_group if food is not None else None)
            evaluated.append(_MealNutrition(entry, {key: NutrientTotal(amount, 0) for key, amount in values.items()}))
            continue
        recipe = recipes.get(meal.recipe_id)
        if recipe is None:
            evaluated.append(_MealNutrition(ReportEntry(meal, None, True), {}))
            continue
        nutrition = recipe_totals[meal.recipe_id]
        portions = meal.servings / (recipe.servings or 1)
        totals = {key: NutrientTotal(scale_amount(total.amount, portions), total.missing_entries)
                  for key, total in nutrition.nutrients.items()}
        ingredients = ()
        if nutrient is not None:
            ingredients = tuple(IngredientContribution(
                ingredient.name or ingredient.original_text, scale_amount(row.amounts.get(nutrient), portions),
                scale_amount(row.grams, portions),
            ) for ingredient, row in zip(recipe.ingredients, nutrition.ingredients, strict=True))
        evaluated.append(_MealNutrition(ReportEntry(meal, recipe.name, nutrition.incomplete), totals, ingredients,
                                        nutrient == "energy_kcal" and recipe.calories is not None))
    return tuple(evaluated)


def _meal_totals(meals: Sequence[_MealNutrition], nutrient: str | None = None) -> dict[str, NutrientTotal]:
    keys = _KEYS if nutrient is None else (nutrient,)
    amounts: dict[str, list[CalorieAmount]] = {key: [] for key in keys}
    complete_entries = dict.fromkeys(keys, 0)
    for meal in meals:
        for key, total in meal.nutrients.items():
            if total.amount is not None:
                amounts[key].append(total.amount)
                complete_entries[key] += int(total.missing_entries == 0)
    totals = {}
    for key, values in amounts.items():
        amount = sum_amounts(values) if meals else CalorieAmount(0, 0)
        totals[key] = NutrientTotal(amount, len(meals) - complete_entries[key] if amount is not None else len(meals))
    return totals


def report_nutrition(
    plan: DietPlan,
    day: date,
    period: DietPeriod,
    load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
    foods: Mapping[str, FoodEntry],
    *,
    week_start: date | None = None,
) -> DietReport:
    start, end = period_dates(day, period, week_start)
    meals = _period_meals(plan, start, end)
    evaluated = _evaluate_meals(meals, _recipes_for(meals, load_recipes), foods)
    by_day: dict[date, list[_MealNutrition]] = {
        date.fromordinal(ordinal): [] for ordinal in range(start.toordinal(), end.toordinal() + 1)
    }
    for row in evaluated:
        by_day[row.entry.meal.date].append(row)
    return DietReport(
        start, end, (end - start).days + 1, len({meal.date for meal in meals}),
        tuple(meal.entry for meal in evaluated), _meal_totals(evaluated),
        profile_references(plan.profile), adult_upper_limits(plan.profile),
        {row.entry.meal.id: _meal_totals((row,)) for row in evaluated},
        {meal_date: _meal_totals(rows) for meal_date, rows in by_day.items()},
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
        else PlannedIngredient(id=uuid4(), date=day, food_id=portion.food_id, grams=portion.grams,
                               measurement=portion.measurement)
        for portion in portions
    )
    start, end = period_dates(day, period)
    current = _period_meals(plan, start, end)
    meals = current + added
    recipes = _recipes_for(meals, load_recipes)
    for meal in added:
        if isinstance(meal, PlannedMeal) and meal.recipe_id not in recipes:
            raise NotFound(f"recipe {meal.recipe_id} not found")
        if isinstance(meal, PlannedIngredient) and meal.food_id not in foods:
            raise NotFound(f"food {meal.food_id} not found")

    evaluated = _evaluate_meals(meals, recipes, foods)
    proposed = evaluated[len(current):]
    # Sum the original contributions for both totals so the projected value matches a confirmed report.
    projected = sorted(evaluated, key=lambda row: row.entry.meal.date)
    return DietNutritionPreview(
        _meal_totals(evaluated[:len(current)]), _meal_totals(proposed), _meal_totals(projected),
        tuple(_meal_totals((row,)) for row in proposed),
    )


def nutrient_breakdown(
    plan: DietPlan,
    day: date,
    nutrient: str,
    load_recipes: Callable[[set[UUID]], Mapping[UUID, Recipe]],
    foods: Mapping[str, FoodEntry],
) -> NutrientBreakdown:
    if nutrient not in NUTRIENT_KEYS:
        raise InvalidField("Choose a nutrient from the catalog.", ("nutrient",))
    meals = _period_meals(plan, day, day)
    evaluated = _evaluate_meals(meals, _recipes_for(meals, load_recipes), foods, nutrient)
    contributions = []
    for row in evaluated:
        meal = row.entry.meal
        total = row.nutrients.get(nutrient)
        amount = total.amount if total is not None else None
        if isinstance(meal, PlannedIngredient):
            contributions.append(FoodContribution(meal.id, row.entry.name, meal.grams, amount))
        else:
            contributions.append(RecipeContribution(meal.id, row.entry.name, meal.servings, amount, row.ingredients, row.manual_energy))
    return NutrientBreakdown(_meal_totals(evaluated, nutrient)[nutrient], tuple(contributions))
