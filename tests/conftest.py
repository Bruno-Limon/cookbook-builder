from pathlib import Path
from types import SimpleNamespace

import pytest
import reportlab
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from src.cli import PROJECT
from src.importers.card_pdf import extract_card
from src.repositories.assets import AssetStore
from src.repositories.books import BookRepository
from src.repositories.contracts import Contracts
from src.repositories.files import read_json
from src.repositories.recipes import JsonRecipeRepository
from src.repositories.staging import StagingStore
from src.services.cookbooks import CookbookBuilder
from src.services.ingest import Intake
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
    stages = StagingStore(tmp_path / "data/staging")
    books = BookRepository(tmp_path / "data/cookbooks", contracts)
    library = Library(recipes, assets)
    return SimpleNamespace(root=tmp_path, assets=assets, recipes=recipes, stages=stages, books=books,
                           library=library, intake=Intake(library, contracts, stages),
                           builder=CookbookBuilder(library, books, contracts))


@pytest.fixture
def photo(workspace):
    path = workspace.assets.root / "img/demo/demo-cafe.png"
    path.parent.mkdir(parents=True)
    image = Image.new("RGB", (270, 180), "#5a892e")
    ImageDraw.Draw(image).rectangle((150, 0, 270, 180), fill="#ca4030")
    image.save(path)
    return path


@pytest.fixture
def make_pdf(tmp_path):
    pdfmetrics.registerFont(TTFont("FixtureText", str(Path(reportlab.__file__).parent / "fonts/Vera.ttf")))
    def make(name="source.pdf", rating=1, symbols=True, title="Demo café", words="10 g oats",
             extra_tail=False):
        path = tmp_path / name
        c = Canvas(str(path), pagesize=(595, 842), invariant=True)
        c.setTitle("Synthetic native card source")
        for slot, title_text in ((0, title), (1, "Middle dish")):
            y = 842 - 280 * slot
            x = 202 if slot == 0 else 9
            c.setFillColorRGB(.26, .26, .26)
            c.setFont("Helvetica-Bold", 35)
            c.drawString(x, y - 42, title_text)
            if rating is not None:
                for i in range(3):
                    c.setStrokeColorRGB(1, .6, 0)
                    c.setFillColorRGB(1, .6, 0)
                    c.circle(x + 9 + i * 22, y - 67, 7, fill=int(i < rating), stroke=1)
            if symbols:
                mark = Image.new("RGB", (30, 20), "#2d608a")
                c.drawImage(ImageReader(mark), x + 84, y - 76, width=26, height=17)
            c.setFillColorRGB(.26, .26, .26)
            c.setFont("Helvetica", 12)
            c.drawString(x, y - 102, "A synthetic dish for layout tests.")
            c.setFont("FixtureText", 11)
            for col, items in ((x + 4, [words, "Café leaves"]), (x + 180, ["Wash leaves.", "Mix to serve."])):
                for i, text in enumerate(items):
                    c.drawString(col, y - 129 - 16 * i, "•")
                    c.drawString(col + 17, y - 129 - 16 * i, text)
            c.drawString(x + 201, y - 159, "Serve warm.")
            if slot == 0 and extra_tail:
                c.drawString(x + 4, y - 291, "•")
                c.drawString(x + 21, y - 291, "Last leaf")
        c.showPage()
        c.setFont("Helvetica-Bold", 36)
        c.drawString(20, 800, "Introduction")
        c.save()
        return path
    return make


@pytest.fixture
def staged(workspace, make_pdf, photo):
    card = extract_card(make_pdf(), 1, 1)
    return workspace.intake.stage(card, language="en", focus="right")


@pytest.fixture
def saved(workspace, staged):
    return workspace.intake.commit(staged["stage_key"])
