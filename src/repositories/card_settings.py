"""Read and update the workspace's card preferences."""

from pathlib import Path
from uuid import UUID

from filelock import FileLock

from src.course_settings import COURSE_COLORS
from src.models.card_design import CardAppearance, CardDesign, CardSettings
from src.models.recipe import Conflict, CookbookError
from src.repositories.files import MAX_JSON_BYTES, atomic_write, digest, json_bytes, read_json


def _token(record: dict) -> str:
    return digest(json_bytes(dict(sorted(record.items()))))


class CardSettingsRepository:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> CardSettings:
        try:
            return CardSettings.model_validate(read_json(self.path))
        except FileNotFoundError:
            return CardSettings()
        except ValueError as exc:
            raise CookbookError(f"{self.path.name}: {exc}") from exc

    def _lock(self) -> FileLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return FileLock(self.path.with_suffix(".lock"), timeout=10)

    def _write(self, settings: CardSettings) -> None:
        content = json_bytes(settings.model_dump(mode="json", exclude_defaults=True))
        if len(content) > MAX_JSON_BYTES:
            raise CookbookError("The card settings exceed the workspace JSON size limit.")
        atomic_write(self.path, content)

    def design(self, recipe_id: UUID) -> tuple[CardDesign, str]:
        design = self.read().recipes.get(recipe_id, CardDesign())
        return design, _token(design.model_dump())

    def set_design(self, recipe_id: UUID, appearance: CardAppearance, *, token: str | None) -> str:
        default = CardDesign()
        with self._lock():
            settings = self.read()
            old = settings.recipes.get(recipe_id, default)
            expected = _token(old.model_dump())
            if token != expected and (token is not None or old != default):
                raise Conflict("The card design changed. Reload the saved recipe before saving the design.")
            design = old.model_copy(update=appearance.model_dump(exclude={"photo"}))
            if design == old:
                return _token(old.model_dump())
            updated = settings.recipes.copy()
            if design == default:
                updated.pop(recipe_id, None)
            else:
                updated[recipe_id] = design
            self._write(CardSettings(recipes=updated, course_colors=settings.course_colors))
        return _token(design.model_dump())

    def colors(self) -> tuple[dict[str, str], str]:
        colors = self.read().palette()
        return colors, _token(colors)

    def set_colors(self, colors: dict[str, str], *, token: str) -> tuple[dict[str, str], str]:
        validated = CardSettings(course_colors=colors).course_colors
        overrides = {course: color for course, color in validated.items() if color != COURSE_COLORS.get(course)}
        with self._lock():
            settings = self.read()
            if token != _token(settings.palette()):
                raise Conflict("The course colors changed. Reload them before saving.")
            updated = CardSettings(recipes=settings.recipes, course_colors=overrides)
            if updated != settings:
                self._write(updated)
        palette = updated.palette()
        return palette, _token(palette)
