"""Provision and open the local storage for a named space."""

from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from re import fullmatch
from uuid import uuid4

from filelock import FileLock
from pydantic import Field

from src.models.recipe import Conflict, CookbookError, InvalidField, NotFound, Record
from src.repositories.assets import EFFECTS_DIRECTORY, FLAGS_DIRECTORY, ICONS_DIRECTORY, PRINT_EFFECTS, AssetStore, Manifest
from src.repositories.files import atomic_write, json_bytes, read_json, within

DEFAULT_SPACE = "default"
SPACE_MARKER = ".space.json"
STARTER_ARTWORK = Path(__file__).resolve().parents[2] / "assets/shared"


class Space(Record):
    id: str
    name: str = Field(min_length=1, max_length=80)
    artwork_seeded: bool = False

    def summary(self) -> dict[str, str]:
        return {"id": self.id, "name": self.name, "path": f"/spaces/{self.id}/"}


@dataclass(frozen=True)
class WorkspacePaths:
    data: Path
    assets: Path
    output: Path
    space: str | None = None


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
        space=space,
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
        _unlinked(paths.assets / EFFECTS_DIRECTORY),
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
    if not marker.is_file():
        raise NotFound(f"Space {space!r} is missing or incomplete. Run 'python -m src.cli init-space {space}'.")
    if not _read_space(marker).artwork_seeded:
        return initialize_space(root, space)
    _directories(paths)
    return paths


def _seed_artwork(starter: Path, destination: Path) -> None:
    for filename in PRINT_EFFECTS:
        target = _unlinked(destination / EFFECTS_DIRECTORY / filename)
        if target.is_file():
            continue
        source = within(starter, f"{EFFECTS_DIRECTORY}/{filename}")
        if not source.is_file():
            source = STARTER_ARTWORK / EFFECTS_DIRECTORY / filename
        _copy_bytes(target, source.read_bytes())
    AssetStore(destination).install_starter_artwork(AssetStore(starter), STARTER_ARTWORK / "country-flags.zip")


def _copy_bytes(target: Path, content: bytes) -> None:
    _unlinked(target)
    if target.is_file():
        if target.read_bytes() != content:
            raise Conflict(f"Import would overwrite an existing file: {target}")
    else:
        atomic_write(target, content, replace=False)


def _copy_tree(source: Path, target: Path) -> None:
    if not _unlinked(source).is_dir():
        return
    _unlinked(target).mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        if path.name == ".write.lock" or path.name.startswith(".writing-"):
            continue
        _unlinked(path)
        destination = target / path.name
        if path.is_dir():
            _copy_tree(path, destination)
        elif path.is_file():
            _copy_bytes(destination, path.read_bytes())


def _import_default(root: Path, paths: WorkspacePaths, source: AssetStore) -> None:
    for directory in ("recipes", "cookbooks", "libraries", "shopping-lists"):
        _copy_tree(root / "data" / directory, paths.data / directory)
    for name in ("card-settings.json", "nutrition-catalog.json", "pantry-staples.json"):
        record = _unlinked(root / "data" / name)
        if record.is_file():
            _copy_bytes(paths.data / name, record.read_bytes())

    _copy_tree(source.root / "img/original", paths.assets / "img/original")
    _copy_tree(source.root / "img/optimized", paths.assets / "img/optimized")
    registered = source.registered_inventory()
    for asset in registered.values():
        for image in (asset, *asset.variants.values()):
            target = within(paths.assets, image.path)
            if not target.is_file():
                image_file = within(source.root, image.path)
                if image_file.is_file():
                    _copy_bytes(target, image_file.read_bytes())
    destination = AssetStore(paths.assets)
    with destination.write_lock():
        # A retry may open a manifest already updated by starter installation.
        inventory = registered | destination.registered_inventory()
        manifest = Manifest(schema_version=1, assets=tuple(inventory.values()))
        atomic_write(destination.manifest_path, json_bytes(manifest.document()))


def initialize_space(root: Path, space: str, *, name: str | None = None) -> WorkspacePaths:
    root = root.resolve()
    paths = _named_paths(root, space)
    marker = _unlinked(paths.data / SPACE_MARKER)
    asset_root = root / "assets"
    asset_root.mkdir(parents=True, exist_ok=True)
    with FileLock(_unlinked(asset_root / ".spaces.lock"), timeout=10), ExitStack() as locks:
        profile = _read_space(marker) if marker.is_file() else None
        import_existing = space == DEFAULT_SPACE and profile is None
        legacy = AssetStore(asset_root)
        if import_existing:
            # Keep the existing recipe → cookbook → asset lock order during the copy.
            for path in (root / "data/recipes/.write.lock", root / "data/cookbooks/.write.lock"):
                locks.enter_context(FileLock(_unlinked(path), timeout=10))
            locks.enter_context(legacy.write_lock())
            locks.enter_context(FileLock(_unlinked(root / "data/card-settings.lock"), timeout=10))
            shopping = _unlinked(root / "data/shopping-lists")
            if shopping.is_dir():
                locks.enter_context(FileLock(_unlinked(shopping / ".write.lock"), timeout=10))
        for directory in _directories(paths):
            directory.mkdir(parents=True, exist_ok=True)
        if import_existing:
            _import_default(root, paths, legacy)
        if profile is None or not profile.artwork_seeded:
            starter = _unlinked(asset_root / "shared")
            _seed_artwork(starter if starter.is_dir() else STARTER_ARTWORK, paths.assets)
            initial_name = name or ("Default" if space == DEFAULT_SPACE else space)
            ready = Space(id=space, name=profile.name if profile else initial_name, artwork_seeded=True)
            atomic_write(marker, json_bytes(ready.document()), replace=profile is not None)
    return paths


def create_space(root: Path, name: str) -> Space:
    name = name.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise InvalidField("Enter a name of 1–80 printable characters.", ("name",))
    space = Space(id=uuid4().hex, name=name)
    initialize_space(root, space.id, name=space.name)
    return space
