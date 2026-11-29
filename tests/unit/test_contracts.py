from copy import deepcopy

import pytest
from pydantic import ValidationError

from src.models.recipe import CookbookError


@pytest.mark.parametrize("value", [None, 1, 2, 3, 4, 5])
def test_difficulty_contract_and_model(contracts, sample, value):
    sample["difficulty"] = value
    assert contracts.recipe(sample).document() == sample


@pytest.mark.parametrize(("field", "value"), [
    ("difficulty", 0), ("difficulty", 6), ("difficulty", True), ("difficulty", "3"),
    ("id", "../../x"), ("schema_version", 3), ("unexpected", 1),
    ("times", {"prep_minutes": -1, "cook_minutes": None, "rest_minutes": 0}),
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


@pytest.mark.parametrize(("old", "new"), [(None, None), (1, 1), (2, 3), (3, 5)])
def test_migration_is_explicit_and_lossless(contracts, sample, old, new):
    sample.update(schema_version=1, difficulty=old)
    before = deepcopy(sample)
    with pytest.raises(CookbookError, match="migrate-v1"):
        contracts.recipe(sample)
    migrated = contracts.migrate_v1(sample).document()
    assert sample == before and migrated["id"] == before["id"] and migrated["revision"] == before["revision"]
    assert migrated["difficulty"] == new and migrated["schema_version"] == 2
    assert migrated["instructions"] == before["instructions"] and migrated["times"] == before["times"]
    if old is not None:
        assert migrated["source"]["original_difficulty"] == {"filled": old, "total": 3}


def test_cookbook_validates_each_reference(contracts, sample):
    book = {"schema_version": 1, "template": "classic-v1", "title": "Proof", "id": sample["id"],
            "entries": [{"recipe_id": sample["id"], "revision": 1}] * 3}
    assert len(contracts.book(book).entries) == 3
    for bad in ([], [{"recipe_id": "slug", "revision": 1}], [{"recipe_id": sample["id"], "revision": 0}]):
        with pytest.raises(CookbookError):
            contracts.book({**book, "entries": bad})
