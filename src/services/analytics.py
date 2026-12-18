"""Aggregate validated recipes for a notebook or a future application UI."""

from collections import Counter
from collections.abc import Callable, Iterable
from itertools import combinations
from operator import attrgetter
from statistics import mean
from unicodedata import normalize

from src.models.analytics import (
    AnalyticsFilters, AnalyticsReport, Bucket, Coverage, CrossFrequency, DietaryCounts, Frequency, IngredientPair, Number,
    NumericSummary, RecipeAnalyticsRow, RegionFrequency,
)
from src.models.recipe import Conflict, CookbookError, Dietary, Recipe, RecipeBrowse, RecipeStatus


def _present(value: object) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, tuple):
        return bool(value)
    return value is not None


_RECIPE_FIELDS: dict[str, Callable[[Recipe], object]] = {
    name: attrgetter(name)
    for name in (
        "slug", "alternative_names", "language", "description", "classification.category", "classification.course",
        "classification.tags", "difficulty", "servings", "time", "calories", "ingredients", "instructions", "notes",
        "images", "icons", "source.file", "source.page", "source.card", "source.slide", "source.url", "source.author",
        "source.rights", "source.sha256", "source.raw_text", "source.original_difficulty",
        "created_at", "updated_at",
    )
}
_RECIPE_FIELDS.update({
    "yield": attrgetter("yield_text"),
    "origins.country": lambda recipe: next((origin.country for origin in recipe.origins if origin.country), None),
    "origins.region": lambda recipe: next((origin.region for origin in recipe.origins if _present(origin.region)), None),
    "images.alt_text": lambda recipe: next((image.alt_text for image in recipe.images if _present(image.alt_text)), None),
    **{f"dietary.{field}": attrgetter(f"dietary.{field}") for field in Dietary.model_fields},
})
_INGREDIENT_FIELDS = ("name", "quantity", "unit", "preparation", "group", "optional")
_NUMERIC_FIELDS = ("time", "calories", "servings", "ingredient_count", "instruction_count")


def _ingredient_name(name: str) -> str:
    return normalize("NFC", " ".join(name.casefold().split()))


def matches_analytics_text(
    language: str | None, ingredient_names: Iterable[str | None], filters: AnalyticsFilters,
) -> bool:
    if filters.language is not None and (language or "").lower() != filters.language.lower():
        return False
    if filters.ingredient is None:
        return True
    expected = _ingredient_name(filters.ingredient)
    return any(name is not None and _ingredient_name(name) == expected for name in ingredient_names)


def matches_classification(recipe: Recipe | RecipeBrowse, status: RecipeStatus | None, course: str | None, tag: str | None) -> bool:
    return (
        (status is None or recipe.status == status)
        and (course is None or course in recipe.classification.course)
        and (tag is None or tag in recipe.classification.tags)
    )


def _matches_analytics_filters(recipe: Recipe, filters: AnalyticsFilters) -> bool:
    return matches_classification(recipe, filters.status, filters.course, filters.tag) and matches_analytics_text(
        recipe.language, (item.name for item in recipe.ingredients), filters,
    )


def _translation_languages(recipe: Recipe) -> tuple[str, ...]:
    languages = {
        language for language, translation in recipe.translations.items()
        if any(value is not None for value in (
            translation.name, translation.description, *translation.group_labels.values(), *translation.region_labels.values(),
        ))
    }
    languages.update(
        language for ingredient in recipe.ingredients for language, translation in ingredient.translations.items()
        if translation.display_text is not None
    )
    languages.update(
        language for step in recipe.instructions for language, translation in step.translations.items()
        if translation.text is not None
    )
    return tuple(sorted(languages))


def _recipe_row(recipe: Recipe) -> RecipeAnalyticsRow:
    names = {_ingredient_name(item.name) for item in recipe.ingredients if item.name}
    translations = _translation_languages(recipe)
    missing = [field for field, read in _RECIPE_FIELDS.items() if not _present(read(recipe))]
    if not translations:
        missing.append("translations")
    return RecipeAnalyticsRow(
        id=recipe.id, name=recipe.name, status=recipe.status,
        language=recipe.language.lower() if recipe.language else None, origins=recipe.origins,
        classification=recipe.classification, difficulty=recipe.difficulty, servings=recipe.servings, time=recipe.time,
        calories=recipe.calories, dietary=recipe.dietary, ingredient_count=len(recipe.ingredients),
        instruction_count=len(recipe.instructions), ingredient_names=tuple(sorted(names - {""})),
        photo_count=len(recipe.images), source_type=recipe.source.type,
        icons=recipe.icons, translation_languages=translations, created_at=recipe.created_at,
        updated_at=recipe.updated_at, missing_fields=tuple(missing),
    )


def _ranked[T](counts: Counter[T]) -> list[tuple[T, int]]:
    return sorted(counts.items(), key=lambda entry: (-entry[1], str(entry[0])))


def _frequencies(values: Iterable[Bucket]) -> tuple[Frequency, ...]:
    return tuple(Frequency(value=value, count=count) for value, count in _ranked(Counter(values)))


def _countries(row: RecipeAnalyticsRow) -> tuple[str | None, ...]:
    return tuple(sorted({origin.country for origin in row.origins if origin.country is not None})) or (None,)


def _courses(row: RecipeAnalyticsRow) -> tuple[str | None, ...]:
    return row.classification.course or (None,)


def _recipe_counts(rows: tuple[RecipeAnalyticsRow, ...]) -> dict[str, tuple[Frequency, ...]]:
    return {
        "status": _frequencies(row.status for row in rows),
        "category": _frequencies(row.classification.category for row in rows),
        "course": _frequencies(course for row in rows for course in _courses(row)),
        "tag": _frequencies(tag for row in rows for tag in (row.classification.tags or (None,))),
        "country": _frequencies(country for row in rows for country in _countries(row)),
        "difficulty": _frequencies(row.difficulty for row in rows),
        "language": _frequencies(row.language for row in rows),
        "translation_language": _frequencies(language for row in rows for language in row.translation_languages),
        "photo_count": _frequencies(row.photo_count for row in rows),
        "source_type": _frequencies(row.source_type for row in rows),
        "icon": _frequencies(icon for row in rows for icon in row.icons),
        "created_month": _frequencies(row.created_at.strftime("%Y-%m") for row in rows if row.created_at is not None),
        "updated_month": _frequencies(row.updated_at.strftime("%Y-%m") for row in rows if row.updated_at is not None),
    }


def _numeric_summary(values: Iterable[Number | None], total: int) -> NumericSummary:
    known = sorted(value for value in values if value is not None)
    size = len(known)
    if size == 0:
        return NumericSummary(known=0, missing=total)
    middle = size // 2
    median = known[middle] if size % 2 else mean(known[middle - 1:middle + 1])
    return NumericSummary(
        known=size, missing=total - size, minimum=known[0], median=median, mean=mean(known), maximum=known[-1],
    )


def _dietary_counts(rows: tuple[RecipeAnalyticsRow, ...], field: str) -> DietaryCounts:
    counts = Counter(getattr(row.dietary, field) for row in rows)
    return DietaryCounts(yes=counts[True], no=counts[False], unknown=counts[None])


def _cross_frequencies(values: Iterable[tuple[Bucket, Bucket]]) -> tuple[CrossFrequency, ...]:
    return tuple(CrossFrequency(x=x, y=y, count=count) for (x, y), count in _ranked(Counter(values)))


def analyze_recipes(
    recipes: Iterable[Recipe], *, filters: AnalyticsFilters | None = None, pair_limit: int = 12
) -> AnalyticsReport:
    """Summarize one selection of fully validated, uniquely identified recipes."""
    if pair_limit < 0:
        raise CookbookError("ingredient pair limit must be nonnegative")
    recipes = tuple(recipe for recipe in recipes if filters is None or _matches_analytics_filters(recipe, filters))
    if len({recipe.id for recipe in recipes}) != len(recipes):
        raise Conflict("analytics selection contains duplicate recipe IDs")

    rows = tuple(_recipe_row(recipe) for recipe in recipes)
    total = len(rows)
    counts = _recipe_counts(rows)
    regions = Counter(
        region for row in rows for region in {
            (origin.country, origin.region) for origin in row.origins if origin.region and origin.region.strip()
        }
    )

    ingredients = tuple(ingredient for recipe in recipes for ingredient in recipe.ingredients)
    counts["ingredient_unit"] = _frequencies(ingredient.unit for ingredient in ingredients)
    names_ranked = _ranked(Counter(name for row in rows for name in row.ingredient_names))
    counts["ingredient"] = tuple(Frequency(value=name, count=count) for name, count in names_ranked)
    pair_ingredients = tuple(name for name, _ in names_ranked[:pair_limit])
    pair_names = set(pair_ingredients)
    paired = Counter(
        pair for row in rows for pair in combinations((name for name in row.ingredient_names if name in pair_names), 2)
    )

    missing = Counter(field for row in rows for field in row.missing_fields)
    ingredient_missing = {
        field: sum(not _present(getattr(ingredient, field)) for ingredient in ingredients) for field in _INGREDIENT_FIELDS
    }
    return AnalyticsReport(
        recipe_count=total, ingredient_line_count=len(ingredients), counts=counts,
        regions=tuple(
            RegionFrequency(country=country, region=region, count=count)
            for (country, region), count in _ranked(regions)
        ),
        dietary={field: _dietary_counts(rows, field) for field in Dietary.model_fields},
        numeric={field: _numeric_summary((getattr(row, field) for row in rows), total) for field in _NUMERIC_FIELDS},
        coverage={field: Coverage(present=total - missing[field], missing=missing[field])
                  for field in (*_RECIPE_FIELDS, "translations")},
        ingredient_coverage={field: Coverage(present=len(ingredients) - value, missing=value)
                             for field, value in ingredient_missing.items()},
        course_by_country=_cross_frequencies((course, country) for row in rows for course in _courses(row)
                                             for country in _countries(row)),
        difficulty_by_course=_cross_frequencies((row.difficulty, course) for row in rows for course in _courses(row)),
        pair_ingredients=pair_ingredients,
        ingredient_pairs=tuple(IngredientPair(first=first, second=second, count=count)
                               for (first, second), count in _ranked(paired)),
        recipes=rows,
    )
