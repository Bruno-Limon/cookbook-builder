from collections.abc import Iterator
from uuid import UUID, uuid4

from src.models.card_design import CardDesign
from src.models.recipe import (
    Book, CookbookError, MissingTranslation, NotFound, PrintableRecipe, RecipeFilters, RecipePrintText, RecipeSummary,
)
from src.renderers.classic import ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, Asset
from src.repositories.books import BookRepository
from src.repositories.card_settings import CardSettingsRepository
from src.repositories.contracts import Contracts
from src.repositories.files import MAX_JSON_BYTES
from src.services.library import Library


class CookbookBuilder:
    def __init__(self, library: Library, books: BookRepository, contracts: Contracts,
                 settings: CardSettingsRepository):
        self.library = library
        self.books = books
        self.contracts = contracts
        self.settings = settings

    def define(self, title: str, ids: list[str], copies: int) -> Book:
        with self.library.recipes.write_lock():
            recipes = [self.library.recipes.get_summary(recipe_id) for recipe_id in ids]
            return self._save_definition(title, recipes, copies)

    def define_matching(self, title: str, query: str, filters: RecipeFilters, copies: int) -> Book:
        with self.library.recipes.write_lock():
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

    def save(self, book: Book, *, expected_token: str | None = None) -> None:
        if expected_token is None and not book.entries:
            raise CookbookError("Choose at least one recipe for the new cookbook.")
        with self.library.recipes.write_lock():
            for recipe_id in dict.fromkeys(book.entries):
                self.library.recipes.get_summary(recipe_id)
            if expected_token is None:
                self.books.create(book)
            else:
                self.books.update(book, expected_token=expected_token)

    def _recipe_for_print(
        self, recipe_id: UUID | str, language: str | None
    ) -> tuple[PrintableRecipe, RecipePrintText]:
        recipe = self.library.recipes.get_for_print(recipe_id, language=language)
        try:
            return recipe, recipe.print_text(language)
        except MissingTranslation as exc:
            filename = self.library.recipes.path(recipe.id).name
            raise MissingTranslation(exc.language, [f"{filename}: {detail}" for detail in exc.details]) from exc

    def _print_card(
        self, recipe: PrintableRecipe, text: RecipePrintText, inventory: dict[str, Asset], *,
        require_photo: bool, design: CardDesign, palette: dict[str, str],
    ) -> PrintCard:
        photo = recipe.images[0] if recipe.images else None
        assets = self.library.assets
        portrait = None
        if photo is not None:
            try:
                portrait = assets.resolve(photo.asset_id, PORTRAIT, inventory=inventory)
            except (NotFound, FileNotFoundError):
                if require_photo:
                    raise
        elif require_photo:
            raise CookbookError(f"{recipe.name}: select and optimize a photo before printing")
        flags, icons = assets.card_artwork(recipe.origins, recipe.icons, inventory=inventory,
                                           dietary=recipe.dietary, region_labels=text.region_labels)
        translated = text.language is not None and text.language.lower() != (recipe.language or "").lower()
        photo_alt = photo.alt_text if photo and not translated else None
        return PrintCard(recipe, portrait, photo_alt, flags, icons, text=text, design=design, course_colors=palette)

    def build_card(self, recipe_id: str, renderer: ClassicRenderer, *, language: str | None = None) -> bytes:
        recipe, text = self._recipe_for_print(recipe_id, language)
        settings = self.settings.read()
        card = self._print_card(recipe, text, self.library.assets.inventory(), require_photo=True,
                                design=settings.recipes.get(recipe.id, CardDesign()), palette=settings.palette())
        return renderer.render(text.name, [card], single=True)

    def build(self, book: Book, renderer: ClassicRenderer, *, language: str | None = None) -> bytes:
        return renderer.render(book.title, self._ordered_cards(book, language))

    def preview_card(
        self, recipe: PrintableRecipe, renderer: ClassicRenderer, *, design: CardDesign | None = None,
    ) -> tuple[str, bool, int]:
        settings = self.settings.read()
        card = self._print_card(recipe, recipe.print_text(), self.library.assets.inventory(), require_photo=False,
                                design=design or settings.recipes.get(recipe.id, CardDesign()), palette=settings.palette())
        html, height = renderer.preview_card(card)
        return html, card.portrait is not None, height

    def preview_book(self, book: Book, renderer: ClassicRenderer, *, sheet: int) -> tuple[str, bool]:
        return renderer.preview_book(book.title, self._ordered_cards(book, None), sheet=sheet)

    def _ordered_cards(self, book: Book, language: str | None) -> Iterator[PrintCard]:
        if not book.entries:
            raise CookbookError("Add at least one recipe before previewing or printing this cookbook.")
        # Capture each distinct printable record before generating the first sheet.
        recipes: dict[UUID, tuple[PrintableRecipe, RecipePrintText]] = {}
        missing = []
        for recipe_id in dict.fromkeys(book.entries):
            try:
                recipes[recipe_id] = self._recipe_for_print(recipe_id, language)
            except MissingTranslation as exc:
                missing.extend(exc.details)
        if language is not None and missing:
            raise MissingTranslation(language, missing)

        inventory = self.library.assets.inventory()
        settings = self.settings.read()
        palette = settings.palette()

        def ordered() -> Iterator[PrintCard]:
            for recipe_id in book.entries:
                recipe, text = recipes[recipe_id]
                yield self._print_card(recipe, text, inventory, require_photo=False,
                                       design=settings.recipes.get(recipe_id, CardDesign()), palette=palette)

        return ordered()
