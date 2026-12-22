"""Saved shopping lists contain a snapshot of the portions and their ingredients."""
from datetime import date
from typing import Annotated, Self
from unicodedata import normalize
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from src.models.diet_planner import Portion
from src.models.recipe import FoodId, QuantityRange, Record

type ShoppingName = Annotated[str, Field(min_length=1, max_length=160, pattern=r"\S")]


def ingredient_name_key(name: str) -> str:
    return normalize("NFC", " ".join(name.split()).casefold())


class PantryStaple(Record):
    name: Annotated[str, Field(min_length=1, max_length=512, pattern=r"\S")]
    food_id: FoodId | None = None


class PantryStaples(Record):
    items: tuple[PantryStaple, ...] = (
        PantryStaple(name="Salt"),
        PantryStaple(name="Pepper"),
        PantryStaple(name="Olive oil"),
    )

    @model_validator(mode="after")
    def unique_staples(self) -> Self:
        keys = {(item.food_id, "" if item.food_id else ingredient_name_key(item.name)) for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("pantry staples must be distinct")
        return self


class ShoppingSource(Record):
    portion: Portion
    name: str | None
    food_group: str | None = None


class ShoppingAmount(Record):
    unit: Annotated[str, Field(min_length=1)]
    quantity: QuantityRange
    counted: bool = False
    estimated: bool = False


class ShoppingItem(Record):
    id: UUID
    name: str | None
    food_id: FoodId | None = None
    food_group: str | None = None
    amounts: tuple[ShoppingAmount, ...] = ()
    unmeasured: tuple[str, ...] = ()
    missing_recipe: bool = False
    checked: bool = False


class ShoppingList(Record):
    id: UUID
    name: ShoppingName
    created_at: AwareDatetime
    start: date | None = None
    end: date | None = None
    sources: tuple[ShoppingSource, ...] = Field(min_length=1)
    items: tuple[ShoppingItem, ...] = ()

    @model_validator(mode="after")
    def valid_list(self) -> Self:
        if (self.start is None) != (self.end is None) or (
            self.start is not None and self.end is not None and self.start > self.end
        ):
            raise ValueError("the shopping list date range must be ordered")
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("shopping item IDs must be unique")
        return self
