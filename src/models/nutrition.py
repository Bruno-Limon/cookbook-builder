"""Food composition per 100 g, using edible weight unless a form is weighed as purchased."""
from dataclasses import dataclass
from math import floor
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, HttpUrl, StringConstraints, field_validator, model_validator

from src.models.recipe import FoodId, Record

type Amount = Annotated[float, Field(strict=True, ge=0)] | None
type Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
type FoodMatch = Literal["exact", "approximate", "unmatched", "manual"]

# Metric measurements and standard measuring spoons use fixed conversions. Count weights belong to each food.
MASS_UNITS = {"mg": 0.001, "g": 1, "kg": 1000}
VOLUME_UNITS = {"ml": 1, "l": 1000, "teaspoon": 5, "tablespoon": 15, "tsp": 5, "tbsp": 15}
COUNT_UNITS = frozenset({"piece", "clove", "head", "bulb", "slice", "leaf", "stalk", "sprig", "bunch", "fillet",
                         "sheet", "pod", "stick", "ear"})
type CountUnit = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$",
                                     json_schema_extra={"not": {"enum": sorted(MASS_UNITS.keys() | VOLUME_UNITS.keys())}})]


class FattyAcids(Record):
    saturated_g: Amount = None
    trans_g: Amount = None
    monounsaturated_g: Amount = None
    polyunsaturated_g: Amount = None
    omega_3_total_g: Amount = None
    omega_6_total_g: Amount = None
    oleic_acid_g: Amount = None
    linoleic_acid_g: Amount = None
    ala_g: Amount = None
    epa_g: Amount = None
    dpa_g: Amount = None
    dha_g: Amount = None
    arachidonic_acid_g: Amount = None


class Minerals(Record):
    calcium_mg: Amount = None
    iron_mg: Amount = None
    potassium_mg: Amount = None
    magnesium_mg: Amount = None
    phosphorus_mg: Amount = None
    sodium_mg: Amount = None
    zinc_mg: Amount = None
    copper_mg: Amount = None
    manganese_mg: Amount = None
    selenium_mcg: Amount = None
    fluoride_mcg: Amount = None
    molybdenum_mcg: Amount = None
    chloride_mg: Amount = None


class Vitamins(Record):
    vitamin_a_rae_mcg: Amount = None
    vitamin_c_mg: Amount = None
    vitamin_d_total_mcg: Amount = None
    vitamin_d2_mcg: Amount = None
    vitamin_d3_mcg: Amount = None
    vitamin_e_alpha_tocopherol_mg: Amount = None
    vitamin_k_phylloquinone_mcg: Amount = None
    thiamin_b1_mg: Amount = None
    riboflavin_b2_mg: Amount = None
    niacin_b3_mg: Amount = None
    pantothenic_acid_b5_mg: Amount = None
    vitamin_b6_mg: Amount = None
    biotin_b7_mcg: Amount = None
    folate_total_b9_mcg: Amount = None
    vitamin_b12_mcg: Amount = None


class Nutrients(Record):
    energy_kcal: Amount = None
    protein_g: Amount = None
    total_fat_g: Amount = None
    total_carbohydrate_g: Amount = None
    water_g: Amount = None
    dietary_fiber_g: Amount = None
    soluble_fiber_g: Amount = None
    insoluble_fiber_g: Amount = None
    starch_g: Amount = None
    total_sugars_g: Amount = None
    added_sugars_g: Amount = None
    sucrose_g: Amount = None
    glucose_g: Amount = None
    fructose_g: Amount = None
    lactose_g: Amount = None
    maltose_g: Amount = None
    galactose_g: Amount = None
    total_sugar_alcohols_g: Amount = None
    cholesterol_mg: Amount = None
    caffeine_mg: Amount = None
    alcohol_g: Amount = None
    fatty_acids: FattyAcids = Field(default_factory=FattyAcids)
    minerals: Minerals = Field(default_factory=Minerals)
    vitamins: Vitamins = Field(default_factory=Vitamins)

    def amounts(self) -> dict[str, float | None]:
        amounts = {}
        for key, value in self.model_dump().items():
            if isinstance(value, dict):
                amounts.update({f"{key}.{name}": amount for name, amount in value.items()})
            else:
                amounts[key] = value
        return amounts

    def amount(self, key: str) -> float | None:
        if key not in NUTRIENT_KEYS:
            raise KeyError(key)
        group, separator, field = key.partition(".")
        return getattr(getattr(self, group), field) if separator else getattr(self, group)


NUTRIENT_KEYS = frozenset(Nutrients().amounts())


def _known_nutrient(key: str) -> str:
    if key not in NUTRIENT_KEYS:
        raise ValueError("choose a nutrient from the catalog")
    return key


type NutrientKey = Annotated[str, AfterValidator(_known_nutrient)]


def nutrient_sort_key(value: float | None, *, descending: bool) -> tuple[bool, float]:
    if value is None:
        return True, 0
    return False, -value if descending else value


def nutrient_groups() -> dict[str, list[str]]:
    return {
        "composition": [key for key in Nutrients.model_fields if key not in {"fatty_acids", "minerals", "vitamins"}],
        "fatty_acids": list(FattyAcids.model_fields),
        "minerals": list(Minerals.model_fields),
        "vitamins": list(Vitamins.model_fields),
    }


def _check_nutrient_keys(keys: tuple[str, ...]) -> tuple[str, ...]:
    if len(set(keys)) != len(keys) or not NUTRIENT_KEYS.issuperset(keys):
        raise ValueError("use distinct keys from the nutrition contract")
    return keys


class FoodReference(Record):
    name: Label
    url: HttpUrl | None = None
    fdc_id: Annotated[int, Field(strict=True, ge=1)] | None = None
    dataset: Label | None = None
    release: Label | None = None
    csv_file: Label | None = None
    csv_line: Annotated[int, Field(strict=True, ge=2)] | None = None
    nutrients: tuple[str, ...] = ()

    @field_validator("nutrients")
    @classmethod
    def nutrient_keys(cls, keys: tuple[str, ...]) -> tuple[str, ...]:
        return _check_nutrient_keys(keys)


class FoodInput(Record):
    name: Label
    form: Label | None = None
    food_group: Label | None = None
    as_purchased: bool = Field(default=False, strict=True, description="If true, nutrient amounts are per 100 g weighed as purchased, including discarded parts in that weight.")
    grams_per_ml: Annotated[float, Field(strict=True, gt=0)] | None = None
    grams_per_unit: dict[CountUnit, Annotated[float, Field(strict=True, gt=0)]] = Field(default_factory=dict)
    notes: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] | None = None
    nutrients: Nutrients = Field(default_factory=Nutrients)
    references: tuple[FoodReference, ...] = Field(default=(), max_length=20)

    @field_validator("grams_per_unit")
    @classmethod
    def count_weights(cls, weights: dict[str, float]) -> dict[str, float]:
        if weights.keys() & (MASS_UNITS.keys() | VOLUME_UNITS.keys()):
            raise ValueError("choose a count unit for each unit weight")
        return weights


class FoodEntry(FoodInput):
    id: FoodId
    match: FoodMatch
    edited_nutrients: tuple[str, ...] = ()

    @property
    def display_name(self) -> str:
        return f"{self.name} ({self.form})" if self.form else self.name

    @field_validator("edited_nutrients")
    @classmethod
    def nutrient_keys(cls, keys: tuple[str, ...]) -> tuple[str, ...]:
        return _check_nutrient_keys(keys)


class FoodBasis(Record):
    mass_g: Literal[100] = 100
    edible_portion: Literal[True] = Field(default=True, description="Default basis for entries without an as_purchased override.")


class FoodCatalog(Record):
    basis: FoodBasis = Field(default_factory=FoodBasis)
    entries: tuple[FoodEntry, ...] = ()

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({entry.id for entry in self.entries}) != len(self.entries):
            raise ValueError("food IDs must be unique")
        return self


type DraftNumber = Annotated[float, Field(strict=True)] | None


class DraftQuantityRange(Record):
    min: DraftNumber = None
    max: DraftNumber = None


class CaloriePortion(Record):
    """The fields needed to calculate an ingredient while its recipe is being edited."""

    food_id: FoodId | None = None
    quantity: Annotated[float, Field(strict=True)] | DraftQuantityRange | None = None
    unit: str | None = None
    grams_override: DraftNumber | DraftQuantityRange = None


@dataclass(frozen=True)
class CalorieAmount:
    min: float
    max: float

    def floored(self) -> "CalorieAmount":
        return CalorieAmount(floor(self.min), floor(self.max))
