"""Store a Diet Planner profile and its dated entries inside one workspace."""
from pathlib import Path

from filelock import FileLock

from src.models.diet_planner import DietPlan
from src.models.recipe import Conflict, CookbookError
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, parse_json, read_bytes, within


class DietPlannerRepository:
    def __init__(self, data_directory: Path):
        self.path = within(data_directory, "diet-planner.json")
        self._lock = FileLock(within(data_directory, ".diet-planner.lock"), timeout=10)

    def read(self) -> tuple[DietPlan, str | None]:
        try:
            data = read_bytes(self.path, MAX_JSON_BYTES)
        except FileNotFoundError:
            return DietPlan(), None
        try:
            return DietPlan.model_validate(parse_json(data, self.path.name)), digest(data)
        except ValueError as error:
            raise CookbookError(f"{self.path.name}: {error}") from error

    def save(self, plan: DietPlan, token: str | None) -> str:
        data = json_bytes(plan.model_dump(mode="json"))
        if len(data) > MAX_JSON_BYTES:
            raise CookbookError("The diet plan exceeds its storage limit.")
        with self._lock:
            _, current = self.read()
            if token != current:
                raise Conflict("The diet plan changed since it was opened. Reload it before saving.")
            atomic_write(self.path, data)
        return digest(data)
