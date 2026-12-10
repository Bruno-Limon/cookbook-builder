from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from src.models.recipe import CookbookError
from src.repositories.books import BookRepository
from src.repositories.collections import CollectionRepository
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, read_bytes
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
    with recipes.write_lock(), books.write_lock(), collections.write_lock():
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
                rewrites[collections.path(collection.id)] = content
                token_changes.append(LibraryTokenChange(
                    collection.id, digest(json_bytes(collection.document())), digest(content),
                ))
        _apply_removal(rewrites, paths)
    return RecipeRemoval(ids, tuple(token_changes))


def _apply_removal(rewrites: dict[Path, bytes], paths: list[Path]) -> None:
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
    except OSError:
        # Restore recipes before restoring references to them.
        for path in reversed(completed):
            try:
                atomic_write(path, originals[path])
            except OSError as exc:
                raise CookbookError(f"Recipe deletion failed and {path.name} could not be restored: {exc}") from exc
        raise
