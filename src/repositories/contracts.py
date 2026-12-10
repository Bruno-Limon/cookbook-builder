from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.models.collection import Collection
from src.models.recipe import Book, CookbookError, InvalidField, PrintableRecipe, Recipe, RecipeBrowse, RecipeSummary
from src.repositories.files import read_json


class Contracts:
    def __init__(self, directory: Path):
        self.validators = {}
        for key, filename in (
            ("recipe", "recipe.schema.json"), ("book", "cookbook.schema.json"), ("library", "library.schema.json"),
        ):
            schema = read_json(directory / filename)
            Draft202012Validator.check_schema(schema)
            self.validators[key] = Draft202012Validator(schema, format_checker=FormatChecker())
        recipe = self.validators["recipe"]
        for key, model, content_rules in (
            ("recipe summary", RecipeSummary, {}),
            ("recipe list", RecipeBrowse, {}),
            ("print recipe", PrintableRecipe, {"allOf": recipe.schema["allOf"]}),
        ):
            properties = {field: recipe.schema["properties"][field] for field in model.model_fields}
            if "source" in properties:
                properties["source"] = {
                    "type": "object", "properties": {"symbols": {"$ref": "#/$defs/source_symbols"}},
                }
            if "classification" in properties:
                properties["classification"] = {
                    "type": "object",
                    "properties": {"course": {"$ref": "#/$defs/classification/properties/course"}},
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
            raise InvalidField(f"{key} {issue.json_path}: {detail}", tuple(issue.absolute_path))

    def recipe(self, data: dict) -> Recipe:
        self.check("recipe", data)
        return Recipe.model_validate(data)

    def _recipe_view[T: RecipeSummary](self, key: str, model: type[T], data: dict) -> T:
        self.check(key, data)
        projected = {field: data[field] for field in model.model_fields if field in data}
        for field, printed_key in (("source", "symbols"), ("classification", "course")):
            if field in projected:
                projected[field] = {key: value for key, value in projected[field].items() if key == printed_key}
        return model.model_validate(projected)

    def recipe_summary(self, data: dict) -> RecipeSummary:
        return self._recipe_view("recipe summary", RecipeSummary, data)

    def recipe_browse(self, data: dict) -> RecipeBrowse:
        return self._recipe_view("recipe list", RecipeBrowse, data)

    def printable_recipe(self, data: dict, *, language: str | None = None) -> PrintableRecipe:
        if "times" in data:
            raise CookbookError("print recipe $.times: replace times with time in minutes")
        source_language = data.get("language")
        if isinstance(source_language, str) and source_language.lower() == language:
            language = None

        def for_language(record: dict) -> dict:
            if "translations" not in record:
                return record
            selected = record.copy()
            translations = selected.pop("translations")
            if language is not None:
                if not isinstance(translations, dict):
                    selected["translations"] = translations
                elif language in translations:
                    selected["translations"] = {language: translations[language]}
            return selected

        projected = for_language(data).copy()
        if not isinstance(projected.get("classification"), dict):
            projected.pop("classification", None)
        for field in ("ingredients", "instructions"):
            rows = projected.get(field)
            if isinstance(rows, list):
                projected[field] = [for_language(row) if isinstance(row, dict) else row for row in rows]
        return self._recipe_view("print recipe", PrintableRecipe, projected)

    def book(self, data: dict) -> Book:
        self.check("book", data)
        return Book.model_validate(data)

    def collection(self, data: dict) -> Collection:
        self.check("library", data)
        return Collection.model_validate(data)
