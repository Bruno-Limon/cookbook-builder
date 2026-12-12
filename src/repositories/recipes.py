from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import inf
from pathlib import Path
from uuid import UUID

from filelock import FileLock

from src.models.recipe import (
    Conflict, CookbookError, Dietary, InvalidField, NotFound, PrintableRecipe, Recipe, RecipeBrowse, RecipeFilters,
    RecipeSummary,
)
from src.repositories.contracts import Contracts
from src.repositories.files import (
    atomic_write, digest, json_bytes, name_key, read_json, require_unique_name, uuid_name, within,
)


def _text_matches(value: object, expected: str | None) -> bool:
    return expected is None or (isinstance(value, str) and value.casefold() == expected.casefold())


def _recipe_category(document: dict) -> str | None:
    classification = document.get("classification")
    value = classification.get("category") if isinstance(classification, dict) else None
    return value if isinstance(value, str) else None


def _within_bounds(value: object, lower: int | float | None, upper: int | float | None) -> bool:
    if lower is None and upper is None:
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < inf:
        return False
    return (lower is None or value > lower) and (upper is None or value < upper)


def _matches_metadata(document: dict, filters: RecipeFilters) -> bool:
    if filters.country is not None or filters.region is not None:
        origins = document.get("origins")
        if not isinstance(origins, list) or not any(
            isinstance(origin, dict)
            and _text_matches(origin.get("country"), filters.country)
            and _text_matches(origin.get("region"), filters.region)
            for origin in origins
        ):
            return False
    if filters.category is not None and not _text_matches(_recipe_category(document), filters.category):
        return False
    difficulty = document.get("difficulty")
    if filters.difficulty is not None and (isinstance(difficulty, bool) or difficulty != filters.difficulty):
        return False
    dietary = document.get("dietary")
    for field in Dietary.model_fields:
        expected = getattr(filters, field)
        if expected is not None and (not isinstance(dietary, dict) or dietary.get(field) is not expected):
            return False
    return _within_bounds(document.get("time"), filters.time_gt, filters.time_lt) and _within_bounds(
        document.get("calories"), filters.calories_gt, filters.calories_lt
    )


@dataclass(frozen=True)
class RecipeBrowseCandidate:
    recipe: RecipeBrowse
    _document: dict = field(repr=False)

    def matches(self, filters: RecipeFilters) -> bool:
        return _matches_metadata(self._document, filters)

    @property
    def category(self) -> str | None:
        value = _recipe_category(self._document)
        return value if value and value.strip() else None

    def dietary(self, name: str) -> bool | None:
        dietary = self._document.get("dietary")
        value = dietary.get(name) if isinstance(dietary, dict) else None
        return value if isinstance(value, bool) else None

    @property
    def language(self) -> str | None:
        value = self._document.get("language")
        return value if isinstance(value, str) else None

    def ingredient_names(self) -> Iterator[str]:
        ingredients = self._document.get("ingredients")
        if isinstance(ingredients, list):
            for item in ingredients:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    yield item["name"]


class JsonRecipeRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory.resolve()
        self.contracts = contracts
        self._write_lock = FileLock(self.directory / ".write.lock", timeout=10)

    def path(self, recipe_id: UUID | str) -> Path:
        key = uuid_name(recipe_id)
        name = f"{key}.json"
        matches = [path for path in self._recipe_paths(f"*{name}")
                   if path.name.lower() == name or path.name.lower().endswith("--" + name)]
        if len(matches) > 1:
            raise Conflict(f"multiple recipe files for {key}")
        return matches[0] if matches else self.directory / name

    def folders(self) -> list[Path]:
        return sorted(folder for folder in self.directory.glob("*/")
                      if not folder.name.startswith(".") and not folder.is_symlink()
                      and not folder.is_junction())

    def _recipe_paths(self, pattern: str, *, keys: set[str] | None = None) -> Iterator[Path]:
        for folder in (self.directory, *self.folders()):
            for path in folder.glob(pattern, case_sensitive=False):
                if path.name.startswith(".") or (keys is not None and path.stem.lower().rsplit("--", 1)[-1] not in keys):
                    continue
                if path.is_symlink():
                    raise CookbookError(f"Recipe file {path.name!r} is a link.")
                yield within(self.directory, path.relative_to(self.directory).as_posix())

    def locations(self, ids: set[UUID] | None = None) -> dict[UUID, Path]:
        keys = {str(recipe_id) for recipe_id in ids} if ids is not None else None
        return {UUID(key): path for path, key in self._recipe_files(keys=keys)}

    def _existing_recipe(self, document: dict) -> Recipe:
        return self.contracts.recipe(document, existing=True)

    def get(self, recipe_id: UUID | str) -> Recipe:
        return self._get(recipe_id, self._existing_recipe)

    def get_for_edit(self, recipe_id: UUID | str) -> tuple[Recipe, str]:
        path = self.path(recipe_id)
        if not path.is_file():
            raise NotFound(f"recipe {recipe_id} not found")
        recipe, document = self._read(path, self._existing_recipe, key=uuid_name(recipe_id))
        return recipe, digest(json_bytes(document))

    def get_file(self, path: Path) -> Recipe:
        recipe, _ = self._read(path, self.contracts.recipe)
        return recipe

    def get_summary(self, recipe_id: UUID | str) -> RecipeSummary:
        return self._get(recipe_id, self.contracts.recipe_summary)

    def get_for_print(self, recipe_id: UUID | str, *, language: str | None = None) -> PrintableRecipe:
        return self._get(recipe_id, lambda data: self.contracts.printable_recipe(data, language=language, existing=True))

    def _get[T: Recipe | RecipeSummary](self, recipe_id: UUID | str, parse: Callable[[dict], T]) -> T:
        key = uuid_name(recipe_id)
        path = self.path(key)
        if not path.is_file():
            raise NotFound(f"recipe {key} not found")
        recipe, _ = self._read(path, parse, key=key)
        return recipe

    def _read[T: Recipe | RecipeSummary](
        self, path: Path, parse: Callable[[dict], T], *, key: str | None = None
    ) -> tuple[T, dict]:
        try:
            document = read_json(path)
            recipe = parse(document)
        except InvalidField as exc:
            raise InvalidField(f"{path.name}: {exc}", exc.path) from exc
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
        if key is not None and str(recipe.id) != key:
            raise CookbookError(f"record ID differs from filename {path.name}")
        return recipe, document

    def list(
        self, query: str = "", offset: int = 0, limit: int | None = None, *, filters: RecipeFilters | None = None,
        ids: set[UUID] | None = None,
    ) -> list[Recipe]:
        return self._list(query, offset, limit, self._existing_recipe, filters=filters, ids=ids)

    def list_summaries(
        self, query: str = "", offset: int = 0, limit: int | None = None, *, filters: RecipeFilters | None = None
    ) -> list[RecipeSummary]:
        return self._list(query, offset, limit, self.contracts.recipe_summary, filters=filters)

    def category_keys(self) -> list[str]:
        return sorted({
            category for _, document in self._search("", self.contracts.recipe_summary, None)
            if (category := _recipe_category(document)) and self.contracts.category_key.is_valid(category)
        })

    def list_browse(self, query: str, *, filters: RecipeFilters, ids: set[UUID] | None) -> list[RecipeBrowse]:
        return self._list(query, 0, None, self.contracts.recipe_browse, filters=filters, ids=ids)

    def browse_candidates(self, query: str, *, ids: set[UUID] | None) -> Iterator[RecipeBrowseCandidate]:
        for recipe, document in self._search(query, self.contracts.recipe_browse, ids):
            yield RecipeBrowseCandidate(recipe, document)

    def _list[T: Recipe | RecipeSummary](
        self, query: str, offset: int, limit: int | None, parse: Callable[[dict], T], *,
        filters: RecipeFilters | None = None, ids: set[UUID] | None = None,
    ) -> list[T]:
        if offset < 0 or (limit is not None and limit < 0):
            raise CookbookError("pagination values must be nonnegative")
        matches = [recipe for recipe, document in self._search(query, parse, ids)
                   if filters is None or _matches_metadata(document, filters)]
        return matches[offset:] if limit is None else matches[offset:offset + limit]

    def _search[T: Recipe | RecipeSummary](
        self, query: str, parse: Callable[[dict], T], ids: set[UUID] | None,
    ) -> Iterator[tuple[T, dict]]:
        query = query.casefold()
        for path, key in self._recipe_files():
            if ids is not None and UUID(key) not in ids:
                continue
            recipe, document = self._read(path, parse, key=key)
            if query in recipe.name.casefold():
                yield recipe, document

    def _recipe_files(self, *, keys: set[str] | None = None) -> Iterator[tuple[Path, str]]:
        seen = set()
        for path in sorted(self._recipe_paths("*.json", keys=keys), key=lambda entry: (entry.name.casefold(), entry)):
            suffix = path.stem.rsplit("--", 1)[-1]
            key = uuid_name(suffix)
            if suffix.lower() != key:
                raise CookbookError(f"expected a hyphenated UUID in recipe filename {path.name}")
            if key in seen:
                raise Conflict(f"multiple recipe files for {key}")
            seen.add(key)
            yield path, key

    def assign_courses(self, mapping: Mapping[str, str], *, dry_run: bool = False) -> dict:
        changes: dict[Path, bytes] = {}
        unmapped: dict[str, int] = {}
        with self.write_lock():
            for path, key in self._recipe_files():
                recipe, document = self._read(path, self._existing_recipe, key=key)
                category = recipe.classification.category
                if category is None or category not in mapping:
                    label = category if category is not None else "(unknown)"
                    unmapped[label] = unmapped.get(label, 0) + 1
                    continue
                course = mapping[category]
                if recipe.classification.course != (course,):
                    document["classification"]["course"] = [course]
                    self._existing_recipe(document)
                    changes[path] = json_bytes(document)
            if not dry_run:
                for path, data in changes.items():
                    atomic_write(path, data)
        return {"would_update" if dry_run else "updated": len(changes), "unmapped": unmapped}

    def write_lock(self) -> FileLock:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self._write_lock

    def _save(self, path: Path, record: dict, prior: Recipe | None = None) -> Recipe:
        recipe = self.contracts.recipe(record)
        recipe.check_publication(prior)
        atomic_write(path, json_bytes(recipe.document()))
        return recipe

    def create(self, recipe: Recipe, *, folder: Path | None = None) -> Recipe:
        with self.write_lock():
            directory = self.directory if folder is None else folder
            if folder is not None and folder not in self.folders():
                raise NotFound("The destination library folder is unavailable.")
            if self.path(recipe.id).exists():
                raise Conflict(f"recipe ID {recipe.id} already exists")
            require_unique_name(recipe.name, "name", "recipe", (path for path, _ in self._recipe_files()))
            now = datetime.now(timezone.utc).isoformat()
            prefix = f"{recipe.slug[:100]}--" if recipe.slug else ""
            path = within(directory, f"{prefix}{recipe.id}.json")
            return self._save(path, {**recipe.document(), "created_at": now, "updated_at": now})

    def update(self, recipe: Recipe, *, expected_token: str | None = None) -> Recipe:
        with self.write_lock():
            old, token = self.get_for_edit(recipe.id)
            if expected_token is not None and expected_token != token:
                raise Conflict("This recipe changed on disk. Reload it before saving.")
            if name_key(old.name) != name_key(recipe.name):
                require_unique_name(recipe.name, "name", "recipe", (
                    path for path, key in self._recipe_files() if key != str(recipe.id)
                ))
            return self._save(self.path(recipe.id), {
                **recipe.document(), "created_at": old.document()["created_at"],
                "updated_at": datetime.now(timezone.utc).isoformat()
            }, old)

    def delete(self, recipe_id: UUID | str) -> None:
        with self.write_lock():
            self.get(recipe_id)
            self.path(recipe_id).unlink()
