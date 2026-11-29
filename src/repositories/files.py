"""Bounded local reads and same-volume atomic writes."""
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import UUID

from src.models.recipe import Conflict, CookbookError


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(data: object) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read_bytes(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise CookbookError(f"{path.name} exceeds the {limit}-byte input limit")
    return data


def read_json(path: Path) -> dict:
    def reject_constant(value):
        raise CookbookError(f"{path.name}: invalid JSON number {value}")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise CookbookError(f"{path.name}: duplicate JSON key {key}")
            result[key] = value
        return result

    result = json.loads(read_bytes(path, 4 * 1024 * 1024).decode("utf-8-sig"),
                        object_pairs_hook=unique, parse_constant=reject_constant)
    if not isinstance(result, dict):
        raise CookbookError(f"{path.name}: expected a JSON object")
    return result


def within(root: Path, relative: str) -> Path:
    win = PureWindowsPath(relative)
    parts = relative.split("/")
    if win.drive or "\\" in relative or any(p in ("", ".", "..") or ":" in p for p in parts):
        raise CookbookError(f"unsafe relative path: {relative}")
    resolved = (root / relative).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise CookbookError(f"path escapes its storage directory: {relative}")
    return resolved


def uuid_name(value: str | UUID) -> str:
    try:
        return str(UUID(str(value)))
    except ValueError as exc:
        raise CookbookError("expected a recipe or cookbook UUID") from exc


def atomic_write(path: Path, data: bytes, *, replace: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".writing-", delete=False) as stream:
        temp = Path(stream.name)
    try:
        with temp.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def new_directory(destination: Path):
    """Expose a complete bundle in one rename. An existing nonempty destination wins."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise Conflict(f"directory already exists: {destination}")
    with TemporaryDirectory(dir=destination.parent, prefix=".preparing-") as parent:
        temp = Path(parent) / "bundle"
        temp.mkdir()
        yield temp
        if destination.exists():
            raise Conflict(f"directory already exists: {destination}")
        temp.rename(destination)
