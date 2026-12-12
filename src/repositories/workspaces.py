"""Provision and open the local storage for a named space."""

from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from re import fullmatch
from tempfile import TemporaryDirectory
from uuid import uuid4

from filelock import FileLock
from pydantic import Field

from src.models.recipe import Conflict, CookbookError, InvalidField, NotFound, Record
from src.repositories.assets import FLAGS_DIRECTORY, ICONS_DIRECTORY, AssetStore, Manifest
from src.repositories.files import atomic_write, json_bytes, read_json, within

DEFAULT_SPACE = "default"
SPACE_MARKER = ".space.json"


class Space(Record):
    id: str
    name: str = Field(min_length=1, max_length=80)

    def summary(self) -> dict[str, str]:
        return {"id": self.id, "name": self.name, "path": f"/spaces/{self.id}/"}


@dataclass(frozen=True)
class WorkspacePaths:
    data: Path
    assets: Path
    output: Path
    shared_artwork: Path | None = None


def _unlinked(path: Path) -> Path:
    if path.resolve() != path:
        raise CookbookError(f"A space storage path cannot be a link: {path}")
    return path


def _check_id(space: str) -> None:
    if len(space) > 32 or not fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", space) or PureWindowsPath(space).is_reserved():
        raise CookbookError("Use a space ID of 1–32 lowercase letters or digits, with optional internal hyphens.")


def _named_paths(root: Path, space: str) -> WorkspacePaths:
    _check_id(space)
    return WorkspacePaths(
        data=_unlinked(root / "data/spaces" / space),
        assets=_unlinked(root / "assets/spaces" / space),
        output=_unlinked(root / "output/spaces" / space),
        shared_artwork=_unlinked(root / "assets/shared"),
    )


def _directories(paths: WorkspacePaths) -> tuple[Path, ...]:
    for path in (paths.data / "card-settings.json", paths.assets / "manifest.json"):
        _unlinked(path)
    return (
        _unlinked(paths.data / "recipes"),
        _unlinked(paths.data / "cookbooks"),
        _unlinked(paths.assets / "img/original"),
        _unlinked(paths.assets / ICONS_DIRECTORY),
        _unlinked(paths.assets / FLAGS_DIRECTORY),
        paths.output,
    )


def default_space(root: Path) -> str | None:
    marker = _unlinked(root.resolve() / "data/spaces" / DEFAULT_SPACE / SPACE_MARKER)
    return DEFAULT_SPACE if marker.is_file() else None


def _read_space(marker: Path) -> Space:
    space = Space.model_validate(read_json(_unlinked(marker)))
    _check_id(space.id)
    if space.id != marker.parent.name:
        raise Conflict(f"Space ID differs from its folder: {marker.parent.name!r}.")
    return space


def list_spaces(root: Path) -> list[Space]:
    directory = _unlinked(root.resolve() / "data/spaces")
    spaces = [_read_space(marker) for marker in directory.glob(f"*/{SPACE_MARKER}")]
    return sorted(spaces, key=lambda space: (space.id != DEFAULT_SPACE, space.name.casefold(), space.id))


def open_workspace(root: Path, space: str | None = None) -> WorkspacePaths:
    root = root.resolve()
    space = default_space(root) if space is None else space
    if space is None:
        return WorkspacePaths(root / "data", root / "assets", root / "output")
    paths = _named_paths(root, space)
    marker = paths.data / SPACE_MARKER
    if not marker.is_file() or not (root / "assets/shared").is_dir():
        raise NotFound(f"Space {space!r} is missing or incomplete. Run 'python -m src.cli init-space {space}'.")
    _read_space(marker)
    _directories(paths)
    return paths


def _seed_artwork(source: AssetStore, destination: Path) -> None:
    if destination.is_dir():
        return
    with TemporaryDirectory(dir=source.root, prefix=".shared-") as temporary:
        staged = Path(temporary) / "catalog"
        for directory in (FLAGS_DIRECTORY, ICONS_DIRECTORY):
            (staged / directory).mkdir(parents=True)
        inventory = source.inventory()
        artwork = []
        for asset in inventory.values():
            if asset.kind == "photo":
                continue
            image = source.resolve(asset.id, inventory=inventory)
            target = within(staged, asset.path)
            if not target.is_file():
                atomic_write(target, image.content, replace=False)
            artwork.append(asset.model_copy(update={"variants": {}}))
        manifest = Manifest(schema_version=1, assets=tuple(artwork))
        atomic_write(staged / "manifest.json", json_bytes(manifest.document()))
        staged.rename(destination)


def _copy_bytes(target: Path, content: bytes) -> None:
    _unlinked(target)
    if target.is_file():
        if target.read_bytes() != content:
            raise Conflict(f"Import would overwrite an existing file: {target}")
    else:
        atomic_write(target, content, replace=False)


def _copy_tree(source: Path, target: Path, *, exclude: tuple[str, ...] = ()) -> None:
    if not _unlinked(source).is_dir():
        return
    _unlinked(target).mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        if path.name in exclude or path.name == ".write.lock" or path.name.startswith(".writing-"):
            continue
        _unlinked(path)
        destination = target / path.name
        if path.is_dir():
            _copy_tree(path, destination)
        elif path.is_file():
            _copy_bytes(destination, path.read_bytes())


def _import_default(root: Path, paths: WorkspacePaths, source: AssetStore) -> None:
    for directory in ("recipes", "cookbooks", "libraries"):
        _copy_tree(root / "data" / directory, paths.data / directory)
    settings = _unlinked(root / "data/card-settings.json")
    if settings.is_file():
        _copy_bytes(paths.data / settings.name, settings.read_bytes())

    _copy_tree(source.root / "img/original", paths.assets / "img/original")
    _copy_tree(source.root / "img/optimized", paths.assets / "img/optimized", exclude=("flags", "icons"))
    photos = tuple(asset for asset in source.registered_inventory().values() if asset.kind == "photo")
    for asset in photos:
        for image in (asset, *asset.variants.values()):
            target = within(paths.assets, image.path)
            if not target.is_file():
                image_file = within(source.root, image.path)
                if image_file.is_file():
                    _copy_bytes(target, image_file.read_bytes())
    manifest = Manifest(schema_version=1, assets=photos)
    _copy_bytes(paths.assets / "manifest.json", json_bytes(manifest.document()))


def initialize_space(root: Path, space: str, *, name: str | None = None) -> WorkspacePaths:
    root = root.resolve()
    paths = _named_paths(root, space)
    marker = _unlinked(paths.data / SPACE_MARKER)
    asset_root = root / "assets"
    asset_root.mkdir(parents=True, exist_ok=True)
    with FileLock(_unlinked(asset_root / ".spaces.lock"), timeout=10), ExitStack() as locks:
        already_created = marker.is_file()
        import_existing = space == DEFAULT_SPACE and not already_created
        legacy = AssetStore(asset_root)
        if import_existing:
            # Keep the existing recipe → cookbook → asset lock order during the copy.
            for path in (root / "data/recipes/.write.lock", root / "data/cookbooks/.write.lock"):
                locks.enter_context(FileLock(_unlinked(path), timeout=10))
            locks.enter_context(legacy.write_lock())
            locks.enter_context(FileLock(_unlinked(root / "data/card-settings.lock"), timeout=10))
        shared = _unlinked(asset_root / "shared")
        if not shared.is_dir():
            if not import_existing:
                locks.enter_context(legacy.write_lock())
            _seed_artwork(legacy, shared)
        for directory in _directories(paths):
            directory.mkdir(parents=True, exist_ok=True)
        if import_existing:
            _import_default(root, paths, legacy)
        if not already_created:
            profile = Space(id=space, name=name or ("Default" if space == DEFAULT_SPACE else space))
            atomic_write(marker, json_bytes(profile.document()), replace=False)
        else:
            _read_space(marker)
    return paths


def create_space(root: Path, name: str) -> Space:
    name = name.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise InvalidField("Enter a name of 1–80 printable characters.", ("name",))
    space = Space(id=uuid4().hex, name=name)
    initialize_space(root, space.id, name=space.name)
    return space
