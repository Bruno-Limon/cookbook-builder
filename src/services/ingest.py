import re
from uuid import uuid4

from src.importers.card_pdf import ExtractedCard, slugify
from src.models.recipe import Conflict, CookbookError, Recipe
from src.repositories.assets import AssetInput
from src.repositories.contracts import Contracts
from src.repositories.files import digest, json_bytes
from src.repositories.staging import StagingStore
from src.services.library import Library


def ingredient(line: str) -> dict:
    # Split only explicit numbers and known units. The source wording remains authoritative.
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s+(tsp|tbsp|g|kg|ml|l|cup|cups)\s+(.+)", line, re.I)
    quantity, unit, name = None, None, line
    if match:
        number, unit, name = match.groups()
        quantity = float(number) if "." in number else int(number)
        unit = unit.lower().removesuffix("s")
    elif line[0].isdigit():
        name = None
    return {"name": name, "quantity": quantity, "unit": unit, "original_text": line,
            "preparation": None, "group": None, "optional": None}


class Intake:
    def __init__(self, library: Library, contracts: Contracts, stages: StagingStore):
        self.library = library
        self.contracts = contracts
        self.stages = stages

    def stage(self, card: ExtractedCard, *, language: str | None = None, photo: str | None = None,
              focus: str = "center", dry_run: bool = False) -> dict:
        warnings = list(card.diagnostics)
        slug = slugify(card.name)
        options = [photo] if photo else self.library.assets.photo_candidates(slug)
        inputs, images, symbols = [], [], {}
        if len(options) == 1:
            original = self.library.assets.photo_input(options[0], focus)
            inputs.append(original)
            images.append({"asset_id": original.asset_id, "role": "primary", "alt_text": card.name})
        else:
            warnings.append("No matching original photo." if not options else
                            "Multiple matching original photos; select one with --photo.")
        for content in card.symbols:
            checksum = digest(content)
            filename = f"symbol-{checksum}.png"
            symbols[filename] = content
            inputs.append(AssetInput(kind="symbol", path=filename, sha256=checksum))
        source = {"type": "file", "file": card.source_name, "slide": None, "url": None,
                  "author": None, "rights": None, "raw_text": card.raw_text, "page": card.page,
                  "card": card.slot, "sha256": card.fingerprint,
                  "symbols": [a.asset_id for a in inputs if a.kind == "symbol"]}
        if card.rating:
            source["original_difficulty"] = card.rating.document()
        records = self.library.recipes.list()
        same_source = next((r for r in records if r.source.locator ==
                            (card.fingerprint, card.page, card.slot, None)), None)
        recipe = self.contracts.recipe({
            "schema_version": 2, "id": str(same_source.id if same_source else uuid4()), "revision": 1,
            "slug": slug or None, "name": card.name, "alternative_names": [], "language": language,
            "description": card.description, "origins": [], "classification": {"category": None, "course": [], "tags": []},
            "difficulty": card.rating.five_circle_value() if card.rating else None,
            "servings": None, "yield": None, "times": {"prep_minutes": None, "cook_minutes": None, "rest_minutes": None},
            "ingredients": [ingredient(item) for item in card.ingredients],
            "instructions": [{"text": step, "group": None} for step in card.instructions], "notes": [],
            "images": images, "dietary": {"labels": None, "allergens": None, "review_status": "unknown"},
            "source": source, "status": "draft", "created_at": None, "updated_at": None})
        assets = [a.document() for a in inputs]
        key = digest(json_bytes([2, card.fingerprint, card.page, card.slot, language, assets]))
        report = {"stage_key": key, "recipe_id": str(recipe.id), "title": recipe.name, "page": card.page,
                  "card": card.slot, "source_sha256": card.fingerprint, "ingredients": len(recipe.ingredients),
                  "instructions": len(recipe.instructions), "difficulty": recipe.difficulty, "assets": assets,
                  "photo_candidates": options, "skipped": card.skipped, "diagnostics": warnings,
                  "duplicate_candidates": [str(r.id) for r in records if r.name.casefold() == card.name.casefold()]}
        if dry_run:
            return {**report, "recipe_id": str(same_source.id) if same_source else None, "dry_run": True}
        saved = self.stages.save(key, recipe.document(), report, symbols)
        return {**saved, "duplicate_candidates": report["duplicate_candidates"],
                "existing_recipe_id": str(same_source.id) if same_source else None}

    def optimize(self, key: str) -> list[str]:
        _, report, directory = self.stages.read(key)
        if report["stage_key"] != key:
            raise CookbookError("staging key mismatch")
        specs = tuple(AssetInput.model_validate(a) for a in report["assets"])
        self.library.assets.install(specs, directory)
        return [spec.asset_id for spec in specs]

    def commit(self, key: str, *, allow_same_title: bool = False) -> Recipe:
        draft, report, _ = self.stages.read(key)
        recipe = self.contracts.recipe(draft)
        locator = (report["source_sha256"], report["page"], report["card"], None)
        if (report["stage_key"] != key or str(recipe.id) != report["recipe_id"] or recipe.source.locator != locator
                or recipe.status != "draft" or recipe.revision != 1):
            raise CookbookError("staged identity, locator, status or initial revision changed")
        records = self.library.recipes.list()
        for existing in records:
            if existing.source.locator == locator:
                return existing
            if existing.id == recipe.id:
                raise Conflict("staged ID collides with an existing recipe")
        if not allow_same_title and any(r.name.casefold() == recipe.name.casefold() for r in records):
            raise Conflict("same-title candidate exists; review before allowing a separate recipe")
        self.optimize(key)
        if issues := self.library.asset_issues(recipe):
            raise CookbookError(", ".join(issues))
        return self.library.recipes.create(recipe, import_draft=True, allow_same_title=allow_same_title)
