from src.models.recipe import CookbookError, Recipe
from src.repositories.assets import PORTRAIT, AssetStore
from src.repositories.recipes import JsonRecipeRepository


class Library:
    def __init__(self, recipes: JsonRecipeRepository, assets: AssetStore):
        self.recipes = recipes
        self.assets = assets

    def asset_issues(self, recipe: Recipe) -> list[str]:
        issues = []
        for image in recipe.images:
            try:
                self.assets.resolve(image.asset_id, PORTRAIT if image.role == "primary" else None)
            except (CookbookError, OSError) as exc:
                issues.append(str(exc))
        return issues

    def save(self, recipe: Recipe, *, update: bool = False) -> Recipe:
        issues = self.asset_issues(recipe)
        if issues and recipe.status in ("reviewed", "published"):
            raise CookbookError("asset review failed: " + ", ".join(issues))
        if update:
            return self.recipes.update(recipe)
        return self.recipes.create(recipe)
