import os
import socket
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
from pypdf import PdfReader

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from playwright.sync_api import Error as BrowserError, expect, sync_playwright

from src.course_settings import COURSE_COLORS
from src.repositories.collections import CollectionRepository
from src.web.app import PROJECT, create_app


@pytest.fixture
def local_app(workspace):
    if not (PROJECT / "web/dist/index.html").is_file():
        pytest.skip("Run pnpm build in web/ to test the app in a browser.")
    channel = os.environ.get("COOKBOOK_TEST_BROWSER") or ("chrome" if os.name == "nt" else None)
    app = create_app(workspace.root, browser_channel=channel)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, ws="none"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(.04)
            assert server.started, "Local HTTP server did not start"
            yield f"http://127.0.0.1:{port}", channel
        finally:
            server.should_exit = True
            thread.join(12)


def assert_pdf(page, size, width, height, output):
    page.get_by_role("button", name="Print PDF", exact=True).click()
    page.get_by_role("button", name="Generate PDF", exact=True).click()
    expect(page.get_by_text("PDF ready", exact=True)).to_be_visible(timeout=25000)
    link = page.get_by_role("link", name="Download", exact=True)
    response = page.request.get(link.get_attribute("href"))
    assert response.ok
    path = max(output.glob("*.pdf"), key=lambda file: file.stat().st_mtime_ns)
    assert response.body() == path.read_bytes()
    with PdfReader(path) as reader:
        assert len(reader.pages) == size
        for side in reader.pages:
            assert float(side.mediabox.width) * 25.4 / 72 == pytest.approx(width, abs=.2)
            assert float(side.mediabox.height) * 25.4 / 72 == pytest.approx(height, abs=.2)
            assert "BROWSER PANCAKES" in side.extract_text().upper()
    page.get_by_role("button", name="Dismiss export status").click()


def test_local_browser_recipe_assets_book_library_and_charts(local_app, workspace, photo):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1360, "height": 900}, color_scheme="light")
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        page.get_by_role("link", name="New recipe").click()
        page.get_by_label("Recipe name", exact=True).fill("Browser pancakes")
        page.get_by_label("Total time (min)", exact=True).fill("15")
        course = page.get_by_role("combobox", name="Course", exact=True)
        expect(course.locator("option")).to_have_count(len(COURSE_COLORS) + 1)
        assert course.locator("option").evaluate_all("options => options.map(option => option.value)") == [
            "", *sorted(COURSE_COLORS),
        ]
        course.select_option("main")
        expect(page.get_by_role("button", name="Add origin", exact=True)).to_have_count(0)
        page.get_by_label("Country", exact=True).select_option("IT")
        page.get_by_label("Region", exact=True).fill("Lazio")
        card = page.frame_locator('iframe[title="Printable recipe card"]')
        expect(card.get_by_role("heading", name="Browser pancakes", exact=True)).to_be_visible()
        page.get_by_role("button", name="Ingredients", exact=True).click()
        page.get_by_role("button", name="Add ingredient", exact=True).click()
        expect(page.get_by_label("Line that prints")).to_be_focused()
        page.get_by_label("Line that prints").fill("50 g flour")
        expect(card.get_by_text("50 g flour", exact=True)).to_be_visible()
        ingredient = page.get_by_role("button", name="50 g flour", exact=True)
        expect(ingredient).to_have_attribute("aria-expanded", "true")
        ingredient.click()
        expect(ingredient).to_have_attribute("aria-expanded", "false")
        expect(page.get_by_label("Ingredient name", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Method", exact=True).click()
        page.get_by_role("button", name="Add step", exact=True).click()
        expect(page.get_by_label("Instruction", exact=True)).to_be_focused()
        page.get_by_label("Instruction", exact=True).fill("Whisk and cook both sides.")
        step = page.get_by_role("button", name="Whisk and cook both sides.", exact=True)
        step.click()
        expect(step).to_have_attribute("aria-expanded", "false")
        expect(page.get_by_label("Instruction", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Artwork", exact=True).click()
        page.get_by_role("button", name="Choose primary", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        page.get_by_label("JPEG or PNG file").set_input_files(PROJECT / "examples/demo-pancakes.jpg")
        expect(page.get_by_alt_text("Optimized portrait")).to_be_visible()
        page.get_by_role("button", name="Import photo", exact=True).click()
        expect(card.locator(".photo img")).to_be_visible()
        page.get_by_role("button", name="Add icon", exact=True).click()
        page.get_by_role("button", name="Import icon", exact=True).click()
        page.get_by_label("JPEG or PNG file").set_input_files(photo)
        page.get_by_label("Name", exact=True).fill("Kitchen")
        page.get_by_role("button", name="Import icon", exact=True).click()
        expect(card.get_by_alt_text("Kitchen", exact=True)).to_be_visible()
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        recipe_url = page.url
        authored = workspace.recipes.list()[0].document()
        assert authored["classification"]["course"] == ["main"]
        assert authored["origins"] == [{"country": "IT", "region": "Lazio"}]
        page.screenshot(path=workspace.root / "recipe-screen.png")
        assert_pdf(page, 1, 210, 99, workspace.root / "output")

        page.get_by_role("link", name="Assets", exact=True).click()
        page.get_by_role("button", name="Flags", exact=True).click()
        page.get_by_role("button", name="Import flag", exact=True).click()
        page.get_by_label("JPEG or PNG file").set_input_files(photo)
        page.get_by_label("Country", exact=True).select_option("IT")
        page.get_by_role("dialog").get_by_role("button", name="Import flag", exact=True).click()
        expect(page.get_by_role("link", name="Browser pancakes", exact=True)).to_be_visible()
        page.get_by_role("link", name="Browser pancakes", exact=True).click()
        expect(card.get_by_alt_text("IT", exact=True)).to_be_visible()
        assert page.url == recipe_url

        page.get_by_role("navigation").get_by_role("link", name="Cookbooks", exact=True).click()
        page.get_by_role("link", name="New cookbook").click()
        page.get_by_label("Cookbook title").fill("Sunday table")
        page.get_by_role("button", name="Add recipes", exact=True).click()
        page.get_by_role("checkbox", name="Select Browser pancakes").check()
        page.get_by_role("button", name="Add selected recipes (1)", exact=True).click()
        page.get_by_role("button", name="Repeat Browser pancakes", exact=True).click()
        sheet = page.frame_locator('iframe[title="Cookbook sheet"]')
        expect(sheet.locator(".card")).to_have_count(2)
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert_pdf(page, 1, 210, 297, workspace.root / "output")
        page.get_by_role("navigation").get_by_role("link", name="Cookbooks", exact=True).click()
        delete = page.get_by_role("button", name="Delete Sunday table", exact=True)
        delete.click()
        dialog = page.get_by_role("dialog", name="Delete cookbook?")
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.get_by_role("link", name="Sunday table")).to_be_visible()
        delete.click()
        dialog.get_by_role("button", name="Delete cookbook", exact=True).click()
        expect(page.get_by_text("Create a cookbook to arrange recipes for A4 printing.")).to_be_visible()
        assert len(list((workspace.root / "output").glob("*.pdf"))) == 2

        page.get_by_role("navigation").get_by_role("link", name="Recipes", exact=True).click()
        page.get_by_role("checkbox", name="Select Browser pancakes").check()
        page.get_by_role("button", name="Add to library").click()
        page.get_by_role("button", name="Continue with 1 selected").click()
        page.get_by_label("Library name").fill("Brunch")
        page.get_by_role("button", name="Save", exact=True).click()
        page.get_by_role("link", name="Browse recipes").click()
        expect(page.get_by_role("link", name="Browser pancakes", exact=True)).to_be_visible()

        page.get_by_role("link", name="Visualizations", exact=True).click()
        page.get_by_label("Library", exact=True).select_option(label="Brunch")
        expect(page.get_by_role("heading", name="Recipes by course")).to_be_visible()
        page.get_by_role("button", name="Recipe measures", exact=True).click()
        expect(page.get_by_role("heading", name="Total time", exact=True)).to_be_visible()
        expect(page.locator(".chart-plot .main-svg").first).to_be_visible()
        page.get_by_role("link", name="Browser pancakes", exact=True).click()
        page.set_viewport_size({"width": 320, "height": 760})
        expect(card.get_by_role("heading", name="Browser pancakes", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        saved = workspace.recipes.list()[0].document()
        saved.update(
            id=str(uuid4()), name="Double card fixture",
            origins=[{"country": "IT", "region": None}, {"country": "FR", "region": None}],
            ingredients=[{**saved["ingredients"][0], "original_text": f"Ingredient {index}"} for index in range(25)],
            instructions=[{"text": f"Method step {index}.", "group": None} for index in range(20)],
        )
        workspace.recipes.create(workspace.recipes.contracts.recipe(saved))
        page.goto(url + "/recipes/" + saved["id"])
        expect(card.locator(".card.double")).to_be_visible()
        expect(page.get_by_text("210 × 198 mm", exact=True)).to_be_visible()
        expect(page.get_by_label("Country", exact=True)).to_have_value("IT")
        expect(page.get_by_text("Also recorded: France", exact=True)).to_be_visible()
        page.get_by_label("Region", exact=True).fill("Piemonte")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert workspace.recipes.get(saved["id"]).document()["origins"] == [
            {"country": "IT", "region": "Piemonte"}, {"country": "FR", "region": None},
        ]

        for size in ({"width": 1050, "height": 650}, {"width": 320, "height": 650}):
            page.set_viewport_size(size)
            for tab, last_line, field, add in (
                ("Ingredients", "Ingredient 24", "Line that prints", "Add ingredient"),
                ("Method", "Method step 19.", "Instruction", "Add step"),
            ):
                page.get_by_role("button", name=tab, exact=True).click()
                expect(page.get_by_label(field, exact=True)).to_have_count(0)
                last = page.get_by_role("button", name=last_line, exact=True)
                last.scroll_into_view_if_needed()
                assert page.evaluate("window.scrollY > 0")
                expect(page.get_by_role("button", name=add, exact=True)).to_be_in_viewport(ratio=1)
                last.click()
                expect(last).to_have_attribute("aria-expanded", "true")
                expect(page.get_by_label(field, exact=True)).to_have_value(last_line)
                last.click()
                expect(page.get_by_label(field, exact=True)).to_have_count(0)
        assert not errors, errors
        browser.close()


def test_recipe_removal_controls_and_recipe_picker_actions(local_app, workspace, contracts, sample):
    recipes = [
        workspace.recipes.create(contracts.recipe({
            **sample, "id": str(uuid4()), "slug": f"picker-recipe-{index:02}", "name": f"Picker recipe {index:02}",
        }))
        for index in range(1, 27)
    ]
    ids = [str(recipe.id) for recipe in recipes]
    book = workspace.builder.define("Original menu", [*ids[:3], ids[0]], 1)
    libraries = CollectionRepository(workspace.root / "data/libraries", contracts)
    library = contracts.collection({"id": str(uuid4()), "name": "Picker library", "recipe_ids": ids[:4]})
    libraries.save(library)
    url, channel = local_app

    def open_picker_and_add(page):
        page.get_by_role("button", name="Add recipes", exact=True).click()
        chooser = page.get_by_role("dialog", name="Choose recipes")
        expect(chooser.get_by_role("button", name="Add selected recipes (0)", exact=True)).to_be_in_viewport(ratio=1)
        select = chooser.get_by_role("checkbox", name="Select Picker recipe 24", exact=True)
        select.scroll_into_view_if_needed()
        assert chooser.locator(".dialog-body").evaluate("body => body.scrollTop") > 0
        expect(chooser.get_by_role("button", name="Add all matches", exact=True)).to_be_in_viewport(ratio=1)
        select.check()
        add = chooser.get_by_role("button", name="Add selected recipes (1)", exact=True)
        expect(add).to_be_in_viewport(ratio=1)
        add.click()
        expect(chooser).to_be_hidden()

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1050, "height": 650})
        page.set_default_timeout(10000)
        page.goto(url + "/cookbooks/new")
        open_picker_and_add(page)
        expect(page.get_by_role("link", name="Picker recipe 24", exact=True)).to_be_visible()
        page.get_by_label("Cookbook title").fill("Another menu")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()

        page.set_viewport_size({"width": 320, "height": 650})
        page.goto(url + "/libraries/" + str(library.id))
        open_picker_and_add(page)
        page.get_by_label("Library name").fill("Renamed library")
        for index in (1, 2):
            page.get_by_role("checkbox", name=f"Select Picker recipe {index:02}", exact=True).check()
        bulk = page.get_by_role("button", name="Delete selected", exact=True)
        expect(bulk).to_have_count(0)
        page.get_by_role("checkbox", name="Select Picker recipe 03", exact=True).check()
        bulk.click()
        page.get_by_role("dialog", name="Delete recipes?").get_by_role("button", name="Delete 3 recipes", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 01", exact=True)).to_have_count(0)
        expect(page.get_by_label("Library name")).to_have_value("Renamed library")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert libraries.get(library.id).document()["recipe_ids"] == [ids[3], ids[23]]
        assert workspace.books.get(str(book.id)).entries == ()

        page.get_by_role("button", name="Delete Picker recipe 04", exact=True).click()
        page.get_by_role("dialog", name="Delete recipe?").get_by_role("button", name="Delete recipe", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 04", exact=True)).to_have_count(0)

        page.set_viewport_size({"width": 1050, "height": 650})
        page.goto(url + "/recipes")
        for index in range(5, 8):
            page.get_by_role("checkbox", name=f"Select Picker recipe {index:02}", exact=True).check()
        page.get_by_role("button", name="Delete selected", exact=True).click()
        page.get_by_role("dialog", name="Delete recipes?").get_by_role("button", name="Delete 3 recipes", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 05", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="Delete selected", exact=True)).to_have_count(0)

        page.get_by_role("button", name="Delete Picker recipe 08", exact=True).click()
        confirm = page.get_by_role("dialog", name="Delete recipe?")
        confirm.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 08", exact=True)).to_be_visible()
        page.get_by_role("button", name="Delete Picker recipe 08", exact=True).click()
        confirm.get_by_role("button", name="Delete recipe", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 08", exact=True)).to_have_count(0)

        page.get_by_role("link", name="Picker recipe 09", exact=True).click()
        page.get_by_label("Recipe name", exact=True).fill("An unsaved name")
        page.get_by_role("button", name="Delete recipe", exact=True).click()
        confirm.get_by_role("button", name="Delete recipe", exact=True).click()
        expect(page).to_have_url(url + "/recipes")
        assert page.request.get("/api/recipes/" + ids[8]).status == 404
        browser.close()
