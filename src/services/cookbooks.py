from uuid import uuid4

from src.models.recipe import Book, Conflict, CookbookError
from src.renderers.classic import ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, SYMBOL
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.repositories.files import digest, json_bytes
from src.services.library import Library


class CookbookBuilder:
    def __init__(self, library: Library, books: BookRepository, contracts: Contracts):
        self.library = library
        self.books = books
        self.contracts = contracts

    def define(self, title: str, ids: list[str], copies: int) -> Book:
        if copies < 1 or not ids or len(ids) * copies > 300:
            raise CookbookError("select between 1 and 300 recipe placements")
        entries = []
        for recipe_id in ids:
            recipe = self.library.recipes.get(recipe_id)
            entries.append({"recipe_id": str(recipe.id), "revision": recipe.revision})
        book = self.contracts.book({"schema_version": 1, "id": str(uuid4()), "title": title,
                                    "template": "classic-v1", "entries": entries * copies})
        self.books.create(book)
        return book

    def build(self, book: Book, renderer: ClassicRenderer) -> dict[str, bytes]:
        cards, snapshot, ordered = {}, {}, []
        for entry in book.entries:
            if entry.recipe_id not in cards:
                recipe = self.library.recipes.get(entry.recipe_id)
                if not recipe.primary:
                    raise CookbookError(f"{recipe.name}: select and optimize a primary photo before printing")
                portrait = self.library.assets.resolve(recipe.primary.asset_id, PORTRAIT)
                marks = tuple(self.library.assets.resolve(mark, SYMBOL) for mark in recipe.source.symbols)
                cards[recipe.id] = PrintCard(recipe, portrait, marks)
                snapshot[str(recipe.id)] = {"revision": recipe.revision, "recipe_sha256": digest(json_bytes(recipe.document())),
                                            "status": recipe.status, "portrait": portrait.metadata.document(),
                                            "symbols": [mark.metadata.document() for mark in marks]}
            card = cards[entry.recipe_id]
            if card.recipe.revision != entry.revision:
                raise Conflict(f"{card.recipe.name}: book pins revision {entry.revision}, library has {card.recipe.revision}")
            ordered.append(card)
        artifacts, details = renderer.render(book.title, ordered)
        receipt = {"kind": "local-proof", "book": book.document(), "recipes": snapshot, **details,
                   "files": {name: digest(data) for name, data in artifacts.items()}}
        artifacts["edition.json"] = json_bytes(receipt)
        return artifacts
