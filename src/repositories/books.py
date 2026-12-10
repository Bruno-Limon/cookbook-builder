import os
from pathlib import Path

from filelock import FileLock

from src.models.recipe import Book, Conflict, CookbookError, NotFound
from src.repositories.contracts import Contracts
from src.repositories.files import (
    MAX_JSON_BYTES, atomic_write, digest, filename_slug, json_bytes, name_key, read_json, require_unique_name,
    uuid_json_path, uuid_name, within,
)


class BookRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def create(self, book: Book) -> None:
        content = self._content(book)
        with self.write_lock():
            existing = uuid_json_path(self.directory, book.id, "cookbook")
            if existing.exists() or self._find_by_contents(str(book.id)) is not None:
                raise Conflict(f"cookbook {book.id} already exists")
            require_unique_name(book.title, "title", "cookbook", self._paths())
            label = filename_slug(book.title, fallback="cookbook")
            suffix = f"--{book.id}.json"
            if os.name == "nt":
                # Windows reserves one of the 260 UTF-16 path units for the terminator.
                suffix_path = self.directory.resolve() / suffix
                available = 259 - len(str(suffix_path).encode("utf-16-le")) // 2
                label = label[:max(1, available)].rstrip("-")
            path = within(self.directory, label + suffix)
            atomic_write(path, content)

    def write_lock(self) -> FileLock:
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(self.directory / ".write.lock", timeout=10)

    @staticmethod
    def _content(book: Book) -> bytes:
        content = json_bytes(book.document())
        if len(content) > MAX_JSON_BYTES:
            raise CookbookError(f"cookbook exceeds the {MAX_JSON_BYTES}-byte JSON size limit")
        return content

    def path(self, book_id: str) -> Path:
        key = uuid_name(book_id)
        path = uuid_json_path(self.directory, key, "cookbook")
        if not path.is_file():
            match = self._find_by_contents(key)
            if match is None:
                raise NotFound(f"cookbook {key} not found")
            path = match
        return path

    def get(self, book_id: str) -> Book:
        return self._get_matching(self.path(book_id), uuid_name(book_id))

    def _get_matching(self, path: Path, key: str) -> Book:
        book = self.get_file(path)
        if str(book.id) != key:
            raise Conflict(f"cookbook ID differs from filename {path.name}")
        return book

    def _paths(self):
        return (within(self.directory, entry.name) for entry in self.directory.glob("*.json", case_sensitive=False))

    def list(self) -> list[Book]:
        books = {}
        for path in self._paths():
            book = self.get_file(path)
            if book.id in books:
                raise Conflict(f"multiple cookbook files for {book.id}")
            books[book.id] = book
        return sorted(books.values(), key=lambda book: (book.title.casefold(), book.id))

    def update(self, book: Book, *, expected_token: str) -> None:
        content = self._content(book)
        with self.write_lock():
            key = str(book.id)
            path = self.path(key)
            current = self._get_matching(path, key)
            if digest(self._content(current)) != expected_token:
                raise Conflict("This cookbook changed on disk. Reload it before saving.")
            if name_key(current.title) != name_key(book.title):
                require_unique_name(book.title, "title", "cookbook", (entry for entry in self._paths() if entry != path))
            atomic_write(path, content)

    def delete(self, book_id: str) -> None:
        key = uuid_name(book_id)
        if not self.directory.is_dir():
            raise NotFound(f"cookbook {key} not found")
        with self.write_lock():
            path = self.path(key)
            try:
                self._get_matching(path, key)
                # Check for duplicate IDs in hand-named files as well as UUID filenames.
                self._find_by_contents(key)
                path.unlink()
            except FileNotFoundError as exc:
                raise NotFound(f"cookbook {key} not found") from exc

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
