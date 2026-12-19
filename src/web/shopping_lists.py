"""Generate, save and check off shopping lists in the active workspace."""
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import Field

from src.models.diet_planner import Portion, RecipePortion
from src.models.recipe import Conflict, InvalidField, Record
from src.models.shopping_list import PantryStaple, PantryStaples, ShoppingList, ShoppingName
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


class ShoppingAppend(ShoppingToken):
    portions: tuple[Portion, ...] = Field(min_length=1)


class PantryChange(Record):
    record: PantryStaples
    token: Token | None


def _saved(record: ShoppingList, token: str) -> dict:
    return {"record": record, "token": token}


def shopping_list_routes(
    lists: ShoppingListRepository, plans: DietPlannerRepository,
    recipes: JsonRecipeRepository, foods: JsonFoodRepository,
) -> APIRouter:
    router = APIRouter(prefix="/api/shopping-lists")

    def generate(
        name: str, portions: tuple[Portion, ...], *, start: date | None = None, end: date | None = None,
        previous: ShoppingList | None = None, append: bool = False,
    ) -> ShoppingList:
        recipe_ids = {portion.recipe_id for portion in portions if isinstance(portion, RecipePortion)}
        return build_shopping_list(name, portions, recipes.get_many(recipe_ids), foods.snapshot().entries,
                                   start=start, end=end, previous=previous, pantry=lists.read_pantry()[0], append=append)

    @router.get("")
    def browse():
        return {"items": [{
            "id": record.id, "name": record.name, "created_at": record.created_at,
            "start": record.start, "end": record.end,
            "item_count": len(record.items), "checked_count": sum(item.checked for item in record.items),
            "token": token,
        } for record, token in lists.list()]}

    @router.get("/pantry-staples")
    def pantry_staples():
        record, token = lists.read_pantry()
        return {"record": record, "token": token}

    @router.put("/pantry-staples")
    def update_pantry(change: PantryChange):
        previous, token = lists.read_pantry()
        if token != change.token:
            raise Conflict("The pantry staples changed since they were opened. Reload them before saving.")
        known_ids = {item.food_id for item in previous.items}
        catalog = foods.snapshot().entries
        items = []
        for index, item in enumerate(change.record.items):
            food = catalog.get(item.food_id) if item.food_id else None
            if item.food_id and food is None and item.food_id not in known_ids:
                raise InvalidField("Choose an existing food entry.", ("record", "items", index, "food_id"))
            items.append(PantryStaple(name=food.display_name if food else item.name.strip(), food_id=item.food_id))
        record = PantryStaples(items=tuple(items))
        return {"record": record, "token": lists.save_pantry(record, change.token)}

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

    @router.post("/{list_id}/portions")
    def append_portions(list_id: UUID, change: ShoppingAppend):
        previous, token = lists.get(list_id)
        if token != change.token:
            raise Conflict("The shopping list changed since it was opened. Reload it before adding ingredients.")
        record = generate(previous.name, change.portions, start=previous.start, end=previous.end,
                          previous=previous, append=True)
        return _saved(record, lists.save(record, change.token))

    @router.patch("/{list_id}/items/{item_id}")
    def check_item(list_id: UUID, item_id: UUID, change: ShoppingCheck):
        return _saved(*lists.check_item(list_id, item_id, change.checked, change.token))

    @router.delete("/{list_id}", status_code=204)
    def delete(list_id: UUID, change: ShoppingToken):
        lists.delete(list_id, change.token)
        return Response(status_code=204)

    return router
