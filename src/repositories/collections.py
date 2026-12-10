from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re
from uuid import NAMESPACE_URL, UUID, uuid5

from src.models.collection import Collection
from src.models.recipe import Conflict, CookbookError, InvalidField, NotFound
from src.repositories.files import atomic_write, digest, json_bytes, name_key, read_json, within
from src.repositories.recipes import JsonRecipeRepository


MARKER = ".library.json"


@dataclass(frozen=True)
class LibraryFolder:
    path: Path
    collection: Collection


class CollectionRepository:
    """Derive library membership from the files inside each recipe folder."""

    def __init__(self, recipes: JsonRecipeRepository):
        self.recipes = recipes
        self.directory = recipes.directory

    @staticmethod
    def _marker(folder: Path) -> Path:
        marker = folder / MARKER
        if marker.is_symlink():
            raise Conflict(f"The library marker in {folder.name!r} is a link.")
        return marker

    def _target(self, name: str) -> Path:
        name = name.strip()
        if (not name or name.startswith(".") or name.endswith(".") or
                re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or PureWindowsPath(name).is_reserved()):
            raise InvalidField("Enter a library name that can be used as a Windows folder name.", ("name",))
        if name_key(name) == "all recipes":
            raise InvalidField("All recipes is the name of the workspace catalog.", ("name",))
        path = self.directory / name
        if path.is_symlink() or path.is_junction():
            raise Conflict(f"The library path {name!r} is a link.")
        return within(self.directory, name)

    def _folders(self, locations: dict[UUID, Path]) -> dict[UUID, LibraryFolder]:
        members: dict[Path, list[str]] = {}
        for recipe_id, path in locations.items():
            members.setdefault(path.parent, []).append(str(recipe_id))
        result = {}
        for folder in self.recipes.folders():
            marker = self._marker(folder)
            default_id = uuid5(NAMESPACE_URL, f"cookbook-library/{folder.name.casefold()}")
            data = read_json(marker) if marker.exists() else {"id": str(default_id)}
            entry = self.recipes.contracts.collection({
                **data, "name": folder.name, "recipe_ids": members.get(folder, []),
            })
            if entry.id in result:
                raise Conflict(f"Multiple library folders use ID {entry.id}.")
            result[entry.id] = LibraryFolder(folder, entry)
        return result

    def _get(self, collection_id: UUID) -> LibraryFolder:
        match = self._folders(self.recipes.locations()).get(collection_id)
        if match is None:
            raise NotFound(f"library {collection_id} not found")
        return match

    def get(self, collection_id: UUID) -> Collection:
        return self._get(collection_id).collection

    def folder(self, collection_id: UUID) -> Path:
        return self._get(collection_id).path

    def list(self) -> list[Collection]:
        return sorted((entry.collection for entry in self._folders(self.recipes.locations()).values()),
                      key=lambda collection: (collection.name.casefold(), collection.id))

    def save(self, collection: Collection, *, expected_token: str | None = None) -> Collection:
        with self.recipes.write_lock():
            locations = self.recipes.locations()
            folders = self._folders(locations)
            current = folders.get(collection.id)
            if expected_token is None:
                if current is not None:
                    raise Conflict(f"library {collection.id} already exists")
            elif current is None or digest(json_bytes(current.collection.document())) != expected_token:
                raise Conflict("This library changed on disk. Reload it before saving.")
            target = self._target(collection.name)
            if any(name_key(entry.path.name) == name_key(target.name) and entry != current for entry in folders.values()):
                raise Conflict(f"A library named {target.name!r} already exists.")
            self._apply(collection, target, locations, current)
            return self.get(collection.id)

    def _apply(
        self, collection: Collection, target: Path, locations: dict[UUID, Path], current: LibraryFolder | None,
    ) -> int:
        if missing := [str(recipe_id) for recipe_id in collection.recipe_ids if recipe_id not in locations]:
            raise NotFound("Remove missing recipe references before saving: " + ", ".join(missing))

        old_folder = current.path if current else None
        if target != old_folder and target.exists():
            raise Conflict(f"A file or folder named {target.name!r} already exists.")
        requested = set(collection.recipe_ids)
        moves = []
        for recipe_id, path in locations.items():
            if recipe_id in requested:
                destination_folder = target
            elif old_folder is not None and path.parent == old_folder:
                destination_folder = self.directory
            else:
                continue
            source = target / path.name if path.parent == old_folder else path
            if source.parent != destination_folder:
                moves.append((source, destination_folder / source.name))

        completed: list[tuple[Path, Path]] = []
        changed_folder = False
        try:
            if old_folder is None:
                target.mkdir()
                changed_folder = True
            elif old_folder != target:
                old_folder.rename(target)
                changed_folder = True
            for source, destination in moves:
                if destination.exists() or destination.is_symlink():
                    raise Conflict(f"A file named {destination.name!r} already exists in {destination.parent.name}.")
                source.rename(destination)
                completed.append((source, destination))
            atomic_write(self._marker(target), json_bytes({"id": str(collection.id)}))
        except (OSError, CookbookError):
            for source, destination in reversed(completed):
                destination.rename(source)
            if changed_folder:
                if old_folder is None:
                    target.rmdir()
                else:
                    target.rename(old_folder)
            raise
        return len(moves)

    def import_legacy(self, directory: Path) -> dict[str, int]:
        """Move the members of old library definitions into their named folders once."""
        with self.recipes.write_lock():
            locations = self.recipes.locations()
            folders = self._folders(locations)
            by_name = {name_key(entry.path.name): entry for entry in folders.values()}
            pending = []
            claimed: set[UUID] = set()
            names: set[str] = set()
            for path in sorted(directory.glob("*.json")):
                record = self.recipes.contracts.collection(read_json(within(directory, path.name)))
                if path.name != f"{record.id}.json":
                    raise Conflict(f"library ID differs from filename {path.name}")
                if record.id in folders:
                    continue
                target = self._target(record.name)
                key = name_key(target.name)
                current = by_name.get(key)
                if key in names or (current and self._marker(current.path).exists()):
                    raise Conflict(f"A library named {target.name!r} already exists.")
                if (current is None or current.path != target) and target.exists():
                    raise Conflict(f"A file or folder named {target.name!r} already exists.")
                if claimed.intersection(record.recipe_ids):
                    raise Conflict(f"A recipe in {record.name!r} also belongs to another old library. Choose one folder first.")
                for recipe_id in record.recipe_ids:
                    recipe_path = locations.get(recipe_id)
                    if recipe_path is None:
                        raise NotFound(f"Recipe {recipe_id} in old library {record.name!r} is missing.")
                    if recipe_path.parent not in (self.directory, current.path if current is not None else target):
                        raise Conflict(f"Recipe {recipe_id} already lives in another library folder.")
                names.add(key)
                claimed.update(record.recipe_ids)
                if current is not None:
                    record = record.model_copy(update={
                        "recipe_ids": tuple(dict.fromkeys((*current.collection.recipe_ids, *record.recipe_ids))),
                    })
                pending.append((record, target, current))
            moved = sum(self._apply(record, folder, self.recipes.locations(), current) for record, folder, current in pending)
        return {"libraries_converted": len(pending), "recipes_moved": moved}
