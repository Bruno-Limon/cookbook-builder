from pathlib import Path

from filelock import FileLock

from src.models.recipe import Book, Conflict, CookbookError
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes, read_json, uuid_json_path, uuid_name


class BookRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def create(self, book: Book) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with FileLock(self.directory / ".write.lock", timeout=10):
            path = uuid_json_path(self.directory, book.id, "cookbook")
            if path.exists():
                raise Conflict(f"cookbook {book.id} already exists")
            atomic_write(path, json_bytes(book.document()))

    def get(self, book_id: str) -> Book:
        key = uuid_name(book_id)
        path = uuid_json_path(self.directory, key, "cookbook")
        book = self.get_file(path)
        if str(book.id) != key:
            raise Conflict(f"cookbook ID differs from filename {path.name}")
        return book

    def get_file(self, path: Path) -> Book:
        try:
            return self.contracts.book(read_json(path))
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
