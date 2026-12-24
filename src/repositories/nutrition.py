"""Read and edit the per-space nutrition catalog under a single file lock."""
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4

from filelock import FileLock
from pydantic import ValidationError

from src.models.nutrition import FoodCatalog, FoodEntry, FoodInput
from src.models.recipe import Conflict, CookbookError, NotFound
from src.repositories.files import atomic_write, digest, json_bytes, name_key, parse_json, read_bytes, within

MAX_CATALOG_BYTES = 32 * 1024 * 1024


def _food_name(entry: FoodInput) -> tuple[str, str]:
    return name_key(entry.name), name_key(entry.form or "")


def food_token(entry: FoodEntry) -> str:
    fields = entry.model_dump(mode="json")
    if not entry.as_purchased:
        fields.pop("as_purchased")
    if entry.grams_per_ml is None:
        fields.pop("grams_per_ml")
    if not entry.grams_per_unit:
        fields.pop("grams_per_unit")
    return digest(json_bytes(fields))


@dataclass(frozen=True)
class FoodSnapshot:
    entries: Mapping[str, FoodEntry]
    token: str | None = None


class JsonFoodRepository:
    def __init__(self, data_directory: Path):
        self.path = within(data_directory, "nutrition-catalog.json")
        self._lock = FileLock(within(data_directory, ".nutrition-catalog.lock"), timeout=10)
        self._catalog_snapshot = lru_cache(maxsize=1)(self._read_snapshot)

    def _read(self) -> FoodCatalog:
        try:
            return self._parse(read_bytes(self.path, MAX_CATALOG_BYTES))
        except FileNotFoundError:
            return FoodCatalog()

    def _parse(self, data: bytes) -> FoodCatalog:
        try:
            return FoodCatalog.model_validate(parse_json(data, self.path.name))
        except ValidationError as exc:
            issue = exc.errors(include_input=False)[0]
            location = ".".join(map(str, issue["loc"]))
            raise CookbookError(f"{self.path.name}: {location or 'catalog'}: {issue['msg']}") from exc
        except ValueError as exc:
            raise CookbookError(f"{self.path.name}: {exc}") from exc

    def _read_snapshot(self, _version: tuple[int, int, int, int]) -> FoodSnapshot:
        try:
            data = read_bytes(self.path, MAX_CATALOG_BYTES)
        except FileNotFoundError:
            return FoodSnapshot(MappingProxyType({}))
        return FoodSnapshot(MappingProxyType({entry.id: entry for entry in self._parse(data).entries}), digest(data))

    def snapshot(self) -> FoodSnapshot:
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            return FoodSnapshot(MappingProxyType({}))
        return self._catalog_snapshot((stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino))

    def _write(self, entries: tuple[FoodEntry, ...]) -> None:
        catalog = FoodCatalog(entries=tuple(sorted(entries, key=_food_name)))
        document = catalog.model_dump(mode="json")
        for entry in document["entries"]:
            if not entry["as_purchased"]:
                entry.pop("as_purchased")
            if not entry["grams_per_unit"]:
                entry.pop("grams_per_unit")
        data = json_bytes(document)
        if len(data) > MAX_CATALOG_BYTES:
            raise CookbookError("The food catalog exceeds its storage limit.")
        atomic_write(self.path, data)

    def list(self) -> tuple[FoodEntry, ...]:
        return tuple(sorted(self.snapshot().entries.values(), key=_food_name))

    @staticmethod
    def _require(entries: tuple[FoodEntry, ...], food_id: str, token: str | None = None) -> FoodEntry:
        entry = next((item for item in entries if item.id == food_id), None)
        if entry is None:
            raise NotFound("This food entry does not exist.")
        if token is not None and food_token(entry) != token:
            raise Conflict("This food entry changed on disk. Reopen it before making changes.")
        return entry

    @staticmethod
    def _unique(entries: tuple[FoodEntry, ...], entry: FoodEntry) -> None:
        if any(other.id != entry.id and _food_name(other) == _food_name(entry) for other in entries):
            raise Conflict("A food with this name and form already exists.")

    def get(self, food_id: str) -> FoodEntry:
        return self._require(self._read().entries, food_id)

    def get_many(self, food_ids: tuple[str, ...]) -> tuple[FoodEntry, ...]:
        entries = self._read().entries
        return tuple(self._require(entries, food_id) for food_id in food_ids)

    def create(self, details: FoodInput) -> FoodEntry:
        entry = FoodEntry(**details.model_dump(), id=str(uuid4()), match="manual")
        with self._lock:
            entries = self._read().entries
            self._unique(entries, entry)
            self._write((*entries, entry))
        return entry

    def update(self, food_id: str, details: FoodInput, *, token: str) -> FoodEntry:
        with self._lock:
            entries = self._read().entries
            previous = self._require(entries, food_id, token)
            amounts = previous.nutrients.amounts()
            edits = {key for key, value in details.nutrients.amounts().items() if amounts[key] != value}
            match = previous.match if details.references == previous.references else "manual"
            fields = details.model_dump()
            if "as_purchased" not in details.model_fields_set:
                fields["as_purchased"] = previous.as_purchased
            if "grams_per_ml" not in details.model_fields_set:
                fields["grams_per_ml"] = previous.grams_per_ml
            if "grams_per_unit" not in details.model_fields_set:
                fields["grams_per_unit"] = previous.grams_per_unit
            entry = FoodEntry(
                **fields, id=food_id, match=match,
                edited_nutrients=tuple(sorted(set(previous.edited_nutrients) | edits)),
            )
            self._unique(entries, entry)
            self._write(tuple(entry if other.id == food_id else other for other in entries))
        return entry

    def delete(self, food_id: str, *, token: str) -> None:
        self.delete_many({food_id: token})

    def delete_many(self, tokens: Mapping[str, str]) -> None:
        if not tokens:
            raise CookbookError("Choose at least one ingredient to delete.")
        with self._lock:
            entries = self._read().entries
            for food_id, token in tokens.items():
                self._require(entries, food_id, token)
            self._write(tuple(entry for entry in entries if entry.id not in tokens))
