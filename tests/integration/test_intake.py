from shutil import copyfile

import pytest
from PIL import Image

from src.importers import card_pdf
from src.importers.card_pdf import extract_card
from src.models.recipe import Conflict, CookbookError
from src.repositories.assets import PORTRAIT, SYMBOL
from src.repositories.files import digest, json_bytes, read_json


def test_real_pdf_adapter_dry_run_and_explicit_commit(workspace, make_pdf, photo):
    original = photo.read_bytes()
    pdf = make_pdf(rating=2)
    card = extract_card(pdf, 1, 1)
    assert card.name == "Demo café" and card.ingredients == ["10 g oats", "Café leaves"]
    assert card.instructions == ["Wash leaves.", "Mix to serve. Serve warm."]
    assert len(card.symbols) == 1 and card.rating.five_circle_value() == 3
    dry = workspace.intake.stage(card, language="en", focus="right", dry_run=True)
    assert dry["dry_run"] and dry["recipe_id"] is None
    assert not (workspace.root / "data").exists() and not workspace.assets.manifest_path.exists()
    first = workspace.intake.stage(card, language="en", focus="right")
    second = workspace.intake.stage(card, language="en", focus="right")
    assert first == second and first["stage_key"] == dry["stage_key"]
    assert workspace.recipes.list() == []
    stored = workspace.intake.commit(first["stage_key"])
    assert stored.status == "draft" and stored.created_at and stored.language == "en"
    assert stored.source.page == 1 and stored.source.card == 1 and stored.source.slide is None
    assert stored.source.file == pdf.name and stored.source.sha256 == digest(pdf.read_bytes())
    assert "Café leaves" in stored.source.raw_text and stored.origins == ()
    assert stored.difficulty == 3 and stored.dietary.allergens is None and stored.servings is None
    assert stored.ingredients[0].quantity == 10 and stored.ingredients[1].quantity is None
    assert workspace.intake.commit(first["stage_key"]) == stored and len(workspace.recipes.list()) == 1
    assert photo.read_bytes() == original
    variant = workspace.assets.resolve(stored.primary.asset_id, PORTRAIT)
    assert (variant.metadata.width, variant.metadata.height) == (120, 180)
    assert variant.metadata.path.startswith("img/optimized/")
    with Image.open(workspace.assets.root / variant.metadata.path) as image:
        assert image.getpixel((15, 90))[0] > 150 and not image.getexif()
    mark = workspace.assets.resolve(stored.source.symbols[0], SYMBOL)
    assert mark.metadata.path.startswith("img/optimized/") and (mark.metadata.width, mark.metadata.height) == (30, 20)
    assert len(first["skipped"]) == 3


def test_mirrored_source_separator_and_unknown_meter(make_pdf):
    pdf = make_pdf(rating=None, symbols=False)
    card = extract_card(pdf, 1, 2)
    assert card.name == "Middle dish" and not card.rating and not card.symbols
    assert "Café leaves" in card.ingredients
    assert any("unknown" in warning for warning in card.diagnostics)
    for page, slot in ((1, 3), (2, 1), (3, 1)):
        with pytest.raises(CookbookError):
            extract_card(pdf, page, slot)


def test_line_starting_below_nominal_trim_is_retained(make_pdf):
    card = extract_card(make_pdf(extra_tail=True), 1, 1)
    assert card.ingredients[-1] == "Last leaf"
    assert any("nominal trim" in line for line in card.diagnostics)


def test_missing_and_ambiguous_matches_stay_unresolved(workspace, make_pdf, photo):
    pdf = make_pdf()
    card = extract_card(pdf, 1, 1)
    second = photo.with_name("demo-cafe-slide-002.png")
    copyfile(photo, second)
    ambiguous = workspace.intake.stage(card)
    assert len(ambiguous["photo_candidates"]) == 2 and "Multiple" in str(ambiguous["diagnostics"])
    assert workspace.intake.commit(ambiguous["stage_key"]).primary is None
    new_card = extract_card(make_pdf("other.pdf", title="Different starter"), 1, 1)
    missing = workspace.intake.stage(new_card)
    assert missing["photo_candidates"] == [] and "No matching" in str(missing["diagnostics"])
    assert workspace.intake.commit(missing["stage_key"]).primary is None


def test_same_name_candidate_requires_explicit_resolution(workspace, make_pdf, saved):
    changed = extract_card(make_pdf("revision.pdf", words="25 g oats"), 1, 1)
    report = workspace.intake.stage(changed, focus="right")
    assert report["duplicate_candidates"] == [str(saved.id)]
    with pytest.raises(Conflict, match="same-title"):
        workspace.intake.commit(report["stage_key"])
    second = workspace.intake.commit(report["stage_key"], allow_same_title=True)
    assert second.id != saved.id and second.primary.asset_id == saved.primary.asset_id


def test_source_changed_after_stage_preserves_library(workspace, staged, photo):
    photo.write_bytes(b"replaced input")
    with pytest.raises(Conflict, match="changed after staging"):
        workspace.intake.commit(staged["stage_key"])
    assert workspace.recipes.list() == [] and not workspace.assets.manifest_path.exists()


def test_staged_identity_and_source_limits(workspace, staged, make_pdf, monkeypatch):
    path = workspace.stages.directory(staged["stage_key"]) / "draft.json"
    record = read_json(path)
    record["source"]["page"] = 2
    path.write_bytes(json_bytes(record))
    with pytest.raises(CookbookError, match="locator"):
        workspace.intake.commit(staged["stage_key"])
    monkeypatch.setattr(card_pdf, "MAX_PDF_BYTES", 20)
    with pytest.raises(CookbookError, match="byte input limit"):
        extract_card(make_pdf(), 1, 1)


def test_manifest_path_hash_and_pixel_checks(workspace, saved, monkeypatch):
    from src.repositories import assets
    store = workspace.assets
    portrait = store.resolve(saved.primary.asset_id, PORTRAIT)
    good = read_json(store.manifest_path)
    changed = read_json(store.manifest_path)
    record = next(a for a in changed["assets"] if a["id"] == saved.primary.asset_id)
    record["variants"][PORTRAIT]["path"] = "img/optimized/../../../private.png"
    store.manifest_path.write_bytes(json_bytes(changed))
    with pytest.raises(CookbookError, match="unsafe|escapes"):
        store.resolve(saved.primary.asset_id, PORTRAIT)
    store.manifest_path.write_bytes(json_bytes(good))
    monkeypatch.setattr(assets, "MAX_PIXELS", 1)
    with pytest.raises(CookbookError, match="pixels"):
        store.resolve(saved.primary.asset_id, PORTRAIT)
    monkeypatch.undo()
    optimized = store.root / portrait.metadata.path
    with optimized.open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(Conflict, match="changed"):
        store.resolve(saved.primary.asset_id, PORTRAIT)


def test_unresolved_refs_reported_and_block_review(contracts, workspace, sample):
    sample["images"] = [{"asset_id": "missing", "role": "primary"}]
    draft = contracts.recipe(sample)
    assert "missing" in workspace.library.asset_issues(draft)[0]
    for status in ("reviewed", "published"):
        with pytest.raises(CookbookError):
            workspace.library.save(contracts.recipe({**sample, "status": status}))


def test_repair_missing_derivative_and_repeat_diagnostics(workspace, make_pdf, saved, staged):
    original = workspace.assets.resolve(saved.primary.asset_id, PORTRAIT)
    (workspace.assets.root / original.metadata.path).unlink()
    workspace.intake.optimize(staged["stage_key"])
    assert workspace.assets.resolve(saved.primary.asset_id, PORTRAIT).content == original.content
    repeat = workspace.intake.stage(extract_card(make_pdf(), 1, 1), language="en", focus="right")
    assert repeat["existing_recipe_id"] == str(saved.id) and repeat["duplicate_candidates"] == [str(saved.id)]


def test_publication_uses_saved_reviewed_content(workspace, contracts, saved):
    def change(recipe, **fields):
        return contracts.recipe({**recipe.document(), **fields})
    with pytest.raises(CookbookError, match="review"):
        workspace.library.save(change(saved, status="published"), 1)
    reviewed = workspace.library.save(change(saved, status="reviewed"), 1)
    with pytest.raises(CookbookError, match="changed content"):
        workspace.library.save(change(reviewed, status="published", name="Different dish"), 2)
    published = workspace.library.save(change(reviewed, status="published"), 2)
    assert published.revision == 3 and published.status == "published"
