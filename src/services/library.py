from src.models.recipe import CookbookError, Recipe
from src.repositories.assets import PORTRAIT, SYMBOL, AssetStore
from src.repositories.recipes import JsonRecipeRepository


class Library:
    def __init__(self, recipes: JsonRecipeRepository, assets: AssetStore):
        self.recipes = recipes
        self.assets = assets

    def asset_issues(self, recipe: Recipe) -> list[str]:
        issues = []
        for ref, profile in ([(im.asset_id, PORTRAIT if im.role == "primary" else None)
                              for im in recipe.images] + [(s, SYMBOL) for s in recipe.source.symbols]):
            try:
                self.assets.resolve(ref, profile)
            except (CookbookError, OSError) as exc:
                issues.append(str(exc))
        return issues

    def save(self, recipe: Recipe, expected_revision: int | None = None) -> Recipe:
        issues = self.asset_issues(recipe)
        if issues and recipe.status in ("reviewed", "published"):
            raise CookbookError("asset review failed: " + ", ".join(issues))
        if recipe.status == "published":
            if expected_revision is None:
                raise CookbookError("review the saved recipe before publication")
            prior = self.recipes.get(recipe.id)
            if prior.status not in ("reviewed", "published"):
                raise CookbookError("review the saved recipe before publication")
            ignore = {"status", "revision", "created_at", "updated_at"}
            if prior.model_dump(exclude=ignore) != recipe.model_dump(exclude=ignore):
                raise CookbookError("save changed content for review before publication")
        if expected_revision is None:
            return self.recipes.create(recipe)
        return self.recipes.update(recipe, expected_revision)
