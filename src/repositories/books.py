import os
from pathlib import Path

from filelock import FileLock

from src.models.recipe import Book, Conflict, CookbookError, NotFound
from src.repositories.contracts import Contracts
from src.repositories.files import (
    MAX_JSON_BYTES, atomic_write, filename_slug, json_bytes, read_json, uuid_json_path, uuid_name, within,
)


class BookRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def create(self, book: Book) -> None:
        content = json_bytes(book.document())
        if len(content) > MAX_JSON_BYTES:
            raise CookbookError(f"cookbook exceeds the {MAX_JSON_BYTES}-byte JSON size limit")
        self.directory.mkdir(parents=True, exist_ok=True)
        with FileLock(self.directory / ".write.lock", timeout=10):
            existing = uuid_json_path(self.directory, book.id, "cookbook")
            if existing.exists() or self._find_by_contents(str(book.id)) is not None:
                raise Conflict(f"cookbook {book.id} already exists")
            label = filename_slug(book.title, fallback="cookbook")
            suffix = f"--{book.id}.json"
            if os.name == "nt":
                # Windows reserves one of the 260 UTF-16 path units for the terminator.
                suffix_path = self.directory.resolve() / suffix
                available = 259 - len(str(suffix_path).encode("utf-16-le")) // 2
                label = label[:max(1, available)].rstrip("-")
            path = within(self.directory, label + suffix)
            atomic_write(path, content)

    def get(self, book_id: str) -> Book:
        key = uuid_name(book_id)
        path = uuid_json_path(self.directory, key, "cookbook")
        if not path.is_file():
            match = self._find_by_contents(key)
            if match is None:
                raise NotFound(f"cookbook {key} not found")
            path = match
        book = self.get_file(path)
        if str(book.id) != key:
            raise Conflict(f"cookbook ID differs from filename {path.name}")
        return book

    def _find_by_contents(self, key: str) -> Path | None:
        match = None
        for candidate in self.directory.glob("*.json", case_sensitive=False):
            try:
                path = within(self.directory, candidate.name)
                file_id = uuid_name(read_json(path).get("id"))
            except (ValueError, OSError):
                # Lookup by contents requires a readable JSON record with a UUID.
                continue
            if file_id == key:
                if match is not None:
                    raise Conflict(f"multiple cookbook files for {key}")
                match = path
        return match

    def get_file(self, path: Path) -> Book:
        try:
            return self.contracts.book(read_json(path))
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
