"""Bounded local reads and same-volume atomic writes."""
import hashlib
import json
import os
import re
from collections.abc import Iterable
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from unicodedata import normalize
from uuid import UUID

from src.models.recipe import Conflict, CookbookError

MAX_JSON_BYTES = 4 * 1024 * 1024


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def filename_slug(value: str, *, fallback: str) -> str:
    text = normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:100].rstrip("-") or fallback


def name_key(value: str) -> str:
    return normalize("NFC", " ".join(value.split()).casefold())


def require_unique_name(name: str, field: str, kind: str, paths: Iterable[Path]) -> None:
    key = name_key(name)
    for path in paths:
        try:
            existing = read_json(path).get(field)
        except ValueError as exc:
            raise CookbookError(f"{path.name}: {exc}") from exc
        if isinstance(existing, str) and name_key(existing) == key:
            raise Conflict(f"A {kind} named {existing!r} already exists. Choose a different name.")


def json_bytes(data: object) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def read_bytes(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        # Size the first read to local files instead of allocating the maximum on every open.
        initial = min(os.fstat(stream.fileno()).st_size + 1, limit + 1)
        data = stream.read(initial)
        if len(data) == initial < limit + 1:
            data += stream.read(limit + 1 - initial)
    if len(data) > limit:
        raise CookbookError(f"{path.name} exceeds the {limit}-byte input limit")
    return data


def read_json(path: Path) -> dict:
    return parse_json(read_bytes(path, MAX_JSON_BYTES), path.name)


def parse_json(data: bytes, name: str) -> dict:
    def reject_constant(value):
        raise CookbookError(f"{name}: invalid JSON number {value}")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise CookbookError(f"{name}: duplicate JSON key {key}")
            result[key] = value
        return result

    result = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_constant)
    if not isinstance(result, dict):
        raise CookbookError(f"{name}: expected a JSON object")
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


def uuid_json_path(directory: Path, record_id: str | UUID, kind: str) -> Path:
    key = uuid_name(record_id)
    filename = key + ".json"
    matches = [
        path for path in directory.glob(f"*{filename}", case_sensitive=False)
        if path.name.lower() == filename or path.name.lower().endswith("--" + filename)
    ]
    if len(matches) > 1:
        raise Conflict(f"multiple {kind} files for {key}")
    return within(directory, matches[0].name if matches else filename)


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
        elif os.name == "nt":
            # Windows rename is atomic and refuses an existing destination.
            os.rename(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)
