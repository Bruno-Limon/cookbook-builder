from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from filelock import FileLock

from src.models.recipe import Conflict, CookbookError, NotFound, Recipe
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes, read_json, uuid_name, within


class JsonRecipeRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def path(self, recipe_id: UUID | str) -> Path:
        return within(self.directory, uuid_name(recipe_id) + ".json")

    def get(self, recipe_id: UUID | str) -> Recipe:
        path = self.path(recipe_id)
        if not path.is_file():
            raise NotFound(f"recipe {recipe_id} not found")
        recipe = self.contracts.recipe(read_json(path))
        if str(recipe.id) != path.stem:
            raise CookbookError(f"record ID differs from filename {path.name}")
        return recipe

    def list(self, query: str = "", offset: int = 0, limit: int | None = None) -> list[Recipe]:
        if offset < 0 or (limit is not None and limit < 0):
            raise CookbookError("pagination values must be nonnegative")
        records = (self.get(p.stem) for p in sorted(self.directory.glob("*.json")))
        matches = [r for r in records if query.casefold() in r.name.casefold()]
        return matches[offset:] if limit is None else matches[offset:offset + limit]

    def _lock(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(self.directory / ".write.lock", timeout=10)

    def _save(self, record: dict) -> Recipe:
        recipe = self.contracts.recipe(record)
        atomic_write(self.path(recipe.id), json_bytes(recipe.document()))
        return recipe

    def create(self, recipe: Recipe, *, import_draft: bool = False, allow_same_title: bool = False) -> Recipe:
        with self._lock():
            if import_draft:
                if recipe.status != "draft":
                    raise CookbookError("imports must enter the library as drafts")
                records = self.list()
                for existing in records:
                    if recipe.source.locator and existing.source.locator == recipe.source.locator:
                        return existing
                if not allow_same_title and any(r.name.casefold() == recipe.name.casefold() for r in records):
                    raise Conflict("same-title candidate exists; review before allowing a separate recipe")
            if self.path(recipe.id).exists():
                raise Conflict(f"recipe ID {recipe.id} already exists")
            if recipe.revision != 1:
                raise Conflict("new recipes must start at revision 1")
            now = datetime.now(timezone.utc).isoformat()
            return self._save({**recipe.document(), "created_at": now, "updated_at": now})

    def update(self, recipe: Recipe, expected_revision: int) -> Recipe:
        with self._lock():
            old = self.get(recipe.id)
            if old.revision != expected_revision or recipe.revision != expected_revision:
                raise Conflict(f"revision conflict: current revision is {old.revision}")
            return self._save({**recipe.document(), "revision": old.revision + 1,
                               "created_at": old.document()["created_at"],
                               "updated_at": datetime.now(timezone.utc).isoformat()})

    def delete(self, recipe_id: UUID | str, expected_revision: int) -> None:
        with self._lock():
            old = self.get(recipe_id)
            if old.revision != expected_revision:
                raise Conflict(f"revision conflict: current revision is {old.revision}")
            self.path(recipe_id).unlink()
