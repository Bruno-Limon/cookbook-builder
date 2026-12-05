from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.models.recipe import Book, CookbookError, PrintableRecipe, Recipe, RecipeSummary
from src.repositories.files import read_json


class Contracts:
    def __init__(self, directory: Path):
        self.validators = {}
        for key, filename in (("recipe", "recipe.schema.json"), ("book", "cookbook.schema.json")):
            schema = read_json(directory / filename)
            Draft202012Validator.check_schema(schema)
            self.validators[key] = Draft202012Validator(schema, format_checker=FormatChecker())
        recipe = self.validators["recipe"]
        for key, model, content_rules in (
            ("recipe summary", RecipeSummary, {}),
            ("print recipe", PrintableRecipe, {"allOf": recipe.schema["allOf"]}),
        ):
            properties = {field: recipe.schema["properties"][field] for field in model.model_fields}
            if "source" in properties:
                properties["source"] = {
                    "type": "object", "properties": {"symbols": {"$ref": "#/$defs/source_symbols"}},
                }
            self.validators[key] = recipe.evolve(schema={
                "type": "object",
                "$defs": recipe.schema["$defs"],
                "properties": properties,
                "required": [name for name, field in model.model_fields.items() if field.is_required()],
                **content_rules,
            })

    def check(self, key: str, data: dict) -> None:
        issue = next(self.validators[key].iter_errors(data), None)
        if issue:
            description = issue.schema.get("description") if isinstance(issue.schema, dict) else None
            detail = f"{issue.message}. {description}" if description else issue.message
            raise CookbookError(f"{key} {issue.json_path}: {detail}")

    def recipe(self, data: dict) -> Recipe:
        self.check("recipe", data)
        return Recipe.model_validate(data)

    def _recipe_view[T: RecipeSummary](self, key: str, model: type[T], data: dict) -> T:
        self.check(key, data)
        projected = {field: data[field] for field in model.model_fields if field in data}
        if "source" in projected:
            projected["source"] = {key: value for key, value in data["source"].items() if key == "symbols"}
        return model.model_validate(projected)

    def recipe_summary(self, data: dict) -> RecipeSummary:
        return self._recipe_view("recipe summary", RecipeSummary, data)

    def printable_recipe(self, data: dict) -> PrintableRecipe:
        if "times" in data:
            raise CookbookError("print recipe $.times: replace times with time in minutes")
        return self._recipe_view("print recipe", PrintableRecipe, data)

    def book(self, data: dict) -> Book:
        self.check("book", data)
        return Book.model_validate(data)
