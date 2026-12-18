"""Resolve recipe ingredient filters against the current food catalog."""

from src.repositories.nutrition import JsonFoodRepository
from src.repositories.recipes import JsonRecipeRepository


def matching_food_ids(foods: JsonFoodRepository, food_group: str | None, food_id: str | None) -> set[str] | None:
    """None means unrestricted; an empty set means no current catalog entries match."""
    if food_group is None and food_id is None:
        return None
    return {
        entry.id for entry in foods.snapshot().entries.values()
        if (food_id is None or entry.id == food_id)
        and (food_group is None or food_group == ("missing" if entry.food_group is None else "value:" + entry.food_group))
    }


def recipe_food_usage(food_id: str, recipes: JsonRecipeRepository) -> list[dict[str, str]]:
    uses = [
        {"id": str(candidate.recipe.id), "name": candidate.recipe.name}
        for candidate in recipes.browse_candidates("", ids=None) if candidate.uses_food(food_id)
    ]
    return sorted(uses, key=lambda recipe: (recipe["name"].casefold(), recipe["id"]))
