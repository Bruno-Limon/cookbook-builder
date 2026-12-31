from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from threading import Lock
from uuid import UUID, uuid4

from src.models.card_design import CardAppearance, CardDesign, CardSettings
from src.models.nutrition import CalorieAmount, FoodEntry
from src.models.recipe import (
    Book, CookbookError, MissingTranslation, NotFound, PrintableRecipe, RecipeFilters, RecipePrintText,
    RecipeSummary,
)
from src.renderers.classic import BookLayout, ClassicRenderer, PrintCard
from src.repositories.assets import PORTRAIT, Asset, is_card_portrait
from src.repositories.books import BookRepository
from src.repositories.card_settings import CardSettingsRepository
from src.repositories.contracts import Contracts
from src.repositories.files import MAX_JSON_BYTES, digest, json_bytes
from src.repositories.nutrition import JsonFoodRepository
from src.services.ingredient_print import IngredientPrintLines, format_ingredient_line
from src.services.library import Library
from src.services.recipe_calories import calculate_calories


@dataclass(frozen=True)
class BookPreview:
    html: str
    sheet: int
    sheet_count: int
    placement_sheets: tuple[int, ...]


type PreparedRecipe = tuple[PrintableRecipe, RecipePrintText, CalorieAmount | None, IngredientPrintLines]


@dataclass(frozen=True)
class _BookPreviewLayout:
    layout: BookLayout
    recipes: dict[UUID, PreparedRecipe]


class CookbookBuilder:
    def __init__(self, library: Library, books: BookRepository, contracts: Contracts,
                 settings: CardSettingsRepository, foods: JsonFoodRepository):
        self.library = library
        self.books = books
        self.contracts = contracts
        self.settings = settings
        self.foods = foods
        self._preview_layouts: dict[tuple[ClassicRenderer, str], _BookPreviewLayout] = {}
        self._preview_lock = Lock()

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
        require_photo: bool, design: CardDesign, palette: dict[str, str], preview: bool = False,
        include_photo: bool = True, calculated_calories: CalorieAmount | None, ingredient_lines: IngredientPrintLines,
    ) -> PrintCard:
        photo = recipe.images[0] if include_photo and recipe.images else None
        assets = self.library.assets
        portrait = None
        if photo is not None:
            asset_id = photo.asset_id
            try:
                portrait = assets.resolve(asset_id, PORTRAIT, inventory=inventory)
            except (NotFound, FileNotFoundError):
                if preview:
                    try:
                        asset = assets.find_asset(asset_id, inventory)
                        source = assets.resolve(asset.id, inventory=inventory)
                        portrait = assets.preview_photo(source.content, "center", None)
                    except (NotFound, FileNotFoundError):
                        pass
                if require_photo and portrait is None:
                    raise
            # Read experimental saved framing in memory until a newly edited portrait replaces it.
            if design.photo and design.photo.asset_id == asset_id and portrait and not is_card_portrait(portrait.metadata):
                frames = design.photo.frames
                framing = frames.get("single") or frames.get("double")
                if framing:
                    asset = assets.find_asset(asset_id, inventory)
                    try:
                        source = portrait if framing.source == "portrait" else assets.resolve(asset.id, inventory=inventory)
                        portrait = assets.preview_framing(source, framing.crop)
                    except (NotFound, FileNotFoundError):
                        pass
        elif require_photo:
            raise CookbookError(f"{recipe.name}: select and optimize a photo before printing")
        flags, icons = assets.card_artwork(recipe.origins, recipe.icons, inventory=inventory,
                                           dietary=recipe.dietary, region_labels=text.region_labels)
        translated = text.language is not None and text.language.lower() != (recipe.language or "").lower()
        photo_alt = photo.alt_text if photo and not translated else None
        return PrintCard(recipe, portrait, photo_alt, flags, icons, text=text, design=design, course_colors=palette,
                         calculated_calories=calculated_calories, ingredient_lines=ingredient_lines)

    def _prepare_recipe(
        self, recipe: PrintableRecipe, text: RecipePrintText, foods: Mapping[str, FoodEntry] | None = None,
    ) -> PreparedRecipe:
        linked = any(row.food_id for row in recipe.ingredients)
        if foods is None:
            foods = self.foods.snapshot().entries if linked else {}
        ingredients = tuple(
            (group, format_ingredient_line(line, row, foods.get(row.food_id) if row.food_id else None))
            for row, (group, line) in zip(recipe.ingredients, text.ingredients, strict=True)
        )
        calories = calculate_calories(recipe.ingredients, foods).total if linked and recipe.calories is None else None
        return recipe, text, calories, ingredients

    def build_card(self, recipe_id: str, renderer: ClassicRenderer, *, language: str | None = None) -> bytes:
        recipe, text = self._recipe_for_print(recipe_id, language)
        recipe, text, calories, ingredients = self._prepare_recipe(recipe, text)
        settings = self.settings.read()
        card = self._print_card(recipe, text, self.library.assets.card_inventory(recipe.origins), require_photo=True,
                                design=settings.recipes.get(recipe.id, CardDesign()), palette=settings.palette(),
                                calculated_calories=calories, ingredient_lines=ingredients)
        return renderer.render(text.name, [card], single=True)

    def build(self, book: Book, renderer: ClassicRenderer, *, language: str | None = None) -> bytes:
        recipes = self._book_recipes(book, language, self.foods.snapshot().entries)
        inventory = self.library.assets.inventory()
        settings = self.settings.read()
        return renderer.render(book.title, self._ordered_cards(book.entries, recipes, inventory, settings))

    def preview_card(
        self, recipe: PrintableRecipe, renderer: ClassicRenderer, *, appearance: CardAppearance | None = None,
    ) -> tuple[str, bool, int, dict | None]:
        settings = self.settings.read()
        assets = self.library.assets
        inventory = assets.card_inventory(recipe.origins)
        design = settings.recipes.get(recipe.id, CardDesign())
        if appearance is not None:
            design = design.with_appearance(appearance)
        recipe, text, calories, ingredients = self._prepare_recipe(recipe, recipe.print_text())
        card = self._print_card(recipe, text, inventory, require_photo=False,
                                design=design, palette=settings.palette(), preview=True,
                                calculated_calories=calories, ingredient_lines=ingredients)
        photo_sources = None
        if recipe.images:
            asset_id = recipe.images[0].asset_id
            try:
                asset = assets.find_asset(asset_id, inventory)
            except NotFound:
                pass
            else:
                if asset.kind == "photo":
                    photo_sources = {"reference": asset_id, "id": asset.id,
                                     "original": assets.photo_source_version(asset)}
        html, height = renderer.preview_card(card)
        return html, card.portrait is not None, height, photo_sources

    def preview_book(self, book: Book, renderer: ClassicRenderer, *, sheet: int, clamp: bool = False) -> BookPreview:
        if not book.entries:
            raise CookbookError("Add at least one recipe before previewing or printing this cookbook.")
        inventory = self.library.assets.inventory()
        settings = self.settings.read()
        nutrition = self.foods.snapshot()
        key = renderer, self._layout_version(book, inventory, settings, nutrition.token)
        with self._preview_lock:
            cached = self._preview_layouts.get(key)
            if cached is None:
                recipes = self._book_recipes(book, None, nutrition.entries)
                # The photo frame has fixed dimensions in both card layouts.
                cards = self._ordered_cards(book.entries, recipes, inventory, settings, include_photos=False)
                cached = _BookPreviewLayout(renderer.book_layout(book.title, cards), recipes)
                if len(self._preview_layouts) >= 4:
                    del self._preview_layouts[next(iter(self._preview_layouts))]
                self._preview_layouts[key] = cached

        layout = cached.layout
        sheet_count = len(layout.sheets)
        if clamp:
            sheet = min(sheet, sheet_count)
        if not 1 <= sheet <= sheet_count:
            raise NotFound(f"Cookbook sheet {sheet} is outside this selection.")
        cards = self._ordered_cards(layout.sheets[sheet - 1], cached.recipes, inventory, settings)
        html = renderer.preview_sheet(book.title, cards, sheet=sheet, double_cards=layout.double_cards)
        return BookPreview(html, sheet, sheet_count, layout.placement_sheets)

    def _layout_version(
        self, book: Book, inventory: dict[str, Asset], settings: CardSettings, food_token: str | None,
    ) -> str:
        locations = self.library.recipes.locations(set(book.entries))
        versions = []
        for recipe_id in dict.fromkeys(book.entries):
            path = locations.get(recipe_id)
            if path is None:
                raise NotFound(f"recipe {recipe_id} not found")
            try:
                stat = path.stat()
            except FileNotFoundError as exc:
                raise NotFound(f"recipe {recipe_id} not found") from exc
            versions.append((str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino))
        artwork = [(asset.id, asset.path, asset.sha256) for asset in inventory.values() if asset.kind != "photo"]
        return digest(json_bytes([list(map(str, book.entries)), versions, settings.model_dump(mode="json"), artwork, food_token]))

    def _book_recipes(
        self, book: Book, language: str | None, foods: Mapping[str, FoodEntry],
    ) -> dict[UUID, PreparedRecipe]:
        if not book.entries:
            raise CookbookError("Add at least one recipe before previewing or printing this cookbook.")
        # Capture each distinct printable record before generating the first sheet.
        recipes: dict[UUID, PreparedRecipe] = {}
        missing = []
        for recipe_id in dict.fromkeys(book.entries):
            try:
                recipe, text = self._recipe_for_print(recipe_id, language)
            except MissingTranslation as exc:
                missing.extend(exc.details)
            else:
                recipes[recipe_id] = self._prepare_recipe(recipe, text, foods)
        if language is not None and missing:
            raise MissingTranslation(language, missing)
        return recipes

    def _ordered_cards(
        self, entries: Iterable[UUID], recipes: dict[UUID, PreparedRecipe],
        inventory: dict[str, Asset], settings: CardSettings, *, include_photos: bool = True,
    ) -> Iterator[PrintCard]:
        palette = settings.palette()
        for recipe_id in entries:
            recipe, text, calories, ingredients = recipes[recipe_id]
            yield self._print_card(recipe, text, inventory, require_photo=False,
                                   design=settings.recipes.get(recipe_id, CardDesign()), palette=palette,
                                   include_photo=include_photos, calculated_calories=calories, ingredient_lines=ingredients)
