from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.models.recipe import Book, CookbookError, Recipe
from src.repositories.files import read_json


class Contracts:
    def __init__(self, directory: Path):
        self.validators = {}
        for key, filename in (("recipe", "recipe.schema.json"), ("book", "cookbook.schema.json")):
            schema = read_json(directory / filename)
            Draft202012Validator.check_schema(schema)
            self.validators[key] = Draft202012Validator(schema, format_checker=FormatChecker())

    def check(self, key: str, data: dict) -> None:
        issue = next(self.validators[key].iter_errors(data), None)
        if issue:
            raise CookbookError(f"{key} {issue.json_path}: {issue.message}")

    def recipe(self, data: dict) -> Recipe:
        self.check("recipe", data)
        return Recipe.model_validate(data)

    def book(self, data: dict) -> Book:
        self.check("book", data)
        return Book.model_validate(data)
