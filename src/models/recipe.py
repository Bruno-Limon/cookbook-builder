"""Immutable domain records. Storage locations and print layout belong to adapters."""
from datetime import datetime, timedelta
from typing import Literal, Self
from uuid import UUID

import langcodes
import pycountry
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


class CookbookError(ValueError):
    """An actionable input, storage or export error, suitable for the CLI."""


class Conflict(CookbookError):
    pass


class NotFound(CookbookError):
    pass


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    def document(self) -> dict:
        return self.model_dump(mode="json", by_alias=True, exclude_unset=True)


class QuantityRange(Record):
    min: float = Field(gt=0)
    max: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError("quantity minimum exceeds maximum")
        return self


class Ingredient(Record):
    name: str | None
    quantity: int | float | QuantityRange | None
    unit: str | None
    original_text: str
    preparation: str | None
    group: str | None
    optional: bool | None


class Instruction(Record):
    text: str
    group: str | None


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


class Dietary(Record):
    vegetarian: StrictBool | None
    vegan: StrictBool | None
    gluten_free: StrictBool | None
    dairy_free: StrictBool | None


class ImageRef(Record):
    asset_id: str
    role: Literal["primary", "additional", "step"]
    alt_text: str | None = None


def _primary_image(images: tuple[ImageRef, ...]) -> ImageRef | None:
    return next((image for image in images if image.role == "primary"), None)


def _check_language_and_images(language: str | None, images: tuple[ImageRef, ...]) -> None:
    if language and not langcodes.tag_is_valid(language):
        raise ValueError("unrecognized BCP 47 language tag")
    if len({image.asset_id for image in images}) != len(images):
        raise ValueError("duplicate recipe image ID")


class SourceRating(Record):
    filled: int = Field(ge=1)
    total: Literal[3, 5]

    @model_validator(mode="after")
    def within_scale(self) -> Self:
        if self.filled > self.total:
            raise ValueError("filled circles exceed source scale")
        return self


class SourceSymbols(Record):
    symbols: tuple[str, ...] = ()


class Source(SourceSymbols):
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


class PrintableRecipe(RecipeSummary):
    language: str | None
    description: str | None
    origins: tuple[Origin, ...]
    difficulty: int | None = Field(ge=1, le=5)
    time: int | None = Field(default=None, ge=0)
    calories: int | float | None = Field(default=None, ge=0)
    ingredients: tuple[Ingredient, ...]
    instructions: tuple[Instruction, ...]
    images: tuple[ImageRef, ...]
    source: SourceSymbols = Field(default_factory=SourceSymbols)
    dietary: Dietary

    @model_validator(mode="after")
    def semantic_checks(self) -> Self:
        _check_language_and_images(self.language, self.images)
        return self

    @property
    def primary(self) -> ImageRef | None:
        return _primary_image(self.images)


class Recipe(Record):
    id: UUID
    slug: str | None
    name: str
    alternative_names: tuple[str, ...]
    language: str | None
    description: str | None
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
    images: tuple[ImageRef, ...]
    dietary: Dietary
    source: Source
    status: RecipeStatus
    created_at: datetime | None
    updated_at: datetime | None

    @model_validator(mode="after")
    def semantic_checks(self) -> Self:
        _check_language_and_images(self.language, self.images)
        dates = (self.created_at, self.updated_at)
        if any(d is not None and d.utcoffset() != timedelta(0) for d in dates):
            raise ValueError("use UTC timestamps")
        if self.created_at and self.updated_at and self.created_at > self.updated_at:
            raise ValueError("updated_at precedes created_at")
        if self.status == "published" and not self.primary:
            raise ValueError("the classic template requires a primary photo for publication")
        return self

    def check_publication(self, prior: Self | None) -> None:
        if self.status != "published":
            return
        if prior is None or prior.status not in ("reviewed", "published"):
            raise CookbookError("review the saved recipe before publication")
        ignore = {"status", "created_at", "updated_at"}
        if prior.model_dump(exclude=ignore) != self.model_dump(exclude=ignore):
            raise CookbookError("save changed content for review before publication")

    @property
    def primary(self) -> ImageRef | None:
        return _primary_image(self.images)


class Book(Record):
    id: UUID
    title: str
    entries: tuple[UUID, ...] = Field(min_length=1)
