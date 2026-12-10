"""Chart data and recipe summaries for library analytics."""

from datetime import datetime

from pydantic import Field

from src.models.recipe import Classification, Dietary, Origin, RecipeStatus, RecipeSummary, Record


type Bucket = str | int | None
type Number = int | float


class AnalyticsFilters(Record):
    status: RecipeStatus | None = None
    course: str | None = None
    tag: str | None = None
    language: str | None = None
    ingredient: str | None = Field(default=None, pattern=r"\S")


class Frequency(Record):
    value: Bucket
    count: int


class RegionFrequency(Record):
    country: str | None
    region: str
    count: int


class CrossFrequency(Record):
    x: Bucket
    y: Bucket
    count: int


class IngredientPair(Record):
    first: str
    second: str
    count: int


class Coverage(Record):
    present: int
    missing: int


class DietaryCounts(Record):
    yes: int
    no: int
    unknown: int


class NumericSummary(Record):
    known: int
    missing: int
    minimum: Number | None = None
    median: Number | None = None
    mean: Number | None = None
    maximum: Number | None = None


class RecipeAnalyticsRow(RecipeSummary):
    language: str | None
    origins: tuple[Origin, ...]
    classification: Classification
    difficulty: int | None
    servings: Number | None
    time: int | None
    calories: Number | None
    dietary: Dietary
    ingredient_count: int
    instruction_count: int
    ingredient_names: tuple[str, ...]
    image_roles: tuple[str, ...]
    source_type: str
    source_symbols: tuple[str, ...]
    translation_languages: tuple[str, ...]
    created_at: datetime | None
    updated_at: datetime | None
    missing_fields: tuple[str, ...]


class AnalyticsReport(Record):
    recipe_count: int
    ingredient_line_count: int
    counts: dict[str, tuple[Frequency, ...]]
    regions: tuple[RegionFrequency, ...]
    dietary: dict[str, DietaryCounts]
    numeric: dict[str, NumericSummary]
    coverage: dict[str, Coverage]
    ingredient_coverage: dict[str, Coverage]
    course_by_country: tuple[CrossFrequency, ...]
    difficulty_by_course: tuple[CrossFrequency, ...]
    pair_ingredients: tuple[str, ...]
    ingredient_pairs: tuple[IngredientPair, ...]
    recipes: tuple[RecipeAnalyticsRow, ...]
