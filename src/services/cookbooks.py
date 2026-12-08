from collections.abc import Iterator
from uuid import UUID, uuid4

from src.models.recipe import Book, CookbookError, NotFound, PrintableRecipe, RecipeFilters, RecipeSummary
from src.renderers.classic import ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, Asset
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.repositories.files import MAX_JSON_BYTES
from src.services.library import Library


class CookbookBuilder:
    def __init__(self, library: Library, books: BookRepository, contracts: Contracts):
        self.library = library
        self.books = books
        self.contracts = contracts

    def define(self, title: str, ids: list[str], copies: int) -> Book:
        recipes = [self.library.recipes.get_summary(recipe_id) for recipe_id in ids]
        return self._save_definition(title, recipes, copies)

    def define_matching(self, title: str, query: str, filters: RecipeFilters, copies: int) -> Book:
        recipes = self.library.recipes.list_summaries(query, filters=filters)
        return self._save_definition(title, recipes, copies)

    def _save_definition(self, title: str, recipes: list[RecipeSummary], copies: int) -> Book:
        if copies < 1:
            raise CookbookError("copies must be at least 1")
        if not recipes:
            raise CookbookError("no recipes match the selection")
        # A canonical UUID takes at least 36 bytes in JSON.
        if len(recipes) * copies * 36 > MAX_JSON_BYTES:
            raise CookbookError(f"cookbook exceeds the {MAX_JSON_BYTES}-byte JSON size limit")
        entries = [str(recipe.id) for recipe in recipes]
        book = self.contracts.book({"id": str(uuid4()), "title": title, "entries": entries * copies})
        self.books.create(book)
        return book

    def _print_card(self, recipe: PrintableRecipe, inventory: dict[str, Asset], *, require_photo: bool) -> PrintCard:
        primary = recipe.primary
        assets = self.library.assets
        portrait = None
        if primary is not None:
            try:
                portrait = assets.resolve(primary.asset_id, PORTRAIT, inventory=inventory)
            except (NotFound, FileNotFoundError):
                if require_photo:
                    raise
        elif require_photo:
            raise CookbookError(f"{recipe.name}: select and optimize a primary photo before printing")
        flags, icons = assets.card_symbols(recipe.origins, recipe.source.symbols, inventory=inventory,
                                           vegetarian=recipe.dietary.vegetarian)
        return PrintCard(recipe, portrait, primary.alt_text if primary else None, flags, icons)

    def build_card(self, recipe_id: str, renderer: ClassicRenderer) -> bytes:
        recipe = self.library.recipes.get_for_print(recipe_id)
        card = self._print_card(recipe, self.library.assets.inventory(), require_photo=True)
        return renderer.render(recipe.name, [card], single=True)

    def build(self, book: Book, renderer: ClassicRenderer) -> bytes:
        inventory = self.library.assets.inventory()

        def ordered_cards() -> Iterator[PrintCard]:
            recipes: dict[UUID, PrintableRecipe] = {}
            for recipe_id in book.entries:
                if recipe_id not in recipes:
                    recipes[recipe_id] = self.library.recipes.get_for_print(recipe_id)
                yield self._print_card(recipes[recipe_id], inventory, require_photo=False)

        return renderer.render(book.title, ordered_cards())
