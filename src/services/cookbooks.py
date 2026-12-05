from uuid import uuid4

from src.models.recipe import Book, CookbookError, PrintableRecipe
from src.renderers.classic import ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, Asset
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.services.library import Library


class CookbookBuilder:
    def __init__(self, library: Library, books: BookRepository, contracts: Contracts):
        self.library = library
        self.books = books
        self.contracts = contracts

    def define(self, title: str, ids: list[str], copies: int) -> Book:
        if copies < 1 or not ids or len(ids) * copies > 300:
            raise CookbookError("select between 1 and 300 recipe placements")
        entries = [str(self.library.recipes.get_summary(recipe_id).id) for recipe_id in ids]
        book = self.contracts.book({"id": str(uuid4()), "title": title, "entries": entries * copies})
        self.books.create(book)
        return book

    def _print_card(self, recipe: PrintableRecipe, inventory: dict[str, Asset]) -> PrintCard:
        primary = recipe.primary
        if primary is None:
            raise CookbookError(f"{recipe.name}: select and optimize a primary photo before printing")
        assets = self.library.assets
        portrait = assets.resolve(primary.asset_id, PORTRAIT, inventory=inventory)
        flags, icons = assets.card_symbols(recipe.origins, recipe.source.symbols, inventory=inventory,
                                           vegetarian=recipe.dietary.vegetarian)
        return PrintCard(recipe, portrait, primary.alt_text, flags, icons)

    def build_card(self, recipe_id: str, renderer: ClassicRenderer) -> bytes:
        recipe = self.library.recipes.get_for_print(recipe_id)
        return renderer.render(recipe.name, [self._print_card(recipe, self.library.assets.inventory())], single=True)

    def build(self, book: Book, renderer: ClassicRenderer) -> bytes:
        cards, ordered = {}, []
        inventory = self.library.assets.inventory()
        for recipe_id in book.entries:
            if recipe_id not in cards:
                cards[recipe_id] = self._print_card(self.library.recipes.get_for_print(recipe_id), inventory)
            ordered.append(cards[recipe_id])
        return renderer.render(book.title, ordered)
