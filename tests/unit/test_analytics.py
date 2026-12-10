from copy import deepcopy
from uuid import uuid4

import pytest

from src.models.analytics import AnalyticsFilters, AnalyticsReport
from src.models.recipe import Conflict, CookbookError
from src.services.analytics import analyze_recipes


def test_breakdowns_count_distinct_recipes_and_preserve_unknowns(contracts, sample):
    sample.update(
        origins=[{"country": "FR", "region": "West"}, {"country": "FR", "region": "North"},
                 {"country": "IT", "region": "West"}],
        time=0, calories=0, created_at="2026-01-30T12:00:00Z", updated_at="2026-02-01T13:00:00+00:00",
    )
    sample["classification"]["course"] = ["breakfast", "dessert"]
    first = contracts.recipe(sample)
    sample.update(id=str(uuid4()), origins=[{"country": None, "region": "West"}], time=30, calories=150.5,
                  status="archived", images=[{"asset_id": "demo", "alt_text": "Pancakes"}], icons=["spicy"])
    second = contracts.recipe(sample)
    sample.update(id=str(uuid4()), origins=[], time=None, calories=None, difficulty=None, language=None, images=[],
                  classification={"category": None, "course": [], "tags": []}, icons=[])
    sample["dietary"]["vegetarian"] = False
    third = contracts.recipe(sample)

    report = analyze_recipes(iter((first, second, third)))
    assert report.recipe_count == 3
    assert {row.value: row.count for row in report.counts["country"]} == {"FR": 1, "IT": 1, None: 2}
    assert {(row.country, row.region): row.count for row in report.regions} == {
        ("FR", "West"): 1, ("FR", "North"): 1, ("IT", "West"): 1, (None, "West"): 1,
    }
    assert {row.value: row.count for row in report.counts["course"]} == {"breakfast": 2, "dessert": 2, None: 1}
    assert {(row.x, row.y): row.count for row in report.course_by_country}["breakfast", "FR"] == 1
    assert {(row.x, row.y): row.count for row in report.difficulty_by_course}[1, "dessert"] == 2
    assert {row.value: row.count for row in report.counts["status"]} == {"draft": 1, "archived": 2}
    assert report.counts["created_month"][0].value == "2026-01"
    assert report.counts["updated_month"][0].value == "2026-02"
    assert report.dietary["vegetarian"].model_dump() == {"yes": 2, "no": 1, "unknown": 0}
    assert report.dietary["gluten_free"].unknown == 3
    assert report.coverage["dietary.vegetarian"].present == 3
    assert report.coverage["images"].present == 1
    assert report.coverage["icons"].present == 1
    assert {row.value: row.count for row in report.counts["photo_count"]} == {0: 2, 1: 1}
    assert {row.value: row.count for row in report.counts["icon"]} == {"spicy": 1}
    assert report.coverage["images.alt_text"].present == 1
    assert report.coverage["calories"].present == 2
    assert report.numeric["time"].model_dump() == {
        "known": 2, "missing": 1, "minimum": 0, "median": 15, "mean": 15, "maximum": 30,
    }
    assert report.numeric["calories"].minimum == 0
    assert report.numeric["calories"].mean == 75.25
    assert report.recipes[0].id == first.id
    assert report.recipes[0].calories == 0
    assert "calories" in report.recipes[2].missing_fields
    assert AnalyticsReport.model_validate_json(report.model_dump_json()) == report


def test_ingredients_and_translations_use_authored_content(contracts, sample):
    ingredient = sample["ingredients"][0]
    sample["ingredients"] = [
        {**ingredient, "name": " Crème   fraîche ", "quantity": {"min": 10, "max": 15}, "optional": False},
        {**ingredient, "name": "CRE\u0300ME FRAÎCHE", "translations": {"it": {"display_text": "Panna acida"}}},
        {**ingredient, "name": "Citrus"},
        {**ingredient, "name": None, "quantity": None, "unit": None},
    ]
    sample["translations"] = {"es": {"name": None}, "fr": {"group_labels": {"Dough": "Pâte"}}}
    sample["instructions"][0]["translations"] = {"it": {"text": "Mescolare."}, "es": {}}
    other = deepcopy(sample)
    other.update(id=str(uuid4()), ingredients=other["ingredients"][:1])
    other["translations"] = {}
    other["instructions"][0]["translations"] = {}
    originals = [contracts.recipe(record) for record in (sample, other)]

    report = analyze_recipes(originals, pair_limit=2)
    assert report.ingredient_line_count == 5
    assert [(row.value, row.count) for row in report.counts["ingredient"]] == [("crème fraîche", 2), ("citrus", 1)]
    assert {row.value: row.count for row in report.counts["ingredient_unit"]} == {"g": 4, None: 1}
    assert report.ingredient_coverage["name"].present == 4
    assert report.ingredient_coverage["quantity"].present == 4
    assert report.ingredient_coverage["optional"].present == 2
    assert report.pair_ingredients == ("crème fraîche", "citrus")
    assert [pair.model_dump() for pair in report.ingredient_pairs] == [{"first": "citrus", "second": "crème fraîche", "count": 1}]
    assert report.recipes[0].translation_languages == ("fr", "it")
    assert report.coverage["translations"].present == 1
    assert report.recipes[0].ingredient_names == ("citrus", "crème fraîche")
    assert originals[0].ingredients[0].name == " Crème   fraîche "
    assert analyze_recipes(originals, pair_limit=1).ingredient_pairs == ()
    matching = AnalyticsFilters(status="draft", course="breakfast", tag="demo", language="EN", ingredient="  CITRUS ")
    assert [row.id for row in analyze_recipes(originals, filters=matching).recipes] == [originals[0].id]
    assert analyze_recipes(originals, filters=AnalyticsFilters(status="archived", ingredient="citrus")).recipe_count == 0


def test_empty_selection_and_invalid_inputs(contracts, sample):
    report = analyze_recipes([])
    assert report.recipe_count == 0
    assert report.recipes == ()
    assert all(not buckets for buckets in report.counts.values())
    assert report.numeric["calories"].mean is None
    assert report.coverage["time"].model_dump() == {"present": 0, "missing": 0}
    assert report.ingredient_coverage["name"].present == 0
    with pytest.raises(CookbookError, match="nonnegative"):
        analyze_recipes([], pair_limit=-1)
    recipe = contracts.recipe(sample)
    with pytest.raises(Conflict, match="duplicate recipe IDs"):
        analyze_recipes([recipe, recipe])
