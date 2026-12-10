from collections.abc import Iterable
from pathlib import Path

from src.repositories.assets import PORTRAIT, Asset, flag_key
from src.repositories.recipes import JsonRecipeRepository


def flag_regions(assets: Iterable[Asset]) -> dict[str, list[str]]:
    regions: dict[str, dict[str, str]] = {}
    for asset in assets:
        if place := asset.flag_place:
            country, region = place
            if region:
                regions.setdefault(country, {}).setdefault(flag_key(region), region)
    return {country: sorted(names.values(), key=str.casefold) for country, names in regions.items()}


def recipe_asset_usage(asset: Asset, recipes: JsonRecipeRepository) -> list[dict]:
    """Find explicit links and the existing origin/dietary associations."""
    ids = {asset.id}
    if portrait := asset.variants.get(PORTRAIT):
        ids.add(Path(portrait.path).stem)
    flag = flag_key(Path(asset.path).stem) if asset.kind == "flag" else None
    dietary = asset.dietary_field
    uses = []
    for recipe in recipes.list():
        references = []
        if any(image.asset_id in ids for image in recipe.images):
            references.append("photo")
        if dietary and getattr(recipe.dietary, dietary) is True:
            references.append("dietary icon")
        elif asset.id in recipe.icons:
            references.append("attached icon")
        if flag and any(origin.country and flag in (
            flag_key(origin.country), flag_key(origin.country + (origin.region or "")),
        ) for origin in recipe.origins):
            references.append("origin flag")
        if references:
            uses.append({"id": str(recipe.id), "name": recipe.name, "references": references})
    return uses
