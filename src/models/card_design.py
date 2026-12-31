"""Print preferences kept separately from recipe content."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from src.course_settings import COURSE_COLORS
from src.models.recipe import Record

type HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$", to_upper=True)]
type PhotoLayout = Literal["single", "double"]
type PhotoSource = Literal["original", "portrait"]
type Fraction = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

class PhotoCrop(Record):
    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def ordered_edges(self):
        if self.right - self.left < 0.001 or self.bottom - self.top < 0.001:
            raise ValueError("The photo crop must have positive width and height.")
        return self


class PhotoFraming(Record):
    source: PhotoSource
    crop: PhotoCrop


class CardPhotoDesign(Record):
    asset_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")]
    frames: dict[PhotoLayout, PhotoFraming] = Field(min_length=1)


class TitleAccentSelection(Record):
    start: int = Field(ge=0, strict=True)
    text: str = Field(pattern=r"\S")


type TitleAccent = Literal["auto", "none"] | TitleAccentSelection


class CardAppearance(Record):
    image_side: Literal["auto", "left", "right"] = "auto"
    layout: Literal["auto", "single", "double"] = "auto"
    accent_color: HexColor | None = None
    title_accent: TitleAccent = "auto"
    show_ingredient_forms: bool = True


class CardDesign(CardAppearance):
    photo: CardPhotoDesign | None = Field(default=None, exclude_if=lambda value: value is None)

    def with_appearance(self, appearance: CardAppearance) -> Self:
        return self.model_copy(update={name: getattr(appearance, name) for name in CardAppearance.model_fields})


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
