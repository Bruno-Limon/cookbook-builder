from pathlib import Path

from src.models.recipe import CookbookError, Recipe
from src.repositories.assets import PORTRAIT, AssetStore
from src.repositories.recipes import JsonRecipeRepository


class Library:
    def __init__(self, recipes: JsonRecipeRepository, assets: AssetStore):
        self.recipes = recipes
        self.assets = assets

    def asset_issues(self, recipe: Recipe) -> list[str]:
        if not (recipe.images or recipe.icons):
            return []
        inventory = (self.assets.inventory(flag_filter=lambda _: False) if recipe.icons
                     else self.assets.registered_inventory())
        issues = []
        for image in recipe.images:
            try:
                self.assets.resolve(image.asset_id, PORTRAIT, inventory=inventory)
            except (CookbookError, OSError) as exc:
                issues.append(str(exc))
        for asset_id in recipe.icons:
            try:
                self.assets.resolve_icon(asset_id, inventory=inventory)
            except (CookbookError, OSError) as exc:
                issues.append(str(exc))
        return issues

    def save(
        self, recipe: Recipe, *, update: bool = False, expected_token: str | None = None, folder: Path | None = None,
    ) -> Recipe:
        issues = self.asset_issues(recipe)
        if issues and recipe.status in ("reviewed", "published"):
            raise CookbookError("asset review failed: " + ", ".join(issues))
        if update:
            return self.recipes.update(recipe, expected_token=expected_token)
        return self.recipes.create(recipe, folder=folder)
