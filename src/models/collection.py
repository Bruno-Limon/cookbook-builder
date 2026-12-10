from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from src.models.recipe import Record


class Collection(Record):
    """Named membership in the workspace recipe catalog."""

    id: UUID
    name: str = Field(min_length=1, pattern=r"\S")
    recipe_ids: tuple[UUID, ...]

    @model_validator(mode="after")
    def unique_members(self) -> Self:
        if len(set(self.recipe_ids)) != len(self.recipe_ids):
            raise ValueError("a library can include each recipe once")
        return self
