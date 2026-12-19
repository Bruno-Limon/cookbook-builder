"""Generate, save and check off shopping lists in the active workspace."""
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import Field

from src.models.diet_planner import Portion, RecipePortion
from src.models.recipe import Conflict, Record
from src.models.shopping_list import ShoppingList, ShoppingName
from src.repositories.diet_planner import DietPlannerRepository
from src.repositories.nutrition import JsonFoodRepository
from src.repositories.recipes import JsonRecipeRepository
from src.repositories.shopping_lists import ShoppingListRepository
from src.services.diet_planner import period_dates, planned_portions
from src.services.shopping_list import build_shopping_list

type Token = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ShoppingInput(Record):
    name: ShoppingName
    portions: tuple[Portion, ...] = Field(min_length=1)


class ShoppingChange(ShoppingInput):
    token: Token


class ShoppingFromPlan(Record):
    name: ShoppingName
    day: date = Field(alias="date")
    period: Literal["daily", "weekly"]
    week_start: date | None = None
    token: Token | None


class ShoppingToken(Record):
    token: Token


class ShoppingCheck(ShoppingToken):
    checked: bool


def _saved(record: ShoppingList, token: str) -> dict:
    return {"record": record, "token": token}


def shopping_list_routes(
    lists: ShoppingListRepository, plans: DietPlannerRepository,
    recipes: JsonRecipeRepository, foods: JsonFoodRepository,
) -> APIRouter:
    router = APIRouter(prefix="/api/shopping-lists")

    def generate(
        name: str, portions: tuple[Portion, ...], *, start: date | None = None, end: date | None = None,
        previous: ShoppingList | None = None,
    ) -> ShoppingList:
        recipe_ids = {portion.recipe_id for portion in portions if isinstance(portion, RecipePortion)}
        return build_shopping_list(name, portions, recipes.get_many(recipe_ids), foods.snapshot().entries,
                                   start=start, end=end, previous=previous)

    @router.get("")
    def browse():
        return {"items": [{
            "id": record.id, "name": record.name, "created_at": record.created_at,
            "start": record.start, "end": record.end,
            "item_count": len(record.items), "checked_count": sum(item.checked for item in record.items),
        } for record in lists.list()]}

    @router.post("", status_code=201)
    def create(change: ShoppingInput):
        record = generate(change.name, change.portions)
        return _saved(record, lists.save(record))

    @router.post("/from-plan", status_code=201)
    def from_plan(change: ShoppingFromPlan):
        plan, token = plans.read()
        if token != change.token:
            raise Conflict("The diet plan changed since it was opened. Reload it before generating a shopping list.")
        start, end = period_dates(change.day, change.period, change.week_start)
        record = generate(change.name, planned_portions(plan, start, end), start=start, end=end)
        return _saved(record, lists.save(record))

    @router.get("/{list_id}")
    def open_list(list_id: UUID):
        return _saved(*lists.get(list_id))

    @router.put("/{list_id}")
    def update(list_id: UUID, change: ShoppingChange):
        previous, token = lists.get(list_id)
        if token != change.token:
            raise Conflict("The shopping list changed since it was opened. Reload it before saving.")
        if change.portions == tuple(source.portion for source in previous.sources):
            record = previous.model_copy(update={"name": change.name.strip()})
        else:
            record = generate(change.name, change.portions, start=previous.start, end=previous.end, previous=previous)
        return _saved(record, lists.save(record, change.token))

    @router.patch("/{list_id}/items/{item_id}")
    def check_item(list_id: UUID, item_id: UUID, change: ShoppingCheck):
        return _saved(*lists.check_item(list_id, item_id, change.checked, change.token))

    @router.delete("/{list_id}", status_code=204)
    def delete(list_id: UUID, change: ShoppingToken):
        lists.delete(list_id, change.token)
        return Response(status_code=204)

    return router
