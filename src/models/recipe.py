"""Immutable domain records. Storage locations and print layout belong to adapters."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import chain
from typing import Annotated, Literal, Self
from uuid import UUID

import langcodes
import pycountry
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator


class CookbookError(ValueError):
    """An actionable input, storage or export error, suitable for the CLI."""


class Conflict(CookbookError):
    pass


class NotFound(CookbookError):
    pass


class InvalidField(CookbookError):
    def __init__(self, message: str, path: tuple[str | int, ...]):
        super().__init__(message)
        self.path = path


class MissingTranslation(CookbookError):
    def __init__(self, language: str, details: list[str]):
        self.language = language
        self.message = f"missing '{language}' translation"
        self.details = details
        super().__init__("\n".join([self.message, *details]))


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    def document(self) -> dict:
        return self.model_dump(mode="json", by_alias=True, exclude_unset=True)


PRINT_LANGUAGE_PATTERN = r"^[a-z]{2}$"
type LanguageCode = Annotated[str, Field(pattern=PRINT_LANGUAGE_PATTERN)]
type TranslationText = Annotated[str, Field(pattern=r"\S")] | None


class RecipeTranslation(Record):
    name: TranslationText = None
    description: TranslationText = None
    group_labels: dict[str, TranslationText] = Field(default_factory=dict)
    region_labels: dict[str, TranslationText] = Field(default_factory=dict)


class IngredientTranslation(Record):
    display_text: TranslationText = None


class InstructionTranslation(Record):
    text: TranslationText = None


class QuantityRange(Record):
    min: float = Field(gt=0)
    max: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError("quantity minimum exceeds maximum")
        return self


type FoodId = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)]


class Ingredient(Record):
    name: str | None
    food_id: FoodId | None = None
    quantity: int | float | QuantityRange | None
    unit: str | None = None
    grams_override: Annotated[float, Field(strict=True, gt=0)] | QuantityRange | None = None
    original_text: str
    print_mode: Literal["measured", "weight"] | None = None
    preparation: str | None = None
    group: str | None
    optional: bool | None
    translations: dict[LanguageCode, IngredientTranslation] = Field(default_factory=dict)


class InstructionTimer(Record):
    name: str | None = Field(default=None, pattern=r"\S")
    duration_seconds: int = Field(gt=0, le=2_147_483_647)

    @field_validator("duration_seconds", mode="before")
    @classmethod
    def numeric_duration(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("timer duration must be a whole number of seconds")
        return value


class Instruction(Record):
    text: str
    group: str | None
    timers: tuple[InstructionTimer, ...] = ()
    translations: dict[LanguageCode, InstructionTranslation] = Field(default_factory=dict)


class Origin(Record):
    country: str | None
    region: str | None

    @model_validator(mode="after")
    def known_country(self) -> Self:
        if self.country is not None and not pycountry.countries.get(alpha_2=self.country):
            raise ValueError("unrecognized ISO 3166-1 country")
        return self


class Classification(Record):
    category: str | None
    course: tuple[str, ...]
    tags: tuple[str, ...]


class PrintClassification(Record):
    course: tuple[str, ...] = ()


class BrowseClassification(PrintClassification):
    tags: tuple[str, ...] = ()


class Dietary(Record):
    vegetarian: StrictBool | None
    vegan: StrictBool | None
    gluten_free: StrictBool | None
    dairy_free: StrictBool | None


class ImageRef(Record):
    asset_id: str
    alt_text: str | None = None


type RecipePhotos = Annotated[tuple[ImageRef, ...], Field(max_length=1)]


def _check_language(language: str | None) -> None:
    if language and not langcodes.tag_is_valid(language):
        raise ValueError("unrecognized BCP 47 language tag")


class SourceRating(Record):
    filled: int = Field(ge=1)
    total: Literal[3, 5]

    @model_validator(mode="after")
    def within_scale(self) -> Self:
        if self.filled > self.total:
            raise ValueError("filled circles exceed source scale")
        return self


class Source(Record):
    type: Literal["presentation", "manual", "website", "book", "file", "other"]
    file: str | None
    slide: int | None
    url: str | None
    author: str | None
    rights: str | None
    raw_text: str | None
    page: int | None = None
    card: int | None = None
    sha256: str | None = None
    original_difficulty: SourceRating | None = None

    @model_validator(mode="after")
    def valid_locator(self) -> Self:
        if self.file and (any(c in self.file for c in "/\\:") or self.file in {".", ".."}):
            raise ValueError("source.file must be a basename")
        if self.card is not None and self.page is None:
            raise ValueError("source.card requires source.page")
        return self


RecipeStatus = Literal["draft", "reviewed", "published", "archived"]


class RecipeSummary(Record):
    id: UUID
    name: str
    status: RecipeStatus


class RecipeBrowse(RecipeSummary):
    origins: tuple[Origin, ...]
    classification: BrowseClassification = Field(default_factory=BrowseClassification)
    time: int | None = Field(default=None, ge=0)
    calories: int | float | None = Field(default=None, ge=0)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    images: RecipePhotos


class RecipeFilters(Record):
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    region: str | None = Field(default=None, min_length=1)
    category: str | None = Field(default=None, min_length=1)
    difficulty: int | None = Field(default=None, ge=1, le=5)
    vegetarian: StrictBool | None = None
    vegan: StrictBool | None = None
    gluten_free: StrictBool | None = None
    dairy_free: StrictBool | None = None
    time_gt: int | None = Field(default=None, ge=0)
    time_lt: int | None = Field(default=None, ge=0)
    calories_gt: float | None = Field(default=None, ge=0)
    calories_lt: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def ordered_bounds(self) -> Self:
        for field, lower, upper in (
            ("time", self.time_gt, self.time_lt),
            ("calories", self.calories_gt, self.calories_lt),
        ):
            if lower is not None and upper is not None and lower >= upper:
                raise ValueError(f"{field} lower bound must be smaller than its upper bound")
        return self


type PrintLine = tuple[str | None, str]


@dataclass(frozen=True)
class RecipePrintText:
    language: str | None
    name: str
    description: str | None
    ingredients: tuple[PrintLine, ...]
    instructions: tuple[PrintLine, ...]
    group_labels: dict[str, str] = field(default_factory=dict)
    region_labels: dict[str, str] = field(default_factory=dict)


class PrintableRecipe(RecipeSummary):
    language: str | None
    description: str | None
    translations: dict[LanguageCode, RecipeTranslation] = Field(default_factory=dict)
    origins: tuple[Origin, ...]
    classification: PrintClassification = Field(default_factory=PrintClassification)
    difficulty: int | None = Field(ge=1, le=5)
    time: int | None = Field(default=None, ge=0)
    calories: int | float | None = Field(default=None, ge=0)
    ingredients: tuple[Ingredient, ...]
    instructions: tuple[Instruction, ...]
    images: RecipePhotos
    icons: tuple[str, ...] = ()
    dietary: Dietary

    @model_validator(mode="after")
    def semantic_checks(self) -> Self:
        _check_language(self.language)
        return self

    def print_text(self, language: str | None = None) -> RecipePrintText:
        if language is None or language == (self.language or "").lower():
            return RecipePrintText(
                language or self.language, self.name, self.description,
                tuple((item.group, item.original_text) for item in self.ingredients),
                tuple((step.group, step.text) for step in self.instructions),
            )

        missing: list[str] = []

        def require(value: str | None, path: str) -> str:
            if value is None:
                missing.append(path)
                return ""
            return value

        key = f"translations.{language}"
        translation = self.translations.get(language, RecipeTranslation())
        name = require(translation.name, f"{key}.name")
        description = translation.description
        if self.description is not None:
            description = require(description, f"{key}.description")

        empty_ingredient = IngredientTranslation()
        empty_instruction = InstructionTranslation()
        ingredients = tuple(
            (item.group, require(item.translations.get(language, empty_ingredient).display_text,
                                 f"ingredients[{index}].{key}.display_text"))
            for index, item in enumerate(self.ingredients)
        )
        instructions = tuple(
            (step.group, require(step.translations.get(language, empty_instruction).text,
                                 f"instructions[{index}].{key}.text"))
            for index, step in enumerate(self.instructions)
        )
        groups = dict.fromkeys(group for group, _ in chain(ingredients, instructions) if group is not None)
        group_labels = {group: require(translation.group_labels.get(group), f"{key}.group_labels[{group!r}]")
                        for group in groups}
        regions = dict.fromkeys(origin.region for origin in self.origins if origin.region is not None)
        region_labels = {region: require(translation.region_labels.get(region), f"{key}.region_labels[{region!r}]")
                         for region in regions}
        if missing:
            raise MissingTranslation(language, [f"{self.name}: {', '.join(missing)}"])
        return RecipePrintText(language, name, description, ingredients, instructions, group_labels, region_labels)


class Recipe(Record):
    id: UUID
    slug: str | None
    name: str
    alternative_names: tuple[str, ...]
    language: str | None
    description: str | None
    translations: dict[LanguageCode, RecipeTranslation] = Field(default_factory=dict)
    origins: tuple[Origin, ...]
    classification: Classification
    difficulty: int | None = Field(ge=1, le=5)
    servings: int | float | None
    yield_text: str | None = Field(alias="yield")
    time: int | None = Field(default=None, ge=0)
    calories: int | float | None = Field(default=None, ge=0)
    ingredients: tuple[Ingredient, ...]
    instructions: tuple[Instruction, ...]
    notes: tuple[str, ...]
    images: RecipePhotos
    icons: tuple[str, ...] = ()
    dietary: Dietary
    source: Source
    status: RecipeStatus
    created_at: datetime | None
    updated_at: datetime | None

    @model_validator(mode="after")
    def semantic_checks(self) -> Self:
        _check_language(self.language)
        dates = (self.created_at, self.updated_at)
        if any(d is not None and d.utcoffset() != timedelta(0) for d in dates):
            raise ValueError("use UTC timestamps")
        if self.created_at and self.updated_at and self.created_at > self.updated_at:
            raise ValueError("updated_at precedes created_at")
        if self.status == "published" and not self.images:
            raise ValueError("the classic template requires a photo for publication")
        return self

    def check_publication(self, prior: Self | None) -> None:
        if self.status != "published":
            return
        if prior is None or prior.status not in ("reviewed", "published"):
            raise CookbookError("review the saved recipe before publication")
        ignore = {"status", "created_at", "updated_at"}
        if prior.model_dump(exclude=ignore) != self.model_dump(exclude=ignore):
            raise CookbookError("save changed content for review before publication")


class Book(Record):
    id: UUID
    title: str
    entries: tuple[UUID, ...]
