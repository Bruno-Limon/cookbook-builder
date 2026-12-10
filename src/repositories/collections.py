from pathlib import Path
from uuid import UUID

from filelock import FileLock

from src.models.collection import Collection
from src.models.recipe import Conflict, CookbookError, NotFound
from src.repositories.contracts import Contracts
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, read_json, within


class CollectionRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def path(self, collection_id: UUID) -> Path:
        return within(self.directory, f"{collection_id}.json")

    def write_lock(self) -> FileLock:
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(self.directory / ".write.lock", timeout=10)

    def _read(self, path: Path) -> Collection:
        try:
            collection = self.contracts.collection(read_json(path))
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
        if path.name != f"{collection.id}.json":
            raise Conflict(f"library ID differs from filename {path.name}")
        return collection

    def get(self, collection_id: UUID) -> Collection:
        path = self.path(collection_id)
        if not path.is_file():
            raise NotFound(f"library {collection_id} not found")
        return self._read(path)

    def list(self) -> list[Collection]:
        collections = [self._read(within(self.directory, path.name)) for path in self.directory.glob("*.json")]
        return sorted(collections, key=lambda collection: (collection.name.casefold(), collection.id))

    def save(self, collection: Collection, *, expected_token: str | None = None) -> None:
        content = json_bytes(collection.document())
        if len(content) > MAX_JSON_BYTES:
            raise CookbookError("the library exceeds the JSON size limit")
        with self.write_lock():
            path = self.path(collection.id)
            if expected_token is None:
                if path.exists():
                    raise Conflict(f"library {collection.id} already exists")
            elif digest(json_bytes(self.get(collection.id).document())) != expected_token:
                raise Conflict("This library changed on disk. Reload it before saving.")
            atomic_write(path, content, replace=expected_token is not None)
