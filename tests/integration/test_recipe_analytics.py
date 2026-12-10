from uuid import uuid4

import pytest

from src.models.recipe import CookbookError, RecipeFilters
from src.repositories.files import json_bytes
from src.services.analytics import analyze_recipes


def test_analytics_uses_the_same_filters_as_recipe_listing(workspace, contracts, sample):
    sample.update(name="Café demo", origins=[{"country": "FR", "region": "West"}], time=0)
    first = workspace.recipes.create(contracts.recipe(sample))
    sample.update(id=str(uuid4()), name="Café across borders",
                  origins=[{"country": "FR", "region": "North"}, {"country": "IT", "region": "West"}])
    workspace.recipes.create(contracts.recipe(sample))
    sample.update(id=str(uuid4()), name="Café with unknown time", origins=[{"country": "FR", "region": "West"}])
    sample.pop("time")
    workspace.recipes.create(contracts.recipe(sample))

    filters = RecipeFilters(country="fr", region="west", vegetarian=True, time_lt=10)
    matches = workspace.recipes.list("CAFÉ", filters=filters)
    report = analyze_recipes(matches)
    assert [row.id for row in report.recipes] == [row.id for row in workspace.recipes.list_summaries("CAFÉ", filters=filters)]
    assert report.recipe_count == 1
    assert report.recipes[0].id == first.id
    assert report.numeric["time"].minimum == 0
    assert analyze_recipes(workspace.recipes.list()).numeric["time"].missing == 1


def test_analytics_reports_a_bad_saved_record_without_writing_it(workspace, sample):
    sample["classification"]["category"] = "Salad"
    path = workspace.recipes.directory / f"invalid--{sample['id']}.json"
    path.parent.mkdir(parents=True)
    original = json_bytes(sample)
    path.write_bytes(original)

    with pytest.raises(CookbookError, match=r"invalid--.*\.json.*classification\.category"):
        analyze_recipes(workspace.recipes.list())
    assert path.read_bytes() == original
