from math import isfinite
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from src.models.collection import Collection
from src.models.recipe import (
    Book, BrowseClassification, CookbookError, InvalidField, PrintClassification, PrintableRecipe, Recipe,
    RecipeBrowse, RecipeSummary,
)
from src.repositories.assets import AssetStore
from src.repositories.files import read_json


def _recipe_photo(data: dict, *, existing: bool) -> dict:
    images = data.get("images")
    if not isinstance(images, list):
        return data
    has_roles = any(isinstance(image, dict) and "role" in image for image in images)
    if not has_roles:
        if existing and len(images) > 1:
            return {**data, "images": images[:1]}
        return data
    card_photo = None
    ordered = []
    for index, image in enumerate(images):
        role = image.get("role") if isinstance(image, dict) else None
        if role in ("primary", "additional", "step"):
            image = {key: value for key, value in image.items() if key != "role"}
        if role == "primary":
            if card_photo is not None:
                raise InvalidField("Older recipes can designate only one card photo.", ("images", index, "role"))
            card_photo = image
        else:
            ordered.append(image)
    if card_photo is not None:
        ordered.insert(0, card_photo)
    return {**data, "images": ordered[:1] if existing else ordered}


class Contracts:
    def __init__(self, directory: Path, *, assets: AssetStore | None = None):
        self.assets = assets
        self.validators = {}
        for key, filename in (
            ("recipe", "recipe.schema.json"), ("book", "cookbook.schema.json"), ("library", "library.schema.json"),
        ):
            schema = read_json(directory / filename)
            Draft202012Validator.check_schema(schema)
            self.validators[key] = Draft202012Validator(schema, format_checker=FormatChecker())
        recipe = self.validators["recipe"]
        self.icon_ids = Draft202012Validator(recipe.schema["$defs"]["icon_ids"])
        self.category_key = Draft202012Validator(recipe.schema["$defs"]["classification"]["properties"]["category"])
        self.browse_numbers = {
            name: Draft202012Validator(recipe.schema["properties"][name])
            for name in ("calories", "difficulty")
        }
        for key, model, classification, content_rules in (
            ("recipe summary", RecipeSummary, None, {}),
            ("recipe list", RecipeBrowse, BrowseClassification, {}),
            ("print recipe", PrintableRecipe, PrintClassification, {"allOf": recipe.schema["allOf"]}),
        ):
            properties = {field: recipe.schema["properties"][field] for field in model.model_fields}
            if classification is not None:
                properties["classification"] = {
                    "type": "object",
                    "properties": {
                        field: {"$ref": f"#/$defs/classification/properties/{field}"}
                        for field in classification.model_fields
                    },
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

    def recipe(self, data: dict, *, existing: bool = False) -> Recipe:
        data = self._artwork(data, existing=existing)
        self.check("recipe", data)
        return Recipe.model_validate(data)

    def _artwork(self, data: dict, *, existing: bool) -> dict:
        data = _recipe_photo(data, existing=existing)
        source = data.get("source")
        if not isinstance(source, dict) or "symbols" not in source:
            return data

        older_ids = source["symbols"]
        issue = next(self.icon_ids.iter_errors(older_ids), None)
        if issue:
            raise InvalidField(f"recipe $.source.symbols: {issue.message}", ("source", "symbols", *issue.path))
        record = {**data, "source": {key: value for key, value in source.items() if key != "symbols"}}
        attached = data.get("icons", [])
        if older_ids and self.icon_ids.is_valid(attached):
            registered = self.assets.registered_inventory() if self.assets else {}
            # Older records mixed icons with flags and other source images.
            icons = (key for key in older_ids if key not in registered or registered[key].kind == "icon")
            merged = list(dict.fromkeys((*icons, *attached)))
            if merged:
                record["icons"] = merged
        return record

    def _recipe_view[T: RecipeSummary](self, key: str, model: type[T], data: dict) -> T:
        self.check(key, data)
        projected = {field: data[field] for field in model.model_fields if field in data}
        if "classification" in projected:
            fields = self.validators[key].schema["properties"]["classification"]["properties"]
            projected["classification"] = {
                name: value for name, value in projected["classification"].items() if name in fields
            }
        return model.model_validate(projected)

    def recipe_summary(self, data: dict) -> RecipeSummary:
        return self._recipe_view("recipe summary", RecipeSummary, data)

    def recipe_browse(self, data: dict) -> RecipeBrowse:
        data = _recipe_photo(data, existing=True)
        unknown = {}
        for name, validator in self.browse_numbers.items():
            value = data.get(name)
            if not validator.is_valid(value) or (isinstance(value, float) and not isfinite(value)):
                unknown[name] = None
        return self._recipe_view("recipe list", RecipeBrowse, {**data, **unknown})

    def printable_recipe(
        self, data: dict, *, language: str | None = None, existing: bool = False,
    ) -> PrintableRecipe:
        if "times" in data:
            raise CookbookError("print recipe $.times: replace times with time in minutes")
        source_language = data.get("language")
        if isinstance(source_language, str) and source_language.lower() == language:
            language = None

        def for_print(record: dict, *, instruction: bool = False) -> dict:
            selected = record.copy()
            if instruction:
                selected.pop("timers", None)
            if "translations" not in selected:
                return selected
            translations = selected.pop("translations")
            if language is not None:
                if not isinstance(translations, dict):
                    selected["translations"] = translations
                elif language in translations:
                    selected["translations"] = {language: translations[language]}
            return selected

        projected = for_print(self._artwork(data, existing=existing))
        if not isinstance(projected.get("classification"), dict):
            projected.pop("classification", None)
        for field in ("ingredients", "instructions"):
            rows = projected.get(field)
            if isinstance(rows, list):
                projected[field] = [
                    for_print(row, instruction=field == "instructions") if isinstance(row, dict) else row
                    for row in rows
                ]
        return self._recipe_view("print recipe", PrintableRecipe, projected)

    def book(self, data: dict) -> Book:
        self.check("book", data)
        return Book.model_validate(data)

    def collection(self, data: dict) -> Collection:
        self.check("library", data)
        return Collection.model_validate(data)
