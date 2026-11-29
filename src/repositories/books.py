from pathlib import Path

from filelock import FileLock

from src.models.recipe import Book, Conflict
from src.repositories.contracts import Contracts
from src.repositories.files import atomic_write, json_bytes, read_json, uuid_name, within


class BookRepository:
    def __init__(self, directory: Path, contracts: Contracts):
        self.directory = directory
        self.contracts = contracts

    def create(self, book: Book) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = within(self.directory, uuid_name(book.id) + ".json")
        with FileLock(self.directory / ".write.lock", timeout=10):
            if path.exists():
                raise Conflict(f"cookbook {book.id} already exists")
            atomic_write(path, json_bytes(book.document()))

    def get(self, book_id: str) -> Book:
        book = self.contracts.book(read_json(within(self.directory, uuid_name(book_id) + ".json")))
        if str(book.id) != uuid_name(book_id):
            raise Conflict("cookbook ID differs from filename")
        return book
