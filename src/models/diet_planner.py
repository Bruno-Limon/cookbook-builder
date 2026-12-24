from datetime import date
from math import isclose
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from src.models.nutrition import MASS_UNITS, NUTRIENT_KEYS, VOLUME_UNITS, CountUnit
from src.models.recipe import FoodId, Record

type DietPeriod = Literal["daily", "weekly", "monthly"]
type ReferenceSex = Literal["female", "male"]
type Activity = Literal["inactive", "low_active", "active", "very_active"]
type PositiveNumber = Annotated[float, Field(gt=0, strict=True)]
type NonnegativeNumber = Annotated[float, Field(ge=0, strict=True)]


class CustomReference(Record):
    low: NonnegativeNumber
    high: NonnegativeNumber | None = None

    @model_validator(mode="after")
    def ordered_bounds(self) -> Self:
        if self.high is not None and self.high < self.low:
            raise ValueError("the maximum must be at least the minimum")
        return self


class DietProfile(Record):
    age: Annotated[int, Field(ge=19, le=130, strict=True)]
    sex: ReferenceSex
    height_cm: PositiveNumber
    weight_kg: PositiveNumber
    activity: Activity
    smokes: bool = False
    vegetarian: bool = False
    custom_references: dict[str, CustomReference] = Field(
        default_factory=dict,
        description="Daily overrides in the catalog units. Use a minimum of zero for an upper limit.",
        json_schema_extra={"propertyNames": {"enum": sorted(NUTRIENT_KEYS)}},
    )

    @field_validator("custom_references")
    @classmethod
    def known_nutrients(cls, references: dict[str, CustomReference]) -> dict[str, CustomReference]:
        if unknown := references.keys() - NUTRIENT_KEYS:
            raise ValueError(f"unknown nutrient: {min(unknown)}")
        return references


class RecipePortion(Record):
    recipe_id: UUID
    servings: PositiveNumber


class CountMeasurement(Record):
    unit: CountUnit
    quantity: PositiveNumber
    grams_per_unit: PositiveNumber

    @field_validator("unit")
    @classmethod
    def count_unit(cls, unit: str) -> str:
        if unit in MASS_UNITS or unit in VOLUME_UNITS:
            raise ValueError("choose a count unit for the portion")
        return unit


class IngredientPortion(Record):
    food_id: FoodId
    grams: PositiveNumber
    measurement: CountMeasurement | None = Field(
        default=None, exclude_if=lambda value: value is None,
        description="Count quantity and unit weight recorded when selecting a catalog unit.",
    )

    @model_validator(mode="after")
    def matching_weight(self) -> Self:
        if self.measurement is not None:
            weight = self.measurement.quantity * self.measurement.grams_per_unit
            if not isclose(self.grams, weight, rel_tol=1e-12):
                raise ValueError("grams must match the count quantity and unit weight")
        return self


type Portion = RecipePortion | IngredientPortion


def portion_id(portion: Portion) -> UUID | str:
    return portion.recipe_id if isinstance(portion, RecipePortion) else portion.food_id


class PlannedMeal(RecipePortion):
    id: UUID
    date: date


class PlannedIngredient(IngredientPortion):
    id: UUID
    date: date


class DietPlan(Record):
    profile: DietProfile | None = None
    entries: tuple[PlannedMeal | PlannedIngredient, ...] = ()
    hotbar: tuple[Portion, ...] = Field(
        default=(),
        description="Reusable portions in display order, one per recipe or food ID.",
        json_schema_extra={"uniqueItems": True},
    )

    @field_validator("hotbar")
    @classmethod
    def unique_hotbar_items(cls, portions: tuple[Portion, ...]) -> tuple[Portion, ...]:
        if len({portion_id(portion) for portion in portions}) != len(portions):
            raise ValueError("a recipe or ingredient can only appear once in the hotbar")
        return portions

    @model_validator(mode="after")
    def unique_entries(self) -> Self:
        if len({entry.id for entry in self.entries}) != len(self.entries):
            raise ValueError("planned entry IDs must be unique")
        return self
