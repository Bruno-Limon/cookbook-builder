"""Diet Planner reads and writes for the active workspace."""
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field

from src.models.diet_planner import DietPeriod, DietPlan, IngredientPortion, Portion, RecipePortion, portion_id
from src.models.recipe import Conflict, NotFound, Record
from src.repositories.diet_planner import DietPlannerRepository
from src.repositories.nutrition import JsonFoodRepository
from src.repositories.recipes import JsonRecipeRepository
from src.services.diet_planner import (
    DietNutritionPreview, DietReport, NutrientBreakdown, nutrient_breakdown, preview_nutrition, report_nutrition,
)
from src.services.diet_references import DRI_TABLES, ENERGY_DRI, FOLATE_DRI, NIACIN_DRI, USDA_DRI


class PlanChange(Record):
    record: DietPlan
    token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None
    names: dict[str, str | None] = Field(default_factory=dict, description="Display names are resolved on save.")


class PlanPreview(Record):
    day: date = Field(alias="date")
    period: DietPeriod = "daily"
    portions: tuple[Portion, ...] = Field(min_length=1)
    token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None


def _links(record: DietPlan) -> set[tuple[UUID | None, UUID | str]]:
    return {(entry.id, portion_id(entry)) for entry in record.entries} | {
        (None, portion_id(portion)) for portion in record.hotbar
    }


def diet_planner_routes(
    plans: DietPlannerRepository, recipes: JsonRecipeRepository, foods: JsonFoodRepository,
) -> APIRouter:
    router = APIRouter(prefix="/api/diet-planner")

    def hotbar_names(record: DietPlan) -> dict[str, str | None]:
        catalog = foods.snapshot().entries if any(isinstance(item, IngredientPortion) for item in record.hotbar) else {}
        names = {}
        for item in record.hotbar:
            if isinstance(item, RecipePortion):
                try:
                    name = recipes.get_summary(item.recipe_id).name
                except NotFound:
                    name = None
                names[f"recipe:{item.recipe_id}"] = name
            else:
                food = catalog.get(item.food_id)
                names[f"food:{item.food_id}"] = food.display_name if food else None
        return names

    @router.get("")
    def open_plan():
        record, token = plans.read()
        return {"record": record, "token": token, "names": hotbar_names(record)}

    @router.put("")
    def save_plan(change: PlanChange):
        with recipes.write_lock():
            previous, token = plans.read()
            if token != change.token:
                raise Conflict("The diet plan changed since it was opened. Reload it before saving.")
            record = change.record
            if "hotbar" not in record.model_fields_set:
                record = record.model_copy(update={"hotbar": previous.hotbar})
            new_links = _links(record) - _links(previous)
            new_recipes = {key for _, key in new_links if isinstance(key, UUID)}
            if new_recipes and (missing := new_recipes.difference(recipes.locations(new_recipes))):
                raise NotFound(f"recipe {min(missing)} not found")
            new_foods = {key for _, key in new_links if isinstance(key, str)}
            if new_foods and (missing_foods := new_foods.difference(foods.snapshot().entries)):
                raise NotFound(f"food {min(missing_foods)} not found")
            names = hotbar_names(record)
            token = plans.save(record, change.token)
        return {"record": record, "token": token, "names": names}

    @router.get("/report")
    def plan_report(
        day: Annotated[date, Query(alias="date")], period: DietPeriod = "daily",
        week_start: Annotated[date | None, Query(description="First date of an explicit seven-day weekly report.")] = None,
    ) -> DietReport:
        plan, _ = plans.read()
        return report_nutrition(plan, day, period, recipes.get_many, foods.snapshot().entries, week_start=week_start)

    @router.post("/preview")
    def plan_preview(change: PlanPreview) -> DietNutritionPreview:
        plan, token = plans.read()
        if token != change.token:
            raise Conflict("The diet plan changed since it was opened. Reload it before previewing.")
        return preview_nutrition(plan, change.day, change.period, change.portions, recipes.get_many, foods.snapshot().entries)

    @router.get("/breakdown")
    def breakdown(day: Annotated[date, Query(alias="date")], nutrient: str) -> NutrientBreakdown:
        plan, _ = plans.read()
        return nutrient_breakdown(plan, day, nutrient, recipes.get_many, foods.snapshot().entries)

    @router.get("/sources")
    def plan_sources():
        return {"usda": USDA_DRI, "energy": ENERGY_DRI, "tables": DRI_TABLES, "folate": FOLATE_DRI, "niacin": NIACIN_DRI}

    return router
