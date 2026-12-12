from codecs import BOM_UTF8
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from src.models.recipe import CookbookError
from src.repositories.assets import AssetStore
from src.repositories.books import BookRepository
from src.repositories.collections import CollectionRepository
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, parse_json, read_bytes
from src.repositories.recipes import JsonRecipeRepository


@dataclass(frozen=True)
class LibraryTokenChange:
    id: UUID
    previous_token: str
    token: str


@dataclass(frozen=True)
class RecipeRemoval:
    deleted_ids: tuple[UUID, ...]
    libraries: tuple[LibraryTokenChange, ...]


def remove_recipes(
    recipes: JsonRecipeRepository, books: BookRepository, collections: CollectionRepository, recipe_ids: tuple[UUID, ...],
) -> RecipeRemoval:
    ids = tuple(dict.fromkeys(recipe_ids))
    selected = set(ids)
    if not ids:
        raise CookbookError("Choose at least one recipe to delete.")
    token_changes = []
    with recipes.write_lock(), books.write_lock():
        for recipe_id in ids:
            recipes.get_summary(recipe_id)
        paths = [recipes.path(recipe_id) for recipe_id in ids]
        rewrites = {}
        for book in books.list():
            entries = tuple(recipe_id for recipe_id in book.entries if recipe_id not in selected)
            if entries != book.entries:
                updated = book.model_copy(update={"entries": entries})
                rewrites[books.path(str(book.id))] = json_bytes(updated.document())
        for collection in collections.list():
            members = tuple(recipe_id for recipe_id in collection.recipe_ids if recipe_id not in selected)
            if members != collection.recipe_ids:
                updated = collection.model_copy(update={"recipe_ids": members})
                content = json_bytes(updated.document())
                token_changes.append(LibraryTokenChange(
                    collection.id, digest(json_bytes(collection.document())), digest(content),
                ))
        _apply_removal(rewrites, paths)
    return RecipeRemoval(ids, tuple(token_changes))


def remove_asset(recipes: JsonRecipeRepository, assets: AssetStore, asset_id: str) -> None:
    assets.require_writable(asset_id)
    with recipes.write_lock(), assets.write_lock():
        asset = assets.find_asset(asset_id, assets.registered_inventory() | assets.inventory())
        rewrites = _symbol_removals(recipes, {asset.id, asset_id})
        _apply_removal(rewrites, [], finish=lambda: assets.delete(asset.id))


def _remove_symbols(record: dict, field: str, asset_ids: set[str]) -> bool:
    values = record.get(field)
    if not isinstance(values, list):
        return False
    kept = [value for value in values if not isinstance(value, str) or value not in asset_ids]
    if len(kept) == len(values):
        return False
    record[field] = kept
    return True


def _symbol_removals(recipes: JsonRecipeRepository, asset_ids: set[str]) -> dict[Path, bytes]:
    rewrites = {}
    for path in recipes.locations().values():
        original = read_bytes(path, MAX_JSON_BYTES)
        try:
            record = parse_json(original, path.name)
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
        current_changed = _remove_symbols(record, "icons", asset_ids)
        source = record.get("source")
        legacy_changed = isinstance(source, dict) and _remove_symbols(source, "symbols", asset_ids)
        if current_changed or legacy_changed:
            content = json_bytes(record)
            if b"\r\n" in original:
                content = content.replace(b"\n", b"\r\n")
            if original.startswith(BOM_UTF8):
                content = BOM_UTF8 + content
            rewrites[path] = content
    return rewrites


def _apply_removal(
    rewrites: dict[Path, bytes], paths: list[Path], *, finish: Callable[[], None] | None = None,
) -> None:
    originals = {path: read_bytes(path, MAX_JSON_BYTES) for path in [*rewrites, *paths]}
    completed = []
    try:
        # A partial removal cannot leave a saved reference to a deleted recipe.
        for path, content in rewrites.items():
            atomic_write(path, content)
            completed.append(path)
        for path in paths:
            path.unlink()
            completed.append(path)
        if finish is not None:
            finish()
    except Exception as failure:
        # Restore recipes before restoring references to them.
        unrestored = []
        for path in reversed(completed):
            try:
                atomic_write(path, originals[path])
            except OSError:
                unrestored.append(path.name)
        if unrestored:
            raise CookbookError(f"Deletion failed. Could not restore: {', '.join(unrestored)}") from failure
        raise
