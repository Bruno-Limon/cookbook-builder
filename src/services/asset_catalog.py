from pathlib import Path

from src.repositories.assets import DIETARY_ICON_PATHS, PORTRAIT, Asset, flag_key
from src.repositories.recipes import JsonRecipeRepository


def recipe_asset_usage(asset: Asset, recipes: JsonRecipeRepository) -> list[dict]:
    """Find explicit links and the existing origin/dietary associations."""
    ids = {asset.id}
    if portrait := asset.variants.get(PORTRAIT):
        ids.add(Path(portrait.path).stem)
    flag = flag_key(Path(asset.path).stem) if asset.kind == "flag" else None
    dietary = next((field for field, path in DIETARY_ICON_PATHS.items() if path == asset.path), None)
    uses = []
    for recipe in recipes.list():
        roles = [image.role for image in recipe.images if image.asset_id in ids]
        if asset.id in recipe.icons:
            roles.append("attached icon")
        if asset.id in recipe.source.symbols:
            roles.append("source icon")
        if dietary and getattr(recipe.dietary, dietary) is True:
            roles.append("dietary icon")
        if flag and any(origin.country and flag in (
            flag_key(origin.country), flag_key(origin.country + (origin.region or "")),
        ) for origin in recipe.origins):
            roles.append("origin flag")
        if roles:
            uses.append({"id": str(recipe.id), "name": recipe.name, "roles": roles})
    return uses
