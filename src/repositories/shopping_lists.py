"""Store independent shopping-list snapshots and their checked items in a local space."""
from pathlib import Path
from uuid import UUID

from filelock import FileLock

from src.models.recipe import Conflict, CookbookError, NotFound
from src.models.shopping_list import PantryStaples, ShoppingList
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, parse_json, read_bytes, within


class ShoppingListRepository:
    def __init__(self, data_directory: Path):
        self.directory = within(data_directory, "shopping-lists")
        self.pantry_path = within(data_directory, "pantry-staples.json")

    def _lock(self) -> FileLock:
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(within(self.directory, ".write.lock"), timeout=10)

    def _path(self, list_id: UUID) -> Path:
        return within(self.directory, f"{list_id}.json")

    def get(self, list_id: UUID) -> tuple[ShoppingList, str]:
        path = self._path(list_id)
        try:
            data = read_bytes(path, MAX_JSON_BYTES)
        except FileNotFoundError as error:
            raise NotFound(f"shopping list {list_id} not found") from error
        try:
            record = ShoppingList.model_validate(parse_json(data, path.name))
        except ValueError as error:
            raise CookbookError(f"{path.name}: {error}") from error
        if record.id != list_id:
            raise Conflict(f"Shopping list ID differs from filename {path.name}.")
        return record, digest(data)

    def list(self) -> list[tuple[ShoppingList, str]]:
        if not self.directory.is_dir():
            return []
        with self._lock():
            records = []
            for path in self.directory.glob("*.json"):
                try:
                    list_id = UUID(path.stem)
                except ValueError as error:
                    raise CookbookError(f"{path.name}: expected a shopping list UUID filename") from error
                records.append(self.get(list_id))
        return sorted(records, key=lambda saved: (saved[0].created_at, saved[0].id), reverse=True)

    def read_pantry(self) -> tuple[PantryStaples, str | None]:
        try:
            data = read_bytes(self.pantry_path, MAX_JSON_BYTES)
        except FileNotFoundError:
            return PantryStaples(), None
        try:
            return PantryStaples.model_validate(parse_json(data, self.pantry_path.name)), digest(data)
        except ValueError as error:
            raise CookbookError(f"{self.pantry_path.name}: {error}") from error

    def save_pantry(self, pantry: PantryStaples, token: str | None) -> str:
        data = json_bytes(pantry.model_dump(mode="json"))
        if len(data) > MAX_JSON_BYTES:
            raise CookbookError("The pantry staples exceed their storage limit.")
        with self._lock():
            _, current = self.read_pantry()
            if token != current:
                raise Conflict("The pantry staples changed since they were opened. Reload them before saving.")
            atomic_write(self.pantry_path, data)
        return digest(data)

    def _write(self, record: ShoppingList, *, replace: bool = True) -> str:
        data = json_bytes(record.model_dump(mode="json"))
        if len(data) > MAX_JSON_BYTES:
            raise CookbookError("The shopping list exceeds its storage limit.")
        atomic_write(self._path(record.id), data, replace=replace)
        return digest(data)

    @staticmethod
    def _check_token(current: str, expected: str) -> None:
        if current != expected:
            raise Conflict("The shopping list changed since it was opened. Reload it before saving.")

    def save(self, record: ShoppingList, token: str | None = None) -> str:
        with self._lock():
            if token is None:
                if self._path(record.id).exists():
                    raise Conflict(f"shopping list {record.id} already exists")
            else:
                _, current = self.get(record.id)
                self._check_token(current, token)
            return self._write(record, replace=token is not None)

    def check_item(self, list_id: UUID, item_id: UUID, checked: bool, token: str) -> tuple[ShoppingList, str]:
        with self._lock():
            record, current = self.get(list_id)
            self._check_token(current, token)
            if not any(item.id == item_id for item in record.items):
                raise NotFound(f"shopping item {item_id} not found")
            items = tuple(item.model_copy(update={"checked": checked}) if item.id == item_id else item for item in record.items)
            if items == record.items:
                return record, current
            updated = record.model_copy(update={"items": items})
            return updated, self._write(updated)

    def delete(self, list_id: UUID, token: str) -> None:
        with self._lock():
            _, current = self.get(list_id)
            self._check_token(current, token)
            self._path(list_id).unlink()
