from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from src.cli import PROJECT
from src.repositories.assets import AssetStore
from src.repositories.books import BookRepository
from src.repositories.card_settings import CardSettingsRepository
from src.repositories.contracts import Contracts
from src.repositories.files import read_json
from src.repositories.nutrition import JsonFoodRepository
from src.repositories.recipes import JsonRecipeRepository
from src.services.cookbooks import CookbookBuilder
from src.services.library import Library


@pytest.fixture(scope="session")
def contracts():
    return Contracts(PROJECT / "schemas")


@pytest.fixture
def sample():
    return read_json(PROJECT / "examples/recipe.example.json")


@pytest.fixture
def workspace(tmp_path, contracts):
    assets = AssetStore(tmp_path / "assets")
    recipes = JsonRecipeRepository(tmp_path / "data/recipes", contracts)
    books = BookRepository(tmp_path / "data/cookbooks", contracts)
    library = Library(recipes, assets)
    settings = CardSettingsRepository(tmp_path / "data/card-settings.json")
    foods = JsonFoodRepository(tmp_path / "data")
    return SimpleNamespace(root=tmp_path, assets=assets, recipes=recipes, books=books, library=library,
                           settings=settings, foods=foods, builder=CookbookBuilder(library, books, contracts, settings, foods))


@pytest.fixture
def photo(workspace):
    path = workspace.assets.root / "img/demo/demo-cafe.png"
    path.parent.mkdir(parents=True)
    image = Image.new("RGB", (270, 180), "#5a892e")
    ImageDraw.Draw(image).rectangle((150, 0, 270, 180), fill="#ca4030")
    image.save(path)
    return path


@pytest.fixture
def saved(workspace, contracts, sample, photo):
    relative = photo.relative_to(workspace.assets.root).as_posix()
    asset_id = workspace.assets.optimize_photo(relative, "right")
    sample.update(name="Demo café", slug="demo-cafe", images=[{"asset_id": asset_id}])
    sample["ingredients"][-1].update(name="Café leaves", original_text="Café leaves")
    return workspace.library.save(contracts.recipe(sample))
