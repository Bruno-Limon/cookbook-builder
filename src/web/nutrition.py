"""HTTP endpoints for the workspace food catalog."""
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field

from src.models.nutrition import FoodBasis, FoodEntry, FoodInput, NutrientKey, nutrient_groups, nutrient_sort_key
from src.models.recipe import FoodId, Record
from src.repositories.nutrition import JsonFoodRepository, food_token
from src.repositories.recipes import JsonRecipeRepository
from src.services.food_usage import recipe_food_usage

type FoodToken = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class FoodVersion(Record):
    token: FoodToken


class FoodChange(FoodVersion):
    record: FoodInput


class FoodSelection(Record):
    ids: tuple[FoodId, ...] = Field(min_length=1)


class FoodDeletion(Record):
    tokens: dict[FoodId, FoodToken] = Field(min_length=1)


def _saved(entry: FoodEntry) -> dict:
    record = entry.model_dump(mode="json")
    if not entry.as_purchased:
        record.pop("as_purchased")
    return {"record": record, "token": food_token(entry)}


def _summary(entry: FoodEntry) -> dict:
    nutrients = entry.nutrients
    return {
        "id": entry.id, "name": entry.name, "form": entry.form, "food_group": entry.food_group, "match": entry.match,
        **({"as_purchased": True} if entry.as_purchased else {}),
        **({"grams_per_unit": entry.grams_per_unit} if entry.grams_per_unit else {}),
        "energy_kcal": nutrients.energy_kcal, "protein_g": nutrients.protein_g, "total_fat_g": nutrients.total_fat_g,
        "total_carbohydrate_g": nutrients.total_carbohydrate_g, "dietary_fiber_g": nutrients.dietary_fiber_g,
        "omega_3_total_g": nutrients.fatty_acids.omega_3_total_g, "omega_6_total_g": nutrients.fatty_acids.omega_6_total_g,
    }


def nutrition_routes(foods: JsonFoodRepository, recipes: JsonRecipeRepository) -> APIRouter:
    router = APIRouter(prefix="/api/nutrition")

    @router.get("")
    def list_foods(nutrient: NutrientKey | None = None, direction: Literal["asc", "desc"] = "desc",
                   include_nutrients: bool = False):
        items = []
        for entry in foods.list():
            item = _summary(entry)
            if include_nutrients:
                item["nutrient_amounts"] = entry.nutrients.amounts()
            if nutrient is not None:
                item["nutrient_amount"] = entry.nutrients.amount(nutrient)
            items.append(item)
        if nutrient is not None:
            items.sort(key=lambda item: nutrient_sort_key(item["nutrient_amount"], descending=direction == "desc"))
        return {"items": items}

    @router.get("/fields")
    def food_fields():
        return {"basis": FoodBasis(), "groups": nutrient_groups()}

    @router.post("", status_code=201)
    def add_food(details: FoodInput):
        return _saved(foods.create(details))

    @router.post("/versions")
    def food_versions(selection: FoodSelection):
        return {"items": [_saved(entry) for entry in foods.get_many(selection.ids)]}

    @router.post("/bulk-delete", status_code=204)
    def delete_foods(selection: FoodDeletion) -> None:
        foods.delete_many(selection.tokens)

    @router.get("/{food_id}")
    def open_food(food_id: FoodId):
        return _saved(foods.get(food_id))

    @router.get("/{food_id}/recipes")
    def food_recipes(food_id: FoodId):
        foods.get(food_id)
        return {"items": recipe_food_usage(food_id, recipes)}

    @router.put("/{food_id}")
    def edit_food(food_id: FoodId, change: FoodChange):
        return _saved(foods.update(food_id, change.record, token=change.token))

    @router.delete("/{food_id}", status_code=204)
    def delete_food(food_id: FoodId, version: FoodVersion) -> None:
        foods.delete(food_id, token=version.token)

    return router
