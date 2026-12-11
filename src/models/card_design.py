"""Print preferences kept separately from recipe content."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from src.course_settings import COURSE_COLORS
from src.models.recipe import Record

type HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$", to_upper=True)]


class CardDesign(Record):
    image_side: Literal["auto", "left", "right"] = "auto"
    layout: Literal["auto", "single", "double"] = "auto"
    accent_color: HexColor | None = None


class CardSettings(Record):
    recipes: dict[UUID, CardDesign] = Field(default_factory=dict)
    course_colors: dict[str, HexColor] = Field(default_factory=dict)

    @field_validator("course_colors")
    @classmethod
    def known_courses(cls, colors: dict[str, str]) -> dict[str, str]:
        unknown = sorted(colors.keys() - COURSE_COLORS.keys())
        if unknown:
            raise ValueError(f"Unknown course: {', '.join(unknown)}")
        return colors

    def palette(self) -> dict[str, str]:
        return COURSE_COLORS | self.course_colors
