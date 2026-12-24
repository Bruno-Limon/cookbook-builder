"""Scale and combine shopping quantities, using the catalog to estimate counts from weights."""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from uuid import UUID, uuid4, uuid5

from src.models.diet_planner import IngredientPortion, Portion, portion_id
from src.models.nutrition import COUNT_UNITS, CalorieAmount, FoodEntry
from src.models.recipe import Ingredient, InvalidField, QuantityRange, Recipe
from src.models.shopping_list import PantryStaples, ShoppingAmount, ShoppingItem, ShoppingList, ShoppingSource, ingredient_name_key
from src.services.recipe_calories import ingredient_grams, quantity_bounds, scale_amount, sum_amounts


_STAPLE_NAMES = {
    "salt": {"salt", "table salt", "sea salt", "coarse salt", "fine salt", "kosher salt", "iodized salt"},
    "pepper": {"pepper", "black pepper", "ground pepper", "ground black pepper", "black peppercorns",
               "freshly ground black pepper", "white pepper", "ground white pepper", "white peppercorns", "peppercorns"},
    "olive oil": {"olive oil", "virgin olive oil", "extra virgin olive oil", "extra-virgin olive oil",
                  "olive oil (for frying)", "extra virgin olive oil (for frying)"},
}


@dataclass
class _IngredientGroup:
    name: str | None
    food_id: str | None = None
    food_group: str | None = None
    missing_recipe: bool = False
    amounts: dict[str, list[CalorieAmount]] = field(default_factory=dict)
    unmeasured: list[str] = field(default_factory=list)
    counted: set[str] = field(default_factory=set)
    estimated: set[str] = field(default_factory=set)


def _scaled_ingredient(
    ingredient: Ingredient, food: FoodEntry | None, servings: float,
) -> tuple[str, CalorieAmount, bool] | None:
    unit = (ingredient.unit or "").strip().casefold()
    counted = unit in COUNT_UNITS or (food is not None and unit in food.grams_per_unit)
    quantity = quantity_bounds(ingredient.quantity)
    if counted and quantity is not None:
        amount = scale_amount(quantity, servings)
        return (unit, amount, True) if amount is not None and amount.min > 0 else None

    grams, _ = ingredient_grams(ingredient, food)
    if grams is not None:
        amount = scale_amount(grams, servings)
        if amount is not None and amount.min > 0:
            return "g", amount, False
        return None
    # Keep measured legacy quantities in their recorded unit when grams cannot be resolved.
    if not unit or quantity is None:
        return None
    amount = scale_amount(quantity, servings)
    return (unit, amount, counted) if amount is not None and amount.min > 0 else None


def _shopping_amounts(group: _IngredientGroup, food: FoodEntry | None) -> tuple[ShoppingAmount, ...]:
    totals: dict[str, CalorieAmount] = {}
    for unit, values in group.amounts.items():
        total = sum_amounts(values)
        if total is None:
            group.unmeasured.append("")
        else:
            totals[unit] = total

    # Combine weight-based contributions with a count when the purchase unit is unambiguous.
    # Keep explicit counts even when their measured weight differs from the catalog estimate.
    if "g" in totals and food is not None:
        candidates = group.counted or food.grams_per_unit.keys()
        if len(candidates) == 1:
            unit = next(iter(candidates))
            weight = food.grams_per_unit.get(unit)
            if weight is not None:
                grams = totals["g"]
                converted = scale_amount(grams, 1 / weight)
                if converted is not None and converted.min > 0:
                    total = sum_amounts([totals[unit], converted]) if unit in totals else converted
                    if total is not None:
                        totals[unit] = total
                        totals.pop("g")
                        group.counted.add(unit)
                        group.estimated.add(unit)

    return tuple(ShoppingAmount(unit=unit, quantity=QuantityRange(min=total.min, max=total.max),
                                counted=unit in group.counted, estimated=unit in group.estimated)
                 for unit, total in sorted(totals.items(), key=lambda entry: (entry[0] != "g", entry[0])))


def _ingredient_key(recipe_id: UUID, index: int, ingredient: Ingredient) -> str:
    if ingredient.food_id:
        return f"food:{ingredient.food_id}"
    if ingredient.name and ingredient.name.strip():
        return f"name:{ingredient_name_key(ingredient.name)}"
    return f"line:{recipe_id}:{index}"


def build_shopping_list(
    name: str, portions: Sequence[Portion], recipes: Mapping[UUID, Recipe], foods: Mapping[str, FoodEntry],
    *, start: date | None = None, end: date | None = None, previous: ShoppingList | None = None,
    pantry: PantryStaples = PantryStaples(), append: bool = False,
) -> ShoppingList:
    if not portions:
        raise InvalidField("Add at least one recipe or ingredient to the shopping list.", ("portions",))
    list_id = previous.id if previous else uuid4()
    old_items = {item.id: item for item in previous.items} if previous else {}
    old_sources = {portion_id(source.portion): source for source in previous.sources} if previous else {}
    groups: dict[UUID, _IngredientGroup] = {}
    updated: set[UUID] = set()
    sources = []
    if append and previous:
        sources.extend(previous.sources)
        for item in previous.items:
            group = _IngredientGroup(item.name, item.food_id, item.food_group, item.missing_recipe,
                                     unmeasured=list(item.unmeasured))
            for amount in item.amounts:
                group.amounts.setdefault(amount.unit, []).append(CalorieAmount(amount.quantity.min, amount.quantity.max))
                if amount.counted:
                    group.counted.add(amount.unit)
                if amount.estimated:
                    group.estimated.add(amount.unit)
            groups[item.id] = group

    staple_ids = {item.food_id for item in pantry.items if item.food_id}
    staple_names: set[str] = set()
    unlinked_names: set[str] = set()
    for item in pantry.items:
        key = ingredient_name_key(item.name)
        if item.food_id:
            unlinked_names.add(key)
            if food := foods.get(item.food_id):
                unlinked_names.add(ingredient_name_key(food.display_name))
        else:
            staple_names.update(_STAPLE_NAMES.get(key, {key}))
    unlinked_names.update(staple_names)

    def is_staple(food_id: str | None, food: FoodEntry | None, name: str | None) -> bool:
        if food_id in staple_ids:
            return True
        if food is None:
            return bool(name and ingredient_name_key(name) in unlinked_names)
        keys = {ingredient_name_key(food.name), ingredient_name_key(food.display_name)}
        # A catalog vegetable called Pepper is distinct from the seasoning.
        if food.food_group and ingredient_name_key(food.food_group) == "vegetables":
            keys.discard("pepper")
        return bool(keys & staple_names)

    for portion in portions:
        prior_source = old_sources.get(portion_id(portion))
        if isinstance(portion, IngredientPortion):
            food = foods.get(portion.food_id)
            display_name = food.display_name if food else prior_source.name if prior_source else None
            food_group = food.food_group if food else prior_source.food_group if prior_source else None
            sources.append(ShoppingSource(portion=portion, name=display_name, food_group=food_group))
            if is_staple(portion.food_id, food, display_name):
                continue
            item_id = uuid5(list_id, f"food:{portion.food_id}")
            updated.add(item_id)
            group = groups.setdefault(item_id,
                                      _IngredientGroup(display_name, portion.food_id, food_group))
            if portion.measurement is not None:
                unit, quantity = portion.measurement.unit, portion.measurement.quantity
                group.counted.add(unit)
            else:
                unit, quantity = "g", portion.grams
            group.amounts.setdefault(unit, []).append(CalorieAmount(quantity, quantity))
            continue

        recipe = recipes.get(portion.recipe_id)
        display_name = recipe.name if recipe else prior_source.name if prior_source else None
        sources.append(ShoppingSource(portion=portion, name=display_name))
        if recipe is None:
            groups.setdefault(uuid5(list_id, f"missing-recipe:{portion.recipe_id}"),
                              _IngredientGroup(display_name, missing_recipe=True))
            continue
        servings = portion.servings / (recipe.servings or 1)
        for index, ingredient in enumerate(recipe.ingredients):
            food = foods.get(ingredient.food_id) if ingredient.food_id else None
            display_name = food.display_name if food else ingredient.name or ingredient.original_text or None
            if is_staple(ingredient.food_id, food, display_name):
                continue
            item_id = uuid5(list_id, _ingredient_key(recipe.id, index, ingredient))
            updated.add(item_id)
            group = groups.setdefault(
                item_id,
                _IngredientGroup(display_name, ingredient.food_id, food.food_group if food else None),
            )
            if not group.name:
                group.name = display_name
            scaled = _scaled_ingredient(ingredient, food, servings)
            if scaled is None:
                group.unmeasured.append(ingredient.original_text or ingredient.name or "")
            else:
                unit, amount, counted = scaled
                group.amounts.setdefault(unit, []).append(amount)
                if counted:
                    group.counted.add(unit)

    items = []
    for item_id, group in groups.items():
        old = old_items.get(item_id)
        if append and old is not None and item_id not in updated:
            items.append(old)
            continue
        food = foods.get(group.food_id) if group.food_id else None
        amounts = _shopping_amounts(group, food)
        item = ShoppingItem(
            id=item_id, name=group.name or (old.name if old else None), food_id=group.food_id,
            food_group=group.food_group, missing_recipe=group.missing_recipe,
            amounts=amounts, unmeasured=tuple(group.unmeasured),
        )
        if old and old.checked and (old.amounts, old.unmeasured, old.missing_recipe) == (
            item.amounts, item.unmeasured, item.missing_recipe
        ):
            item = item.model_copy(update={"checked": True})
        items.append(item)

    return ShoppingList(
        id=list_id, name=name.strip(), created_at=previous.created_at if previous else datetime.now(timezone.utc),
        start=start, end=end, sources=tuple(sources),
        items=tuple(sorted(items, key=lambda item: (item.food_group is None, (item.food_group or "").casefold(),
                                                   (item.name or "").casefold(), item.id))),
    )
