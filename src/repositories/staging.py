import re
from pathlib import Path

from filelock import FileLock

from src.models.recipe import CookbookError
from src.repositories.files import json_bytes, new_directory, read_json, within


class StagingStore:
    def __init__(self, root: Path):
        self.root = root

    def directory(self, key: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise CookbookError("expected the stage key from stage-pdf")
        return within(self.root, key)

    def save(self, key: str, draft: dict, report: dict, symbols: dict[str, bytes]) -> dict:
        destination = self.directory(key)
        self.root.mkdir(parents=True, exist_ok=True)
        with FileLock(self.root / ".write.lock", timeout=10):
            if not destination.exists():
                with new_directory(destination) as temp:
                    (temp / "draft.json").write_bytes(json_bytes(draft))
                    (temp / "report.json").write_bytes(json_bytes(report))
                    for name, data in symbols.items():
                        within(temp, name).write_bytes(data)
            return read_json(destination / "report.json")

    def read(self, key: str) -> tuple[dict, dict, Path]:
        directory = self.directory(key)
        return read_json(directory / "draft.json"), read_json(directory / "report.json"), directory
