import pytest
from pydantic import ValidationError

from src.models.recipe import CookbookError, Dietary, MissingTranslation, Recipe


@pytest.mark.parametrize("value", [None, 1, 2, 3, 4, 5])
def test_difficulty_contract_and_model(contracts, sample, value):
    sample["difficulty"] = value
    assert contracts.recipe(sample).document() == sample


def test_dietary_contract_and_model(contracts, sample):
    flags = sample["dietary"]
    assert contracts.recipe(sample).dietary.document() == flags
    assert contracts.printable_recipe(sample).dietary.document() == flags

    legacy = {"labels": None, "allergens": None, "review_status": "unknown"}
    for dietary in (
        legacy,
        {**flags, **legacy},
        {"vegetarian": True, "vegan": False, "gluten_free": None},
        {**flags, "vegetarian": "true"},
        {**flags, "vegan": 0},
    ):
        record = {**sample, "dietary": dietary}
        with pytest.raises(CookbookError, match=r"\$\.dietary"):
            contracts.recipe(record)
        with pytest.raises(CookbookError, match=r"\$\.dietary"):
            contracts.printable_recipe(record)
        with pytest.raises(ValidationError):
            Dietary.model_validate(dietary)


@pytest.mark.parametrize(("field", "value"), [
    ("difficulty", 0), ("difficulty", 6), ("difficulty", True), ("difficulty", "3"),
    ("id", "../../x"), ("unexpected", 1),
    ("times", {"prep_minutes": 5, "cook_minutes": 20, "rest_minutes": 0}),
    ("time", -1), ("time", 1.5), ("time", "20"), ("time", True),
    ("calories", -1), ("calories", "650"), ("calories", True),
    ("images", [{"asset_id": "a", "role": "primary"}, {"asset_id": "b", "role": "primary"}]),
    ("alternative_names", ["test", "test"]),
    ("created_at", "today"), ("tags", []),
])
def test_invalid_records(contracts, sample, field, value):
    sample[field] = value
    with pytest.raises(CookbookError):
        contracts.recipe(sample)


@pytest.mark.parametrize("change", ["missing", "range", "time-order", "country", "language",
                                    "repeated-image", "reviewed-empty", "missing-primary", "source-path", "rating"])
def test_semantic_and_structural_failures(contracts, sample, change):
    if change == "missing":
        del sample["servings"]
    elif change == "range":
        sample["ingredients"][0]["quantity"] = {"min": 2, "max": 1}
    elif change == "time-order":
        sample.update(created_at="2025-01-01T00:00:00Z", updated_at="2024-01-01T00:00:00Z")
    elif change == "country":
        sample["origins"] = [{"country": "ZZ", "region": None}]
    elif change == "language":
        sample["language"] = "zzzzzzzz"
    elif change == "repeated-image":
        sample["images"] = [{"asset_id": "x", "role": "additional"}] * 2
    elif change == "reviewed-empty":
        sample.update(status="reviewed", instructions=[])
    elif change == "missing-primary":
        sample["status"] = "published"
    elif change == "source-path":
        sample["source"]["file"] = "../private.pdf"
    else:
        sample["source"]["original_difficulty"] = {"filled": 4, "total": 3}
    with pytest.raises((CookbookError, ValidationError)):
        contracts.recipe(sample)


def test_cookbook_validates_each_reference(contracts, sample):
    book = {"title": "Proof", "id": sample["id"], "entries": [sample["id"]] * 3}
    assert contracts.book(book).document() == book
    assert contracts.book({**book, "entries": []}).entries == ()
    for bad in (["slug"], [{"recipe_id": sample["id"]}]):
        with pytest.raises(CookbookError):
            contracts.book({**book, "entries": bad})


def test_time_and_calorie_fields(contracts, sample):
    del sample["time"], sample["calories"]
    assert contracts.recipe(sample).document() == sample
    assert contracts.printable_recipe(sample).time is None

    for time in (0, 20, None):
        record = {**sample, "time": time, "calories": 650.5}
        assert contracts.recipe(record).document() == record
        printable = contracts.printable_recipe(record)
        assert printable.time == time and printable.calories == 650.5

    sample.update(time=20, times={"prep_minutes": 8, "cook_minutes": 25, "rest_minutes": 3})
    with pytest.raises(CookbookError, match=r"\$\.times"):
        contracts.printable_recipe(sample)


@pytest.mark.parametrize("translations", [
    {"it-IT": {"name": "Frittelle"}},
    {"IT": {"name": "Frittelle"}},
    {"it": {"name": " \t"}},
    {"it": {"quantity": 2}},
])
def test_translation_contract_rejects_malformed_entries(contracts, sample, translations):
    sample["translations"] = translations
    with pytest.raises(CookbookError, match="translations"):
        contracts.recipe(sample)
    with pytest.raises(ValidationError, match="translations"):
        Recipe.model_validate(sample)


def test_partial_translations_round_trip_and_are_checked_for_the_requested_language(contracts, sample):
    sample["translations"] = {"it": {"name": "Frittelle"}}
    sample["ingredients"][0]["translations"] = {"it": {"display_text": "50 g di farina"}, "de": {}}
    sample["instructions"][0]["translations"] = {"it": {"text": None}}
    assert contracts.recipe(sample).document() == sample

    original = contracts.printable_recipe(sample, language="en").print_text("en")
    assert original.name == sample["name"]
    assert original.ingredients[0][1] == sample["ingredients"][0]["original_text"]
    with pytest.raises(MissingTranslation) as error:
        contracts.printable_recipe(sample, language="it").print_text("it")
    assert "translations.it.description" in str(error.value)
    assert "instructions[0].translations.it.text" in str(error.value)
    assert "ingredients[0].translations.it.display_text" not in str(error.value)
