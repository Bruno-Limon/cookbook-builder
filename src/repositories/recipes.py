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
        key = uuid_name(recipe_id)
        filename = key + ".json"
        matches = [path for path in self.directory.glob(f"*{filename}", case_sensitive=False)
                   if path.name.lower() == filename or path.name.lower().endswith("--" + filename)]
        if len(matches) > 1:
            raise Conflict(f"multiple recipe files for {key}")
        return within(self.directory, matches[0].name if matches else filename)

    def get(self, recipe_id: UUID | str) -> Recipe:
        key = uuid_name(recipe_id)
        path = self.path(key)
        if not path.is_file():
            raise NotFound(f"recipe {key} not found")
        return self._read(path, key)

    def _read(self, path: Path, key: str) -> Recipe:
        recipe = self.contracts.recipe(read_json(path))
        if str(recipe.id) != key:
            raise CookbookError(f"record ID differs from filename {path.name}")
        return recipe

    def list(self, query: str = "", offset: int = 0, limit: int | None = None) -> list[Recipe]:
        if offset < 0 or (limit is not None and limit < 0):
            raise CookbookError("pagination values must be nonnegative")
        matches = []
        seen = set()
        for path in sorted(self.directory.glob("*.json", case_sensitive=False)):
            suffix = path.stem.rsplit("--", 1)[-1]
            key = uuid_name(suffix)
            if suffix.lower() != key:
                raise CookbookError(f"expected a hyphenated UUID in recipe filename {path.name}")
            if key in seen:
                raise Conflict(f"multiple recipe files for {key}")
            seen.add(key)
            recipe = self._read(within(self.directory, path.name), key)
            if query.casefold() in recipe.name.casefold():
                matches.append(recipe)
        return matches[offset:] if limit is None else matches[offset:offset + limit]

    def _lock(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(self.directory / ".write.lock", timeout=10)

    def _save(self, path: Path, record: dict, prior: Recipe | None = None) -> Recipe:
        recipe = self.contracts.recipe(record)
        recipe.check_publication(prior)
        atomic_write(path, json_bytes(recipe.document()))
        return recipe

    def create(self, recipe: Recipe) -> Recipe:
        with self._lock():
            if self.path(recipe.id).exists():
                raise Conflict(f"recipe ID {recipe.id} already exists")
            now = datetime.now(timezone.utc).isoformat()
            prefix = f"{recipe.slug[:100]}--" if recipe.slug else ""
            path = within(self.directory, f"{prefix}{recipe.id}.json")
            return self._save(path, {**recipe.document(), "created_at": now, "updated_at": now})

    def update(self, recipe: Recipe) -> Recipe:
        with self._lock():
            old = self.get(recipe.id)
            return self._save(self.path(recipe.id), {
                **recipe.document(), "created_at": old.document()["created_at"],
                "updated_at": datetime.now(timezone.utc).isoformat()
            }, old)

    def delete(self, recipe_id: UUID | str) -> None:
        with self._lock():
            self.get(recipe_id)
            self.path(recipe_id).unlink()
