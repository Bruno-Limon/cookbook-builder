from io import BytesIO
import json
import os
from pathlib import Path
import re
import socket
from threading import Thread
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from playwright.sync_api import Error as BrowserError, expect, sync_playwright

from src.course_settings import COURSE_COLORS
from src.models.card_design import CardDesign
from src.models.nutrition import FattyAcids, FoodInput, Minerals, Nutrients, Vitamins
from src.repositories.collections import CollectionRepository
from src.repositories.files import digest
from src.repositories.nutrition import JsonFoodRepository, food_token
from src.web.app import PROJECT, create_app


@pytest.fixture
def local_app(workspace):
    ui = Path(os.environ["COOKBOOK_TEST_UI_DIR"]) if "COOKBOOK_TEST_UI_DIR" in os.environ else PROJECT / "web/dist"
    if not (ui / "index.html").is_file():
        pytest.skip("Run pnpm build in web/ to test the app in a browser.")
    channel = os.environ.get("COOKBOOK_TEST_BROWSER") or ("chrome" if os.name == "nt" else None)
    app = create_app(workspace.root, browser_channel=channel, ui_directory=ui.resolve())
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


def recipe_action(page, name, menu_label="Recipe actions"):
    trigger = page.get_by_role("button", name=menu_label, exact=True)
    expect(trigger).to_be_visible()
    if trigger.get_attribute("aria-expanded") != "true":
        trigger.click()
    return page.get_by_role("group", name=menu_label, exact=True).get_by_role("button", name=name, exact=True)


def assert_pdf(page, size, width, height, output):
    if "/recipes/" in page.url:
        recipe_action(page, "Print PDF").click()
    else:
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


def pick_sidebar_option(page, control, name):
    page.get_by_role("button", name=control, exact=True).click()
    page.get_by_role("group", name=control, exact=True).get_by_role("button", name=name, exact=True).click()


def open_plan_choices(page, kind):
    plan = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
    plan.get_by_role("button", name="Add recipe or ingredient", exact=True).click()
    page.get_by_role("dialog", name="Add recipe or ingredient", exact=True).get_by_role("button", name=kind, exact=True).click()
    return page.get_by_role("dialog", name="Choose recipes" if kind == "Recipe" else "Add ingredient", exact=True)


def test_recipe_ingredient_picker_saves_forms_and_browses_uncategorized(local_app, workspace, saved):
    catalog = JsonFoodRepository(workspace.root / "data")
    raw = catalog.create(FoodInput(name="Chicken Breast", form="Skinless, Raw", food_group="Meats"))
    roasted = catalog.create(FoodInput(name="Chicken Breast", form="Skin-On, Roasted", food_group="Meats"))
    egg = catalog.create(FoodInput(name="Egg"))
    for index in range(18):
        catalog.create(FoodInput(name=f"Test food {index}", food_group="Meats"))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 720}, is_mobile=True, has_touch=True)
        page.goto(f"{url}/recipes/{saved.id}")
        ingredients = page.get_by_role("button", name="Ingredients", exact=True)
        ingredients.click()
        row = page.locator(".recipe-edit-row").first
        row.get_by_role("button", name=saved.ingredients[0].original_text, exact=True).click()
        choose = row.get_by_role("button", name="Choose ingredient", exact=True)
        choose.click()
        dialog = page.get_by_role("dialog", name="Choose ingredient", exact=True)
        search = dialog.get_by_role("searchbox", name="Search ingredients", exact=True)
        groups = dialog.get_by_role("combobox", name="Food group", exact=True)
        raw_label = "Chicken Breast (Skinless, Raw)"
        roasted_label = "Chicken Breast (Skin-On, Roasted)"
        raw_option = dialog.get_by_role("button", name=raw_label, exact=True)
        roasted_option = dialog.get_by_role("button", name=roasted_label, exact=True)
        expect(search).to_be_focused()
        expect(groups.locator("option:checked")).to_have_text("All food groups")
        expect(raw_option).to_have_count(0)
        dialog.get_by_role("button", name="Meats", exact=True).click()
        expect(groups.locator("option:checked")).to_have_text("Meats")
        results = dialog.locator(".ingredient-picker-results")
        assert results.evaluate("list => { list.scrollTop = list.scrollHeight; return list.scrollTop; }") > 0
        expect(search).to_be_in_viewport()
        expect(groups).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        search.fill("egg")
        expect(dialog.get_by_text("No ingredients match this search.")).to_be_visible()
        groups.select_option(label="All food groups")
        expect(dialog.get_by_role("heading", name="Uncategorized", exact=True)).to_be_visible()
        expect(dialog.get_by_role("button", name="Egg", exact=True)).to_be_visible()
        search.fill("chicken breast")
        expect(raw_option).to_be_visible()
        expect(roasted_option).to_be_visible()
        search.fill("chicken breast raw skinless")
        expect(roasted_option).to_have_count(0)
        search.press("ArrowDown")
        expect(raw_option).to_be_focused()
        raw_option.press("Enter")
        expect(dialog).to_be_hidden()
        selected = row.get_by_role("button", name=f"Change {raw_label}", exact=True)
        expect(selected).to_be_focused()
        selected.press("Enter")
        expect(search).to_be_focused()
        search.press("Escape")
        expect(selected).to_be_focused()
        printed = row.get_by_label("Print", exact=True)
        expect(printed).to_have_value(saved.ingredients[0].original_text)
        printed.fill("150 g chicken breast for roasting")

        page.get_by_role("button", name="Add ingredient", exact=True).click()
        new_row = page.locator(".recipe-edit-row").last
        new_row.get_by_role("button", name="Choose ingredient", exact=True).click()
        dialog.get_by_role("button", name="Uncategorized", exact=True).click()
        expect(groups.locator("option:checked")).to_have_text("Uncategorized")
        dialog.get_by_role("button", name="Egg", exact=True).click()
        expect(new_row.get_by_role("button", name="Change Egg", exact=True)).to_be_visible()
        new_row.get_by_label("Print", exact=True).fill("1 egg, beaten, for breading")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        record = workspace.recipes.get(saved.id)
        assert record.ingredients[0].food_id == raw.id
        assert record.ingredients[0].name == raw.name
        assert record.ingredients[-1].food_id == egg.id
        assert record.ingredients[-1].original_text == "1 egg, beaten, for breading"
        assert record.ingredients[1].document() == saved.ingredients[1].document()

        page.reload()
        ingredients.click()
        row.get_by_role("button", name="150 g chicken breast for roasting", exact=True).click()
        expect(selected).to_be_visible()
        catalog.delete(raw.id, token=food_token(raw))
        page.reload()
        ingredients.click()
        row.get_by_role("button", name="150 g chicken breast for roasting", exact=True).click()
        expect(row.get_by_text("Catalog entry unavailable", exact=False)).to_be_visible()
        choose.click()
        search.fill("roasted chicken breast")
        roasted_option.click()
        expect(printed).to_have_value("150 g chicken breast for roasting")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert workspace.recipes.get(saved.id).ingredients[0].food_id == roasted.id
        browser.close()


def test_recipe_calories_update_before_save_and_manual_override_can_be_cleared(local_app, workspace, saved):
    grain = workspace.foods.create(FoodInput(name="Test grain", nutrients=Nutrients(
        energy_kcal=241.2, protein_g=20, total_fat_g=4, total_carbohydrate_g=60, minerals=Minerals(iron_mg=8),
    )))
    oil = workspace.foods.create(FoodInput(name="Test oil", grams_per_ml=.9, nutrients=Nutrients(
        energy_kcal=801.2, total_fat_g=90, total_carbohydrate_g=0,
    )))
    record = saved.document()
    ingredient = {**record["ingredients"][0], "food_id": grain.id, "quantity": .05, "unit": "kg",
                  "preparation": "Older preparation note"}
    workspace.recipes.update(workspace.recipes.contracts.recipe({
        **record, "calories": None, "ingredients": [ingredient],
    }))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{url}/recipes/{saved.id}")
        card = page.frame_locator('iframe[title="Printable recipe card"]').locator(".calories")
        expect(card).to_have_text("120 kcal")
        tabs = page.get_by_role("group", name="Recipe fields", exact=True)
        expect(tabs.get_by_role("button")).to_have_text(["Details", "Ingredients", "Method", "Artwork", "Nutrition"])
        nutrition = tabs.get_by_role("button", name="Nutrition", exact=True)
        panel = page.get_by_role("complementary", name="Nutrition", exact=True)
        overview = panel.get_by_role("region", name="Nutrition at a glance", exact=True)
        energy = overview.get_by_role("article", name="Energy", exact=True)
        close_nutrition = panel.get_by_role("button", name="Close nutrition", exact=True)
        card_preview = page.get_by_role("complementary", name="Recipe preview", exact=True)
        ingredients = tabs.get_by_role("button", name="Ingredients", exact=True)
        ingredients.click()
        rows = page.locator(".recipe-edit-row")
        expect(rows.first.locator(".recipe-row-nutrition")).to_have_text("120 kcal · Protein 10 g · Fat 2 g · Carbs 30 g")
        rows.first.get_by_role("button", name=ingredient["original_text"], exact=True).click()
        first_calories = rows.first.get_by_label("Ingredient calories", exact=True)
        expect(first_calories).to_have_text("120 kcal")
        amount = rows.first.get_by_label("Amount (g)", exact=True)
        expect(amount).to_have_value("50")
        expect(rows.first.get_by_label("Unit", exact=True)).to_have_count(0)
        expect(rows.first.get_by_label("Preparation", exact=True)).to_have_count(0)

        nutrition.click()
        expect(ingredients).to_have_attribute("aria-pressed", "true")
        expect(nutrition).to_have_attribute("aria-pressed", "true")
        expect(amount).to_be_visible()
        expect(card_preview).to_be_hidden()
        expect(overview.get_by_text("Whole recipe", exact=True)).to_be_visible()
        expect(energy.locator(".diet-overview-value")).to_have_text("120 kcal")
        editor_box = page.get_by_role("region", name="Recipe editor", exact=True).bounding_box()
        panel_box = panel.bounding_box()
        assert panel_box["x"] >= editor_box["x"] + editor_box["width"]
        minerals = overview.get_by_role("button", name="Minerals", exact=True)
        minerals.click()
        iron = overview.get_by_role("listitem").filter(has=page.get_by_text("Iron", exact=True))
        expect(iron.get_by_text("4 mg", exact=True)).to_be_visible()
        amount.fill("80")
        expect(first_calories).to_have_text("192 kcal")
        expect(energy.locator(".diet-overview-value")).to_have_text("192 kcal")
        expect(iron.get_by_text("6.4 mg", exact=True)).to_be_visible()
        expect(minerals).to_have_attribute("aria-pressed", "true")
        close_nutrition.click()
        expect(nutrition).to_have_attribute("aria-pressed", "false")
        expect(nutrition).to_be_focused()
        expect(panel).to_be_hidden()
        expect(card_preview).to_be_visible()
        expect(card).to_have_text("192 kcal")
        expect(amount).to_be_visible()
        rows.first.get_by_role("button", name=ingredient["original_text"], exact=True).click()
        expect(rows.first.locator(".recipe-row-nutrition")).to_have_text("192 kcal · Protein 16 g · Fat 3.2 g · Carbs 48 g")

        page.get_by_role("button", name="Add ingredient", exact=True).click()
        second = rows.last
        expect(card).to_have_text("Calories pending")
        expect(second.get_by_label("Ingredient calories", exact=True)).to_have_text("Calories pending")
        nutrition.click()
        expect(second.get_by_label("Amount (g)", exact=True)).to_be_visible()
        expect(energy.get_by_text("Partial", exact=True)).to_be_visible()
        second.get_by_role("button", name="Choose ingredient", exact=True).click()
        picker = page.get_by_role("dialog", name="Choose ingredient", exact=True)
        picker.get_by_role("searchbox", name="Search ingredients", exact=True).fill("Test oil")
        picker.get_by_role("button", name="Test oil", exact=True).click()
        second.get_by_label("Amount (g)", exact=True).fill("18")
        expect(second.get_by_label("Ingredient calories", exact=True)).to_have_text("144 kcal")
        expect(energy.locator(".diet-overview-value")).to_have_text("337 kcal")
        second.get_by_label("Print", exact=True).fill("20 ml test oil")
        with page.expect_popup() as food_tab:
            second.get_by_role("link", name="Test oil", exact=True).click()
        expect(food_tab.value).to_have_url(f"{url}/nutrition/{oil.id}")
        expect(food_tab.value.get_by_role("heading", name="Test oil", exact=True)).to_be_visible()
        food_tab.value.close()
        second.get_by_role("button", name="20 ml test oil", exact=True).click()
        expect(second.locator(".recipe-row-nutrition")).to_have_text("144 kcal · Protein — · Fat 16.2 g · Carbs 0 g")

        protein = overview.get_by_role("article", name="Protein", exact=True)
        expect(protein.locator(".diet-overview-value")).to_have_text("16 g")
        expect(protein.get_by_text("Partial", exact=True)).to_be_visible()
        minerals.click()
        expect(iron.get_by_text("6.4 mg", exact=True)).to_be_visible()
        assert len(workspace.recipes.get(saved.id).ingredients) == 1

        details = tabs.get_by_role("button", name="Details", exact=True)
        details.click()
        expect(nutrition).to_have_attribute("aria-pressed", "true")
        expect(details).to_have_attribute("aria-pressed", "true")
        override = page.get_by_label("Calories (kcal)", exact=True)
        total = page.get_by_label("Calculated calories", exact=True)
        expect(override).to_have_value("")
        expect(total).to_have_text("Calculated 337 kcal")
        override.fill("123.95")
        expect(override).to_have_value("123")
        expect(energy.locator(".diet-overview-value")).to_have_text("123 kcal")
        override.fill("0")
        expect(total).to_have_text("Calculated 337 kcal")
        expect(energy.locator(".diet-overview-value")).to_have_text("0 kcal")
        expect(energy.get_by_text("Manual calories", exact=True)).to_be_visible()
        close_nutrition.click()
        expect(card).to_have_text("0 kcal")
        nutrition.click()
        override.fill("")
        expect(energy.locator(".diet-overview-value")).to_have_text("337 kcal")
        close_nutrition.click()
        expect(card).to_have_text("337 kcal")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        persisted = workspace.recipes.get(saved.id)
        assert persisted.calories is None
        assert persisted.ingredients[-1].food_id == oil.id
        assert persisted.ingredients[-1].quantity == 18
        assert persisted.ingredients[-1].unit is None
        assert persisted.ingredients[0].preparation == "Older preparation note"
        page.reload()
        expect(card).to_have_text("337 kcal")

        ingredients.click()
        nutrition.click()
        for _ in range(4):
            page.get_by_role("button", name="Add ingredient", exact=True).click()
        rows.last.get_by_label("Amount (g)", exact=True).scroll_into_view_if_needed()
        assert page.evaluate("window.scrollY") > 0
        expect(close_nutrition).to_be_in_viewport()
        close_nutrition.click()
        expect(card_preview.get_by_role("heading", name="Card preview", exact=True)).to_be_in_viewport()
        expect(card).to_have_text("Calories pending")
        browser.close()


def test_cooking_mode_scales_ingredients_and_guides_steps_on_mobile(local_app, workspace, sample):
    flour, milk, egg, salt = sample["ingredients"]
    egg = {**egg, "name": None, "group": "Batter"}
    egg.pop("unit")
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 2, "ingredients": [
            {**flour, "group": "Batter"}, {**milk, "quantity": {"min": 75, "max": 90}, "group": "Batter"},
            egg, {**salt, "optional": True},
        ],
        "instructions": [
            {"text": "Whisk ingredients until smooth.", "group": "Batter"},
            {"text": "Cook small portions until golden on both sides.", "group": "Cooking"},
        ],
    }))
    legacy = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "id": str(uuid4()), "slug": None, "name": "Legacy cooking recipe", "servings": None, "instructions": [],
    }))
    before = workspace.recipes.get(recipe.id).document()
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 720}, is_mobile=True, has_touch=True)
        page.goto(f"{url}/recipes/{recipe.id}")
        recipe_action(page, "Cooking mode").click()
        dialog = page.get_by_role("dialog", name="Cooking mode", exact=True)
        ingredients = dialog.get_by_role("region", name="Ingredients", exact=True)
        method = dialog.get_by_role("region", name="Method", exact=True)
        servings = ingredients.get_by_role("spinbutton", name="Servings", exact=True)
        expect(servings).to_have_value("2")
        expect(ingredients.get_by_role("heading", name="Batter", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("50 g flour", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("75–90 ml", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("25 g", exact=True)).to_be_visible()
        expect(method).to_be_hidden()
        servings.fill("4")
        expect(ingredients.get_by_text("100 g", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("150–180 ml", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("50 g", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("1 large egg", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("A pinch of salt", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("Amount as written, no measured quantity", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("Optional", exact=True)).to_be_visible()
        line = ingredients.locator(".cooking-ingredient").first
        line.tap()
        expect(line.get_by_role("checkbox")).to_be_checked()
        expect(ingredients.get_by_text("1 of 4 checked", exact=True)).to_be_visible()
        assert line.bounding_box()["height"] >= 44

        servings.fill("0.5")
        expect(ingredients.get_by_text("12.5 g", exact=True)).to_be_visible()
        expect(ingredients.get_by_text("18.75–22.5 ml", exact=True)).to_be_visible()
        servings.fill("0")
        expect(servings).to_have_attribute("aria-invalid", "true")
        expect(ingredients.get_by_text("12.5 g", exact=True)).to_be_visible()
        ingredients.get_by_role("button", name="Increase servings", exact=True).tap()
        expect(servings).to_have_value("1.5")
        ingredients.get_by_role("button", name="Decrease servings", exact=True).tap()
        expect(servings).to_have_value("0.5")
        assert dialog.locator(".cooking-columns").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        expect(dialog.get_by_role("button", name="Method", exact=True)).to_be_in_viewport()

        dialog.get_by_role("button", name="Method", exact=True).tap()
        expect(ingredients).to_be_hidden()
        expect(method.get_by_text("Step 1 of 2", exact=True)).to_be_visible()
        expect(method.get_by_text(recipe.instructions[0].text, exact=True)).to_be_visible()
        expect(method.get_by_role("button", name="Previous step", exact=True)).to_be_disabled()
        assert method.locator(".cooking-instruction p").evaluate("el => parseFloat(getComputedStyle(el).fontSize)") >= 21
        method.get_by_role("button", name="Next step", exact=True).tap()
        expect(method.get_by_text("Step 2 of 2", exact=True)).to_be_visible()
        expect(method.get_by_text(recipe.instructions[1].text, exact=True)).to_be_visible()
        dialog.get_by_role("button", name="Ingredients", exact=True).tap()
        expect(ingredients.get_by_role("checkbox").first).to_be_checked()
        expect(servings).to_have_value("0.5")
        dialog.get_by_role("button", name="Method", exact=True).tap()
        expect(method.get_by_text("Step 2 of 2", exact=True)).to_be_visible()
        method.get_by_role("button", name="Previous step", exact=True).tap()
        expect(method.get_by_text(recipe.instructions[0].text, exact=True)).to_be_visible()
        method.get_by_role("button", name="Next step", exact=True).tap()
        method.get_by_role("button", name="Finish cooking", exact=True).tap()
        expect(method.get_by_text("Recipe complete!", exact=True)).to_be_visible()
        method.get_by_role("button", name="Done", exact=True).tap()
        expect(dialog).to_be_hidden()
        assert workspace.recipes.get(recipe.id).document() == before

        page.get_by_label("Recipe name", exact=True).fill("An edited recipe")
        recipe_action(page, "Cooking mode").click()
        expect(dialog.get_by_role("heading", name="An edited recipe", exact=True)).to_be_visible()
        expect(servings).to_have_value("2")
        expect(ingredients.get_by_role("checkbox").first).not_to_be_checked()
        dialog.get_by_role("button", name="Close dialog", exact=True).tap()
        expect(page.get_by_label("Recipe name", exact=True)).to_have_value("An edited recipe")
        expect(page.get_by_text("Unsaved changes", exact=True)).to_be_visible()
        assert workspace.recipes.get(recipe.id).document() == before

        old_recipe = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        old_recipe.goto(f"{url}/recipes/{legacy.id}")
        recipe_action(old_recipe, "Cooking mode").click()
        old_dialog = old_recipe.get_by_role("dialog", name="Cooking mode", exact=True)
        expect(old_dialog.get_by_label("Servings", exact=True)).to_have_value("1")
        expect(old_dialog.get_by_text("No serving count recorded. Recipe amounts treated as 1 serving.", exact=True)).to_be_visible()
        old_dialog.get_by_role("button", name="Increase servings", exact=True).click()
        expect(old_dialog.get_by_text("100 g", exact=True)).to_be_visible()
        old_dialog.get_by_role("button", name="Method", exact=True).click()
        expect(old_dialog.get_by_text("No instructions recorded.", exact=True)).to_be_visible()
        expect(old_dialog.get_by_role("button", name="Next step", exact=True)).to_have_count(0)
        browser.close()


def test_counted_ingredient_editor_cooking_mode_and_grocery_quantities(local_app, workspace, sample):
    garlic = workspace.foods.create(FoodInput(name="Garlic", food_group="Vegetables", nutrients=Nutrients(energy_kcal=200)))
    line = sample["ingredients"][0]
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 1, "calories": None, "ingredients": [
            {**line, "name": "Semolina Pasta", "quantity": 100, "original_text": "100 g spaghetti"},
            {**line, "name": garlic.name, "food_id": garlic.id, "quantity": 10, "original_text": "1 clove garlic"},
            {**line, "name": "Extra Virgin Olive Oil", "quantity": 30, "original_text": "3 tablespoons olive oil"},
        ],
    }))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{url}/nutrition/{garlic.id}")
        page.get_by_role("button", name="Add unit weight", exact=True).click()
        page.get_by_label("Count unit", exact=True).fill("clove")
        page.get_by_label("Grams per unit", exact=True).fill("5")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert workspace.foods.get(garlic.id).grams_per_unit == {"clove": 5}
        page.reload()
        expect(page.get_by_label("Grams per unit", exact=True)).to_have_value("5")

        page.goto(f"{url}/recipes/{recipe.id}")
        page.get_by_role("button", name="Ingredients", exact=True).click()
        row = page.locator(".recipe-edit-row").nth(1)
        row.get_by_role("button", name="1 clove garlic", exact=True).click()
        row.get_by_label("Measurement unit", exact=True).select_option("clove")
        amount = row.get_by_label("Amount", exact=True)
        amount.fill("1")
        weight = row.get_by_label("Weight (g)", exact=True)
        expect(weight).to_have_text("5 g")
        expect(row.get_by_label("Ingredient calories", exact=True)).to_have_text("10 kcal")
        printed = row.get_by_label("Print", exact=True)
        expect(printed).to_have_value("1 clove garlic")
        amount.fill("2")
        expect(printed).to_have_value("2 garlic cloves")
        expect(weight).to_have_text("10 g")
        printed.fill("2 garlic cloves, minced")
        amount.fill("1")
        expect(printed).to_have_value("1 garlic clove, minced")
        measured = row.get_by_role("button", name="Use measured amount", exact=True)
        measured.click()
        expect(printed).to_have_value("1 garlic clove")
        expect(measured).to_have_attribute("aria-pressed", "true")
        override = row.get_by_label("Weight override (g)", exact=True)
        override.fill("7")
        expect(weight).to_have_text("7 g")
        expect(row.get_by_label("Ingredient calories", exact=True)).to_have_text("14 kcal")

        recipe_action(page, "Cooking mode").click()
        cooking = page.get_by_role("dialog", name="Cooking mode", exact=True)
        servings = cooking.get_by_label("Servings", exact=True)
        servings.fill("2")
        garlic_line = cooking.locator(".cooking-ingredient").nth(1)
        expect(garlic_line.get_by_text("2 garlic cloves", exact=True)).to_be_visible()
        expect(garlic_line.locator(".cooking-amount")).to_have_text("14 g")
        cooking.get_by_role("button", name="Close dialog", exact=True).click()

        override.fill("")
        expect(weight).to_have_text("5 g")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        saved = workspace.recipes.get(recipe.id).ingredients[1]
        assert saved.quantity == 1 and saved.unit == "clove" and saved.grams_override is None
        assert saved.original_text == "1 garlic clove"
        recipe_action(page, "Cooking mode").click()
        servings.fill("2")
        expect(garlic_line.get_by_text("2 garlic cloves", exact=True)).to_be_visible()
        expect(garlic_line.locator(".cooking-amount")).to_have_text("10 g")
        expect(cooking.get_by_text("200 g spaghetti", exact=True)).to_be_visible()
        expect(cooking.get_by_text("6 tablespoons olive oil", exact=True)).to_be_visible()
        expect(cooking.locator(".cooking-ingredient").nth(2).locator(".cooking-amount")).to_have_text("60 g")
        servings.fill("1.5")
        expect(garlic_line.get_by_text("1.5 garlic cloves", exact=True)).to_be_visible()
        expect(garlic_line.locator(".cooking-amount")).to_have_text("7.5 g")
        cooking.get_by_role("button", name="Close dialog", exact=True).click()

        recipe_action(page, "Generate shopping list").click()
        dialog = page.get_by_role("dialog", name="Generate shopping list", exact=True)
        dialog.get_by_label("Servings", exact=True).fill("2.5")
        dialog.get_by_label("List name", exact=True).fill("Garlic groceries")
        dialog.get_by_role("button", name="Generate shopping list", exact=True).click()
        expect(page.get_by_role("heading", name="Garlic groceries", exact=True)).to_be_visible()
        garlic_item = page.locator(".shopping-item").filter(has=page.get_by_role("checkbox", name="Garlic", exact=True))
        expect(garlic_item.locator(".shopping-item-amount")).to_have_text("3 cloves")
        saved_list = page.request.get(url + "/api/shopping-lists/" + page.url.rsplit("/", 1)[-1]).json()["record"]
        garlic_amount = next(item["amounts"][0] for item in saved_list["items"] if item["food_id"] == garlic.id)
        assert garlic_amount["quantity"] == {"min": 2.5, "max": 2.5}
        browser.close()


def test_ingredient_print_formats_follow_amounts_and_weights(local_app, workspace, sample):
    garlic = workspace.foods.create(FoodInput(name="Garlic", grams_per_unit={"clove": 5}, nutrients=Nutrients(energy_kcal=200)))
    oil = workspace.foods.create(FoodInput(name="Test oil", grams_per_ml=.8))
    milk = workspace.foods.create(FoodInput(name="Milk", form="Whole", grams_per_ml=1))
    onion = workspace.foods.create(FoodInput(name="Onion"))
    line = sample["ingredients"][0]
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "ingredients": [
            {**line, "name": garlic.name, "food_id": garlic.id, "quantity": 2, "unit": "clove", "original_text": "2 cloves garlic"},
            {**line, "name": "Flour", "quantity": 40, "original_text": "40 g flour"},
            {**line, "name": oil.name, "food_id": oil.id, "quantity": 3, "unit": "ml", "original_text": "3 ml test oil"},
            {**line, "name": milk.name, "food_id": milk.id, "quantity": 0.5, "unit": "teaspoon",
             "original_text": "0.5 teaspoons milk", "print_mode": "measured"},
            {**line, "name": onion.name, "food_id": onion.id, "quantity": 1, "unit": "piece", "original_text": "1 onion"},
        ],
    }))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.goto(f"{url}/recipes/{recipe.id}")
        ingredients = page.get_by_role("button", name="Ingredients", exact=True)
        ingredients.click()
        rows = page.locator(".recipe-edit-row")
        row = rows.first
        row.get_by_role("button", name="2 cloves garlic", exact=True).click()
        printed = row.get_by_label("Print", exact=True)
        measured = row.get_by_role("button", name="Use measured amount", exact=True)
        use_weight = row.get_by_role("button", name="Use weight", exact=True)
        amount = row.get_by_label("Amount", exact=True)
        quantity_format = row.get_by_label("Quantity format", exact=True)
        weight_override = row.get_by_label("Weight override (g)", exact=True)
        expect(measured).to_be_visible()
        expect(use_weight).to_be_enabled()
        expect(measured).to_have_attribute("aria-pressed", "false")
        expect(use_weight).to_have_attribute("aria-pressed", "false")
        assert measured.bounding_box()["y"] < printed.bounding_box()["y"]
        assert use_weight.bounding_box()["x"] > measured.bounding_box()["x"]
        for fields in ((row.get_by_label("Measurement unit", exact=True), amount, quantity_format),
                       (row.get_by_label("Group", exact=True), row.get_by_label("Optional", exact=True), weight_override)):
            boxes = [field.bounding_box() for field in fields]
            assert all(box["y"] == pytest.approx(boxes[0]["y"], abs=1) for box in boxes)
            assert boxes[0]["x"] < boxes[1]["x"] < boxes[2]["x"]

        measured.click()
        expect(measured).to_have_attribute("aria-pressed", "true")
        expect(use_weight).to_be_visible()
        expect(printed).to_have_value("2 garlic cloves")
        amount.fill("3")
        expect(printed).to_have_value("3 garlic cloves")
        use_weight.click()
        expect(printed).to_have_value("15 g garlic")
        expect(use_weight).to_have_attribute("aria-pressed", "true")
        expect(measured).to_have_attribute("aria-pressed", "false")
        amount.fill("4")
        expect(printed).to_have_value("20 g garlic")
        weight_override.fill("17")
        expect(printed).to_have_value("17 g garlic")
        expect(amount).to_have_value("4")
        weight_override.clear()
        expect(printed).to_have_value("20 g garlic")

        quantity_format.select_option("range")
        row.get_by_label("Minimum amount", exact=True).fill("2")
        row.get_by_label("Maximum amount", exact=True).fill("3")
        expect(printed).to_have_value("10–15 g garlic")
        row.get_by_label("Minimum weight override (g)", exact=True).fill("12")
        maximum_override = row.get_by_label("Maximum weight override (g)", exact=True)
        maximum_override.fill("16")
        expect(printed).to_have_value("12–16 g garlic")
        measured.click()
        expect(printed).to_have_value("2–3 garlic cloves")
        printed.fill("2–3 garlic cloves, minced")
        expect(measured).to_have_attribute("aria-pressed", "false")
        expect(use_weight).to_have_attribute("aria-pressed", "false")
        use_weight.click()
        expect(printed).to_have_value("12–16 g garlic")

        rows.nth(1).get_by_role("button", name="40 g flour", exact=True).click()
        flour_weight = rows.nth(1).get_by_role("button", name="Use weight", exact=True)
        flour_weight.click()
        expect(flour_weight).to_have_attribute("aria-pressed", "true")
        rows.nth(2).get_by_role("button", name="3 ml test oil", exact=True).click()
        rows.nth(2).get_by_role("button", name="Use weight", exact=True).click()
        expect(rows.nth(2).get_by_label("Print", exact=True)).to_have_value("2.4 g test oil")
        card = page.frame_locator('iframe[title="Printable recipe card"]')
        expect(card.get_by_text("1/2 teaspoon milk (Whole)", exact=True)).to_be_visible()
        milk_row = rows.nth(3)
        milk_row.get_by_role("button", name="0.5 teaspoons milk", exact=True).click()
        milk_row.get_by_label("Amount", exact=True).fill("0.33")
        expect(card.get_by_text("1/3 teaspoon milk (Whole)", exact=True)).to_be_visible()
        rows.last.get_by_role("button", name="1 onion", exact=True).click()
        expect(rows.last.get_by_role("button", name="Use weight", exact=True)).to_be_disabled()
        expect(rows.last.get_by_role("button", name="Use measured amount", exact=True)).to_be_enabled()

        # Save while the live preview of an updated weight is still pending.
        held = []

        def hold_weight_preview(route):
            override = route.request.post_data_json["ingredients"][0].get("grams_override")
            if override == {"min": 12, "max": 18} and not held:
                held.append(route)
            else:
                route.continue_()

        page.route("**/api/previews/calories?*", hold_weight_preview)
        maximum_override.fill("18")
        page.get_by_role("button", name="Details", exact=True).click()
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert held
        record = workspace.recipes.get(recipe.id)
        assert record.ingredients[0].original_text == "12–18 g garlic"
        assert record.ingredients[0].print_mode == "weight"
        assert record.ingredients[0].quantity.min == 2 and record.ingredients[0].quantity.max == 3
        assert record.ingredients[1].print_mode == "weight"
        assert record.ingredients[2].original_text == "2.4 g test oil"
        assert record.ingredients[3].quantity == 0.33
        assert record.ingredients[3].original_text == "0.33 teaspoons milk"
        page.unroute("**/api/previews/calories?*", hold_weight_preview)
        page.reload()
        ingredients.click()
        row.get_by_role("button", name="12–18 g garlic", exact=True).click()
        expect(use_weight).to_have_attribute("aria-pressed", "true")
        expect(printed).to_have_value("12–18 g garlic")
        rows.nth(1).get_by_role("button", name="40 g flour", exact=True).click()
        expect(flour_weight).to_have_attribute("aria-pressed", "true")
        browser.close()


def test_cooking_mode_timers_and_screen_wake_lock(local_app, workspace, sample):
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        page.add_init_script("""
            window.cookingWake = { requests: 0, releases: 0, denied: false };
            Object.defineProperty(navigator, "wakeLock", { configurable: true, value: {
                request: async type => {
                    if (type !== "screen") throw new Error("Unexpected wake lock type");
                    window.cookingWake.requests++;
                    if (window.cookingWake.denied) throw new DOMException("Denied", "NotAllowedError");
                    const lock = new EventTarget();
                    lock.released = false;
                    lock.release = async () => {
                        if (lock.released) return;
                        lock.released = true;
                        window.cookingWake.releases++;
                        lock.dispatchEvent(new Event("release"));
                    };
                    return lock;
                }
            } });
            let visibility = "visible";
            Object.defineProperty(document, "visibilityState", { get: () => visibility });
            window.cookingWake.setVisibility = value => {
                visibility = value;
                document.dispatchEvent(new Event("visibilitychange"));
            };
            window.cookingAudio = { tones: 0, closed: false };
            window.AudioContext = class {
                state = "suspended";
                currentTime = 0;
                destination = {};
                async resume() { this.state = "running"; }
                async close() { this.state = "closed"; window.cookingAudio.closed = true; }
                createOscillator() {
                    return { frequency: {}, connect: node => node,
                        start: () => window.cookingAudio.tones++, stop() {} };
                }
                createGain() {
                    return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} };
                }
            };
        """)
        page.goto(f"{url}/recipes/{recipe.id}")
        recipe_action(page, "Cooking mode").click()
        dialog = page.get_by_role("dialog", name="Cooking mode", exact=True)
        wake = dialog.get_by_role("button", name="Keep screen awake", exact=True)
        expect(dialog.get_by_text("Screen stays on", exact=True)).to_be_visible()
        assert page.evaluate("window.cookingWake.requests") == 1
        wake.click()
        expect(dialog.get_by_text("Off", exact=True)).to_be_visible()
        assert page.evaluate("window.cookingWake.releases") == 1
        page.evaluate("window.cookingWake.denied = true")
        wake.click()
        expect(dialog.get_by_text("Screen may sleep", exact=True)).to_be_visible()
        page.evaluate("""() => {
            window.cookingWake.denied = false;
            window.cookingWake.setVisibility("hidden");
            window.cookingWake.setVisibility("visible");
        }""")
        expect(dialog.get_by_text("Screen stays on", exact=True)).to_be_visible()
        page.evaluate('window.cookingWake.setVisibility("hidden")')
        assert page.evaluate("window.cookingWake.releases") == 2
        page.evaluate('window.cookingWake.setVisibility("visible")')
        expect(dialog.get_by_text("Screen stays on", exact=True)).to_be_visible()
        assert page.evaluate("window.cookingWake.requests") == 4

        method = dialog.get_by_role("region", name="Method", exact=True)
        timers = dialog.get_by_role("region", name="Timers", exact=True)
        expect(dialog.get_by_role("region", name="Ingredients", exact=True)).to_be_visible()
        expect(method).to_be_visible()
        expect(timers).to_be_visible()
        page.clock.install()
        timer_form = timers.locator("form")
        expect(timer_form).to_have_count(0)
        timers.get_by_role("button", name="Add timer", exact=True).click()
        timer_form.get_by_label("Timer name", exact=True).fill("Oven")
        timer_form.get_by_label("Minutes", exact=True).fill("2")
        timer_form.get_by_role("button", name="Add", exact=True).click()
        expect(timer_form).to_have_count(0)
        oven = timers.get_by_role("listitem").filter(has_text="Oven")
        expect(oven.get_by_text("Step 1 ·", exact=True)).to_be_visible()
        expect(oven.get_by_text("Ready", exact=True)).to_be_visible()
        page.clock.fast_forward(5000)
        expect(oven.get_by_role("timer")).to_have_text("02:00")
        oven.get_by_role("button", name="Start timer", exact=True).click()
        oven.get_by_role("button", name="Pause", exact=True).click()
        paused = oven.get_by_role("timer").inner_text()
        page.clock.fast_forward(5000)
        expect(oven.get_by_role("timer")).to_have_text(paused)
        expect(oven.get_by_text("Paused", exact=True)).to_be_visible()
        method.get_by_role("button", name="Next step", exact=True).click()
        timers.get_by_role("button", name="Add timer", exact=True).click()
        timer_form.get_by_label("Timer name", exact=True).fill("Pan")
        timer_form.get_by_label("Minutes", exact=True).fill("0")
        timer_form.get_by_label("Seconds", exact=True).fill("0")
        expect(timer_form.get_by_role("button", name="Add", exact=True)).to_be_disabled()
        timer_form.get_by_label("Seconds", exact=True).fill("15")
        timer_form.get_by_role("button", name="Add", exact=True).click()
        pan = timers.get_by_role("listitem").filter(has_text="Pan")
        expect(pan.get_by_text("Step 2 ·", exact=True)).to_be_visible()
        pan.get_by_role("button", name="Start timer", exact=True).click()
        oven.get_by_role("button", name="Resume", exact=True).click()
        expect(oven.get_by_text("Running", exact=True)).to_be_visible()

        page.set_viewport_size({"width": 390, "height": 844})
        dialog.get_by_role("button", name="Method", exact=True).click()
        expect(timers).to_be_hidden()
        page.clock.fast_forward(20000)
        expect(dialog.get_by_text("Time’s up · Pan", exact=True)).to_be_visible()
        assert page.evaluate("window.cookingAudio.tones") == 3
        page.clock.fast_forward(3000)
        assert page.evaluate("window.cookingAudio.tones") == 3
        dialog.get_by_role("button", name="Timers", exact=True).click()
        expect(pan.get_by_role("timer")).to_have_text("00:00")
        expect(pan.get_by_text("Time’s up!", exact=True)).to_be_visible()
        expect(oven.get_by_text("Running", exact=True)).to_be_visible()
        pan.get_by_role("button", name="Reset", exact=True).click()
        expect(pan.get_by_role("timer")).to_have_text("00:15")
        expect(dialog.get_by_text("Time’s up · Pan", exact=True)).to_have_count(0)
        pan.get_by_role("button", name="Start timer", exact=True).click()
        pan.get_by_role("button", name="Remove Pan", exact=True).click()
        expect(pan).to_have_count(0)
        oven.get_by_role("button", name="Reset", exact=True).click()
        expect(oven.get_by_role("timer")).to_have_text("02:00")
        oven.get_by_role("button", name="Start timer", exact=True).click()
        page.once("dialog", lambda prompt: prompt.dismiss())
        dialog.get_by_role("button", name="Close dialog", exact=True).click()
        expect(dialog).to_be_visible()
        page.once("dialog", lambda prompt: prompt.accept())
        dialog.get_by_role("button", name="Close dialog", exact=True).click()
        expect(dialog).to_be_hidden()
        assert page.evaluate("window.cookingWake.releases") == 3
        assert page.evaluate("window.cookingAudio.closed")
        page.evaluate('Object.defineProperty(navigator, "wakeLock", { value: undefined })')
        pick_sidebar_option(page, "Language", "Italiano")
        recipe_action(page, "Modalità cucina", "Azioni della ricetta").click()
        localized = page.get_by_role("dialog", name="Modalità cucina", exact=True)
        expect(localized.get_by_role("button", name="Mantieni lo schermo acceso", exact=True)).to_be_disabled()
        expect(localized.get_by_text("Lo schermo potrebbe spegnersi", exact=True)).to_be_visible()
        expect(localized.get_by_text(sample["ingredients"][0]["original_text"], exact=True)).to_be_visible()
        localized.get_by_role("button", name="Procedimento", exact=True).click()
        expect(localized.get_by_text("Passaggio 1 di 2", exact=True)).to_be_visible()
        expect(localized.get_by_text(sample["instructions"][0]["text"], exact=True)).to_be_visible()
        browser.close()


def test_cooking_mode_preloads_compact_step_timers_and_extends_them(local_app, workspace, sample):
    sample["instructions"][0]["timers"] = [
        {"name": "Pasta", "duration_seconds": 120},
        {"name": "Garlic", "duration_seconds": 180},
        {"name": "Oil", "duration_seconds": 90},
        {"name": "Sauce", "duration_seconds": 60},
    ]
    sample["instructions"][1]["timers"] = [
        {"name": "Rest", "duration_seconds": 15},
        {"name": "Bake", "duration_seconds": 120},
    ]
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
    before = workspace.recipes.get(recipe.id).document()
    url, channel = local_app

    def seconds(row):
        minutes, seconds = row.get_by_role("timer").inner_text().split(":")
        return int(minutes) * 60 + int(seconds)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        page.goto(f"{url}/recipes/{recipe.id}")
        recipe_action(page, "Cooking mode").click()
        dialog = page.get_by_role("dialog", name="Cooking mode", exact=True)
        method = dialog.get_by_role("region", name="Method", exact=True)
        timers = dialog.get_by_role("region", name="Timers", exact=True)
        visible = timers.locator(".cooking-timer-row:visible")
        expect(visible.locator("h3")).to_have_text(["Pasta", "Garlic", "Oil", "Sauce"])
        expect(timers.locator("form")).to_have_count(0)
        assert all(row.bounding_box()["height"] <= 60 for row in visible.all())
        future = timers.get_by_role("button", name="Upcoming timers (2)", exact=True)
        expect(future).to_have_attribute("aria-expanded", "false")
        future.click()
        expect(visible).to_have_count(6)
        future.click()
        expect(visible).to_have_count(4)

        pasta = timers.get_by_role("listitem").filter(has_text="Pasta")
        garlic = timers.get_by_role("listitem").filter(has_text="Garlic")
        expect(pasta.get_by_text("Ready", exact=True)).to_be_visible()
        expect(pasta.get_by_role("timer")).to_have_text("02:00")
        page.clock.install()
        page.clock.fast_forward(10000)
        expect(pasta.get_by_role("timer")).to_have_text("02:00")
        pasta.get_by_role("button", name="Start timer", exact=True).click()
        garlic.get_by_role("button", name="Start timer", exact=True).click()
        garlic.get_by_role("button", name="Pause", exact=True).click()
        paused = seconds(garlic)
        garlic.get_by_role("button", name="Add 1 minute", exact=True).click()
        assert seconds(garlic) == paused + 60
        page.clock.fast_forward(5000)
        assert seconds(garlic) == paused + 60
        expect(garlic.get_by_text("Paused", exact=True)).to_be_visible()
        running = seconds(pasta)
        pasta.get_by_role("button", name="Add 1 minute", exact=True).click()
        assert running + 58 <= seconds(pasta) <= running + 60
        expect(pasta.get_by_text("Running", exact=True)).to_be_visible()

        method.get_by_role("button", name="Next step", exact=True).click()
        expect(visible.locator("h3")).to_have_text(["Pasta", "Garlic", "Rest", "Bake"])
        expect(timers.get_by_role("button", name="Other step timers (2)", exact=True)).to_have_attribute("aria-expanded", "false")
        rest = timers.get_by_role("listitem").filter(has_text="Rest")
        expect(rest).to_have_attribute("data-current", "true")
        expect(pasta).to_have_attribute("data-current", "false")

        page.set_viewport_size({"width": 390, "height": 844})
        dialog.get_by_role("button", name="Method", exact=True).click()
        method.get_by_role("button", name="Start timer · Rest", exact=True).click()
        expect(method.get_by_role("button", name="Pause · Rest", exact=True)).to_be_visible()
        method.get_by_role("button", name="Add 1 minute · Rest", exact=True).click()
        expect(method.get_by_role("button", name="Pause · Rest", exact=True)).to_contain_text(re.compile(r"01:1[45]"))
        page.clock.fast_forward(80000)
        expect(dialog.get_by_text("Time’s up · Rest", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="Timers", exact=True).click()
        completed = timers.get_by_role("button", name="Completed timers (1)", exact=True)
        expect(completed).to_have_attribute("aria-expanded", "true")
        expect(rest.get_by_role("timer")).to_have_text("00:00")
        completed.click()
        expect(rest).to_be_hidden()
        completed.click()
        extend = rest.get_by_role("button", name="Add 1 minute", exact=True)
        assert extend.bounding_box()["height"] >= 44
        extend.click()
        expect(rest.get_by_text("Running", exact=True)).to_be_visible()
        assert 59 <= seconds(rest) <= 60
        expect(completed).to_have_count(0)
        page.clock.fast_forward(61000)
        expect(rest.get_by_text("Time’s up!", exact=True)).to_be_visible()
        rest.get_by_role("button", name="Reset", exact=True).click()
        expect(rest.get_by_role("timer")).to_have_text("00:15")
        expect(rest.get_by_text("Ready", exact=True)).to_be_visible()
        bake = timers.get_by_role("listitem").filter(has_text="Bake")
        bake.get_by_role("button", name="Add 1 minute", exact=True).click()
        expect(bake.get_by_role("timer")).to_have_text("03:00")
        expect(bake.get_by_text("Ready", exact=True)).to_be_visible()
        bake.get_by_role("button", name="Reset", exact=True).click()
        expect(bake.get_by_role("timer")).to_have_text("02:00")
        assert dialog.locator(".cooking-columns").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        expect(dialog.get_by_role("button", name="Timers", exact=True)).to_be_in_viewport()

        timers.get_by_role("button", name="Add timer", exact=True).click()
        form = timers.locator("form")
        form.get_by_label("Timer name", exact=True).fill("Extra")
        form.get_by_label("Minutes", exact=True).fill("1")
        form.get_by_role("button", name="Add", exact=True).click()
        expect(form).to_have_count(0)
        extra = timers.get_by_role("listitem").filter(has_text="Extra")
        expect(extra.get_by_text("Ready", exact=True)).to_be_visible()
        page.clock.fast_forward(5000)
        expect(extra.get_by_role("timer")).to_have_text("01:00")
        page.once("dialog", lambda prompt: prompt.accept())
        dialog.get_by_role("button", name="Close dialog", exact=True).click()
        assert workspace.recipes.get(recipe.id).document() == before
        recipe_action(page, "Cooking mode").click()
        dialog.get_by_role("button", name="Timers", exact=True).click()
        expect(pasta.get_by_role("timer")).to_have_text("02:00")
        expect(pasta.get_by_text("Ready", exact=True)).to_be_visible()
        expect(timers.get_by_text("Extra", exact=True)).to_have_count(0)
        browser.close()


def test_shopping_lists_build_edit_and_check_off_on_mobile(local_app, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Shopping grain", form="Dry", food_group="Grains"))
    oil = workspace.foods.create(FoodInput(name="Shopping oil", food_group="Oils"))
    line = sample["ingredients"][0]
    first = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "name": "First shopping recipe", "servings": 2, "ingredients": [
            {**line, "food_id": grain.id, "quantity": 100}, {**line, "food_id": oil.id, "quantity": 40},
        ],
    }))
    second = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "id": str(uuid4()), "slug": None, "name": "Second shopping recipe", "servings": 1,
        "ingredients": [{**line, "food_id": grain.id, "quantity": 20}],
    }))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url)
        page.get_by_role("link", name="Shopping list", exact=True).click()
        page.get_by_role("link", name="New shopping list", exact=True).click()
        page.get_by_label("List name", exact=True).fill("Weekend groceries")
        page.get_by_role("button", name="Add recipes", exact=True).click()
        picker = page.get_by_role("dialog", name="Choose recipes", exact=True)
        for recipe in (first, second):
            picker.get_by_role("row").filter(has_text=recipe.name).get_by_role("checkbox").check()
        picker.get_by_role("button", name="Add selected recipes (2)", exact=True).click()
        rows = page.locator(".shopping-sources li")
        rows.filter(has_text=first.name).get_by_label("Servings").fill("3")
        rows.filter(has_text=second.name).get_by_label("Servings").fill("2")
        page.get_by_role("button", name="Add ingredient", exact=True).click()
        ingredients = page.get_by_role("dialog", name="Add ingredient", exact=True)
        ingredients.get_by_label("Search ingredients").fill(grain.name)
        ingredients.get_by_role("button", name=grain.display_name, exact=True).click()
        ingredients.get_by_label("Amount (g)").fill("25")
        ingredients.get_by_role("button", name="Add ingredient", exact=True).click()
        expect(rows).to_have_count(3)
        page.get_by_role("button", name="Generate shopping list", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        detail_url = page.url
        api_url = url + "/api/shopping-lists/" + detail_url.rsplit("/", 1)[-1]
        expect(page.get_by_role("heading", name="Weekend groceries", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Grains", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Oils", exact=True)).to_be_visible()
        grain_check = page.get_by_role("checkbox", name=grain.display_name, exact=True)
        oil_check = page.get_by_role("checkbox", name=oil.name, exact=True)
        grain_item = page.locator(".shopping-item").filter(has=grain_check)
        oil_item = page.locator(".shopping-item").filter(has=oil_check)
        expect(grain_item.locator(".shopping-item-amount")).to_have_text("215 g")
        expect(oil_item.locator(".shopping-item-amount")).to_have_text("60 g")
        for checkbox in (grain_check, oil_check):
            with page.expect_response(lambda response: response.request.method == "PATCH" and "/items/" in response.url):
                checkbox.check()
        expect(page.get_by_text("2 of 2 checked", exact=True)).to_be_visible()
        page.reload()
        expect(grain_check).to_be_checked()
        expect(oil_check).to_be_checked()
        page.get_by_role("button", name="Edit list", exact=True).click()
        rows.filter(has_text=grain.display_name).get_by_label("Amount (g)").fill("35")
        page.get_by_role("button", name="Update list", exact=True).click()
        expect(grain_item.locator(".shopping-item-amount")).to_have_text("225 g")
        expect(grain_check).not_to_be_checked()
        expect(oil_check).to_be_checked()
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mobile.goto(detail_url)
        mobile_grain = mobile.get_by_role("checkbox", name=grain.display_name, exact=True)
        expect(mobile_grain).not_to_be_checked()
        expect(mobile.get_by_role("checkbox", name=oil.name, exact=True)).to_be_checked()
        mobile_item = mobile.locator(".shopping-item").filter(has=mobile_grain)
        assert mobile_item.bounding_box()["height"] >= 44
        assert mobile.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        with mobile.expect_response(lambda response: response.request.method == "PATCH" and "/items/" in response.url):
            mobile_item.tap()
        expect(mobile_grain).to_be_checked()
        expect(mobile.get_by_text("2 of 2 checked", exact=True)).to_be_visible()
        mobile.reload()
        expect(mobile_grain).to_be_checked()
        assert all(item["checked"] for item in page.request.get(api_url).json()["record"]["items"])
        browser.close()


def test_shopping_list_overview_pantry_and_recipe_editor_generation(local_app, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Shopping grain", food_group="Grains"))
    tomato = workspace.foods.create(FoodInput(name="Tomato", food_group="Vegetables"))
    salt = workspace.foods.create(FoodInput(name="Salt", food_group="Spices and Herbs"))
    pepper = workspace.foods.create(FoodInput(name="Black Pepper", food_group="Spices and Herbs"))
    oil = workspace.foods.create(FoodInput(name="Extra Virgin Olive Oil", food_group="Fats and Oils"))
    cumin = workspace.foods.create(FoodInput(name="Cumin", food_group="Spices and Herbs"))
    oregano = workspace.foods.create(FoodInput(name="Oregano", food_group="Spices and Herbs"))
    line = sample["ingredients"][0]
    ingredients = [{**line, "name": food.name, "food_id": food.id, "quantity": quantity, "unit": "g",
                    "original_text": f"{quantity} g {food.name}"} for food, quantity in (
        (grain, 50), (salt, 2), (pepper, 1), (oil, 5), (cumin, 1),
    )]
    ingredients.append({**line, "name": oregano.name, "food_id": None, "quantity": 1, "unit": "g", "original_text": "1 g Oregano"})
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 1, "ingredients": ingredients,
    }))
    url, channel = local_app
    api_url = url + "/api/shopping-lists"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url + "/shopping-lists")
        page.get_by_role("button", name="Pantry staples", exact=True).click()
        pantry = page.get_by_role("dialog", name="Pantry staples", exact=True)
        expect(pantry.locator(".shopping-pantry-items li")).to_have_count(3)
        expect(pantry.get_by_role("button", name="Add by name", exact=True)).to_have_count(0)
        expect(pantry.get_by_role("textbox")).to_have_count(0)
        pantry.get_by_role("button", name="Remove Pepper", exact=True).click()
        for staple in (cumin, oregano):
            pantry.get_by_role("button", name="Add ingredient", exact=True).click()
            picker = page.get_by_role("dialog", name="Choose ingredient", exact=True)
            picker.get_by_label("Search ingredients").fill(staple.name)
            picker.get_by_role("button", name=staple.name, exact=True).click()
        pantry.get_by_role("button", name="Save", exact=True).click()
        expect(pantry).to_be_hidden()
        saved_staples = page.request.get(api_url + "/pantry-staples").json()["record"]["items"]
        assert {item["food_id"] for item in saved_staples if item["food_id"]} == {cumin.id, oregano.id}
        page.reload()
        page.get_by_role("button", name="Pantry staples", exact=True).click()
        expect(pantry.locator(".shopping-pantry-items li span")).to_have_text(["Salt", "Olive oil", "Cumin", "Oregano"])
        pantry.get_by_role("button", name="Close dialog", exact=True).click()

        quick = page.request.post(api_url, data={"name": "A quick trip", "portions": [
            {"food_id": tomato.id, "grams": 10},
        ]}).json()
        market = page.request.post(api_url, data={"name": "Weekend market", "portions": [
            {"food_id": grain.id, "grams": 10}, {"food_id": tomato.id, "grams": 20},
        ]}).json()
        for saved_list in (quick, market):
            item = next(item for item in saved_list["record"]["items"] if item["food_id"] == tomato.id)
            assert page.request.patch(api_url + "/" + saved_list["record"]["id"] + "/items/" + item["id"],
                                      data={"token": saved_list["token"], "checked": True}).ok

        recipe_url = url + "/recipes/" + str(recipe.id)
        page.goto(recipe_url)
        generate = recipe_action(page, "Generate shopping list")
        expect(page.get_by_role("button", name="Print PDF", exact=True)).to_be_visible()
        expect(generate).to_be_enabled()
        generate.click()
        dialog = page.get_by_role("dialog", name="Generate shopping list", exact=True)
        dialog.get_by_label("Servings", exact=True).fill("2")
        dialog.get_by_label("List name", exact=True).fill("Dinner groceries")
        dialog.get_by_role("button", name="Generate shopping list", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.get_by_role("heading", name="Dinner groceries", exact=True)).to_be_visible()
        expect(page.locator(".shopping-item-name strong")).to_have_text([grain.name, pepper.name])
        expect(page.locator(".shopping-item-amount")).to_have_text(["100 g", "2 g"])

        page.goto(recipe_url)
        page.get_by_role("button", name="Ingredients", exact=True).click()
        row = page.locator(".recipe-edit-row").first
        row.get_by_role("button", name="50 g Shopping grain", exact=True).click()
        row.get_by_label("Amount (g)", exact=True).fill("55")
        recipe_action(page, "Generate shopping list").click()
        dialog.get_by_label("Shopping list", exact=True).select_option(market["record"]["id"])
        dialog.get_by_label("Servings", exact=True).fill("3")
        dialog.get_by_role("button", name="Save & add to list", exact=True).click()
        expect(page).to_have_url(url + "/shopping-lists/" + market["record"]["id"])
        expect(page.get_by_role("heading", name="Weekend market", exact=True)).to_be_visible()
        expect(page.locator(".shopping-item-amount")).to_have_text(["175 g", "3 g", "20 g"])
        expect(page.get_by_role("checkbox", name=tomato.name, exact=True)).to_be_checked()
        assert workspace.recipes.get(recipe.id).ingredients[0].quantity == 55
        page.get_by_role("link", name="Back to shopping lists", exact=True).click()
        rows = page.locator(".shopping-list-row")
        expect(rows.locator("h2")).to_have_text(["Dinner groceries", "Weekend market", "A quick trip"])
        order = page.get_by_label("Order by", exact=True)
        page.get_by_role("button", name="Sort low to high", exact=True).click()
        expect(rows.locator("h2")).to_have_text(["A quick trip", "Weekend market", "Dinner groceries"])
        order.select_option("items")
        expect(rows.locator("h2")).to_have_text(["Weekend market", "Dinner groceries", "A quick trip"])
        page.get_by_role("button", name="Sort low to high", exact=True).click()
        expect(rows.locator("h2")).to_have_text(["A quick trip", "Dinner groceries", "Weekend market"])
        order.select_option("remaining")
        expect(rows.locator("h2")).to_have_text(["Dinner groceries", "Weekend market", "A quick trip"])
        order.select_option("name")
        expect(rows.locator("h2")).to_have_text(["A quick trip", "Dinner groceries", "Weekend market"])
        assert len(set(rows.evaluate_all("els => els.map(el => el.getBoundingClientRect().top)"))) == 3
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.get_by_role("button", name="Delete A quick trip", exact=True).click()
        deletion = page.get_by_role("dialog", name="Delete list", exact=True)
        deletion.get_by_role("button", name="Cancel", exact=True).click()
        expect(rows).to_have_count(3)
        page.get_by_role("button", name="Delete A quick trip", exact=True).click()
        deletion.get_by_role("button", name="Delete list", exact=True).click()
        expect(rows).to_have_count(2)
        expect(page).to_have_url(url + "/shopping-lists")
        assert page.request.get(api_url + "/" + quick["record"]["id"]).status == 404
        browser.close()


def test_new_recipe_saves_before_generating_shopping_list(local_app, workspace):
    food = workspace.foods.create(FoodInput(name="Draft grain", food_group="Grains"))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url + "/recipes/new")
        page.get_by_label("Recipe name", exact=True).fill("Draft shopping recipe")
        page.get_by_role("button", name="Ingredients", exact=True).click()
        page.get_by_role("button", name="Add ingredient", exact=True).click()
        row = page.locator(".recipe-edit-row").first
        row.get_by_role("button", name="Choose ingredient", exact=True).click()
        picker = page.get_by_role("dialog", name="Choose ingredient", exact=True)
        picker.get_by_label("Search ingredients").fill(food.name)
        picker.get_by_role("button", name=food.name, exact=True).click()
        row.get_by_label("Amount (g)", exact=True).fill("40")
        row.get_by_label("Print", exact=True).fill("40 g grain")
        recipe_action(page, "Generate shopping list").click()
        dialog = page.get_by_role("dialog", name="Generate shopping list", exact=True)
        dialog.get_by_role("button", name="Save & generate list", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.locator(".shopping-item-amount")).to_have_text("40 g")
        assert [(recipe.name, recipe.ingredients[0].quantity) for recipe in workspace.recipes.list()] == [("Draft shopping recipe", 40)]
        browser.close()


def test_cookbook_generates_shopping_list_from_current_recipes(local_app, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Cookbook shopping grain", food_group="Grains"))
    flour = {**sample["ingredients"][0], "name": grain.name, "food_id": grain.id, "quantity": 100}
    salt = {**sample["ingredients"][0], "name": "Salt", "food_id": None, "quantity": 3}
    first = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "name": "Main dish for shopping", "servings": 2, "ingredients": [flour, salt],
    }))
    second = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "id": str(uuid4()), "name": "Side dish for shopping", "servings": 1,
        "ingredients": [{**flour, "quantity": 25}],
    }))
    book = workspace.builder.define("Shopping cookbook", [str(first.id)], 2)
    url, channel = local_app
    book_url = f"{url}/cookbooks/{book.id}"

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 760}, is_mobile=True, has_touch=True)
        page.goto(url + "/cookbooks/new")
        generate = page.locator(".book-editor > .page-heading").get_by_role("button", name="Generate shopping list", exact=True)
        expect(generate).to_be_disabled()
        page.goto(book_url)
        expect(generate).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        generate.click()
        dialog = page.get_by_role("dialog", name="Generate shopping list", exact=True)
        servings = dialog.get_by_label("Servings per recipe", exact=True)
        create = dialog.get_by_role("button", name="Generate shopping list", exact=True)
        name = dialog.get_by_label("List name", exact=True)
        expect(name).to_have_value(book.title)
        expect(servings).to_be_focused()
        expect(servings).to_have_value("")
        expect(create).to_be_disabled()
        servings.fill("0")
        expect(create).to_be_disabled()
        servings.fill("2")
        name.fill("Dinner groceries from cookbook")
        create.click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.locator(".shopping-item-amount")).to_have_text(["100 g"])
        list_url = page.url
        list_id = list_url.rsplit("/", 1)[-1]
        grain_item = page.get_by_role("checkbox", name=grain.name, exact=True)
        with page.expect_response(lambda response: response.request.method == "PATCH" and response.ok):
            grain_item.check()

        page.goto(book_url)
        page.get_by_role("button", name="Add recipes", exact=True).click()
        picker = page.get_by_role("dialog", name="Choose recipes", exact=True)
        picker.get_by_role("checkbox", name="Select Side dish for shopping", exact=True).check()
        picker.get_by_role("button", name="Add selected recipes (1)", exact=True).click()
        generate.click()
        dialog.get_by_label("Shopping list", exact=True).select_option(list_id)
        expect(name).to_have_count(0)
        append = dialog.get_by_role("button", name="Save & add to list", exact=True)
        expect(append).to_be_disabled()
        servings.fill("2.5")
        append.click()
        expect(page).to_have_url(list_url)
        expect(page.get_by_role("heading", name="Dinner groceries from cookbook", exact=True)).to_be_visible()
        expect(page.locator(".shopping-item-amount")).to_have_text(["287.5 g"])
        expect(grain_item).not_to_be_checked()
        record = page.request.get(f"{url}/api/shopping-lists/{list_id}").json()["record"]
        assert [source["portion"] for source in record["sources"]] == [
            {"recipe_id": str(first.id), "servings": 2},
            {"recipe_id": str(first.id), "servings": 2.5}, {"recipe_id": str(second.id), "servings": 2.5},
        ]
        assert record["start"] is None and record["end"] is None
        assert len(page.request.get(f"{url}/api/shopping-lists").json()["items"]) == 1
        assert workspace.books.get(str(book.id)).entries == (first.id, first.id, second.id)

        page.goto(url + "/cookbooks/new")
        page.get_by_label("Cookbook title", exact=True).fill("New cookbook for shopping")
        page.get_by_role("button", name="Add recipes", exact=True).click()
        picker.get_by_role("checkbox", name="Select Side dish for shopping", exact=True).check()
        picker.get_by_role("button", name="Add selected recipes (1)", exact=True).click()
        generate.click()
        servings.fill("3")
        dialog.get_by_role("button", name="Save & generate list", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.get_by_role("heading", name="New cookbook for shopping", exact=True)).to_be_visible()
        expect(page.locator(".shopping-item-amount")).to_have_text(["75 g"])
        saved_book = next(book for book in workspace.books.list() if book.title == "New cookbook for shopping")
        assert saved_book.entries == (second.id,)
        browser.close()


def test_diet_planner_generates_shopping_lists_for_day_and_visible_week(local_app, workspace, sample):
    food = workspace.foods.create(FoodInput(name="Planned shopping grain", food_group="Grains"))
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "servings": 1, "ingredients": [{**sample["ingredients"][0], "food_id": food.id, "quantity": 50}],
    }))
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        entries = [
            {"id": str(uuid4()), "date": day, **portion} for day, portion in (
                ("2026-12-15", {"food_id": food.id, "grams": 999}),
                ("2026-12-16", {"recipe_id": str(recipe.id), "servings": 1}),
                ("2026-12-19", {"recipe_id": str(recipe.id), "servings": 1}),
                ("2026-12-19", {"food_id": food.id, "grams": 25}),
                ("2026-12-22", {"food_id": food.id, "grams": 30}),
                ("2026-12-23", {"food_id": food.id, "grams": 999}),
            )
        ]
        assert page.request.put(plan_url, data={"record": {"entries": entries}, "token": None}).ok
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill("2026-12-19")
        plan = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
        generate = plan.get_by_role("button", name="Generate shopping list", exact=True)
        expect(plan.get_by_role("listitem")).to_have_count(2)
        plan.get_by_label("Servings").fill("2")
        plan.get_by_role("checkbox").first.check()
        generate.click()
        dialog = page.get_by_role("dialog", name="Generate shopping list", exact=True)
        dialog.get_by_role("button", name="Day", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.locator(".shopping-item-amount")).to_have_text("125 g")
        day_url = page.url
        day = page.request.get(url + "/api/shopping-lists/" + day_url.rsplit("/", 1)[-1]).json()["record"]
        assert day["start"] == day["end"] == "2026-12-19"
        assert len(day["sources"]) == 2
        page.get_by_role("link", name="Diet Planner", exact=True).click()
        page.get_by_label("Choose a date").fill("2026-12-19")
        generate.click()
        dialog.get_by_role("button", name="Week", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        expect(page.locator(".shopping-item-amount")).to_have_text("205 g")
        week = page.request.get(url + "/api/shopping-lists/" + page.url.rsplit("/", 1)[-1]).json()["record"]
        assert (week["start"], week["end"]) == ("2026-12-16", "2026-12-22")
        assert len(week["sources"]) == 4
        page.get_by_role("link", name="Back to shopping lists", exact=True).click()
        expect(page.locator(".shopping-list-row")).to_have_count(2)
        assert len(page.request.get(plan_url).json()["record"]["entries"]) == len(entries)
        browser.close()


def test_diet_planner_reuses_recipe_picker_and_compares_calendar_totals(local_app, workspace, saved):
    food = workspace.foods.create(FoodInput(
        name="Planning grain", form="Whole", food_group="Grains", nutrients=Nutrients(
            energy_kcal=240, protein_g=20, total_fat_g=40, caffeine_mg=80, total_sugars_g=20,
            starch_g=4, sucrose_g=7, lactose_g=10, galactose_g=.2, dietary_fiber_g=4,
            fatty_acids=FattyAcids(oleic_acid_g=5, linoleic_acid_g=3, ala_g=.5),
            minerals=Minerals(sodium_mg=1800),
            vitamins=Vitamins(folate_total_b9_mcg=300, niacin_b3_mg=30),
        ),
    ))
    record = saved.document()
    ingredient = {**record["ingredients"][0], "food_id": food.id, "quantity": 50}
    ingredient.pop("unit")
    workspace.recipes.update(workspace.recipes.contracts.recipe({
        **record, "calories": None, "ingredients": [ingredient],
    }))
    second = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **record, "id": str(uuid4()), "name": "Second planning recipe", "slug": "second-planning-recipe",
        "calories": None, "ingredients": [ingredient, {**ingredient, "food_id": None, "quantity": None,
                                                       "name": "Unmeasured seasoning", "original_text": "Seasoning"}],
    }))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url)
        page.get_by_role("link", name="Diet Planner", exact=True).click()
        page.get_by_label("Choose a date").fill("2024-02-29")
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        tabs = overview.get_by_role("group", name="Nutrient groups", exact=True)
        expect(tabs).to_have_count(1)
        expect(page.get_by_role("group", name="Overview nutrient groups", exact=True)).to_have_count(0)
        period_filter = overview.get_by_role("combobox", name="Period", exact=True)
        expect(period_filter).to_have_value("daily")
        expect(period_filter.locator("option")).to_have_text(["Daily", "Weekly"])
        expect(overview.get_by_label("Amount view")).to_have_count(0)
        expect(overview.get_by_label("Show nutrients")).to_have_count(0)
        expect(overview.get_by_text("Add a recipe or ingredient to see this period’s nutrition overview.")).to_be_visible()
        picker = open_plan_choices(page, "Recipe")
        picker.get_by_role("row").filter(has_text=saved.name).get_by_role("checkbox").check()
        picker.get_by_role("row").filter(has_text=second.name).get_by_role("checkbox").check()
        picker.get_by_role("button", name="Add selected recipes (2)", exact=True).click()
        meals = page.get_by_role("region", name="Planned recipes and ingredients")
        expect(meals.get_by_role("link")).to_have_count(2)
        expect(meals.get_by_label("Meal date")).to_have_count(0)
        protein = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Protein", exact=True))
        expect(protein.get_by_role("button", name="20 g", exact=True)).to_be_visible()
        assert overview.locator(".diet-overview-nutrients").bounding_box()["y"] < overview.get_by_role("table").bounding_box()["y"]
        expect(page.get_by_role("table", name="Energy and composition", exact=True)
               .get_by_role("rowheader", name="Water", exact=True)).to_have_count(0)
        meals.get_by_label("Servings").first.fill("2")
        expect(meals.get_by_role("button", name="Save", exact=True)).to_have_count(0)
        protein_total = protein.get_by_role("button", name="30 g", exact=True)
        expect(protein_total).to_be_visible()
        expect(meals.locator(".diet-meal-nutrition")).to_have_text([
            "240 kcal · Protein 20 g · Carbs — · Fat 40 g",
            "120 kcal · Protein 10 g · Carbs — · Fat 20 g",
        ])
        protein_card = overview.get_by_role("article", name="Protein", exact=True)
        expect(protein_card.get_by_text("No reference", exact=True)).to_be_visible()
        protein_wheel = overview.get_by_role("button", name=re.compile(r"^Protein ·"))
        expect(protein_wheel.get_by_text("30 g", exact=True)).to_be_visible()
        breakdown = page.get_by_role("dialog", name="Protein breakdown", exact=True)
        protein_wheel.press("Enter")
        expect(breakdown.locator(".diet-breakdown-total strong")).to_have_text("100%")
        expect(breakdown.locator("dd").first).to_have_text("67%")
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        expect(protein_wheel).to_be_focused()
        protein_total.hover()
        expect(breakdown.get_by_role("heading", name=saved.name, exact=True)).to_be_visible()
        expect(breakdown.get_by_role("heading", name=second.name, exact=True)).to_be_visible()
        first_contribution = breakdown.locator("dl > div").filter(has_text=ingredient["name"]).first
        expect(first_contribution.locator("dt")).to_have_text(f"{ingredient['name']} 100 g")
        expect(first_contribution.locator("dd")).to_have_text("20 g")
        expect(breakdown.get_by_text("Unmeasured seasoning", exact=True)).to_have_count(0)
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        expect(breakdown).to_be_hidden()

        page.get_by_role("button", name="Set macros", exact=True).click()
        profile = page.get_by_role("dialog", name="Nutrition profile")
        profile.get_by_label("Age (years)").fill("40")
        profile.get_by_label("Sex for reference equations").select_option("female")
        profile.get_by_label("Height (cm)").fill("170")
        profile.get_by_label("Weight (kg)").fill("60")
        profile.get_by_label("Activity level").select_option("low_active")
        profile.get_by_role("button", name="Save profile").click()
        macros = page.get_by_role("dialog", name="Set macros", exact=True)
        expect(macros.get_by_role("group", name="Calories (kcal)", exact=True)).to_be_visible()
        macros.get_by_role("button", name="Cancel", exact=True).click()
        expect(protein_card).to_have_attribute("data-state", "below")
        expect(protein_card.get_by_text("30", exact=True)).to_be_visible()
        expect(overview.get_by_role("article", name="Fat", exact=True)).to_have_attribute("data-state", "met")
        expect(overview.get_by_role("article", name="Carbs", exact=True).get_by_text("No intake data", exact=True)).to_be_visible()
        expect(overview.get_by_text("Striped indicators use known amounts only.")).to_be_visible()
        expect(overview.get_by_role("article").get_by_role("heading", level=3)).to_have_text([
            "Energy", "Protein", "Carbs", "Fat", "Fiber",
        ])
        fiber_card = overview.get_by_role("article", name="Fiber", exact=True)
        expect(fiber_card.get_by_text("6", exact=True)).to_be_visible()
        expect(fiber_card.get_by_text("Reference 25 g", exact=True)).to_be_visible()
        expect(overview.get_by_role("button", name=re.compile(r"^Dietary fiber ·")).get_by_text("24%", exact=True)).to_be_visible()
        fat_wheel = overview.get_by_role("button", name=re.compile(r"^Total fat ·"))
        expect(fat_wheel.get_by_text("126%", exact=True)).to_be_visible()
        expect(fat_wheel.locator(".diet-overview-wheel-overflow")).to_be_visible()
        sucrose_wheel = overview.get_by_role("button", name=re.compile(r"^Sucrose ·"))
        expect(sucrose_wheel.get_by_text("19%", exact=True)).to_be_visible()
        expect(sucrose_wheel.get_by_text("Of maximum", exact=True)).to_be_visible()
        expect(overview.get_by_role("button", name=re.compile(r"^(Caffeine|Alcohol) ·"))).to_have_count(0)
        expect(overview.get_by_role("button", name=re.compile(r"^Water ·"))).to_have_count(0)
        tabs.get_by_role("button", name="Minerals", exact=True).click()
        sodium_overview = overview.get_by_role("button", name=re.compile("^Sodium"))
        expect(sodium_overview.get_by_text("180%", exact=True)).to_be_visible()
        expect(sodium_overview).to_have_attribute("data-state", "above")
        sodium_overview.click()
        sodium_breakdown = page.get_by_role("dialog", name="Sodium breakdown", exact=True)
        expect(sodium_breakdown.locator(".diet-breakdown-total strong")).to_have_text("180%")
        expect(sodium_overview.locator(".diet-overview-wheel-value")).to_have_css("color", "rgb(255, 171, 156)")
        sodium_breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        tabs.get_by_role("button", name="Fatty acids", exact=True).click()
        expect(overview.get_by_role("button", name=re.compile(r"^Saturated fat · No intake data")).get_by_text("—", exact=True)).to_be_visible()
        expect(overview.get_by_role("table", name="Fatty acids", exact=True)).to_be_visible()
        for nutrient in ("Oleic acid", "Alpha-linolenic acid (ALA)", "Linoleic acid"):
            expect(overview.get_by_role("button", name=re.compile(rf"^{re.escape(nutrient)} ·"))).to_have_count(0)
            expect(overview.get_by_role("rowheader", name=nutrient, exact=True)).to_have_count(0)
        totals = page.request.get(url + "/api/diet-planner/report", params={"date": "2024-02-29"}).json()["totals"]
        for nutrient, amount in (("oleic_acid_g", 7.5), ("linoleic_acid_g", 4.5), ("ala_g", .75)):
            assert totals[f"fatty_acids.{nutrient}"]["amount"] == {"min": amount, "max": amount}
        dpa_wheel = overview.get_by_role("button", name=re.compile(r"^DPA ·"))
        dpa_row = overview.get_by_role("rowheader", name="DPA", exact=True)
        expect(dpa_wheel).to_be_visible()
        expect(dpa_row).to_be_visible()
        tabs.get_by_role("button", name="Energy and composition", exact=True).click()
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("48 g")
        expect(protein.get_by_text("Below reference")).to_be_visible()
        expect(protein.get_by_text("Entries with missing data (1)", exact=True)).to_be_visible()
        protein_track = protein.locator(".diet-track")
        expect(protein_track).to_have_attribute("data-incomplete", "true")
        expect(protein_track).to_have_attribute("data-state", "below")
        fat = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Total fat", exact=True))
        fat_track = fat.locator(".diet-track")
        expect(fat_track).to_have_attribute("data-state", "met")
        expect(fat.locator(".diet-target-mark")).to_have_count(2)
        expect(fat_track.locator(".diet-target-band")).to_have_count(0)
        expect(fat_track.locator(".diet-track-segment[data-incomplete] .diet-amount-min")).to_have_css(
            "background-image", re.compile("repeating-linear-gradient"))
        expect(fat.locator(".diet-target-mark[data-tone=minimum]")).to_have_css("background-color", "rgb(172, 220, 184)")
        expect(fat.locator(".diet-target-mark[data-tone=maximum]")).to_have_css("background-color", "rgb(255, 171, 156)")
        fat_control = fat.get_by_role("group", name="Compared with reference", exact=True)
        fat_tip = fat_control.get_by_role("tooltip")
        fat_control.get_by_role("button", name=f"{saved.name} 40 g", exact=True).hover()
        expect(fat_tip).to_have_text(f"{saved.name} · 40 g")
        fat_control.get_by_role("button", name="Minimum reference 47.68 g", exact=True).hover()
        expect(fat_tip).to_have_text("47.68 g")
        fat_control.get_by_role("button", name="Maximum reference 83.45 g", exact=True).hover()
        expect(fat_tip).to_have_text("83.45 g")
        bounds = fat_track.bounding_box()
        assert bounds is not None
        page.mouse.move(bounds["x"] + bounds["width"] - 3, bounds["y"] + bounds["height"] / 2)
        expect(fat_tip).to_be_hidden()
        expect(page.get_by_role("rowheader", name=re.compile("^(Soluble|Insoluble) fiber$"))).to_have_count(0)
        expect(page.get_by_role("rowheader", name="Starch", exact=True)).to_have_count(0)

        caffeine = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Caffeine", exact=True))
        expect(page.get_by_role("rowheader", name="Alcohol", exact=True)).to_be_visible()
        expect(caffeine.get_by_role("link", name="EFSA", exact=True)).to_have_attribute("href", re.compile("efsa.europa.eu"))
        caffeine_control = caffeine.get_by_role("group", name="Compared with reference", exact=True)
        caffeine_maximum = caffeine_control.get_by_role("button", name="Maximum reference 400 mg", exact=True)
        caffeine_maximum.focus()
        caffeine_tip = caffeine_control.get_by_role("tooltip")
        expect(caffeine_tip).to_have_text("400 mg")
        expect(caffeine.locator(".diet-target-mark")).to_have_count(1)
        caffeine_maximum.press("Escape")
        expect(caffeine_tip).to_be_hidden()
        sugars = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Total sugars", exact=True))
        expect(sugars.get_by_role("link", name="EU", exact=True)).to_be_visible()
        expect(sugars.locator(".diet-track")).to_have_attribute("data-state", "neutral")
        for nutrient, limit, state in (
            ("Sucrose", "56 g", "met"), ("Lactose", "14 g", "above"), ("Galactose", "0.3 g", "met"),
        ):
            row = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name=nutrient, exact=True))
            expect(row.get_by_role("cell").nth(1)).to_contain_text(f"≤ {limit} Approx.")
            expect(row.get_by_role("button", name=f"Maximum reference {limit}", exact=True)).to_be_visible()
            expect(row.locator(".diet-track")).to_have_attribute("data-state", state)

        tabs.get_by_role("button", name="Vitamins", exact=True).click()
        for nutrient in ("Total folate (B9)", "Niacin (B3)"):
            row = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name=nutrient, exact=True))
            track = row.locator(".diet-track")
            expect(row.get_by_text("Meets reference", exact=True)).to_be_visible()
            expect(track).to_have_attribute("data-state", "met")
            expect(track).to_have_attribute("data-incomplete", "true")
            expect(row.locator("[data-upper-limit]")).to_have_count(0)
        niacin = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Niacin (B3)", exact=True))
        expect(niacin.get_by_text("UL 35 mg/day · Synthetic niacin from supplements or fortified foods", exact=False)).to_be_visible()
        tabs.get_by_role("button", name="Energy and composition", exact=True).click()

        energy = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Energy", exact=True))
        expect(energy.get_by_text("From macros", exact=True)).to_be_visible()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,586–2,337 kcal")
        page.get_by_role("button", name="Set macros", exact=True).click()
        fat_inputs = macros.get_by_role("group", name="Fat (g)", exact=True)
        fat_inputs.get_by_label("Daily minimum").fill("50")
        fat_inputs.get_by_label("Daily maximum").fill("60")
        macros.get_by_role("button", name="Save macros", exact=True).click()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,607–2,126 kcal")
        page.get_by_role("button", name="Nutrition profile", exact=True).click()
        profile.get_by_text("Custom references", exact=True).click()
        add_nutrient = profile.get_by_label("Add a nutrient")
        for field in ("energy_kcal", "protein_g", "total_carbohydrate_g", "total_fat_g", "dietary_fiber_g",
                      "starch_g", "soluble_fiber_g", "insoluble_fiber_g", "fatty_acids.arachidonic_acid_g",
                      "vitamins.vitamin_d2_mcg", "vitamins.vitamin_d3_mcg"):
            expect(add_nutrient.locator(f'option[value="{field}"]')).to_have_count(0)
        add_nutrient.select_option("total_sugars_g")
        profile.get_by_role("group", name="Total sugars (g)", exact=True).get_by_label("Daily maximum").fill("25")
        profile.get_by_role("button", name="Save profile").click()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,607–2,126 kcal")
        expect(sugars.get_by_role("cell").nth(1)).to_contain_text("≤ 25 g")

        period_filter.select_option("weekly")
        cards = meals.get_by_role("group", name="Days of the week", exact=True).get_by_role("button")
        expect(cards).to_have_count(7)
        assert cards.evaluate_all("els => els.map(el => el.dataset.date)") == [
            "2024-02-26", "2024-02-27", "2024-02-28", "2024-02-29", "2024-03-01", "2024-03-02", "2024-03-03",
        ]
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        for label in ("Daily", "Weekly", "Monthly", "Today"):
            expect(meals.get_by_role("button", name=label, exact=True)).to_have_count(0)
        expect(meals.get_by_label("Choose a date")).to_have_value("2024-02-29")
        expect(page.get_by_text("1 of 7 days planned", exact=True)).to_be_visible()
        expect(fat_wheel.get_by_text("17%", exact=True)).to_be_visible()
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("336 g")
        expect(sugars.get_by_role("cell").nth(1)).to_contain_text("≤ 175 g")
        second_meal = meals.locator("li").filter(has_text=second.name)
        second_meal.get_by_role("button", name=f"Remove {second.name} from plan", exact=True).click()
        expect(second_meal).to_have_count(0)
        first_checkbox = meals.get_by_role("checkbox", name=f"Select {saved.name}", exact=True)
        first_checkbox.check()
        cards.nth(2).click()
        expect(cards.nth(2)).to_have_attribute("aria-pressed", "true")
        expect(meals.get_by_role("listitem")).to_have_count(0)
        picker = open_plan_choices(page, "Recipe")
        picker.get_by_role("button", name=second.name, exact=True).click()
        picker.get_by_role("button", name="Add selected recipes (1)", exact=True).click()
        expect(page.get_by_text("2 of 7 days planned", exact=True)).to_be_visible()
        expect(meals.get_by_role("link")).to_have_text([second.name])
        protein.get_by_role("button", name="30 g", exact=True).press("Enter")
        week_groups = breakdown.locator(".diet-breakdown-day")
        previous_day = breakdown.locator('.diet-breakdown-day[data-date="2024-02-28"]')
        current_day = breakdown.locator('.diet-breakdown-day[data-date="2024-02-29"]')
        expect(week_groups).to_have_count(7)
        expect(breakdown.get_by_label("Breakdown day")).to_have_count(0)
        expect(breakdown.locator(".diet-breakdown-total strong")).to_have_text("30 g")
        expect(previous_day.locator("header strong")).to_contain_text("10 g")
        expect(previous_day.locator("dt")).to_have_text([second.name])
        expect(current_day.locator("header strong")).to_have_text("20 g")
        expect(current_day.locator("dt")).to_have_text([saved.name])
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        cards.nth(3).click()
        expect(meals.get_by_role("link")).to_have_text([saved.name])
        expect(first_checkbox).not_to_be_checked()
        protein.get_by_role("button", name="30 g", exact=True).hover()
        expect(previous_day.locator("dt")).to_have_text([second.name])
        expect(current_day.locator("dt")).to_have_text([saved.name])
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        meals.get_by_role("button", name="Next day", exact=True).click()
        expect(cards.nth(0)).to_have_attribute("data-date", "2024-02-27")
        expect(cards.nth(6)).to_have_attribute("data-date", "2024-03-04")
        expect(cards.nth(3)).to_have_attribute("data-date", "2024-03-01")
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        expect(meals.get_by_role("listitem")).to_have_count(0)
        expect(page.get_by_text("2 of 7 days planned", exact=True)).to_be_visible()
        expect(protein.get_by_role("button", name="30 g", exact=True)).to_be_visible()
        meals.get_by_role("button", name="Previous day", exact=True).click()
        expect(cards.nth(3)).to_have_attribute("data-date", "2024-02-29")
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        expect(meals.get_by_role("link")).to_have_text([saved.name])
        period_filter.select_option("daily")
        expect(cards).to_have_count(7)
        expect(protein.get_by_role("button", name="20 g", exact=True)).to_be_visible()
        expect(protein_card.get_by_text("20", exact=True)).to_be_visible()
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("48 g")
        expect(fat_wheel.get_by_text("80%", exact=True)).to_be_visible()
        tabs.get_by_role("button", name="Vitamins", exact=True).click()
        expect(overview.get_by_role("button", name=re.compile(r"^Niacin \(B3\) ·")).get_by_text("214%", exact=True)).to_be_visible()
        tabs.get_by_role("button", name="Fatty acids", exact=True).click()
        expect(page.get_by_role("rowheader", name="Arachidonic acid", exact=True)).to_have_count(0)
        tabs.get_by_role("button", name="Vitamins", exact=True).click()
        expect(page.get_by_role("rowheader", name="Vitamin D", exact=True)).to_be_visible()
        expect(page.get_by_role("rowheader", name=re.compile("^Vitamin D[23]$"))).to_have_count(0)
        for nutrient, amount, status, state in (
            ("Total folate (B9)", "400 µg", "Below reference", "below"),
            ("Niacin (B3)", "14 mg", "Meets reference", "met"),
        ):
            row = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name=nutrient, exact=True))
            expect(row.get_by_role("cell").nth(1)).to_contain_text(f"{amount} Approx.")
            expect(row.get_by_role("link", name="NIH", exact=True)).to_be_visible()
            expect(row.get_by_text(status, exact=True)).to_be_visible()
            expect(row.locator(".diet-track")).to_have_attribute("data-state", state)
        expect(page.get_by_role("row", name=re.compile("Vitamin C")).get_by_text("Entries with missing data (1)")).to_be_visible()

        page.get_by_role("button", name="Nutrition targets", exact=True).click()
        refs = page.get_by_role("dialog", name="Nutrition targets")
        expect(refs.get_by_role("link", name="USDA DRI Calculator")).to_be_visible()
        refs.get_by_text("Your daily reference values", exact=True).click()
        expect(refs.get_by_text("48 g", exact=False)).to_be_visible()
        refs.get_by_role("button", name="Close dialog", exact=True).click()
        cards.nth(2).click()
        second_meal.get_by_role("button", name=f"Remove {second.name} from plan", exact=True).click()
        expect(meals.get_by_role("link")).to_have_count(0)
        cards.nth(3).click()
        expect(meals.get_by_role("link")).to_have_count(1)
        expect(cards).to_have_count(7)
        expect(meals.get_by_label("Choose a date")).to_have_value("2024-02-29")
        with page.expect_response(lambda response: "/api/diet-planner" in response.url):
            page.reload()
        page.get_by_label("Choose a date").fill("2024-02-29")
        expect(meals.get_by_role("link", name=saved.name)).to_be_visible()
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("48 g")
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,607–2,126 kcal")
        page.get_by_role("button", name="Set macros", exact=True).click()
        expect(fat_inputs.get_by_label("Daily maximum")).to_have_value("60")
        macros.get_by_role("button", name="Remove custom reference for Fat", exact=True).click()
        macros.get_by_role("button", name="Save macros", exact=True).click()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,586–2,337 kcal")
        expect(sugars.get_by_text("custom", exact=True)).to_be_visible()

        ingredient_picker = open_plan_choices(page, "Ingredient")
        ingredient_picker.get_by_role("button", name="Grains", exact=True).click()
        ingredient_picker.get_by_label("Search ingredients").fill("Planning grain")
        ingredient_name = "Planning grain (Whole)"
        ingredient_picker.get_by_role("button", name=ingredient_name, exact=True).click()
        submit_ingredient = ingredient_picker.get_by_role("button", name="Add ingredient", exact=True)
        expect(ingredient_picker.get_by_label("Amount (g)")).to_have_value("100")
        ingredient_picker.get_by_label("Amount (g)").fill("25")
        submit_ingredient.click()
        standalone = meals.get_by_role("listitem").filter(has_text=ingredient_name)
        expect(standalone.get_by_role("link", name=ingredient_name)).to_have_attribute("href", f"/nutrition/{food.id}")
        expect(protein_card.get_by_text("25", exact=True)).to_be_visible()
        expect(standalone.locator(".diet-meal-nutrition")).to_have_text("60 kcal · Protein 5 g · Carbs — · Fat 10 g")
        protein.get_by_role("button", name="25 g", exact=True).press("Enter")
        portion = breakdown.locator("section").filter(has=page.get_by_role("heading", name=ingredient_name, exact=True))
        expect(portion.get_by_text("5 g", exact=True)).to_be_visible()
        expect(portion.get_by_text("25 g", exact=True)).to_be_visible()
        expect(breakdown.get_by_role("heading", name=saved.name, exact=True)).to_be_visible()
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()
        standalone.get_by_label("Amount (g)").fill("50")
        expect(standalone.get_by_role("button", name="Save", exact=True)).to_have_count(0)
        expect(protein.get_by_role("button", name="30 g", exact=True)).to_be_visible()
        expect(standalone.locator(".diet-meal-nutrition")).to_have_text("120 kcal · Protein 10 g · Carbs — · Fat 20 g")
        standalone.get_by_role("button", name=f"Remove {ingredient_name} from plan", exact=True).click()
        expect(protein.get_by_role("button", name="20 g", exact=True)).to_be_visible()
        page.get_by_label("Choose a date").fill("2024-02-28")
        ingredient_picker = open_plan_choices(page, "Ingredient")
        ingredient_picker.get_by_label("Search ingredients").fill("Planning grain")
        ingredient_picker.get_by_role("button", name=ingredient_name, exact=True).click()
        ingredient_picker.get_by_label("Amount (g)").fill("50")
        submit_ingredient.click()
        expect(protein.get_by_role("button", name="10 g", exact=True)).to_be_visible()
        standalone.get_by_role("button", name=f"Remove {ingredient_name} from plan", exact=True).click()
        expect(standalone).to_have_count(0)
        browser.close()


def test_diet_planner_sets_macro_targets_separately_and_preserves_other_references(local_app):
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    initial = {
        "energy_kcal": {"low": 1750, "high": 1900},
        "protein_g": {"low": 100, "high": None},
        "total_carbohydrate_g": {"low": 120, "high": 144},
        "total_fat_g": {"low": 80, "high": 100},
        "dietary_fiber_g": {"low": 38, "high": None},
        "minerals.iron_mg": {"low": 10, "high": 20},
    }
    profile = {"age": 40, "sex": "female", "height_cm": 170, "weight_kg": 60, "activity": "low_active",
               "custom_references": initial}
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        assert page.request.put(plan_url, data={"record": {"profile": profile}, "token": None}).ok
        page.goto(url + "/diet-planner")
        energy = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Energy", exact=True))
        protein = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Protein", exact=True))
        fiber = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Dietary fiber", exact=True))
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,750–1,900 kcal")
        expect(energy.get_by_text("custom", exact=True)).to_be_visible()
        page.get_by_role("button", name="Set macros", exact=True).click()
        dialog = page.get_by_role("dialog", name="Set macros", exact=True)
        fields = (
            ("Calories (kcal)", "energy_kcal", "1800", "2000"),
            ("Protein (g)", "protein_g", "110", ""),
            ("Carbs (g)", "total_carbohydrate_g", "120", "140"),
            ("Fat (g)", "total_fat_g", "75", "90"),
            ("Fiber (g)", "dietary_fiber_g", "35", ""),
        )
        expect(dialog.get_by_role("group")).to_have_count(5)
        for label, key, low, high in fields:
            group = dialog.get_by_role("group", name=label, exact=True)
            minimum = group.get_by_label("Daily minimum")
            maximum = group.get_by_label("Daily maximum")
            expect(minimum).to_have_value(str(initial[key]["low"]))
            expect(maximum).to_have_value("" if initial[key]["high"] is None else str(initial[key]["high"]))
            minimum.fill(low)
            maximum.fill(high)
        dialog.get_by_role("button", name="Save macros", exact=True).click()
        expect(dialog).to_be_hidden()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,800–2,000 kcal")
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("110 g")
        expect(fiber.get_by_role("cell").nth(1)).to_contain_text("35 g")
        expected = {key: {"low": int(low), "high": int(high) if high else None} for _, key, low, high in fields}
        assert page.request.get(plan_url).json()["record"]["profile"]["custom_references"] == {
            **expected, "minerals.iron_mg": initial["minerals.iron_mg"],
        }

        page.get_by_role("button", name="Nutrition profile", exact=True).click()
        editor = page.get_by_role("dialog", name="Nutrition profile", exact=True)
        editor.get_by_text("Custom references", exact=True).click()
        for _, key, _, _ in fields:
            expect(editor.locator(f'option[value="{key}"]')).to_have_count(0)
        iron = editor.get_by_role("group", name="Iron (mg)", exact=True)
        expect(iron.get_by_label("Daily maximum")).to_have_value("20")
        iron.get_by_label("Daily maximum").fill("25")
        editor.get_by_role("button", name="Save profile", exact=True).click()
        expect(editor).to_be_hidden()
        assert page.request.get(plan_url).json()["record"]["profile"]["custom_references"] == {
            **expected, "minerals.iron_mg": {"low": 10, "high": 25},
        }
        page.get_by_label("Period").select_option("weekly")
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("12,600–14,000 kcal")
        expect(protein.get_by_role("cell").nth(1)).to_contain_text("770 g")
        expect(fiber.get_by_role("cell").nth(1)).to_contain_text("245 g")
        page.reload()
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Set macros", exact=True).click()
        expect(dialog.get_by_role("group", name="Calories (kcal)", exact=True).get_by_label("Daily minimum")).to_have_value("1800")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        dialog.get_by_role("button", name="Remove custom reference for Calories", exact=True).click()
        dialog.get_by_role("button", name="Remove custom reference for Fiber", exact=True).click()
        dialog.get_by_role("button", name="Save macros", exact=True).click()
        expect(energy.get_by_role("cell").nth(1)).to_contain_text("1,595–1,810 kcal")
        expect(energy.get_by_text("From macros", exact=True)).to_be_visible()
        expect(fiber.get_by_role("cell").nth(1)).to_contain_text("25 g")
        browser.close()


def test_diet_planner_totals_follow_the_visible_seven_days(local_app, workspace, sample):
    food = workspace.foods.create(FoodInput(name="Calendar grain", nutrients=Nutrients(
        energy_kcal=100, protein_g=10, total_carbohydrate_g=20, total_fat_g=5,
    )))
    ingredient = {**sample["ingredients"][0], "food_id": food.id, "quantity": 100}
    ingredient.pop("unit", None)
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "calories": None, "servings": 1, "ingredients": [ingredient],
    }))
    selected_day = "2026-12-19"
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        entries = [
            {"id": str(uuid4()), "date": day, "food_id": food.id, "grams": grams}
            for day, grams in (
                ("2026-12-15", 50), ("2026-12-16", 100), ("2026-12-17", 100), ("2026-12-18", 100),
                (selected_day, 50), ("2026-12-20", 100), ("2026-12-21", 100),
                ("2026-12-22", 300), ("2026-12-23", 400),
            )
        ]
        entries.append({"id": str(uuid4()), "date": selected_day, "recipe_id": str(recipe.id), "servings": 2})
        response = page.request.put(url + "/api/diet-planner", data={"token": None, "record": {
            "profile": {"age": 40, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
                        "custom_references": {"protein_g": {"low": 100, "high": None}}},
            "entries": entries,
        }})
        assert response.ok, response.text()
        page.goto(url + "/diet-planner")
        meals = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        calendar = meals.get_by_label("Choose a date")
        calendar.fill(selected_day)
        cards = meals.get_by_role("group", name="Days of the week", exact=True).get_by_role("button")
        rows = meals.locator(".diet-plan-row")
        period = overview.get_by_role("combobox", name="Period", exact=True)
        protein_card = overview.get_by_role("article", name="Protein", exact=True)
        protein_row = overview.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Protein", exact=True))
        protein_wheel = overview.get_by_role("button", name=re.compile(r"^Protein ·"))

        def verify(amount, reference, percent):
            expect(protein_card.locator(".diet-overview-actual")).to_have_text(f"{amount} g")
            expect(protein_card.get_by_text(f"Reference {reference} g", exact=True)).to_be_visible()
            expect(protein_row.get_by_role("button", name=f"{amount} g", exact=True)).to_be_visible()
            expect(protein_row.get_by_role("button", name=f"Reference {reference} g", exact=True)).to_be_visible()
            expect(protein_wheel.locator(".diet-overview-wheel-value")).to_have_text(f"{percent}%")

        expect(cards.nth(0)).to_have_attribute("data-date", "2026-12-16")
        expect(cards.nth(6)).to_have_attribute("data-date", "2026-12-22")
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        verify(25, 100, 25)
        expect(rows.get_by_role("link")).to_have_text([food.name, recipe.name])
        recipe_row = rows.filter(has=page.get_by_role("link", name=recipe.name, exact=True))
        recipe_row.get_by_role("checkbox").check()

        period.select_option("weekly")
        verify(105, 700, 15)
        expect(recipe_row.get_by_role("checkbox")).to_be_checked()
        expect(recipe_row.get_by_label("Servings")).to_have_value("2")
        day_colors = cards.evaluate_all("els => els.map(el => getComputedStyle(el).borderBlockStartColor)")
        assert len(set(day_colors)) == 7
        for region in (protein_card, protein_row):
            segments = region.locator(".diet-track-segment")
            expect(segments).to_have_count(7)
            assert segments.locator(".diet-amount-min").evaluate_all(
                "els => els.map(el => getComputedStyle(el).backgroundColor)") == day_colors
        wheel_segments = protein_wheel.locator(".diet-overview-wheel-segment")
        expect(wheel_segments).to_have_count(7)
        for index, color in enumerate(day_colors):
            assert color in wheel_segments.nth(index).evaluate("el => getComputedStyle(el).backgroundImage")
        protein_card.get_by_role("button", name="Dec 19 25 g", exact=True).hover()
        expect(protein_card.get_by_role("tooltip")).to_have_text("Dec 19 · 25 g")
        protein_wheel.click()
        breakdown = page.get_by_role("dialog", name="Protein breakdown", exact=True)
        expect(breakdown.locator(".diet-breakdown-day")).to_have_count(7)
        expect(breakdown.locator(".diet-breakdown-total strong")).to_have_text("15%")
        selected_group = breakdown.locator(f'.diet-breakdown-day[data-date="{selected_day}"]')
        expect(selected_group.locator("header strong")).to_have_text("4%")
        expect(selected_group.locator("dt")).to_have_text([recipe.name, food.name])
        expect(selected_group.locator("dd")).to_have_text(["3%", "<1%"])
        assert selected_group.locator(".diet-breakdown-swatch").evaluate("el => getComputedStyle(el).backgroundColor") == day_colors[3]
        breakdown.get_by_role("button", name="Close dialog", exact=True).click()

        cards.nth(6).click()
        expect(rows.get_by_role("link")).to_have_text([food.name])
        expect(rows.get_by_label("Amount (g)")).to_have_value("300")
        verify(105, 700, 15)
        rows.get_by_label("Amount (g)").fill("400")
        verify(115, 700, 16)
        period.select_option("daily")
        verify(40, 100, 40)
        period.select_option("weekly")
        verify(115, 700, 16)

        meals.get_by_role("button", name="Next day", exact=True).click()
        expect(cards.nth(0)).to_have_attribute("data-date", "2026-12-17")
        expect(cards.nth(6)).to_have_attribute("data-date", "2026-12-23")
        expect(cards.nth(6)).to_have_attribute("aria-pressed", "true")
        verify(145, 700, 21)
        assert cards.nth(2).evaluate("el => getComputedStyle(el).borderBlockStartColor") == day_colors[3]
        meals.get_by_role("button", name="Previous day", exact=True).click()
        expect(cards.nth(0)).to_have_attribute("data-date", "2026-12-16")
        expect(cards.nth(6)).to_have_attribute("data-date", "2026-12-22")
        verify(115, 700, 16)
        calendar.fill("2026-12-15")
        expect(cards.nth(0)).to_have_attribute("data-date", "2026-12-12")
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        expect(cards.nth(6)).to_have_attribute("data-date", "2026-12-18")
        verify(35, 700, 5)
        browser.close()


def test_diet_planner_orders_filtered_choices_and_saves_portions(local_app, workspace, sample):
    nutrient = "vitamins.vitamin_k_phylloquinone_mcg"

    def food(name, group, vitamin, energy):
        return workspace.foods.create(FoodInput(name=name, food_group=group, nutrients=Nutrients(
            energy_kcal=energy, vitamins=Vitamins(vitamin_k_phylloquinone_mcg=vitamin),
        )))

    spinach = food("Spinach greens", "Produce", 80, 200.9)
    lettuce = food("Lettuce greens", "Produce", 20, 101.9)
    other = food("Herb flakes", "Spices", 120, 100)

    def recipe(name, course, linked, grams, servings=1):
        ingredient = {**sample["ingredients"][0], "food_id": linked.id, "quantity": grams,
                      "name": linked.name, "original_text": f"{grams} g {linked.name}"}
        ingredient.pop("unit")
        return workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "id": str(uuid4()), "slug": None, "name": name, "calories": None,
            "servings": servings, "ingredients": [ingredient],
            "classification": {**sample["classification"], "course": [course]},
        }))

    high = recipe("Zest appetizer", "appetizer", spinach, 50, servings=2)
    low = recipe("Garden appetizer", "appetizer", lettuce, 100)
    recipe("Main dish", "main", other, 100)
    day = "2024-02-29"
    plan_entry = {"id": str(uuid4()), "food_id": lettuce.id, "date": day, "grams": 50}
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        response = page.request.put(plan_url, data={"token": None, "record": {
            "entries": [plan_entry],
            "profile": {"age": 40, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
                        "custom_references": {nutrient: {"low": 100, "high": None}}},
        }})
        assert response.ok, response.text
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        meals = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        energy_card = overview.get_by_role("article", name="Energy", exact=True)
        overview.get_by_role("button", name="Vitamins", exact=True).click()
        wheel = overview.get_by_role("button", name=re.compile(r"^Vitamin K"))
        center = wheel.locator(".diet-overview-wheel-value")
        expect(center).to_have_text("10%")
        expect(energy_card.locator(".diet-overview-actual")).to_have_text("50 kcal")

        picker = open_plan_choices(page, "Recipe")
        course = picker.get_by_label("Course", exact=True)
        course.select_option("appetizer")
        order = picker.get_by_label("Order by", exact=True)
        order.select_option("energy_kcal")
        expect(picker.locator("tbody .recipe-cell button")).to_have_text([low.name, high.name])
        expect(picker.locator("tbody .recipe-nutrient-order")).to_have_text(["101 kcal", "100 kcal"])
        order.select_option(nutrient)
        expect(picker.locator("tbody .recipe-cell button")).to_have_text([high.name, low.name])
        expect(picker.locator("tbody .recipe-nutrient-order")).to_have_text(["40 µg", "20 µg"])
        expect(course).to_have_value("appetizer")
        picker.get_by_role("button", name=high.name, exact=True).click()
        picker.get_by_role("button", name="Sort low to high", exact=True).click()
        expect(picker.locator("tbody .recipe-cell button")).to_have_text([low.name, high.name])
        expect(picker.locator("th.recipe-nutrient-order")).to_have_attribute("aria-sort", "ascending")
        expect(course).to_have_value("appetizer")
        expect(picker.get_by_role("checkbox", name=f"Select {high.name}")).to_be_checked()
        picker.get_by_role("button", name="Sort high to low", exact=True).click()
        expect(picker.locator("tbody .recipe-cell button")).to_have_text([high.name, low.name])
        expect(picker.get_by_role("button", name="See preview")).to_have_count(0)
        picker.get_by_role("button", name="Add selected recipes (1)", exact=True).click()
        expect(picker).to_be_hidden()
        recipe_row = meals.get_by_role("listitem").filter(has_text=high.name)
        expect(recipe_row.get_by_label("Servings")).to_have_value("1")
        expect(center).to_have_text("30%")
        expect(energy_card.locator(".diet-overview-actual")).to_have_text("101 kcal")
        updated = page.request.get(plan_url).json()["record"]["entries"]
        assert (updated[-1]["recipe_id"], updated[-1]["servings"]) == (str(high.id), 1)
        recipe_row.get_by_label("Servings").fill("2")
        expect(center).to_have_text("50%")
        overview.get_by_role("combobox", name="Period", exact=True).select_option("weekly")
        expect(center).to_have_text("7%")
        overview.get_by_role("combobox", name="Period", exact=True).select_option("daily")
        expect(center).to_have_text("50%")

        ingredients = open_plan_choices(page, "Ingredient")
        group = ingredients.get_by_label("Food group")
        search = ingredients.get_by_label("Search ingredients")
        group.select_option("value:Produce")
        search.fill("greens")
        ranked = ingredients.locator(".ingredient-ranked-option")
        ingredients.get_by_label("Order by").select_option("energy_kcal")
        expect(ranked.locator("strong")).to_have_text(["200 kcal", "101 kcal"])
        ingredients.get_by_label("Order by").select_option(nutrient)
        expect(ranked.locator("strong")).to_have_text(["80 µg", "20 µg"])
        expect(ranked.first).to_have_attribute("aria-label", spinach.name)
        expect(group).to_have_value("value:Produce")
        expect(search).to_have_value("greens")
        ingredients.get_by_role("button", name="Sort low to high", exact=True).click()
        expect(ranked.locator("strong")).to_have_text(["20 µg", "80 µg"])
        expect(group).to_have_value("value:Produce")
        expect(search).to_have_value("greens")
        ingredients.get_by_role("button", name="Sort high to low", exact=True).click()
        expect(ranked.locator("strong")).to_have_text(["80 µg", "20 µg"])
        group.select_option("")
        search.fill("")
        expect(ranked.locator("strong")).to_have_text(["120 µg", "80 µg", "20 µg"])
        ingredients.get_by_role("button", name=spinach.name, exact=True).click()
        expect(ingredients.get_by_label("Amount (g)")).to_have_value("100")
        ingredients.get_by_role("button", name="Add ingredient", exact=True).click()
        expect(ingredients).to_be_hidden()
        expect(center).to_have_text("130%")
        expect(wheel.locator(".diet-overview-wheel-overflow")).to_be_visible()
        food_row = meals.get_by_role("listitem").filter(has_text=spinach.name)
        food_row.get_by_label("Amount (g)").fill("25")
        expect(center).to_have_text("70%")
        expect(wheel.locator(".diet-overview-wheel-overflow")).to_have_count(0)
        entries = page.request.get(plan_url).json()["record"]["entries"]
        assert len(entries) == 3
        assert (entries[1]["recipe_id"], entries[1]["servings"]) == (str(high.id), 2)
        assert (entries[2]["food_id"], entries[2]["grams"]) == (spinach.id, 25)
        browser.close()


def test_diet_planner_adds_ingredients_by_catalog_unit(local_app, workspace):
    apple = workspace.foods.create(FoodInput(
        name="Planning apple", form="Raw", food_group="Fruits", grams_per_unit={"piece": 182, "slice": 22.75},
        nutrients=Nutrients(energy_kcal=50, protein_g=1),
    ))
    flour = workspace.foods.create(FoodInput(name="Planning flour", food_group="Grains"))
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    day = "2026-12-15"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        meals = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
        picker = open_plan_choices(page, "Ingredient")
        picker.get_by_label("Search ingredients").fill(apple.name)
        picker.get_by_role("button", name=apple.display_name, exact=True).click()
        unit = picker.get_by_label("Unit", exact=True)
        weight = picker.locator("output[aria-label='Weight (g)']")
        submit = picker.get_by_role("button", name="Add ingredient", exact=True)
        expect(unit.locator("option")).to_have_text(["g", "piece (182 g)", "slice (22.75 g)"])
        expect(picker.get_by_label("Amount (g)", exact=True)).to_have_value("100")
        unit.select_option("piece")
        count = picker.get_by_label("Amount", exact=True)
        expect(count).to_have_value("1")
        expect(weight).to_have_text("≈ 182 g")
        count.fill("0")
        expect(submit).to_be_disabled()
        count.fill("1.5")
        expect(weight).to_have_text("≈ 273 g")
        unit.select_option("g")
        expect(picker.get_by_label("Amount (g)", exact=True)).to_have_value("273")
        unit.select_option("piece")
        count.fill("2")
        expect(weight).to_have_text("≈ 364 g")
        submit.click()
        expect(picker).to_be_hidden()
        apple_row = meals.get_by_role("listitem").filter(has_text=apple.display_name)
        pieces = apple_row.get_by_label("Amount (pieces)", exact=True)
        row_weight = apple_row.locator("output[aria-label='Weight (g)']")
        expect(pieces).to_have_value("2")
        expect(row_weight).to_have_text("≈ 364 g")
        for width, height in ((1280, 900), (390, 844)):
            page.set_viewport_size({"width": width, "height": height})
            count_bounds = pieces.bounding_box()
            weight_bounds = row_weight.bounding_box()
            assert weight_bounds["x"] >= count_bounds["x"] + count_bounds["width"]
            assert weight_bounds["y"] + weight_bounds["height"] / 2 == pytest.approx(count_bounds["y"] + count_bounds["height"] / 2, abs=1)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1280, "height": 900})
        expect(apple_row.locator(".diet-meal-nutrition")).to_contain_text("182 kcal")
        record = page.request.get(plan_url).json()["record"]
        assert [(entry["food_id"], entry["grams"]) for entry in record["entries"]] == [(apple.id, 364)]
        assert record["entries"][0]["measurement"] == {"unit": "piece", "quantity": 2, "grams_per_unit": 182}

        pieces.fill("0")
        expect(pieces).to_have_attribute("aria-invalid", "true")
        expect(row_weight).to_have_text("—")
        pieces.fill("1.5")
        expect(row_weight).to_have_text("≈ 273 g")
        expect(apple_row.locator(".diet-meal-nutrition")).to_contain_text("136 kcal")
        record = page.request.get(plan_url).json()["record"]
        assert record["entries"][0]["grams"] == 273
        assert record["entries"][0]["measurement"]["quantity"] == 1.5

        page.reload()
        page.get_by_label("Choose a date").fill(day)
        expect(pieces).to_have_value("1.5")
        expect(row_weight).to_have_text("≈ 273 g")

        picker = open_plan_choices(page, "Ingredient")
        picker.get_by_label("Search ingredients").fill(apple.name)
        picker.get_by_role("button", name=apple.display_name, exact=True).click()
        picker.get_by_label("Unit", exact=True).select_option("slice")
        picker.get_by_label("Search ingredients").fill(flour.name)
        picker.get_by_role("button", name=flour.name, exact=True).click()
        expect(picker.get_by_label("Unit", exact=True)).to_have_count(0)
        grams = picker.get_by_label("Amount (g)", exact=True)
        expect(grams).to_have_value("100")
        grams.fill("25")
        picker.get_by_role("button", name="Add ingredient", exact=True).click()
        expect(meals.get_by_role("listitem").filter(has_text=flour.name).get_by_label("Amount (g)")).to_have_value("25")

        hotbar = page.get_by_role("region", name="Hotbar", exact=True)
        hotbar.get_by_role("button", name="Pin ingredient", exact=True).click()
        pin = page.get_by_role("dialog", name="Pin ingredient", exact=True)
        pin.get_by_label("Search ingredients").fill(apple.name)
        pin.get_by_role("button", name=apple.display_name, exact=True).click()
        pin.get_by_label("Unit", exact=True).select_option("slice")
        pin.get_by_label("Amount", exact=True).fill("1.5")
        pin.get_by_role("button", name="Pin ingredient", exact=True).click()
        shortcut = hotbar.get_by_role("button", name=f"Add {apple.display_name} to the selected date", exact=True)
        expect(shortcut).to_contain_text("1.5 slices (≈ 34.13 g)")
        shortcut.click()
        expect(apple_row).to_have_count(2)
        slices = apple_row.last.get_by_label("Amount (slices)", exact=True)
        expect(slices).to_have_value("1.5")
        expect(row_weight.last).to_have_text("≈ 34.13 g")
        slices.fill("0.5")
        expect(row_weight.last).to_have_text("≈ 11.38 g")
        expect(apple_row.last.locator(".diet-meal-nutrition")).to_contain_text("5 kcal")
        record = page.request.get(plan_url).json()["record"]
        assert record["hotbar"] == [{"food_id": apple.id, "grams": 34.125,
                                    "measurement": {"unit": "slice", "quantity": 1.5, "grams_per_unit": 22.75}}]
        assert [(entry["food_id"], entry["grams"]) for entry in record["entries"]] == [
            (apple.id, 273), (flour.id, 25), (apple.id, 11.375),
        ]
        assert "measurement" not in record["entries"][1]
        assert record["entries"][2]["measurement"] == {"unit": "slice", "quantity": .5, "grams_per_unit": 22.75}

        meals.get_by_role("button", name="Generate shopping list", exact=True).click()
        page.get_by_role("dialog", name="Generate shopping list", exact=True).get_by_role("button", name="Day", exact=True).click()
        expect(page).to_have_url(re.compile(r"/shopping-lists/[a-f0-9-]+$"))
        apple_item = page.locator(".shopping-item").filter(has_text=apple.display_name)
        expect(apple_item.locator(".shopping-item-amount")).to_contain_text("2 pieces")
        expect(apple_item.locator(".shopping-item-amount")).to_contain_text("1 slice")
        page.get_by_role("button", name="Edit list", exact=True).click()
        sources = page.locator(".shopping-sources")
        expect(sources.get_by_label("Amount (pieces)", exact=True)).to_have_value("1.5")
        shopping_slices = sources.get_by_label("Amount (slices)", exact=True)
        expect(shopping_slices).to_have_value("0.5")
        shopping_slices.fill("2")
        page.get_by_role("button", name="Update list", exact=True).click()
        expect(apple_item.locator(".shopping-item-amount")).to_contain_text("2 slices")
        assert page.request.get(plan_url).json()["record"] == record
        browser.close()


def test_diet_planner_unified_plan_colors_and_new_recipe(local_app, workspace, sample):
    nutrient = "vitamins.vitamin_k_phylloquinone_mcg"
    beans = workspace.foods.create(FoodInput(name="Preview beans", form="Cooked", food_group="Legumes",
        nutrients=Nutrients(energy_kcal=200, protein_g=10, total_carbohydrate_g=20, total_fat_g=4, fatty_acids=FattyAcids(dpa_g=1),
                            vitamins=Vitamins(vitamin_k_phylloquinone_mcg=200))))
    oil = workspace.foods.create(FoodInput(name="Preview oil", food_group="Oils",
        nutrients=Nutrients(energy_kcal=100, protein_g=0, total_carbohydrate_g=0, total_fat_g=12.8, fatty_acids=FattyAcids(dpa_g=.5),
                            vitamins=Vitamins(vitamin_k_phylloquinone_mcg=400))))

    def recipe(name, food, quantity, partial=False):
        ingredient = {**sample["ingredients"][0], "name": food.name, "food_id": food.id, "quantity": quantity}
        ingredients = [ingredient]
        if partial:
            ingredients.append({**ingredient, "food_id": None, "quantity": None, "name": "Seasoning", "original_text": "Seasoning"})
        return workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "id": str(uuid4()), "slug": None, "name": name, "ingredients": ingredients,
        }))

    first = recipe("Range recipe", beans, {"min": 50, "max": 100}, partial=True)
    second = recipe("Second recipe", oil, 50)
    for index in range(9):
        recipe(f"Capacity recipe {index}", oil, 10)

    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    day = "2024-02-29"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        response = page.request.put(plan_url, data={"token": None, "record": {
            "entries": [], "profile": {"age": 40, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
                                        "custom_references": {nutrient: {"low": 100, "high": None}}},
        }})
        assert response.ok, response.text()
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        panel = page.get_by_role("region", name="Planned recipes and ingredients", exact=True)
        rows = panel.locator(".diet-plan-row")
        plus = panel.get_by_role("button", name="Add recipe or ingredient", exact=True)
        build = panel.get_by_role("button", name="Build recipe from ingredients", exact=True)
        select_all = panel.get_by_role("button", name="Select all", exact=True)
        clear_selection = panel.get_by_role("button", name="Clear selection", exact=True)
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        energy_card = overview.get_by_role("article", name="Energy", exact=True)
        chart_energy = page.locator(".diet-chart").get_by_role("row").filter(has=page.get_by_role("rowheader", name="Energy", exact=True))

        def add_recipes(*names):
            dialog = open_plan_choices(page, "Recipe")
            for name in names:
                dialog.get_by_role("button", name=name, exact=True).click()
            dialog.get_by_role("button", name=f"Add selected recipes ({len(names)})", exact=True).click()
            expect(dialog).to_be_hidden()

        def add_ingredient(name, grams):
            previous_count = rows.count()
            dialog = open_plan_choices(page, "Ingredient")
            dialog.get_by_label("Search ingredients").fill(name)
            dialog.get_by_role("button", name=name, exact=True).click()
            expect(dialog.get_by_label("Amount (g)")).to_have_value("100")
            dialog.get_by_role("button", name="Add ingredient", exact=True).click()
            expect(dialog).to_be_hidden()
            expect(rows).to_have_count(previous_count + 1)
            row = rows.filter(has=page.get_by_role("link", name=name, exact=True)).last
            row.get_by_label("Amount (g)").fill(grams)

        def row_colors():
            return rows.evaluate_all("els => els.map(el => getComputedStyle(el).borderInlineStartColor)")

        expect(panel).to_be_visible()
        expect(plus).to_be_enabled()
        expect(build).to_be_disabled()
        expect(select_all).to_be_disabled()
        expect(page.get_by_role("region", name="Preview addition", exact=True)).to_have_count(0)
        first_color = plus.evaluate("el => getComputedStyle(el).borderInlineStartColor")
        add_recipes(first.name, second.name)
        expect(rows).to_have_count(2)
        assert rows.nth(1).bounding_box()["y"] > rows.first.bounding_box()["y"]
        rows.first.get_by_label("Servings").fill("1.5")
        original_colors = row_colors()
        assert original_colors[0] == first_color
        add_ingredient(beans.display_name, "12.5")
        add_ingredient(oil.name, "62.5")
        expect(rows).to_have_count(4)
        expect(rows.get_by_role("link")).to_have_text([first.name, second.name, beans.display_name, oil.name])
        expect(rows.nth(2).get_by_text("Legumes", exact=True)).to_be_visible()
        expect(rows.nth(3).get_by_text("Oils", exact=True)).to_be_visible()
        colors = row_colors()
        assert len(set(colors)) == 4 and colors[:2] == original_colors
        assert plus.evaluate("el => getComputedStyle(el).borderInlineStartColor") not in colors
        assert rows.evaluate_all("els => els.map(el => getComputedStyle(el).borderInlineEndColor)") == colors
        assert plus.evaluate("el => getComputedStyle(el).borderInlineEndColor") == plus.evaluate(
            "el => getComputedStyle(el).borderInlineStartColor")
        expect(build).to_be_disabled()
        rows.first.get_by_role("checkbox").check()
        expect(build).to_be_disabled()
        rows.nth(2).get_by_role("checkbox").check()
        expect(build).to_be_enabled()
        select_all.click()
        expect(rows.locator("input[type=checkbox]:checked")).to_have_count(4)
        clear_selection.click()
        expect(rows.locator("input[type=checkbox]:checked")).to_have_count(0)
        expect(build).to_be_disabled()
        expect(rows.locator(".diet-meal-nutrition")).to_have_text([
            "150–300 kcal · Protein 7.5–15 g · Carbs 15–30 g · Fat 3–6 g",
            "50 kcal · Protein 0 g · Carbs 0 g · Fat 6.4 g",
            "25 kcal · Protein 1.25 g · Carbs 2.5 g · Fat 0.5 g",
            "62 kcal · Protein 0 g · Carbs 0 g · Fat 8 g",
        ])
        expect(energy_card.locator(".diet-overview-actual")).to_have_text("287–437 kcal")
        expect(energy_card.locator(".diet-overview-actual strong")).to_have_css("color", "rgb(255, 244, 225)")
        expect(chart_energy.get_by_role("button", name="287–437 kcal", exact=True)).to_have_css("color", "rgb(255, 244, 225)")
        expect(energy_card.locator(".diet-overview-projected, .diet-preview-extra")).to_have_count(0)
        for region in (energy_card, chart_energy):
            segments = region.locator(".diet-track-segment")
            expect(segments).to_have_count(4)
            expect(segments.first).to_have_attribute("data-incomplete", "true")
            for index in range(1, 4):
                assert segments.nth(index).locator(".diet-amount-min").evaluate("el => getComputedStyle(el).backgroundColor") == colors[index]
            bounds = segments.evaluate_all("els => els.map(el => [parseFloat(el.style.insetInlineStart), parseFloat(el.style.width)])")
            assert bounds[0][0] == 0
            for previous, following in zip(bounds, bounds[1:]):
                assert following[0] == pytest.approx(sum(previous))
        energy_card.get_by_role("button", name=f"{second.name} 50 kcal", exact=True).hover()
        expect(energy_card.get_by_role("tooltip")).to_have_text(f"{second.name} · 50 kcal")
        overview.get_by_role("button", name="Vitamins", exact=True).click()
        wheel = overview.get_by_role("button", name=re.compile(r"^Vitamin K"))
        expect(wheel.locator(".diet-overview-wheel-value")).to_have_css("color", "rgb(172, 220, 184)")
        overflow = wheel.locator(".diet-overview-wheel-overflow .diet-overview-wheel-segment")
        expect(overflow).to_have_count(4)
        for index, color in enumerate(colors):
            assert color in overflow.nth(index).evaluate("el => getComputedStyle(el).backgroundImage")
        wheel.click()
        breakdown = page.get_by_role("dialog", name="Vitamin K (phylloquinone) breakdown", exact=True)
        expect(breakdown.get_by_text("25%", exact=True)).to_be_visible()
        expect(breakdown.get_by_text("250%", exact=True)).to_be_visible()
        expect(breakdown.locator(".diet-breakdown-swatch")).to_have_count(4)
        first_breakdown = breakdown.locator("section").filter(has=page.get_by_role("heading", name=first.name, exact=True))
        expect(first_breakdown.locator("dt")).to_have_text(beans.name)
        expect(first_breakdown.locator("dd")).to_have_text("150%–300%")
        assert first_breakdown.locator(".diet-breakdown-swatch").evaluate("el => getComputedStyle(el).backgroundColor") == colors[0]
        breakdown.get_by_role("button", name="Close dialog").click()
        overview.get_by_role("button", name="Fatty acids", exact=True).click()
        dpa = overview.get_by_role("button", name=re.compile(r"^DPA"))
        expect(dpa.get_by_text("Share of total", exact=True)).to_be_visible()
        expect(dpa.locator(".diet-overview-wheel-segment")).to_have_count(4)
        saved = page.request.get(plan_url).json()["record"]["entries"]
        assert [entry.get("servings", entry.get("grams")) for entry in saved] == [1.5, 1, 12.5, 62.5]

        # A longer real-time plan keeps all entries, including additional palette shades.
        picker = open_plan_choices(page, "Recipe")
        picker.get_by_role("searchbox", name="Search recipes").fill("Capacity recipe")
        expect(picker.locator("tbody tr")).to_have_count(9)
        picker.get_by_role("button", name="Add all matches", exact=True).click()
        expect(rows).to_have_count(13)
        all_colors = row_colors()
        assert len(set(all_colors)) == 13 and all_colors[:4] == colors
        rgb = [tuple(map(int, re.findall(r"\d+", color))) for color in all_colors[:12]]
        assert all(len(color) == 3 for color in rgb)
        assert all(sum((left - right) ** 2 for left, right in zip(a, b)) > 80 ** 2
                   for a, b in zip(rgb, rgb[1:]))
        period_filter = overview.get_by_role("combobox", name="Period", exact=True)
        period_filter.select_option("weekly")
        expect(energy_card.locator(".diet-track-segment")).to_have_count(1)
        expect(dpa.locator(".diet-overview-wheel-segment")).to_have_count(1)
        dpa.click()
        week_breakdown = page.get_by_role("dialog", name="DPA breakdown", exact=True)
        expect(week_breakdown.locator(".diet-breakdown-swatch")).to_have_count(7)
        expect(week_breakdown.locator(f'.diet-breakdown-day[data-date="{day}"] dt')).to_have_count(13)
        week_breakdown.get_by_role("button", name="Close dialog").click()
        period_filter.select_option("daily")
        expect(energy_card.locator(".diet-track-segment")).to_have_count(13)
        assert row_colors() == all_colors
        rows.last.get_by_role("button", name=re.compile("Remove .* from plan")).click()
        expect(rows).to_have_count(12)
        expect(plus).to_be_enabled()
        assert panel.locator("ul").evaluate("el => el.scrollHeight <= el.clientHeight + 1")
        assert max(rows.evaluate_all("els => els.map(el => el.getBoundingClientRect().height)")) <= 36
        row_bounds = rows.first.bounding_box()
        plus_bounds = plus.bounding_box()
        assert row_bounds["x"] == pytest.approx(plus_bounds["x"], abs=1)
        assert row_bounds["width"] == pytest.approx(plus_bounds["width"], abs=1)
        assert plus.evaluate("el => getComputedStyle(el).borderInlineStartColor") == all_colors[-1]
        assert row_colors()[:4] == colors
        overview.get_by_role("button", name="Vitamins", exact=True).click()
        wheel.click()
        expect(breakdown.locator(".diet-breakdown-swatch")).to_have_count(12)
        breakdown.get_by_role("button", name="Close dialog").click()
        add_ingredient(beans.display_name, "7.25")
        expect(rows).to_have_count(13)
        expect(build).to_be_disabled()
        select_all.click()
        expect(rows.locator("input[type=checkbox]:checked")).to_have_count(13)
        rows.nth(3).get_by_role("checkbox").uncheck()
        expect(build).to_be_enabled()
        planned = page.request.get(plan_url).json()
        assert len(planned["record"]["entries"]) == 13
        assert planned["record"]["entries"][-1]["grams"] == 7.25

        build.click()
        expect(page).to_have_url(url + "/recipes/new")
        editor = page.get_by_role("region", name="Recipe editor", exact=True)
        expect(editor.get_by_text("Unsaved changes", exact=True)).to_be_visible()
        recipe_rows = editor.locator(".recipe-edit-row")
        expect(recipe_rows).to_have_count(2)
        expect(recipe_rows.locator(".recipe-row-text")).to_have_text([
            "12.5 g Preview beans (Cooked)", "7.25 g Preview beans (Cooked)",
        ])
        for index, grams in enumerate(("12.5", "7.25")):
            recipe_rows.nth(index).locator(".recipe-row-summary").click()
            expect(recipe_rows.nth(index).get_by_label("Amount (g)", exact=True)).to_have_value(grams)
        assert page.request.get(plan_url).json() == planned
        editor.get_by_role("button", name="Details", exact=True).click()
        editor.get_by_label("Recipe name", exact=True).fill("Recipe from plan")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page).to_have_url(re.compile(r"/recipes/[a-f0-9-]+$"))
        record = page.request.get(url + "/api/recipes/" + page.url.rsplit("/", 1)[-1]).json()["record"]
        assert record["servings"] == 1
        assert [row["food_id"] for row in record["ingredients"]] == [beans.id, beans.id]
        assert [row["quantity"] for row in record["ingredients"]] == [12.5, 7.25]
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        expect(rows).to_have_count(13)
        assert page.request.get(plan_url).json() == planned
        workspace.foods.delete(beans.id, token=food_token(beans))
        page.reload()
        page.get_by_label("Choose a date").fill(day)
        expect(rows).to_have_count(13)
        expect(build).to_be_disabled()
        select_all.click()
        expect(build).to_be_enabled()
        build.click()
        expect(page).to_have_url(url + "/recipes/new")
        expect(recipe_rows).to_have_count(3)
        for index, grams in ((0, "12.5"), (2, "7.25")):
            recipe_rows.nth(index).locator(".recipe-row-summary").click()
            expect(recipe_rows.nth(index).get_by_label("Amount (g)", exact=True)).to_have_value(grams)
            expect(recipe_rows.nth(index).get_by_text(beans.id, exact=False)).to_be_visible()
        assert page.request.get(plan_url).json() == planned
        browser.close()


def test_diet_planner_saves_portions_edited_during_another_save(local_app, workspace, saved):
    workspace.recipes.update(workspace.recipes.contracts.recipe({**saved.document(), "servings": 1, "calories": 100}))
    food = workspace.foods.create(FoodInput(name="Test ingredient", grams_per_unit={"piece": 25}, nutrients=Nutrients(energy_kcal=200)))
    day = "2024-02-29"
    recipe_entry_id, ingredient_entry_id = str(uuid4()), str(uuid4())
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        initial = page.request.put(plan_url, data={"token": None, "record": {"entries": [
            {"id": recipe_entry_id, "date": day, "recipe_id": str(saved.id), "servings": 1},
            {"id": ingredient_entry_id, "date": day, "food_id": food.id, "grams": 25,
             "measurement": {"unit": "piece", "quantity": 1, "grams_per_unit": 25}},
        ]}})
        assert initial.ok, initial.text()
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        meals = page.get_by_role("region", name="Planned recipes and ingredients")
        servings = meals.get_by_label("Servings", exact=True)
        pieces = meals.get_by_label("Amount (pieces)", exact=True)
        energy = page.get_by_role("article", name="Energy", exact=True)
        expect(energy.get_by_text("150", exact=True)).to_be_visible()

        held_writes = []

        def hold_first_write(route):
            if route.request.method == "PUT" and not held_writes:
                held_writes.append(route)
            else:
                route.continue_()

        page.route(plan_url, hold_first_write)
        servings.fill("0")
        pieces.fill("")
        expect(servings).to_have_attribute("aria-invalid", "true")
        with page.expect_request(lambda request: request.method == "PUT" and request.url == plan_url) as writing:
            servings.fill("2")
        sent = writing.value.post_data_json["record"]["entries"]
        assert [sent[0]["servings"], sent[1]["grams"]] == [2, 25]

        servings.fill("3")
        pieces.fill("3")
        held_writes[0].continue_()
        expect(energy.get_by_text("450", exact=True)).to_be_visible()
        expect(pieces).to_be_focused()
        expect(meals.get_by_role("button", name="Save", exact=True)).to_have_count(0)
        page.get_by_role("combobox", name="Period", exact=True).select_option("weekly")
        expect(energy.get_by_text("450", exact=True)).to_be_visible()
        cards = meals.get_by_role("group", name="Days of the week", exact=True).get_by_role("button")
        with page.expect_response(lambda response: response.request.method == "PUT" and response.url == plan_url):
            pieces.fill("3.2")
            cards.nth(4).click()
        expect(meals.get_by_role("listitem")).to_have_count(0)
        cards.nth(3).click()
        expect(pieces).to_have_value("3.2")
        expect(energy.get_by_text("460", exact=True)).to_be_visible()
        page.reload()
        page.get_by_label("Choose a date").fill(day)
        expect(servings).to_have_value("3")
        expect(pieces).to_have_value("3.2")
        expect(energy.get_by_text("460", exact=True)).to_be_visible()
        browser.close()


def test_diet_planner_wheels_and_totals_share_the_ranked_breakdown(local_app, workspace, sample):
    grain = workspace.foods.create(FoodInput(name="Test grain", nutrients=Nutrients(minerals=Minerals(iron_mg=8))))
    beans = workspace.foods.create(FoodInput(name="Test beans", nutrients=Nutrients(minerals=Minerals(iron_mg=4))))
    water = workspace.foods.create(FoodInput(name="Test water", nutrients=Nutrients(minerals=Minerals(iron_mg=0))))
    seasoning = workspace.foods.create(FoodInput(name="Test seasoning"))
    line = {**sample["ingredients"][0]}
    line.pop("unit")

    def ingredient(name, food, grams):
        return {**line, "name": name, "original_text": name, "food_id": food.id, "quantity": grams}

    def recipe(name, ingredients):
        return workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "id": str(uuid4()), "slug": None, "name": name, "ingredients": ingredients, "servings": 2,
        }))

    zero = ingredient("Cooking water", water, 150)
    unknown = ingredient("Unlisted seasoning", seasoning, 10)
    main = recipe("Grain and beans", [ingredient("Beans", beans, 200), zero, unknown,
                                     ingredient("Grain", grain, {"min": 20, "max": 300}),
                                     ingredient("Tiny pinch", grain, .1)])
    zero_recipe = recipe("Zero-iron recipe", [zero])
    unknown_recipe = recipe("Unknown-iron recipe", [unknown])
    date = "2024-02-28"
    portions = [
        {"food_id": seasoning.id, "grams": 10}, {"recipe_id": str(zero_recipe.id), "servings": 1},
        {"food_id": grain.id, "grams": 150}, {"recipe_id": str(main.id), "servings": 1},
        {"recipe_id": str(unknown_recipe.id), "servings": 1}, {"food_id": water.id, "grams": 100},
    ]
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        response = page.request.put(url + "/api/diet-planner", data={"token": None, "record": {
            "profile": {"age": 40, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
                        "custom_references": {"minerals.iron_mg": {"low": 10, "high": 20}}},
            "entries": [{"id": str(uuid4()), "date": date, **portion} for portion in portions],
        }})
        assert response.ok, response.text()
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill("2024-02-29")
        page.locator(f'.diet-calendar-day[data-date="{date}"]').click()
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        overview.get_by_role("combobox", name="Period", exact=True).select_option("weekly")
        overview.get_by_role("button", name="Minerals", exact=True).click()
        wheel = overview.get_by_role("button", name=re.compile(r"^Iron ·"))
        breakdown = page.get_by_role("dialog", name="Iron breakdown", exact=True)
        close = breakdown.get_by_role("button", name="Close dialog", exact=True)
        breakdown_day = breakdown.get_by_label("Breakdown day")
        wheel.hover()
        expect(breakdown).to_be_visible()
        page.mouse.move(1, 1)
        expect(breakdown).to_be_hidden()

        wheel.click()
        expect(close).to_be_focused()
        expect(breakdown_day).to_have_count(0)
        expect(breakdown.locator(".diet-breakdown-day")).to_have_count(7)
        day_group = breakdown.locator(f'.diet-breakdown-day[data-date="{date}"]')
        expect(breakdown.locator(".diet-breakdown-total strong")).to_have_text("24%–40%")
        expect(day_group.locator("header strong")).to_contain_text("24%–40%")
        ordered_names = [main.name, grain.name, seasoning.name, zero_recipe.name, unknown_recipe.name, water.name]
        expect(day_group.locator("dt")).to_have_text(ordered_names)
        expect(day_group.locator("dd")).to_have_text([
            "7%–23% · Partial", "17%", "—", "0%", "—", "0%",
        ])
        close.click()
        expect(wheel).to_be_focused()
        iron = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Iron", exact=True))
        expect(iron.locator(".diet-track-segment")).to_have_count(1)
        expect(iron.locator(".diet-track-segment")).to_have_attribute("data-incomplete", "true")
        iron.get_by_role("button", name="16.8–28 mg", exact=True).press("Enter")
        expect(day_group.locator("dt")).to_have_text(ordered_names)
        expect(day_group.locator("dd")).to_have_text(["4.8–16 mg · Partial", "12 mg", "—", "0 mg", "—", "0 mg"])
        close.click()

        overview.get_by_role("combobox", name="Period", exact=True).select_option("daily")
        expect(wheel.locator(".diet-overview-wheel-value")).to_have_text("168%–280%")
        wheel.click()
        expect(breakdown.locator(".diet-breakdown-day")).to_have_count(0)

        def verify_breakdown(total, recipe_amount, food_amount, ingredients, *, percentages=False):
            expect(breakdown.locator(".diet-breakdown-total strong")).to_have_text(total)
            expect(breakdown.get_by_role("heading", level=3)).to_have_text(ordered_names)
            recipes = breakdown.locator("section")
            main_section = recipes.filter(has=page.get_by_role("heading", name=main.name, exact=True))
            expect(main_section.locator("header strong")).to_have_text(recipe_amount)
            expect(main_section.locator("dt")).to_have_text(
                ["Grain", "Beans", "Tiny pinch"] if percentages else ["Grain 10–150 g", "Beans 100 g", "Tiny pinch 0.05 g"]
            )
            expect(main_section.locator("dd")).to_have_text(ingredients)
            standalone = recipes.filter(has=page.get_by_role("heading", name=grain.name, exact=True))
            expect(standalone.locator("header strong")).to_have_text(food_amount)
            if percentages:
                expect(standalone.get_by_text("150 g", exact=True)).to_have_count(0)
            else:
                expect(standalone.get_by_text("150 g", exact=True)).to_be_visible()
            for name in (seasoning.name, zero_recipe.name, unknown_recipe.name, water.name):
                section = recipes.filter(has=page.get_by_role("heading", name=name, exact=True))
                expect(section.locator("header strong")).to_have_text("—")
                expect(section.locator("dl")).to_have_count(0)

        verify_breakdown("168%–280%", "48%–160%", "120%", ["8%–120%", "40%", "<1%"], percentages=True)
        close.click()
        expect(wheel).to_be_focused()
        iron.get_by_role("button", name="16.8–28 mg", exact=True).press("Enter")
        expect(breakdown_day).to_have_count(0)
        verify_breakdown("16.8–28 mg", "4.8–16 mg", "12 mg", ["0.8–12 mg", "4 mg", "<0.01 mg"])
        page.evaluate("window.scrollBy(0, window.scrollY >= 50 ? -50 : 50)")
        expect(breakdown).to_be_hidden()
        browser.close()


def test_diet_planner_hotbar_adds_portions_to_the_selected_date(local_app, workspace, saved):
    food = workspace.foods.create(FoodInput(name="Shortcut beans", form="Cooked"))
    url, channel = local_app
    plan_url = url + "/api/diet-planner"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url + "/diet-planner")
        hotbar = page.get_by_role("region", name="Hotbar", exact=True)
        meals = page.get_by_role("region", name="Planned recipes and ingredients")
        expect(page.locator(".diet-hotbar + .diet-plan")).to_be_visible()
        expect(meals.locator(".diet-period")).to_be_visible()

        hotbar.get_by_role("button", name="Pin recipes").click()
        recipes = page.get_by_role("dialog", name="Pin recipes")
        recipes.get_by_role("row").filter(has_text=saved.name).get_by_role("checkbox").check()
        recipes.get_by_role("button", name="Add selected recipes (1)").click()
        recipe_add = hotbar.get_by_role("button", name=f"Add {saved.name} to the selected date", exact=True)
        expect(recipe_add).to_be_enabled()

        hotbar.get_by_role("button", name="Pin ingredient").click()
        ingredients = page.get_by_role("dialog", name="Pin ingredient")
        ingredients.get_by_label("Search ingredients").fill(food.name)
        ingredients.get_by_role("button", name=food.display_name, exact=True).click()
        pin_food = ingredients.get_by_role("button", name="Pin ingredient", exact=True)
        expect(pin_food).to_be_disabled()
        ingredients.get_by_label("Amount (g)").fill("62.5")
        pin_food.click()
        ingredient_add = hotbar.get_by_role("button", name=f"Add {food.display_name} to the selected date", exact=True)
        expect(ingredient_add).to_contain_text("62.5 g")
        shortcuts = hotbar.get_by_role("listitem")
        expect(shortcuts).to_contain_text([saved.name, food.display_name])

        recipe_add.drag_to(hotbar.get_by_role("heading", name="Hotbar", exact=True))
        expect(shortcuts).to_contain_text([saved.name, food.display_name])
        recipe_add.drag_to(ingredient_add)
        expect(shortcuts).to_contain_text([food.display_name, saved.name])
        expect(meals.get_by_role("listitem")).to_have_count(0)

        page.reload()
        expect(recipe_add).to_be_enabled()
        expect(ingredient_add).to_be_enabled()
        expect(shortcuts).to_contain_text([food.display_name, saved.name])
        hotbar.get_by_role("group", name=f"Reorder {saved.name}", exact=True).press("ArrowLeft")
        expect(shortcuts).to_contain_text([saved.name, food.display_name])
        cards = meals.get_by_role("group", name="Days of the week", exact=True).get_by_role("button")
        expect(cards.nth(3)).to_have_attribute("aria-current", "date")
        expect(cards.nth(3)).to_have_attribute("aria-pressed", "true")
        assert len(set(cards.evaluate_all("els => els.map(el => el.getBoundingClientRect().top)"))) == 1
        assert meals.locator(".diet-week-days").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        expect(meals.get_by_label("Choose a date")).to_have_attribute("type", "date")
        expect(meals.get_by_role("button", name="Today", exact=True)).to_have_count(0)
        page.get_by_label("Choose a date").fill("2026-12-15")
        page.get_by_role("combobox", name="Period", exact=True).select_option("weekly")
        recipe_add.press("Enter")
        recipe_meal = meals.get_by_role("listitem").filter(has_text=saved.name)
        expect(recipe_meal.get_by_label("Servings")).to_have_value("1")
        expect(meals.get_by_label("Meal date")).to_have_count(0)
        assert page.request.get(plan_url).json()["record"]["entries"][0]["date"] == "2026-12-15"

        cards.nth(4).click()
        expect(cards.nth(4)).to_have_attribute("data-date", "2026-12-16")
        expect(recipe_meal).to_have_count(0)
        ingredient_add.click()
        ingredient_meal = meals.get_by_role("listitem").filter(has_text=food.display_name)
        expect(ingredient_meal.get_by_label("Amount (g)")).to_have_value("62.5")
        assert page.request.get(plan_url).json()["record"]["entries"][1]["date"] == "2026-12-16"
        hotbar.get_by_role("button", name=f"Remove {food.display_name} from the hotbar", exact=True).click()
        expect(ingredient_add).to_have_count(0)
        expect(ingredient_meal).to_be_visible()
        expect(recipe_add).to_be_enabled()

        recipe_add.click()
        expect(meals.get_by_role("listitem")).to_have_count(2)
        before = page.request.get(plan_url).json()
        clear_day = meals.get_by_role("button", name="Clear day", exact=True)
        clear_day.click()
        confirmation = page.get_by_role("dialog", name="Clear day", exact=True)
        expect(confirmation.get_by_text("Remove all planned recipes and ingredients for Dec 16, 2026?")).to_be_visible()
        confirmation.get_by_role("button", name="Cancel", exact=True).click()
        assert page.request.get(plan_url).json() == before
        clear_day.click()
        confirmation.get_by_role("button", name="Clear day", exact=True).click()
        expect(confirmation).to_be_hidden()
        expect(meals.get_by_role("listitem")).to_have_count(0)
        expect(clear_day).to_be_disabled()
        after = page.request.get(plan_url).json()["record"]
        assert after["entries"] == [before["record"]["entries"][0]]
        assert after["hotbar"] == before["record"]["hotbar"]
        cards.nth(3).click()
        expect(recipe_meal).to_be_visible()

        page.reload()
        expect(recipe_add).to_be_enabled()
        expect(ingredient_add).to_have_count(0)
        page.get_by_label("Choose a date").fill("2026-12-15")
        expect(recipe_meal).to_be_visible()
        clear_day.click()
        confirmation.get_by_role("button", name="Clear day", exact=True).click()
        expect(meals.get_by_role("listitem")).to_have_count(0)
        expect(clear_day).to_be_disabled()
        assert not page.request.get(plan_url).json()["record"]["entries"]
        expect(recipe_add).to_be_enabled()
        browser.close()


def test_diet_planner_scales_reference_ticks_to_the_full_intake(local_app, workspace, sample):
    food = workspace.foods.create(FoodInput(
        name="Mineral test food", nutrients=Nutrients(minerals=Minerals(
            sodium_mg=12905.6, zinc_mg=16.52, calcium_mg=2501, magnesium_mg=500, selenium_mcg=400,
        )),
    ))
    ingredient = {**sample["ingredients"][0], "food_id": food.id, "quantity": {"min": 90, "max": 105}}
    ingredient.pop("unit")
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({**sample, "ingredients": [ingredient], "servings": 1}))
    day = "2026-12-15"
    range_day = "2026-12-22"
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        response = page.request.put(url + "/api/diet-planner", data={"token": None, "record": {
            "profile": {"age": 40, "height_cm": 175, "weight_kg": 75, "sex": "male", "activity": "active",
                        "custom_references": {"minerals.calcium_mg": {"low": 1000, "high": 3000}}},
            "entries": [{"id": str(uuid4()), "food_id": food.id, "date": day, "grams": 100},
                        {"id": str(uuid4()), "recipe_id": str(recipe.id), "date": range_day, "servings": 1}],
        }})
        assert response.ok, response.text()
        page.goto(url + "/diet-planner")
        page.get_by_label("Choose a date").fill(day)
        page.get_by_role("group", name="Nutrient groups", exact=True).get_by_role("button", name="Minerals", exact=True).click()

        def ticks(row):
            return row.locator(".diet-target-mark").evaluate_all("""marks => marks.map(mark => {
                const track = mark.parentElement.getBoundingClientRect();
                const bounds = mark.getBoundingClientRect();
                return (bounds.left + bounds.width / 2 - track.left) / track.width;
            })""")

        sodium = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Sodium", exact=True))
        zinc = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Zinc", exact=True))
        calcium = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Calcium", exact=True))
        magnesium = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Magnesium", exact=True))
        selenium = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name="Selenium", exact=True))
        expect(sodium.get_by_text("Above upper reference", exact=True)).to_be_visible()
        expect(zinc.get_by_text("Meets reference", exact=True)).to_be_visible()
        assert ticks(sodium) == pytest.approx([1500 / 12905.6, 2300 / 12905.6], abs=.001)
        assert ticks(zinc) == pytest.approx([11 / 50, 40 / 50], abs=.001)
        expect(calcium.get_by_text("Above tolerable upper intake level", exact=True)).to_be_visible()
        expect(calcium.get_by_role("button", name="Maximum reference 3,000 mg", exact=True)).to_be_visible()
        expect(calcium.get_by_role("link", name="Health Canada")).to_have_attribute("href", re.compile("reference-values-elements.html$"))
        calcium.get_by_role("button", name="Tolerable upper intake level 2,500 mg", exact=True).focus()
        expect(calcium.get_by_role("tooltip")).to_have_text("2,500 mg")
        expect(magnesium.get_by_text("UL 350 mg/day · Magnesium from supplements or medicines", exact=False)).to_be_visible()
        expect(magnesium.get_by_text("Meets reference", exact=True)).to_be_visible()
        expect(magnesium.locator("[data-upper-limit]")).to_have_count(0)
        expect(selenium.get_by_text("Meets reference", exact=True)).to_be_visible()
        expect(sodium.locator(".diet-track-segment")).to_have_css("width", sodium.locator(".diet-track").evaluate(
            "el => getComputedStyle(el).width"))
        sodium.get_by_role("button", name="CDRR 2,300 mg", exact=True).hover()
        expect(sodium.get_by_role("tooltip")).to_have_text("2,300 mg")

        page.get_by_role("combobox", name="Period", exact=True).select_option("weekly")
        expect(sodium.get_by_role("button", name="CDRR 16,100 mg", exact=True)).to_be_visible()
        expect(calcium.get_by_role("button", name="UL period equivalent 17,500 mg", exact=True)).to_be_visible()
        expect(calcium.get_by_text("Below reference", exact=True)).to_be_visible()
        assert ticks(sodium) == pytest.approx([1500 / 2875, .8], abs=.001)
        page.get_by_role("combobox", name="Period", exact=True).select_option("daily")
        page.get_by_label("Choose a date").fill(range_day)
        expect(page.locator(f'.diet-calendar-day[data-date="{range_day}"]')).to_have_attribute("aria-pressed", "true")
        expect(calcium.get_by_text("Range crosses the tolerable upper intake level", exact=True)).to_be_visible()
        overview = page.get_by_role("region", name="Nutritional values", exact=True)
        overview.get_by_role("button", name="Minerals", exact=True).click()
        calcium_wheel = overview.get_by_role("button", name=re.compile(r"^Calcium ·"))
        expect(calcium_wheel.get_by_text("225%–263%", exact=True)).to_be_visible()
        expect(calcium_wheel).to_have_attribute("data-state", "crossesLimit")
        browser.close()


def test_web_food_catalog_add_edit_reference_and_delete(local_app):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url)
        page.get_by_role("link", name="Food and Nutrient Database", exact=True).click()
        expect(page.get_by_role("heading", name="Food and Nutrient Database")).to_be_visible()
        page.get_by_role("link", name="Add ingredient", exact=True).click()
        expect(page.get_by_role("heading", name="Add ingredient", exact=True)).to_be_visible()
        page.get_by_label("Ingredient name", exact=True).fill("Browser test bean")
        page.get_by_label("Food form", exact=True).fill("Raw")
        page.get_by_label("Density (g/mL)", exact=True).fill("0.95")
        page.get_by_label("Energy", exact=True).fill("28.95")
        expect(page.get_by_label("Energy", exact=True)).to_have_value("28")
        page.get_by_label("DHA", exact=True).fill("0")
        page.get_by_role("button", name="Add reference", exact=True).click()
        page.get_by_label("Reference name", exact=True).fill("Example composition table")
        page.get_by_label("Reference URL", exact=True).fill("https://example.test/bean")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_role("heading", name="Browser test bean (Raw)", exact=True)).to_be_visible()
        expect(page.get_by_label("Energy", exact=True)).to_have_value("28")
        expect(page.get_by_label("Density (g/mL)", exact=True)).to_have_value("0.95")
        expect(page.get_by_role("link", name="Example composition table")).to_have_attribute("href", "https://example.test/bean")
        expect(page.get_by_label("DHA", exact=True)).to_have_value("0")
        expect(page.get_by_label("Biotin (B7)", exact=True)).to_have_value("")
        expect(page.locator(".nutrition-values input[type=number]")).to_have_count(62)

        page.set_viewport_size({"width": 1440, "height": 900})
        for first, second in (("Food group", "Density (g/mL)"), ("Vitamin C", "Vitamin E (alpha-tocopherol)")):
            a = page.get_by_label(first, exact=True).bounding_box()
            b = page.get_by_label(second, exact=True).bounding_box()
            assert a["y"] == pytest.approx(b["y"], abs=1)
            assert a["height"] == pytest.approx(b["height"], abs=1)

        page.get_by_label("DHA", exact=True).fill("0.058")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_role("status").filter(has_text="Saved")).to_be_visible()
        page.reload()
        expect(page.get_by_label("DHA", exact=True)).to_have_value("0.058")
        page.get_by_role("link", name="Back to ingredients", exact=True).click()
        page.get_by_label("Search ingredients", exact=True).fill("browser test bean")
        page.get_by_role("link", name="Browser test bean (Raw)", exact=True).click()
        page.get_by_role("button", name="Delete ingredient", exact=True).click()
        dialog = page.get_by_role("dialog", name="Delete ingredient")
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(dialog).to_have_count(0)
        page.get_by_role("button", name="Delete ingredient", exact=True).click()
        dialog.get_by_role("button", name="Delete ingredient", exact=True).click()
        expect(page.get_by_label("Search ingredients", exact=True)).to_have_value("browser test bean")
        expect(page.get_by_text("No ingredients match this search.", exact=True)).to_be_visible()
        browser.close()


def test_food_database_deletes_one_form_from_the_list(local_app, workspace):
    catalog = JsonFoodRepository(workspace.root / "data")
    raw = catalog.create(FoodInput(name="Catalog test bean", form="Raw"))
    roasted = catalog.create(FoodInput(name="Catalog test bean", form="Roasted"))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 480, "height": 900})
        page.goto(url + "/nutrition?q=Catalog+test+bean")
        page.get_by_role("checkbox", name="Select Catalog test bean (Raw)", exact=True).check()
        page.get_by_role("checkbox", name="Select Catalog test bean (Roasted)", exact=True).check()
        delete = page.get_by_role("button", name="Delete Catalog test bean (Raw)", exact=True)
        delete.click()
        dialog = page.get_by_role("dialog", name="Delete ingredient", exact=True)
        expect(dialog.get_by_text("Delete Catalog test bean (Raw) and its nutrition data?", exact=True)).to_be_visible()
        cancel = dialog.get_by_role("button", name="Cancel", exact=True)
        expect(cancel).to_be_focused()
        cancel.click()
        expect(delete).to_be_focused()
        assert {entry.id for entry in catalog.list()} == {raw.id, roasted.id}

        delete.click()
        confirm = dialog.get_by_role("button", name="Delete ingredient", exact=True)
        expect(confirm).to_be_enabled()
        catalog.update(raw.id, FoodInput(name=raw.name, form=raw.form, notes="Edited elsewhere"), token=food_token(raw))
        confirm.click()
        expect(dialog.get_by_role("alert")).to_contain_text("This food entry changed on disk.")
        assert catalog.get(raw.id).notes == "Edited elsewhere"
        cancel.click()

        delete.click()
        confirm.click()
        expect(page.get_by_role("link", name="Catalog test bean (Roasted)", exact=True)).to_be_visible()
        expect(delete).to_have_count(0)
        expect(page.get_by_role("button", name="Compare ingredients", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="Remove Catalog test bean (Roasted)", exact=True)).to_be_visible()
        expect(page.get_by_label("Search ingredients", exact=True)).to_have_value("Catalog test bean")
        assert [entry.id for entry in catalog.list()] == [roasted.id]
        browser.close()


def test_food_database_bulk_deletes_selections_and_compares_exactly_two(local_app, workspace):
    catalog = workspace.foods
    raw = catalog.create(FoodInput(name="Bulk bean", form="Raw"))
    roasted = catalog.create(FoodInput(name="Bulk bean", form="Roasted"))
    retained = catalog.create(FoodInput(name="Bulk bean", form="Dried"))
    carrot = catalog.create(FoodInput(name="Bulk carrot"))
    celery = catalog.create(FoodInput(name="Bulk celery"))
    all_ids = {raw.id, roasted.id, retained.id, carrot.id, celery.id}

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url + "/nutrition?q=Bulk+bean")
        toolbar = page.locator(".nutrition-list-toolbar")
        compare = toolbar.get_by_role("button", name="Compare ingredients", exact=True)
        delete = toolbar.get_by_role("button", name="Delete selected", exact=True)
        search = page.get_by_role("searchbox", name="Search ingredients", exact=True)
        expect(delete).to_be_disabled()
        page.get_by_role("checkbox", name="Select Bulk bean (Raw)", exact=True).check()
        expect(delete).to_be_enabled()
        expect(compare).to_be_disabled()
        page.get_by_role("checkbox", name="Select Bulk bean (Roasted)", exact=True).check()
        expect(compare).to_be_enabled()

        search.fill("Bulk carrot")
        carrot_check = page.get_by_role("checkbox", name="Select Bulk carrot", exact=True)
        carrot_check.check()
        expect(compare).to_be_disabled()
        expect(toolbar.get_by_text("3 selected", exact=True)).to_be_visible()
        carrot_check.uncheck()
        expect(compare).to_be_enabled()
        carrot_check.check()
        search.fill("Bulk celery")
        page.get_by_role("checkbox", name="Select Bulk celery", exact=True).check()
        expect(toolbar.get_by_text("4 selected", exact=True)).to_be_visible()
        expect(compare).to_be_disabled()
        search.fill("Bulk bean")

        delete.click()
        dialog = page.get_by_role("dialog", name="Delete ingredients?", exact=True)
        expect(dialog.get_by_role("listitem")).to_have_text(["Bulk bean (Raw)", "Bulk bean (Roasted)", "Bulk carrot", "Bulk celery"])
        cancel = dialog.get_by_role("button", name="Cancel", exact=True)
        expect(cancel).to_be_focused()
        cancel.click()
        expect(delete).to_be_focused()
        assert {entry.id for entry in catalog.list()} == all_ids

        delete.click()
        confirm = dialog.get_by_role("button", name="Delete 4 ingredients", exact=True)
        expect(confirm).to_be_enabled()
        catalog.update(carrot.id, FoodInput(name=carrot.name, notes="Edited elsewhere"), token=food_token(carrot))
        confirm.click()
        expect(dialog.get_by_role("alert")).to_contain_text("This food entry changed on disk.")
        assert {entry.id for entry in catalog.list()} == all_ids
        cancel.click()

        delete.click()
        confirm.click()
        expect(dialog).to_be_hidden()
        names = page.locator(".nutrition-table").get_by_role("link")
        expect(names).to_have_count(1)
        expect(names).to_have_attribute("aria-label", "Bulk bean (Dried)")
        expect(search).to_have_value("Bulk bean")
        expect(compare).to_be_disabled()
        expect(delete).to_be_disabled()
        assert [entry.id for entry in catalog.list()] == [retained.id]
        browser.close()


def test_food_database_filters_sort_pages_and_compares_all_nutrients(local_app, workspace):
    catalog = JsonFoodRepository(workspace.root / "data")
    catalog.create(FoodInput(name="Apple test", form="Cooked", food_group="Produce", nutrients=Nutrients(protein_g=2)))
    raw_apple = catalog.create(FoodInput(
        name="Apple test", form="Raw", food_group="Produce", nutrients=Nutrients(
            energy_kcal=72.9, protein_g=0, total_fat_g=6, total_carbohydrate_g=10, dietary_fiber_g=4,
            water_g=84.2, soluble_fiber_g=.25, caffeine_mg=0,
            fatty_acids=FattyAcids(omega_3_total_g=0.005, omega_6_total_g=0.01, dpa_g=.001, arachidonic_acid_g=.003),
            minerals=Minerals(iron_mg=0, selenium_mcg=.1),
            vitamins=Vitamins(vitamin_c_mg=7.5, vitamin_d2_mcg=.2, vitamin_a_rae_mcg=5),
        ),
    ))
    for index in range(24):
        catalog.create(FoodInput(name=f"Middle test {index:02}", food_group="Other", nutrients=Nutrients(protein_g=index + 1)))
    catalog.create(FoodInput(name="Undefined protein test", food_group="Other"))
    catalog.create(FoodInput(
        name="Zebra test", form="Cooked", nutrients=Nutrients(
            energy_kcal=72.1, protein_g=30, total_fat_g=2, total_carbohydrate_g=1, dietary_fiber_g=0,
            fatty_acids=FattyAcids(omega_3_total_g=0.003, omega_6_total_g=0.03, dha_g=0),
            minerals=Minerals(iron_mg=3), vitamins=Vitamins(vitamin_c_mg=0, vitamin_d3_mcg=1.5),
        ),
    ))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url + "/nutrition")
        table = page.locator(".nutrition-table")
        names = table.get_by_role("link")
        pagers = page.get_by_role("group", name="Result pages", exact=True)
        compare = page.get_by_role("button", name="Compare ingredients", exact=True)
        page.get_by_label("Items per page").select_option("24")
        expect(names).to_have_count(24)
        expect(pagers).to_have_count(2)
        expect(compare).to_be_disabled()
        expect(table.get_by_role("columnheader")).to_have_text([
            "Ingredient name", "Food form", "Food group", "kcal per 100 g", "Protein", "Fat", "Carbohydrates",
            "Fiber", "Omega-3", "Omega-6", "Source match",
        ])

        apple_row = table.get_by_role("row").filter(has=page.get_by_role("link", name="Apple test (Raw)", exact=True))
        expect(apple_row.get_by_role("cell").nth(3)).to_have_text("72")
        tabs = page.get_by_role("group", name="Nutrient groups", exact=True)
        expect(tabs.get_by_role("button")).to_have_text(["Overview", "Energy and composition", "Fatty acids", "Minerals", "Vitamins"])
        expect(tabs.get_by_role("button", name="Overview", exact=True)).to_have_attribute("aria-pressed", "true")
        fields = page.request.get(url + "/api/nutrition/fields").json()["groups"]
        for title, group, examples in (
            ("Energy and composition", "composition", [("energy_kcal", "Energy", "72 kcal"), ("water_g", "Water", "84.2 g"),
                                                       ("soluble_fiber_g", "Soluble fiber", "0.25 g"), ("caffeine_mg", "Caffeine", "0 mg")]),
            ("Fatty acids", "fatty_acids", [("dpa_g", "DPA", "0.001 g"), ("arachidonic_acid_g", "Arachidonic acid", "0.003 g")]),
            ("Minerals", "minerals", [("iron_mg", "Iron", "0 mg"), ("selenium_mcg", "Selenium", "0.1 µg")]),
            ("Vitamins", "vitamins", [("vitamin_a_rae_mcg", "Vitamin A", "5 µg RAE"), ("vitamin_d2_mcg", "Vitamin D2", "0.2 µg"),
                                      ("vitamin_d3_mcg", "Vitamin D3", "—"), ("vitamin_c_mg", "Vitamin C", "7.5 mg")]),
        ):
            tabs.get_by_role("button", name=title, exact=True).click()
            expect(tabs.get_by_role("button", name=title, exact=True)).to_have_attribute("aria-pressed", "true")
            headers = table.get_by_role("columnheader")
            expect(headers).to_have_count(len(fields[group]) + 4)
            expect(headers.first).to_have_text("Ingredient name")
            expect(headers.last).to_have_text("Source match")
            for key, label, value in examples:
                index = 3 + fields[group].index(key)
                expect(headers.nth(index)).to_have_text(label)
                expect(apple_row.get_by_role("cell").nth(index)).to_have_text(value)

        page.reload()
        expect(tabs.get_by_role("button", name="Vitamins", exact=True)).to_have_attribute("aria-pressed", "true")
        vitamin_c = table.get_by_role("columnheader", name="Vitamin C", exact=True)
        vitamin_c.get_by_role("button").click()
        expect(vitamin_c).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_text("Zebra test")
        expect(names.nth(1)).to_have_attribute("aria-label", "Apple test (Raw)")
        vitamin_c.get_by_role("button").click()
        expect(vitamin_c).to_have_attribute("aria-sort", "descending")
        expect(names.first).to_have_attribute("aria-label", "Apple test (Raw)")
        expect(names.nth(1)).to_have_text("Zebra test")
        pagers.last.get_by_role("button", name="Next results", exact=True).click()
        expect(names.last).to_have_text("Undefined protein test")
        tabs.get_by_role("button", name="Overview", exact=True).click()
        expect(names).to_have_count(24)

        search = page.get_by_label("Search ingredients", exact=True)
        for query in ("Produce", "Cooked", "apple (raw)"):
            search.fill(query)
            expect(page.get_by_text("No ingredients match this search.", exact=True)).to_be_visible()
        search.fill("APPLE")
        expect(names).to_have_text(["Apple test", "Apple test"])
        search.clear()
        expect(names).to_have_count(24)

        table.get_by_role("checkbox", name="Select Apple test (Raw)", exact=True).check()
        top_number = pagers.first.get_by_label("Page number", exact=True)
        top_number.fill("2")
        top_number.press("Enter")
        expect(pagers.last.get_by_label("Page number", exact=True)).to_have_value("2")
        expect(names).to_have_count(4)
        tabs.get_by_role("button", name="Minerals", exact=True).click()
        expect(pagers.first.get_by_label("Page number", exact=True)).to_have_value("2")
        expect(page.get_by_role("button", name="Remove Apple test (Raw)", exact=True)).to_be_visible()
        tabs.get_by_role("button", name="Overview", exact=True).click()
        expect(names).to_have_count(4)
        group_filter = page.get_by_role("combobox", name="Food group", exact=True)
        group_filter.select_option(label="Uncategorized")
        expect(names).to_have_text(["Zebra test"])
        expect(page.get_by_role("button", name="Remove Apple test (Raw)", exact=True)).to_be_visible()
        table.get_by_role("checkbox", name="Select Zebra test (Cooked)", exact=True).check()
        compare.click()
        dialog = page.get_by_role("dialog", name="Compare ingredients", exact=True)
        comparisons = dialog.get_by_role("table")
        expect(comparisons.get_by_role("columnheader")).to_have_text(["Nutrient", "Apple test (Raw)", "Zebra test (Cooked)", "Difference"])
        expect(comparisons.locator('th[scope="row"]')).to_have_count(62)
        expect(comparisons.locator('th[scope="rowgroup"]')).to_have_text([
            "Energy and composition", "Fatty acids", "Minerals", "Vitamins",
        ])
        for nutrient, values, direction in (
            ("Protein (g)", ["0", "30", "+30"], "higher"),
            ("Total fat (g)", ["6", "2", "-4"], "lower"),
            ("Total omega-3 (g)", ["0.005", "0.003", "-0.002"], "lower"),
            ("Energy (kcal)", ["72", "72", "0"], None),
            ("DHA (g)", ["—", "0", "—"], None),
        ):
            cells = comparisons.get_by_role("row").filter(has=page.get_by_role("rowheader", name=nutrient, exact=True)).get_by_role("cell")
            expect(cells).to_have_text(values)
            assert cells.last.get_attribute("data-change") == direction
        page.set_viewport_size({"width": 380, "height": 720})
        scroll = dialog.locator(".food-comparison-scroll")
        assert scroll.evaluate("element => { element.scrollTop = element.scrollHeight; return element.scrollTop; }") > 0
        expect(comparisons.get_by_role("columnheader", name="Zebra test (Cooked)")).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(compare).to_be_focused()
        page.set_viewport_size({"width": 1440, "height": 900})

        group_filter.select_option(label="Produce")
        page.get_by_role("combobox", name="Food form", exact=True).select_option(label="Raw")
        search.fill("apple")
        source_filter = page.get_by_role("combobox", name="Source match", exact=True)
        source_filter.select_option(label="Matched")
        expect(page.get_by_text("No ingredients match this search.", exact=True)).to_be_visible()
        source_filter.select_option(label="Manual")
        expect(names).to_have_text(["Apple test"])
        page.get_by_role("button", name="Filters", exact=True).click()
        page.get_by_role("combobox", name="Nutrient", exact=True).select_option(label="Protein (g)")
        page.get_by_label("Minimum", exact=True).fill("1")
        expect(page.get_by_text("No ingredients match this search.", exact=True)).to_be_visible()
        page.get_by_label("Minimum", exact=True).fill("0")
        page.get_by_label("Maximum", exact=True).fill("0")
        expect(names).to_have_text(["Apple test"])
        page.get_by_role("button", name="Clear", exact=True).click()

        page.get_by_role("combobox", name="Nutrient", exact=True).select_option(label="Vitamin C (mg)")
        page.get_by_label("Minimum", exact=True).fill("1")
        expect(names).to_have_text(["Apple test"])
        tabs.get_by_role("button", name="Vitamins", exact=True).click()
        expect(names).to_have_text(["Apple test"])
        expect(table.get_by_role("columnheader", name="Vitamin C", exact=True)).to_be_visible()
        page.get_by_role("button", name="Clear", exact=True).click()
        tabs.get_by_role("button", name="Overview", exact=True).click()

        protein = table.get_by_role("columnheader", name="Protein", exact=True)
        protein.get_by_role("button").click()
        expect(protein).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_attribute("aria-label", "Apple test (Raw)")
        apple = table.get_by_role("row").filter(has=page.get_by_role("link", name="Apple test (Raw)", exact=True))
        expect(apple.get_by_role("cell", name="0 g", exact=True)).to_be_visible()
        protein.get_by_role("button").click()
        expect(protein).to_have_attribute("aria-sort", "descending")
        expect(names.first).to_have_text("Zebra test")
        pagers.last.get_by_role("button", name="Next results", exact=True).click()
        expect(names.last).to_have_text("Undefined protein test")
        page.goto(f"{url}/nutrition/{raw_apple.id}")
        expect(page.get_by_label("Energy", exact=True)).to_have_value("72")
        expect(page.get_by_label("Total omega-3", exact=True)).to_have_value("0.005")
        page.get_by_label("Protein", exact=True).fill("0.125")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_role("status").filter(has_text="Saved")).to_be_visible()
        stored = page.request.get(f"{url}/api/nutrition/{raw_apple.id}").json()["record"]["nutrients"]
        assert stored["energy_kcal"] == 72.9
        assert stored["protein_g"] == .125
        browser.close()


def test_food_recipe_usage_and_sticky_selection_toolbar(local_app, workspace, sample):
    catalog = workspace.foods
    raw = catalog.create(FoodInput(name="Apple test", form="Raw"))
    catalog.create(FoodInput(name="Apple test", form="Cooked"))
    for index in range(28):
        catalog.create(FoodInput(name=f"Middle test {index:02}"))
    catalog.create(FoodInput(name="Zebra unused"))
    sample["ingredients"][0]["food_id"] = raw.id
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 800})
        page.goto(url + "/nutrition?size=50")
        toolbar = page.locator(".nutrition-list-toolbar")
        table = page.locator(".nutrition-table")
        name_header = table.get_by_role("columnheader", name="Ingredient name", exact=True)
        usage = toolbar.get_by_role("button", name="Used in recipes", exact=True)
        compare = toolbar.get_by_role("button", name="Compare ingredients", exact=True)
        expect(usage).to_be_disabled()
        page.get_by_role("checkbox", name="Select Apple test (Raw)", exact=True).check()
        expect(usage).to_be_enabled()
        expect(compare).to_be_disabled()
        usage.click()
        dialog = page.get_by_role("dialog", name="Used in recipes", exact=True)
        expect(dialog.get_by_role("heading", name="Apple test (Raw)", exact=True)).to_be_visible()
        expect(dialog.get_by_role("link")).to_have_text([recipe.name])
        page.keyboard.press("Escape")
        expect(usage).to_be_focused()

        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        assert page.evaluate("window.scrollY") > 300
        expect(toolbar).to_be_in_viewport(ratio=1)
        expect(name_header).to_be_in_viewport(ratio=1)
        bounds = toolbar.bounding_box()
        assert name_header.bounding_box()["y"] == pytest.approx(bounds["y"] + bounds["height"], abs=1)
        expect(toolbar.get_by_label("Items per page")).to_be_in_viewport()
        expect(toolbar.get_by_role("button", name="Remove Apple test (Raw)", exact=True)).to_be_in_viewport()
        tabs = toolbar.get_by_role("group", name="Nutrient groups", exact=True)
        expect(tabs).to_be_in_viewport(ratio=1)
        page.get_by_role("checkbox", name="Select Zebra unused", exact=True).check()
        expect(compare).to_be_enabled()
        expect(usage).to_be_in_viewport()
        usage.click()
        expect(dialog.get_by_role("region", name="Apple test (Raw)").get_by_role("link")).to_have_text([recipe.name])
        expect(dialog.get_by_role("region", name="Zebra unused").get_by_text("No linked recipes.")).to_be_visible()
        expect(dialog.get_by_role("link")).to_have_attribute("href", f"/recipes/{recipe.id}")
        page.keyboard.press("Escape")

        page.set_viewport_size({"width": 380, "height": 720})
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        expect(toolbar).to_be_in_viewport(ratio=1)
        expect(name_header).to_be_in_viewport(ratio=1)
        bounds = toolbar.bounding_box()
        assert name_header.bounding_box()["y"] == pytest.approx(bounds["y"] + bounds["height"], abs=1)
        top_scroll = toolbar.get_by_role("region", name="Scroll nutrient table horizontally", exact=True)
        bottom_scroll = page.locator(".nutrition-table-scroll")
        expect(top_scroll).to_be_in_viewport(ratio=1)
        assert top_scroll.evaluate("element => element.scrollWidth - element.clientWidth") == bottom_scroll.evaluate("element => element.scrollWidth - element.clientWidth")
        top_scroll.evaluate("element => { element.scrollLeft = element.scrollWidth; }")
        page.wait_for_function("""() => {
            const table = document.querySelector('.nutrition-table-scroll');
            return table.scrollLeft === table.scrollWidth - table.clientWidth;
        }""")
        source_header = table.get_by_role("columnheader", name="Source match", exact=True)
        expect(source_header).to_be_in_viewport(ratio=1)
        expect(name_header).to_be_in_viewport(ratio=1)
        assert source_header.bounding_box()["x"] == pytest.approx(table.locator("tbody tr:last-child td:last-child").bounding_box()["x"], abs=1)
        bottom_scroll.evaluate("element => { element.scrollLeft = 0; }")
        page.wait_for_function("() => document.querySelector('.nutrition-table-top-scroll').scrollLeft === 0")
        expect(tabs.get_by_role("button", name="Vitamins", exact=True)).to_be_in_viewport()
        tabs.get_by_role("button", name="Vitamins", exact=True).click()
        expect(table.get_by_role("columnheader", name="Vitamin D2", exact=True)).to_have_count(1)
        assert page.locator(".nutrition-table-scroll").evaluate("element => element.scrollLeft") == 0
        assert top_scroll.evaluate("element => element.scrollWidth - element.clientWidth") == bottom_scroll.evaluate("element => element.scrollWidth - element.clientWidth")
        expect(name_header).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        compare.click()
        expect(page.get_by_role("dialog", name="Compare ingredients", exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        usage.click()
        dialog.get_by_role("link", name=recipe.name, exact=True).click()
        expect(page).to_have_url(f"{url}/recipes/{recipe.id}")
        expect(page.get_by_role("heading", name=recipe.name, exact=True)).to_be_visible()
        browser.close()


def test_web_language_switches_in_place_and_preserves_authored_content(local_app, workspace, saved, photo):
    url, channel = local_app
    record = saved.document()
    record["classification"]["course"] = ["main"]
    record["origins"] = [{"country": "FR", "region": "Île-de-France"}]
    record["translations"] = {"it": {"name": "Titolo della traduzione"}, "es": {"name": "Título de la traducción"}}
    workspace.recipes.update(workspace.recipes.contracts.recipe(record))
    asset_label = workspace.assets.import_symbol(
        photo.read_bytes(), "icon", "Sun & Moon", origin=None, rights=None, attribution=None,
    ).label
    book = workspace.builder.define("Weekend à la maison", [str(saved.id)], 1)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
        page = context.new_page()
        page.goto(f"{url}/recipes/{saved.id}")
        picker = page.get_by_role("button", name="Language", exact=True)
        choices = page.get_by_role("group", name="Language", exact=True)
        expect(picker).to_have_text("en")
        expect(picker.locator("svg")).to_be_visible()
        expect(picker).to_have_attribute("aria-expanded", "false")
        expect(choices).to_have_count(0)
        picker.press("Enter")
        expect(choices.get_by_role("button")).to_have_text(["English", "Italiano", "Español"])
        expect(choices.get_by_role("button", pressed=True)).to_have_text("English")
        picker.press("Escape")
        expect(picker).to_have_attribute("aria-expanded", "false")
        expect(picker).to_be_focused()
        page.get_by_label("Description", exact=True).fill("An unsaved description")
        proof = page.locator("iframe")
        card = proof.content_frame
        expect(card.get_by_text("An unsaved description")).to_be_visible()
        preview_html = proof.get_attribute("srcdoc")

        pick_sidebar_option(page, "Language", "Italiano")
        expect(page.locator("html")).to_have_attribute("lang", "it")
        expect(page.get_by_role("button", name="Lingua", exact=True)).to_have_text("it")
        expect(page.get_by_role("heading", name="Demo café", exact=True)).to_be_visible()
        expect(page.get_by_label("Descrizione", exact=True)).to_have_value("An unsaved description")
        expect(page.get_by_text("Modifiche non salvate", exact=True)).to_be_visible()
        expect(page.get_by_label("Paese", exact=True).locator("option:checked")).to_have_text("Francia")
        expect(page.get_by_label("Regione", exact=True)).to_have_value("Île-de-France")
        expect(page.get_by_label("Portata", exact=True).locator("option:checked")).to_have_text("Secondo")
        theme = page.get_by_role("button", name="Tema", exact=True)
        theme.click()
        expect(page.get_by_role("group", name="Tema", exact=True).get_by_role("button", pressed=True)).to_have_text("Blueberries and Cream")
        theme.press("Escape")
        expect(proof).to_have_attribute("title", "Scheda stampabile della ricetta")
        expect(card.get_by_role("heading", name="Demo café", exact=True)).to_be_visible()
        expect(card.get_by_text("50 g flour", exact=True)).to_be_visible()
        assert proof.get_attribute("srcdoc") == preview_html
        recipe_action(page, "Stampa PDF", "Azioni della ricetta").click()
        expect(page.get_by_role("heading", name="Stampa la scheda", exact=True)).to_be_visible()

        browse = context.new_page()
        browse.goto(f"{url}/cookbooks/{book.id}")
        expect(browse.get_by_role("button", name="Lingua", exact=True)).to_have_text("it")
        expect(browse.get_by_role("heading", name="Weekend à la maison", exact=True)).to_be_visible()
        browse.get_by_role("button", name="Aggiungi ricette", exact=True).click()
        chooser = browse.get_by_role("dialog", name="Scegli le ricette", exact=True)
        expect(chooser.get_by_role("button", name="Aggiungi le ricette selezionate (0)", exact=True)).to_be_disabled()
        chooser.get_by_role("button", name="Chiudi finestra", exact=True).click()

        pick_sidebar_option(browse, "Lingua", "Español")
        expect(browse.get_by_role("heading", name="Orden de impresión", exact=True)).to_be_visible()
        expect(browse.get_by_text("1 ficha", exact=True)).to_be_visible()
        browse.reload()
        expect(browse.get_by_role("button", name="Idioma", exact=True)).to_have_text("es")
        expect(browse.locator("html")).to_have_attribute("lang", "es")

        browse.get_by_role("link", name="Recursos", exact=True).click()
        browse.get_by_role("button", name="Iconos", exact=True).click()
        browse.get_by_role("button", name=asset_label, exact=True).click()
        asset = browse.get_by_role("dialog", name=asset_label, exact=True)
        expect(asset.get_by_role("heading", name="Recetas vinculadas", exact=True)).to_be_visible()
        expect(asset.get_by_alt_text(asset_label, exact=True)).to_be_visible()
        asset.get_by_role("button", name="Cerrar ventana", exact=True).click()
        browse.get_by_role("button", name="Importar icono", exact=True).click()
        expect(browse.get_by_text("Ningún archivo seleccionado", exact=True)).to_be_visible()
        browse.get_by_role("button", name="Cancelar", exact=True).click()

        browse.get_by_role("link", name="Colecciones", exact=True).click()
        browse.get_by_role("link", name="Nueva colección", exact=True).click()
        browse.get_by_label("Nombre de la colección", exact=True).fill("All recipes")
        browse.get_by_role("button", name="Guardar", exact=True).click()
        expect(browse.get_by_role("alert")).to_contain_text("Ese nombre está reservado para el catálogo de recetas.")
        browse.get_by_text("Detalles técnicos", exact=True).click()
        expect(browse.get_by_text("All recipes is the name of the workspace catalog.", exact=True).first).to_be_visible()
        browse.on("dialog", lambda dialog: dialog.accept())
        browse.get_by_role("link", name="Gráficos", exact=True).click()
        expect(browse.get_by_role("heading", name="Recetas por tipo de plato", exact=True)).to_be_visible()
        expect(browse.locator(".chart-plot .modebar-btn[data-title='Descargar el gráfico como PNG']")).to_have_count(1)
        expect(browse.get_by_role("link", name="Demo café", exact=True)).to_be_visible()
        pick_sidebar_option(browse, "Idioma", "English")
        expect(browse.get_by_role("heading", name="Recipes by course", exact=True)).to_be_visible()
        browser.close()


def test_web_language_picker_handles_unavailable_storage_on_mobile(local_app):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 320, "height": 760}, is_mobile=True, has_touch=True)
        page.add_init_script("localStorage.setItem('cookbook.language', 'unknown-language')")
        page.goto(f"{url}/nutrition")
        expect(page.get_by_role("button", name="Language", exact=True)).to_have_text("en")
        page.evaluate("""Object.defineProperty(window, 'localStorage', {
            get() { throw new DOMException('Storage blocked', 'SecurityError'); }
        })""")
        page.get_by_role("button", name="Language", exact=True).click()
        expect(page.get_by_role("group", name="Language", exact=True)).to_be_in_viewport(ratio=1)
        page.get_by_role("button", name="Español", exact=True).click()
        expect(page.get_by_role("button", name="Idioma", exact=True)).to_have_text("es")
        expect(page.get_by_role("heading", name="Base de datos de alimentos y nutrientes", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_web_theme_switches_in_place_and_persists(local_app, saved):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        context = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="light")
        page = context.new_page()
        page.goto(f"{url}/recipes/{saved.id}")
        picker = page.get_by_role("button", name="Theme", exact=True)
        choices = page.get_by_role("group", name="Theme", exact=True)
        expect(picker).to_have_text("")
        expect(picker.locator(".theme-swatch")).to_be_visible()
        expect(choices).to_have_count(0)
        picker.click()
        expect(choices.get_by_role("button")).to_have_text([
            "Blueberries and Cream", "Burnt Honey", "Dark Passionfruit", "Light Passionfruit",
        ])
        expect(choices.get_by_role("button", pressed=True)).to_have_text("Blueberries and Cream")
        picker.press("Escape")
        expect(page.locator("html")).to_have_css("background-color", "rgb(32, 35, 52)")

        name = page.get_by_label("Recipe name", exact=True)
        name.fill("Unsaved theme check")
        proof = page.locator('iframe[title="Printable recipe card"]')
        card = proof.content_frame
        expect(card.get_by_role("heading", name="Unsaved theme check", exact=True)).to_be_visible()
        original_html = proof.get_attribute("srcdoc")
        original_paper = card.locator(".sheet").first.evaluate("element => getComputedStyle(element).backgroundColor")
        for theme, background, action, scheme in (
            ("Burnt Honey", "rgb(35, 29, 32)", "rgb(241, 165, 78)", "dark"),
            ("Dark Passionfruit", "rgb(33, 38, 43)", "rgb(241, 154, 52)", "dark"),
            ("Light Passionfruit", "rgb(244, 234, 206)", "rgb(241, 154, 52)", "light"),
        ):
            pick_sidebar_option(page, "Theme", theme)
            expect(page.locator("html")).to_have_css("background-color", background)
            expect(page.locator("html")).to_have_css("color-scheme", scheme)
            expect(page.get_by_role("button", name="Save", exact=True)).to_have_css("background-color", action)
            expect(name).to_have_value("Unsaved theme check")
            expect(card.locator(".sheet").first).to_have_css("background-color", original_paper)
            assert proof.get_attribute("srcdoc") == original_html

        charts = context.new_page()
        charts.goto(f"{url}/visualizations")
        chart_picker = charts.get_by_role("button", name="Theme", exact=True)
        expect(charts.locator("html")).to_have_attribute("data-theme", "light-passionfruit")
        expect(charts.locator('meta[name="theme-color"]')).to_have_attribute("content", "#f4eace")
        bar = charts.locator(".chart-plot .barlayer .point path").first
        expect(bar).to_have_css("fill", "rgb(158, 80, 21)")

        charts.evaluate("localStorage.setItem('cookbook.theme', 'passionfruit-tart')")
        charts.reload()
        expect(charts.locator("html")).to_have_attribute("data-theme", "passionfruit-tart")
        chart_picker.click()
        chart_choices = charts.get_by_role("group", name="Theme", exact=True)
        expect(chart_choices.get_by_role("button", pressed=True)).to_have_text("Dark Passionfruit")
        expect(bar).to_have_css("fill", "rgb(241, 154, 52)")
        chart_choices.get_by_role("button", name="Blueberries and Cream", exact=True).click()
        expect(bar).to_have_css("fill", "rgb(169, 201, 232)")
        charts.reload()
        expect(charts.locator("html")).to_have_attribute("data-theme", "blueberries-and-cream")

        charts.evaluate("localStorage.setItem('cookbook.theme', 'obsolete-theme')")
        charts.reload()
        expect(charts.locator("html")).to_have_attribute("data-theme", "blueberries-and-cream")
        expect(charts.locator("html")).to_have_css("background-color", "rgb(32, 35, 52)")

        mobile = browser.new_page(viewport={"width": 320, "height": 760}, is_mobile=True, has_touch=True)
        mobile.add_init_script("""
            Object.defineProperty(window, 'localStorage', {
                get() { throw new DOMException('Storage blocked', 'SecurityError'); }
            });
        """)
        mobile.goto(f"{url}/recipes")
        expect(mobile.locator("html")).to_have_attribute("data-theme", "blueberries-and-cream")
        pick_sidebar_option(mobile, "Theme", "Light Passionfruit")
        expect(mobile.locator("html")).to_have_css("background-color", "rgb(244, 234, 206)")
        expect(mobile.locator("html")).to_have_attribute("data-theme", "light-passionfruit")
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_web_sidebar_creates_and_switches_user_spaces(local_app, saved):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 960, "height": 650})
        page.goto(f"{url}/nutrition")
        controls = page.locator(".sidebar nav + .sidebar-controls")
        trigger = controls.get_by_role("button", name="User space", exact=True)
        expect(trigger).to_have_text("")
        expect(trigger.locator("svg")).to_be_visible()
        expect(controls).to_be_in_viewport(ratio=1)
        bounds = controls.bounding_box()
        assert bounds["y"] + bounds["height"] >= 630

        page.locator("#workspace").evaluate("element => element.style.minHeight = '175vh'")
        page.evaluate("window.scrollTo(0, 300)")
        expect(controls).to_be_in_viewport(ratio=1)
        assert controls.bounding_box()["y"] == pytest.approx(bounds["y"], abs=1)
        trigger.click()
        panel = page.get_by_role("group", name="User space", exact=True)
        expect(panel).to_be_in_viewport(ratio=1)
        assert panel.bounding_box()["y"] < trigger.bounding_box()["y"]
        user = panel.get_by_label("User", exact=True)
        change = panel.get_by_role("button", name="Change user", exact=True)
        expect(user.locator("option")).to_have_text(["Default (current)"])
        expect(change).to_be_disabled()
        create = panel.get_by_role("button", name="Create user", exact=True)
        expect(create).to_be_disabled()
        panel.get_by_label("Name", exact=True).fill("Sòfia")
        create.click()
        expect(page).to_have_url(re.compile(re.escape(url) + r"/spaces/[a-f0-9]{32}/recipes$"))
        space = page.url.removesuffix("/recipes")
        expect(page.get_by_role("link", name=saved.name, exact=True)).to_have_count(0)
        record = {**saved.document(), "id": str(uuid4()), "name": "Private test recipe", "images": []}
        assert page.request.post(f"{space}/api/recipes", data=record).status == 201
        page.reload()
        page.get_by_role("link", name=record["name"], exact=True).click()
        expect(page).to_have_url(f"{space}/recipes/{record['id']}")
        json_link = page.get_by_role("link", name="Recipe JSON", exact=True)
        expect(json_link).to_have_attribute("href", re.compile(r"^/spaces/[a-f0-9]{32}/api/recipes/.+/json$"))
        assert page.request.get(url + json_link.get_attribute("href")).json()["name"] == record["name"]

        trigger.click()
        expect(user.locator("option:checked")).to_have_text("Sòfia (current)")
        user.select_option("default")
        change.click()
        expect(page).to_have_url(f"{url}/recipes")
        expect(page.get_by_role("link", name=saved.name, exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=record["name"], exact=True)).to_have_count(0)
        trigger.click()
        expect(user.locator("option")).to_have_text(["Default (current)", "Sòfia"])
        controls.get_by_role("button", name="Theme", exact=True).click()
        expect(panel).to_have_count(0)
        page.get_by_role("heading", name="Recipes", exact=True).click()
        expect(page.get_by_role("group", name="Theme", exact=True)).to_have_count(0)
        browser.close()


def test_live_card_design_and_course_color_editor(local_app, workspace, saved):
    url, channel = local_app
    record = saved.document()
    record["classification"]["course"] = ["main"]
    workspace.recipes.update(workspace.recipes.contracts.recipe(record))
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1280, "height": 900})
        page.goto(f"/recipes/{saved.id}")
        card = page.frame_locator('iframe[title="Printable recipe card"]')
        expect(card.locator(".card:not(.double):not(.image-right)")).to_be_visible()
        page.get_by_role("button", name="Right", exact=True).click()
        page.get_by_role("button", name="Double", exact=True).click()
        expect(card.locator(".card.double.image-right")).to_be_visible()
        expect(page.get_by_text("210 × 198 mm", exact=True)).to_be_visible()
        page.get_by_role("button", name="Single", exact=True).click()
        expect(card.locator(".card.image-right:not(.double)")).to_be_visible()
        page.get_by_role("button", name="Double", exact=True).click()

        accent = page.get_by_label("Card accent", exact=True)
        accent.select_option("custom")
        hex_input = page.get_by_label("Hex color", exact=True)
        expect(hex_input).to_have_value(COURSE_COLORS["main"])
        hex_input.fill("mistake")
        expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
        hex_input.fill("#23548A")
        expect(page.locator(".card-color-point")).to_have_css("background-color", "rgb(35, 84, 138)")
        expect(card.locator(".card")).to_have_attribute("style", "--accent: #23548A")
        page.locator(".card-color-wheel").click(position={"x": 109, "y": 79})
        expect(hex_input).not_to_have_value("#23548A")
        expect(hex_input).to_have_value(re.compile("^#[0-9A-F]{6}$"))
        custom = hex_input.input_value()
        expect(card.locator(".card")).to_have_attribute("style", f"--accent: {custom}")
        page.get_by_label("Recipe name", exact=True).fill("Browser pancakes")

        page.get_by_role("button", name="Edit course colors").click()
        expect(page.get_by_role("heading", name="Course colors", exact=True)).to_be_visible()
        page.get_by_role("button", name="Main", exact=True).click()
        expect(hex_input).to_have_value(COURSE_COLORS["main"])
        page.locator(".card-color-wheel").click(position={"x": 36, "y": 99})
        expect(hex_input).not_to_have_value(COURSE_COLORS["main"])
        hex_input.fill("#427651")
        expect(page.locator(".card-color-point")).to_have_css("background-color", "rgb(66, 118, 81)")
        page.get_by_role("button", name="Save course colors").click()
        expect(page.get_by_text("Course colors saved", exact=True)).to_be_visible()
        page.get_by_role("button", name="Back to recipe").click()

        expect(page.get_by_label("Recipe name", exact=True)).to_have_value("Browser pancakes")
        expect(card.locator(".card.double.image-right")).to_have_attribute("style", f"--accent: {custom}")
        accent.select_option("course")
        expect(card.locator(".card.double.image-right")).to_have_attribute("style", "--accent: #427651")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        page.reload()
        expect(card.locator(".card.double.image-right")).to_have_attribute("style", "--accent: #427651")
        assert_pdf(page, 1, 210, 198, workspace.root / "output")
        page.set_viewport_size({"width": 320, "height": 760})
        accent.select_option("custom")
        expect(hex_input).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_ingredient_variety_toggle_and_shared_card_headings(local_app, workspace, saved):
    milk = workspace.foods.create(FoodInput(name="Milk", form="Whole"))
    record = saved.document()
    record["ingredients"][0].update(name=milk.name, food_id=milk.id, original_text="150 g milk, warmed", group="Batter")
    record["instructions"][0]["group"] = "Mixing"
    workspace.recipes.update(workspace.recipes.contracts.recipe(record))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{url}/recipes/{saved.id}")
        checkbox = page.get_by_role("checkbox", name="Show ingredient varieties", exact=True)
        frame = page.frame_locator('iframe[title="Printable recipe card"]')
        form = frame.locator(".ingredient-form")
        ingredients = frame.locator(".ingredient-column")
        method = frame.locator(".method-column")
        expect(checkbox).to_be_checked()

        page.get_by_role("button", name="Single", exact=True).click()
        expect(frame.locator(".card:not(.double)")).to_be_visible()
        expect(ingredients.get_by_role("heading", name="Batter", exact=True)).to_be_visible()
        expect(method.get_by_role("heading", name="Mixing", exact=True)).to_be_visible()
        expect(form).to_have_text("(Whole)")
        heading_style = "element => getComputedStyle(element).font"
        single_heading = ingredients.get_by_role("heading", name="Batter").evaluate(heading_style)
        assert form.evaluate("element => parseFloat(getComputedStyle(element).fontSize)") < ingredients.locator("li").first.evaluate(
            "element => parseFloat(getComputedStyle(element).fontSize)"
        )

        page.get_by_role("button", name="Double", exact=True).click()
        expect(frame.locator(".card.double")).to_be_visible()
        expect(method.get_by_role("heading", name="Mixing", exact=True)).to_be_visible()
        assert ingredients.get_by_role("heading", name="Batter").evaluate(heading_style) == single_heading
        checkbox.uncheck()
        expect(form).to_have_count(0)
        expect(ingredients.get_by_text("150 g milk, warmed", exact=True)).to_be_visible()
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        page.reload()
        expect(checkbox).not_to_be_checked()
        expect(frame.locator(".card.double")).to_be_visible()
        expect(form).to_have_count(0)
        checkbox.check()
        expect(form).to_have_text("(Whole)")
        assert workspace.recipes.get(saved.id).ingredients[0].original_text == "150 g milk, warmed"
        browser.close()


def test_recipe_title_accent_previews_and_saves_the_selected_occurrence(local_app, workspace):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1280, "height": 900})
        page.goto("/recipes/new")
        title = page.get_by_role("textbox", name="Recipe name", exact=True)
        controls = page.get_by_role("group", name="Title accent", exact=True)
        select = controls.get_by_role("button", name="Accent selection", exact=True)
        automatic = controls.get_by_role("button", name="Automatic", exact=True)
        preview_title = page.frame_locator('iframe[title="Printable recipe card"]').locator(".title")
        accented = preview_title.locator(".accent")

        title.fill("Oil 🥦 Oil")
        expect(select).to_be_disabled()
        expect(accented).to_have_text("🥦 Oil")
        controls.get_by_role("button", name="No accent", exact=True).click()
        expect(accented).to_have_count(0)
        expect(preview_title).to_have_text("Oil 🥦 Oil")

        title.press("End")
        for _ in range(3):
            title.press("Shift+ArrowLeft")
        title.press("Tab")
        expect(select).to_be_focused()
        select.press("Enter")
        expect(accented).to_have_text("Oil")
        assert accented.evaluate("span => span.previousSibling.textContent") == "Oil 🥦 "

        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_url(re.compile(r"/recipes/[a-f0-9-]{36}$"))
        recipe_id = UUID(page.url.rsplit("/", 1)[-1])
        page.reload()
        expect(accented).to_have_text("Oil")
        assert accented.evaluate("span => span.previousSibling.textContent") == "Oil 🥦 "
        design = workspace.settings.read().recipes[recipe_id]
        assert design.model_dump()["title_accent"] == {"start": len("Oil 🥦 "), "text": "Oil"}

        title.fill("Oil and Herbs")
        expect(automatic).to_have_attribute("aria-pressed", "true")
        expect(accented).to_have_text("and Herbs")
        title.press("End")
        for _ in range(5):
            title.press("Shift+ArrowLeft")
        select.click()
        expect(accented).to_have_text("Herbs")
        title.fill("Oil 🥦 Oil")
        expect(automatic).to_have_attribute("aria-pressed", "true")
        expect(accented).to_have_text("🥦 Oil")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        assert recipe_id not in workspace.settings.read().recipes
        browser.close()


def test_recipe_rows_keep_their_controls_and_expand_independently(local_app, workspace, saved):
    url, channel = local_app
    ingredients = ["50 g flour", "90 ml water", "1 g salt"]
    steps = ["Mix the ingredients.", "Rest the dough.", "Bake until golden."]
    record = saved.document()
    record["ingredients"] = [{**record["ingredients"][0], "original_text": line} for line in ingredients]
    record["instructions"] = [{"text": line, "group": None} for line in steps]
    workspace.recipes.update(workspace.recipes.contracts.recipe(record))

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 720}, is_mobile=True, has_touch=True)
        page.goto(f"{url}/recipes/{saved.id}")
        summaries = page.locator(".recipe-row-text")
        for tab, item, field, lines, new_line in (
            ("Ingredients", "ingredient", "Print", ingredients, "2 g sugar"),
            ("Method", "step", "Instruction", steps, "Cool before serving."),
        ):
            page.get_by_role("button", name=tab, exact=True).click()
            first, second, third = [page.get_by_role("button", name=line, exact=True) for line in lines]
            fields = page.get_by_label(field, exact=True)
            expect(second).to_have_attribute("aria-expanded", "false")
            move_up = page.get_by_role("button", name=f"Move {item} 2 up", exact=True)
            expect(move_up).to_be_visible()
            expect(page.get_by_role("button", name=f"Move {item} 2 down", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name=f"Remove {item} 2", exact=True)).to_be_visible()
            move_up.click()
            expect(summaries).to_have_text([lines[1], lines[0], lines[2]])
            expect(second).to_have_attribute("aria-expanded", "false")

            first.click()
            third.click()
            expect(fields).to_have_count(2)
            move_up.click()
            expect(summaries).to_have_text(lines)
            expect(first).to_have_attribute("aria-expanded", "true")
            expect(second).to_have_attribute("aria-expanded", "false")
            expect(third).to_have_attribute("aria-expanded", "true")
            page.get_by_role("button", name=f"Remove {item} 2", exact=True).click()
            expect(summaries).to_have_text([lines[0], lines[2]])

            first.click()
            expect(fields).to_have_value(lines[2])
            page.get_by_role("button", name=f"Add {item}", exact=True).click()
            expect(fields).to_have_count(2)
            expect(fields.last).to_be_focused()
            fields.last.fill(new_line)
            page.get_by_role("button", name=f"Remove {item} 2", exact=True).click()
            expect(summaries).to_have_text([lines[0], new_line])
            expect(fields).to_have_value(new_line)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        updated = workspace.recipes.get(saved.id).document()
        assert [row["original_text"] for row in updated["ingredients"]] == [ingredients[0], "2 g sugar"]
        assert [row["text"] for row in updated["instructions"]] == [steps[0], "Cool before serving."]
        expect(page.get_by_label("Instruction", exact=True)).to_have_value("Cool before serving.")

        updated["instructions"].append({"text": "Garnish the plate.", "group": None})
        workspace.recipes.update(workspace.recipes.contracts.recipe(updated))
        page.get_by_label("Instruction", exact=True).fill("An unsaved instruction.")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("This recipe changed on disk. Reload it before saving.", exact=False)).to_be_visible()
        page.on("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Reload saved recipe", exact=True).click()
        expect(summaries).to_have_text([steps[0], "Cool before serving.", "Garnish the plate."])
        expect(page.get_by_label("Instruction", exact=True)).to_have_count(0)
        browser.close()


def test_method_timer_presets_and_insert_step_at_position(local_app, workspace, sample):
    sample["instructions"] = [
        {"text": "First step.", "group": None, "timers": [{"name": "First timer", "duration_seconds": 120}]},
        {"text": "Second step.", "group": None},
        {"text": "Third step.", "group": None},
    ]
    recipe = workspace.recipes.create(workspace.recipes.contracts.recipe(sample))
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 850})
        page.goto(f"{url}/recipes/{recipe.id}")
        page.get_by_role("button", name="Method", exact=True).click()
        summaries = page.locator(".recipe-row-text")
        rows = page.locator(".recipe-edit-row")
        expect(rows.first.locator(".recipe-row-timer-summary")).to_have_text("02:00")
        insert = page.get_by_role("button", name="Insert step at position 2", exact=True)
        expect(insert).to_have_css("opacity", "0")
        insert.hover()
        expect(insert).to_have_css("opacity", "1")
        insert.click()
        expect(summaries).to_have_text(["First step.", "Step 2", "Second step.", "Third step."])
        inserted = rows.nth(1)
        instruction = inserted.get_by_label("Instruction", exact=True)
        expect(instruction).to_be_focused()
        instruction.fill("Inserted step.")
        timer_section = inserted.get_by_role("region", name="Timers", exact=True)
        group = inserted.get_by_label("Group", exact=True)
        assert timer_section.bounding_box()["y"] < group.bounding_box()["y"]
        group.fill("Cooking")

        def add_timer(name, minutes, seconds):
            timer_section.get_by_role("button", name="Add timer", exact=True).click()
            form = timer_section.locator("form")
            expect(form.get_by_role("button", name="Add timer", exact=True)).to_be_disabled()
            form.get_by_label("Timer name", exact=True).fill(name)
            form.get_by_label("Minutes", exact=True).fill(str(minutes))
            form.get_by_label("Seconds", exact=True).fill(str(seconds))
            form.get_by_role("button", name="Add timer", exact=True).click()
            expect(form).to_have_count(0)

        add_timer("Sauce", 1, 30)
        add_timer("", 0, 45)
        add_timer("Discard", 0, 10)
        timer_section.get_by_role("button", name="Remove Discard", exact=True).click()
        timer_section.get_by_role("button", name="Edit Sauce", exact=True).click()
        form = timer_section.locator("form")
        form.get_by_label("Seconds", exact=True).fill("45")
        form.get_by_role("button", name="Apply timer", exact=True).click()
        expect(timer_section.locator(".recipe-step-timer-row strong")).to_have_text(["01:45", "00:45"])
        inserted.get_by_role("button", name="Inserted step.", exact=True).click()
        expect(inserted.locator(".recipe-row-timer-summary")).to_have_text("2 timers")
        page.get_by_role("button", name="Move step 2 down", exact=True).click()
        expect(summaries).to_have_text(["First step.", "Second step.", "Inserted step.", "Third step."])
        expect(rows.nth(2).locator(".recipe-row-timer-summary")).to_have_text("2 timers")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        saved = workspace.recipes.get(recipe.id).document()["instructions"]
        assert saved == [
            sample["instructions"][0], sample["instructions"][1],
            {"text": "Inserted step.", "group": "Cooking", "timers": [
                {"name": "Sauce", "duration_seconds": 105}, {"duration_seconds": 45},
            ]},
            sample["instructions"][2],
        ]
        page.reload()
        page.get_by_role("button", name="Method", exact=True).click()
        expect(rows.nth(2).locator(".recipe-row-timer-summary")).to_have_text("2 timers")

        mobile = browser.new_page(viewport={"width": 360, "height": 720}, is_mobile=True, has_touch=True)
        mobile.goto(f"{url}/recipes/{recipe.id}")
        mobile.get_by_role("button", name="Method", exact=True).tap()
        mobile_insert = mobile.get_by_role("button", name="Insert step at position 3", exact=True)
        expect(mobile_insert).to_have_css("opacity", "1")
        assert mobile_insert.bounding_box()["height"] >= 44
        mobile_insert.tap()
        mobile_rows = mobile.locator(".recipe-edit-row")
        new_row = mobile_rows.nth(2)
        new_instruction = new_row.get_by_label("Instruction", exact=True)
        expect(new_instruction).to_be_focused()
        new_instruction.fill("Mobile step.")
        mobile_timers = new_row.get_by_role("region", name="Timers", exact=True)
        mobile_timers.get_by_role("button", name="Add timer", exact=True).tap()
        mobile_form = mobile_timers.locator("form")
        mobile_form.get_by_label("Seconds", exact=True).fill("30")
        mobile_form.get_by_role("button", name="Add timer", exact=True).tap()
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        mobile.get_by_role("button", name="Save", exact=True).tap()
        expect(mobile.get_by_text("Saved", exact=True)).to_be_visible()
        assert workspace.recipes.get(recipe.id).document()["instructions"] == [
            *saved[:2], {"text": "Mobile step.", "group": None, "timers": [{"duration_seconds": 30}]}, *saved[2:],
        ]
        browser.close()


def test_drag_crop_and_stretch_live_then_print_the_saved_framing(local_app, workspace, saved, photo):
    url, channel = local_app
    asset_id = saved.images[0].asset_id
    book = workspace.builder.define("Photo framing proof", [str(saved.id)], 2)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1440, "height": 960})
        page.goto(f"/recipes/{saved.id}")
        iframe = page.locator('iframe[title="Printable recipe card"]')
        card = iframe.content_frame
        picture = card.locator(".photo img")
        adjust = page.get_by_role("button", name="Adjust photo", exact=True)
        page.get_by_role("button", name="Artwork", exact=True).click()
        page.get_by_role("button", name="Change photo", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        photo_import = page.get_by_role("dialog", name="Import photo")
        photo_import.get_by_label("Photo file (JPEG, PNG, AVIF or WebP)").set_input_files(photo)
        expect(photo_import.get_by_role("group", name="Move card photo")).to_be_visible()
        photo_import.locator(".photo-handle-e").press("ArrowRight")
        photo_import.get_by_role("button", name="Import photo", exact=True).click()
        expect(photo_import).to_be_hidden()
        page.reload()
        expect(adjust).to_be_enabled()
        portrait = workspace.assets.resolve(asset_id, "portrait-v1")
        assert portrait.metadata.width * 33 == portrait.metadata.height * 20
        initial = picture.get_attribute("src")
        html = iframe.get_attribute("srcdoc")
        adjust.click()
        expect(card.locator(".photo.photo-editing")).to_be_visible()
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(picture).to_have_attribute("src", initial)
        expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()

        adjust.click()
        editing = card.locator(".photo.photo-editing")
        expect(editing).to_be_visible()
        start = editing.get_attribute("style")
        for handle, distance in ((".photo-handle-se", (18, 19)), (".photo-handle-e", (8, 0))):
            grip = page.locator(handle)
            grip.scroll_into_view_if_needed()
            bounds = grip.bounding_box()
            x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + distance[0], y + distance[1], steps=5)
            expect(editing).not_to_have_attribute("style", start)
            page.mouse.up()
            start = editing.get_attribute("style")

        bounds = page.get_by_role("group", name="Move card photo").bounding_box()
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 9, y + 6, steps=4)
        expect(editing).not_to_have_attribute("style", start)
        page.mouse.up()
        assert iframe.get_attribute("srcdoc") == html
        assert not workspace.settings.path.exists()

        page.get_by_role("button", name="Done", exact=True).click()
        live = page.locator(".paper-window").screenshot()
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        expect(picture).to_have_attribute("src", re.compile(r"^data:"))
        expect(picture).not_to_have_attribute("src", initial)
        persisted = picture.get_attribute("src")
        assert persisted != initial
        assert workspace.assets.resolve(asset_id, "portrait-v1").metadata.path == portrait.metadata.path
        assert not workspace.settings.path.exists()
        page.reload()
        expect(picture).to_have_attribute("src", persisted)

        page.goto(f"/cookbooks/{book.id}")
        sheet = page.frame_locator('iframe[title="Cookbook sheet"]')
        expect(sheet.locator(".photo img")).to_have_count(2)
        page.get_by_role("button", name="Print PDF", exact=True).click()
        page.get_by_role("button", name="Generate PDF", exact=True).click()
        expect(page.get_by_text("PDF ready", exact=True)).to_be_visible(timeout=25000)
        download = page.get_by_role("link", name="Download", exact=True).get_attribute("href")
        pdf_path = next((workspace.root / "output").glob("*.pdf"))
        assert page.request.get(download).body() == pdf_path.read_bytes()
        browser.close()

    with Image.open(BytesIO(live)) as card_preview:
        preview = card_preview.crop((0, 0, round(card_preview.width * 60 / 210), card_preview.height)).convert("RGB")
    preview.save(workspace.root / "framing-preview.png")
    with pdfium.PdfDocument(pdf_path) as document:
        assert len(document) == 1
        scale = 2
        bitmap = document[0].render(scale=scale)
        printed = bitmap.to_pil().convert("RGB")
        bitmap.close()
    printed.save(workspace.root / "framing-cookbook.png")
    pixels_per_mm = scale * 72 / 25.4
    samples = [(x, y) for x in (0.18, 0.43, 0.81) for y in (0.24, 0.61)]
    colors = {preview.getpixel((round(preview.width * x), round(preview.height * y))) for x, y in samples}
    assert len(colors) >= 2
    transition = next(x for x in range(preview.width) if preview.getpixel((x, preview.height // 2))[0] > 170)
    for left, top in ((0, 0), (150, 99)):
        for x, y in samples:
            screen = preview.getpixel((round(preview.width * x), round(preview.height * y)))
            paper = printed.getpixel((round((left + 60 * x) * pixels_per_mm), round((top + 99 * y) * pixels_per_mm)))
            assert paper == pytest.approx(screen, abs=10)
        start = round(left * pixels_per_mm)
        paper_y = round((top + 99 / 2) * pixels_per_mm)
        width = round(60 * pixels_per_mm)
        red_start = next(x for x in range(width // 3, width) if printed.getpixel((start + x, paper_y))[0] > 170)
        assert red_start / width == pytest.approx(transition / preview.width, abs=0.02)


def test_local_browser_recipe_assets_book_library_and_charts(local_app, workspace, photo):
    url, channel = local_app
    icon_dir = workspace.assets.root / "img/optimized/icons"
    icon_dir.mkdir(parents=True)
    Image.new("RGB", (20, 20), "#546c34").save(icon_dir / "vegetarian.png")
    Image.new("RGB", (20, 20), "#34914f").save(icon_dir / "vegan.png")
    flag_dir = workspace.assets.root / "img/optimized/flags"
    flag_dir.mkdir()
    Image.new("RGB", (20, 12), "#658f9e").save(flag_dir / "IT_Friuli-VeneziaGiulia.png")
    Image.new("RGB", (20, 12), "#945132").save(flag_dir / "US_NewYork.png")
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
        destination = page.get_by_label("Save in library", exact=True)
        expect(destination).to_have_value("")
        destination.select_option("new")
        new_library = page.get_by_role("dialog", name="New library")
        new_library.get_by_label("Library name", exact=True).fill("Brunch")
        new_library.get_by_role("button", name="Create library", exact=True).click()
        expect(new_library).to_be_hidden()
        expect(destination.locator("option:checked")).to_have_text("Brunch")
        page.get_by_label("Recipe name", exact=True).fill("Browser pancakes")
        page.get_by_label("Total time (min)", exact=True).fill("15")
        category = page.get_by_label("Category", exact=True)
        expect(category.locator("option")).to_have_text(["Unspecified", "Other category…"])
        category.select_option(label="Other category…")
        page.get_by_label("Custom category", exact=True).fill("test")
        course = page.get_by_role("combobox", name="Course", exact=True)
        expect(course.locator("option")).to_have_count(len(COURSE_COLORS) + 1)
        assert course.locator("option").evaluate_all("options => options.map(option => option.value)") == [
            "", *sorted(COURSE_COLORS),
        ]
        course.select_option("main")
        expect(page.get_by_role("button", name="Add origin", exact=True)).to_have_count(0)
        country = page.get_by_label("Country", exact=True)
        country.select_option("US")
        expect(page.locator('datalist option[value="New York"]')).to_have_count(1)
        expect(page.locator('datalist option[value="Friuli Venezia Giulia"]')).to_have_count(0)
        country.select_option("IT")
        expect(page.locator('datalist option[value="Friuli Venezia Giulia"]')).to_have_count(1)
        expect(page.locator('datalist option[value="New York"]')).to_have_count(0)
        page.get_by_label("Region", exact=True).fill("Lazio")
        page.get_by_label("Vegetarian", exact=True).select_option("true")
        page.get_by_label("Vegan", exact=True).select_option("true")
        card = page.frame_locator('iframe[title="Printable recipe card"]')
        expect(card.get_by_role("heading", name="Browser pancakes", exact=True)).to_be_visible()
        page.get_by_role("button", name="Ingredients", exact=True).click()
        page.get_by_role("button", name="Add ingredient", exact=True).click()
        expect(page.get_by_label("Print", exact=True)).to_be_focused()
        page.get_by_label("Print", exact=True).fill("50 g flour")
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
        page.get_by_role("button", name="Add photo", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        avif = workspace.root / "recipe-photo.avif"
        Image.new("RGB", (120, 80), "brown").save(avif)
        picker = page.get_by_label("Photo file (JPEG, PNG, AVIF or WebP)")
        expect(picker).to_have_attribute("accept", re.compile(r"\.avif,\.webp"))
        picker.set_input_files(avif)
        expect(page.get_by_alt_text("Selected image")).to_be_visible()
        page.get_by_role("button", name="Import photo", exact=True).click()
        expect(card.locator(".photo img")).to_be_visible()
        expect(page.get_by_role("button", name="Add photo", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Change photo", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        photo_import = page.get_by_role("dialog", name="Import photo")
        photo_import.get_by_label("Photo file (JPEG, PNG, AVIF or WebP)").set_input_files(photo)
        expect(photo_import.get_by_alt_text("Selected image")).to_be_visible()
        photo_import.get_by_role("button", name="Import photo", exact=True).click()
        expect(photo_import).to_be_hidden()
        expect(page.get_by_label("Alternative text")).to_have_count(1)
        page.get_by_label("Alternative text").fill("Replacement artwork")
        expect(card.get_by_alt_text("Replacement artwork", exact=True)).to_be_visible()
        for badge in ("Vegetarian", "Vegan"):
            expect(page.get_by_role("link", name=badge, exact=True)).to_be_visible()
            expect(card.get_by_alt_text(badge, exact=True)).to_be_visible()

        page.get_by_role("button", name="Add icon", exact=True).click()
        page.get_by_role("button", name="Import icon", exact=True).click()
        page.get_by_label("JPEG or PNG file").set_input_files(photo)
        page.get_by_label("Name", exact=True).fill("Kitchen")
        page.get_by_role("button", name="Import icon", exact=True).click()
        expect(card.get_by_alt_text("Kitchen", exact=True)).to_be_visible()
        page.get_by_role("button", name="Add icon", exact=True).click()
        picker = page.get_by_role("dialog", name="Choose icon")
        expect(picker.get_by_role("button", name="Kitchen", exact=False)).to_be_visible()
        Image.new("RGB", (20, 20), "#275432").save(icon_dir / "gluten-free.png")
        Image.new("RGB", (20, 20), "#523427").save(icon_dir / "dairy-free.png")
        picker.get_by_role("button", name="Refresh assets").click()
        expect(picker.get_by_role("button", name="Gluten free", exact=False)).to_be_visible()
        picker.get_by_role("button", name="Dairy free", exact=False).click()
        expect(card.get_by_alt_text("Dairy free", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name="Dairy-free", exact=True)).to_be_visible()
        page.get_by_role("button", name="Remove Dairy-free", exact=True).click()
        expect(card.get_by_alt_text("Dairy free", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Details", exact=True).click()
        expect(page.get_by_label("Dairy-free", exact=True)).to_have_value("")
        page.get_by_label("Dairy-free", exact=True).select_option("true")
        page.get_by_role("button", name="Artwork", exact=True).click()
        expect(page.get_by_role("link", name="Dairy-free", exact=True)).to_be_visible()
        page.get_by_role("button", name="Move Dairy-free up", exact=True).click()
        page.get_by_role("button", name="Move Dairy-free up", exact=True).click()
        page.get_by_role("button", name="Move icon 1 down", exact=True).click()
        icon_order = ["Dairy free", "Kitchen", "Vegetarian", "Vegan"]
        for index, name in enumerate(icon_order):
            expect(card.locator(".symbols img").nth(index)).to_have_attribute("alt", name)

        page.get_by_role("button", name="Add flag to Assets", exact=True).click()
        flag_import = page.get_by_role("dialog", name="Import flag")
        expect(flag_import.get_by_label("Country", exact=True)).to_have_value("IT")
        expect(flag_import.get_by_label("Region")).to_have_value("Lazio")
        flag_import.get_by_label("JPEG or PNG file").set_input_files(photo)
        flag_import.get_by_role("button", name="Import flag", exact=True).click()
        expect(card.get_by_alt_text("Lazio", exact=True)).to_be_visible()
        expect(page.get_by_text("Unsaved changes", exact=True)).to_be_visible()
        page.get_by_role("button", name="Details", exact=True).click()
        expect(page.locator('datalist option[value="Lazio"]')).to_have_count(1)
        expect(page.get_by_label("Region", exact=True)).to_have_value("Lazio")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_text("Saved", exact=True)).to_be_visible()
        recipe_url = page.url
        authored = workspace.recipes.list()[0].document()
        assert authored["classification"]["category"] == "test"
        assert authored["classification"]["course"] == ["main"]
        assert authored["origins"] == [{"country": "IT", "region": "Lazio"}]
        assert authored["images"] == [{"asset_id": "img-" + digest(photo.read_bytes()), "alt_text": "Replacement artwork"}]
        inventory = workspace.assets.inventory()
        assert [inventory[icon].label for icon in authored["icons"]] == icon_order
        assert workspace.recipes.path(authored["id"]).parent.name == "Brunch"
        assert all(authored["dietary"][field] is True for field in ("vegetarian", "vegan", "dairy_free"))
        page.get_by_role("button", name="Artwork", exact=True).click()
        expect(page.locator(".artwork-line").first.get_by_role("link")).to_have_text("Dairy-free")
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
        cookbook_editor = page.get_by_role("region", name="Cookbook editor", exact=True)
        preview = page.get_by_role("complementary", name="Cookbook preview", exact=True)
        save_book = page.get_by_role("button", name="Save", exact=True)
        for width in (1920, 720, 320):
            page.set_viewport_size({"width": width, "height": 900})
            editor_box, preview_box, save_box = (item.bounding_box() for item in (cookbook_editor, preview, save_book))
            assert preview_box["x"] + preview_box["width"] == pytest.approx(save_box["x"] + save_box["width"], abs=1)
            if width == 1920:
                assert preview_box["width"] > editor_box["width"]
                assert preview_box["y"] == pytest.approx(editor_box["y"], abs=1)
            else:
                assert preview_box["width"] == pytest.approx(editor_box["width"], abs=1)
                assert preview_box["y"] > editor_box["y"] + editor_box["height"]
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1360, "height": 900})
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
        page.get_by_role("button", name="Move to library").click()
        page.get_by_role("button", name="Continue with 1 selected").click()
        page.get_by_label("Library name").fill("Weekend plates")
        page.get_by_role("button", name="Save", exact=True).click()
        page.get_by_role("link", name="Browse recipes").click()
        expect(page.get_by_role("link", name="Browser pancakes", exact=True)).to_be_visible()

        page.get_by_role("link", name="Visualizations", exact=True).click()
        page.get_by_label("Library", exact=True).select_option(label="Weekend plates")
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
                ("Ingredients", "Ingredient 24", "Print", "Add ingredient"),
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
        page.goto(url + "/recipes")
        page.get_by_role("link", name="New recipe", exact=True).click()
        category = page.get_by_label("Category", exact=True)
        category.select_option("test")
        expect(page.get_by_label("Custom category", exact=True)).to_have_count(0)
        category.select_option("")
        category.select_option("test")
        expect(category).to_have_value("test")
        assert not errors, errors
        browser.close()


def test_assets_import_replace_refresh_and_delete_in_browser(local_app, workspace, photo, sample):
    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url)
        page.goto(url + "/assets?kind=icon")
        page.get_by_role("button", name="Import icon", exact=True).click()
        importer = page.get_by_role("dialog", name="Import icon", exact=True)
        importer.get_by_label("JPEG or PNG file").set_input_files(photo)
        importer.get_by_label("Name", exact=True).fill("Variations")
        importer.get_by_role("button", name="Import icon", exact=True).click()
        details = page.get_by_role("dialog", name="Variations", exact=True)
        expect(details).to_be_visible()
        asset, = workspace.assets.registered_inventory().values()
        path = workspace.assets.root / asset.path
        assert path.is_file()
        sample["icons"] = [asset.id]
        assert page.request.post("/api/recipes", data=sample).status == 201
        revised = workspace.root / "revised-icon.png"
        Image.new("RGBA", (18, 30), "#ce4f37").save(revised)
        details.get_by_role("button", name="Replace icon", exact=True).click()
        replace = page.get_by_role("dialog", name="Replace Variations", exact=True)
        replace.get_by_label("JPEG or PNG file").set_input_files(revised)
        expect(replace.get_by_alt_text("Replacement preview")).to_be_visible()
        replace.get_by_role("button", name="Replace icon", exact=True).click()
        expect(details.get_by_text("18 × 30 px", exact=True)).to_be_visible()
        revised_url = details.get_by_alt_text("Variations", exact=True).get_attribute("src")
        assert "v=" + digest(revised.read_bytes()) in revised_url
        assert page.request.get(revised_url).body() == revised.read_bytes()
        assert workspace.recipes.get(sample["id"]).icons == (asset.id,)

        details.get_by_role("button", name="Delete asset", exact=True).click()
        confirm = page.get_by_role("dialog", name="Delete asset?", exact=True)
        confirm.get_by_role("button", name="Cancel", exact=True).click()
        expect(details).to_be_visible()
        assert path.is_file()
        details.get_by_role("button", name="Close dialog", exact=True).click()

        original = path.read_bytes()
        path.unlink()
        page.get_by_role("button", name="Refresh assets", exact=True).click()
        expect(page.get_by_text("No assets match this search.", exact=True)).to_be_visible()
        path.write_bytes(original)
        page.get_by_role("button", name="Refresh assets", exact=True).click()
        page.get_by_role("button", name="Variations", exact=False).click()
        details.get_by_role("button", name="Delete asset", exact=True).click()
        expect(confirm.get_by_text("1 recipe uses this artwork.", exact=False)).to_be_visible()
        confirm.get_by_role("button", name="Delete asset", exact=True).click()
        expect(confirm).to_be_hidden()
        expect(page.get_by_text("No assets match this search.", exact=True)).to_be_visible()
        assert not path.exists()
        assert not workspace.assets.registered_inventory()
        assert workspace.recipes.get(sample["id"]).icons == ()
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
    libraries = CollectionRepository(workspace.recipes)
    library = contracts.collection({"id": str(uuid4()), "name": "Picker library", "recipe_ids": ids[:4]})
    libraries.save(library)
    url, channel = local_app

    def open_picker_and_add(page):
        page.get_by_role("button", name="Add recipes", exact=True).click()
        chooser = page.get_by_role("dialog", name="Choose recipes")
        expect(chooser.get_by_role("button", name="Add selected recipes (0)", exact=True)).to_be_in_viewport(ratio=1)
        chooser.get_by_label("Items per page").select_option("24")
        page_number = chooser.get_by_label("Page number", exact=True)
        expect(chooser.get_by_role("group", name="Result pages", exact=True)).to_contain_text("/ 2")
        expect(page_number).to_be_in_viewport(ratio=1)
        page_number.fill("2")
        page_number.press("Enter")
        expect(chooser.get_by_role("button", name="Picker recipe 25", exact=True)).to_be_visible()
        page_number.fill("1")
        page_number.press("Enter")
        page_checkbox = chooser.get_by_role("checkbox", name="Select all recipes on this page")
        page_checkbox.check()
        expect(chooser.get_by_role("button", name="Add selected recipes (24)", exact=True)).to_be_enabled()
        page_checkbox.uncheck()
        select = chooser.get_by_role("checkbox", name="Select Picker recipe 24", exact=True)
        select.scroll_into_view_if_needed()
        assert chooser.locator(".dialog-body").evaluate("body => body.scrollTop") > 0
        expect(chooser.get_by_role("button", name="Add all matches", exact=True)).to_be_in_viewport(ratio=1)
        select.check()
        expect(page_checkbox).to_have_js_property("indeterminate", True)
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
        page.goto(url + "/recipes?size=24")
        page_checkbox = page.get_by_role("checkbox", name="Select all recipes on this page")
        page_checkbox.check()
        expect(page.get_by_text("24 selected", exact=True)).to_be_visible()
        pagers = page.get_by_role("group", name="Result pages", exact=True)
        pagers.first.get_by_role("button", name="Next results", exact=True).click()
        expect(page_checkbox).not_to_be_checked()
        page_checkbox.check()
        expect(page.get_by_text("26 selected", exact=True)).to_be_visible()
        pagers.last.get_by_role("button", name="Previous results", exact=True).click()
        expect(page_checkbox).to_be_checked()
        page_checkbox.uncheck()
        expect(page.get_by_text("2 selected", exact=True)).to_be_visible()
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
        page_checkbox.check()
        expect(page.get_by_role("checkbox", name="Select Picker recipe 24", exact=True)).to_be_checked()
        page_checkbox.uncheck()
        page.get_by_role("checkbox", name="Select Picker recipe 01", exact=True).check()
        bulk = page.get_by_role("button", name="Delete selected", exact=True)
        expect(bulk).to_have_count(0)
        page.get_by_role("checkbox", name="Select Picker recipe 02", exact=True).check()
        expect(bulk).to_be_visible()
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
        page.get_by_role("checkbox", name="Select Picker recipe 05", exact=True).check()
        expect(bulk).to_have_count(0)
        page.get_by_role("checkbox", name="Select Picker recipe 06", exact=True).check()
        expect(bulk).to_be_visible()
        bulk.click()
        page.get_by_role("dialog", name="Delete recipes?").get_by_role("button", name="Delete 2 recipes", exact=True).click()
        expect(page.get_by_role("link", name="Picker recipe 05", exact=True)).to_have_count(0)
        expect(page.get_by_role("link", name="Picker recipe 07", exact=True)).to_be_visible()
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
        recipe_action(page, "Delete recipe").click()
        confirm.get_by_role("button", name="Delete recipe", exact=True).click()
        expect(page).to_have_url(url + "/recipes")
        assert page.request.get("/api/recipes/" + ids[8]).status == 404
        browser.close()


def test_recipe_filter_dropdowns_follow_library_and_other_filters(local_app, workspace, contracts, sample):
    libraries = CollectionRepository(workspace.recipes)
    recipes = []
    for name, country, region, tags, category, difficulty in (
        ("Pasta proof", "IT", "Piemonte", ["pasta"], "first-course", 2),
        ("Pastry proof", "FR", "Normandy", ["pastry"], "dessert", 4),
        ("Sandwich proof", "AR", "Buenos Aires", [], "sandwich", 1),
        ("Rice proof", "JP", "Kanto", ["rice"], "rice", 3),
    ):
        recipe = workspace.recipes.create(contracts.recipe({
            **sample, "id": str(uuid4()), "name": name, "origins": [{"country": country, "region": region}],
            "classification": {**sample["classification"], "category": category, "tags": tags},
            "difficulty": difficulty,
        }))
        recipes.append(str(recipe.id))
    weeknights = libraries.save(contracts.collection({
        "id": str(uuid4()), "name": "Weeknights", "recipe_ids": recipes[:3],
    }))
    outside = libraries.save(contracts.collection({
        "id": str(uuid4()), "name": "Other recipes", "recipe_ids": recipes[3:],
    }))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url)
        page.goto(url + "/recipes?library=" + str(weeknights.id))
        page.get_by_role("button", name="Filters", exact=True).click()
        country = page.get_by_label("Country", exact=True)
        region = page.get_by_label("Region", exact=True)
        tag = page.get_by_label("Tag", exact=True)
        category = page.get_by_label("Category", exact=True)
        difficulty = page.get_by_label("Difficulty", exact=True)
        expect(country.locator("option")).to_have_text(["Any country", "Argentina", "France", "Italy"])
        expect(region.locator("option")).to_have_text(["Any region", "Buenos Aires", "Normandy", "Piemonte"])
        expect(tag.locator("option")).to_have_text(["Any tag", "pasta", "pastry"])
        expect(category.locator("option")).to_have_text(["Any category", "Dessert", "First course", "Sandwich"])
        expect(difficulty.locator("option")).to_have_text(["Any rating", "1", "2", "4"])

        category.select_option("dessert")
        expect(country.locator("option")).to_have_text(["Any country", "France"])
        category.select_option("sandwich")
        expect(page.get_by_role("link", name="Sandwich proof")).to_be_visible()
        category.select_option("")

        region.select_option("Normandy")
        expect(country.locator("option")).to_have_text(["Any country", "France"])
        region.select_option("")
        country.select_option("AR")
        expect(tag.locator("option")).to_have_text(["Any tag"])
        expect(difficulty.locator("option")).to_have_text(["Any rating", "1"])
        expect(category.locator("option")).to_have_text(["Any category", "Sandwich"])
        expect(page.get_by_role("link", name="Sandwich proof")).to_be_visible()

        country.select_option("IT")
        expect(region).to_have_value("")
        expect(region.locator("option")).to_have_text(["Any region", "Piemonte"])
        region.select_option("Piemonte")
        expect(tag.locator("option")).to_have_text(["Any tag", "pasta"])
        tag.select_option("pasta")
        expect(page.get_by_role("link", name="Pasta proof")).to_be_visible()
        expect(page.get_by_role("link", name="Pastry proof")).to_have_count(0)
        search = page.get_by_role("searchbox", name="Search recipes")
        search.fill("missing recipe")
        expect(page.get_by_text("No recipes match these filters.", exact=True)).to_be_visible()
        expect(tag.locator("option:not(:disabled)")).to_have_text(["Any tag"])
        expect(difficulty.locator("option")).to_have_text(["Any rating"])
        expect(tag).to_have_value("pasta")
        search.clear()
        expect(page.get_by_role("link", name="Pasta proof")).to_be_visible()

        library = page.get_by_label("Library", exact=True)
        library.select_option("")
        expect(country.locator("option")).to_have_text(["Any country", "Italy"])
        expect(country).to_have_value("IT")
        expect(region).to_have_value("Piemonte")
        expect(tag).to_have_value("pasta")
        library.select_option(str(outside.id))
        expect(country.locator("option")).to_have_text(["Any country", "Japan"])
        expect(region.locator("option")).to_have_text(["Any region", "Kanto"])
        expect(tag.locator("option")).to_have_text(["Any tag", "rice"])
        for field in (country, region, tag):
            expect(field).to_have_value("")
        expect(page.get_by_role("link", name="Rice proof")).to_be_visible()
        browser.close()


def test_recipe_food_group_and_ingredient_filters(local_app, workspace, sample):
    raw = workspace.foods.create(FoodInput(name="Apple", form="Raw", food_group="Produce"))
    cooked = workspace.foods.create(FoodInput(name="Apple", form="Cooked", food_group="Produce"))
    workspace.foods.create(FoodInput(name="Pear", food_group="Produce"))
    milk = workspace.foods.create(FoodInput(name="Milk", food_group="Dairy"))
    salt = workspace.foods.create(FoodInput(name="Salt"))
    workspace.foods.create(FoodInput(name="Unused spice", food_group="Spices"))
    for name, food_id in (("Raw recipe", raw.id), ("Cooked recipe", cooked.id), ("Milk recipe", milk.id),
                          ("Salt recipe", salt.id), ("Unlinked recipe", None)):
        workspace.recipes.create(workspace.recipes.contracts.recipe({
            **sample, "id": str(uuid4()), "name": name, "slug": None,
            "ingredients": [{**sample["ingredients"][0], "name": "Apple", "food_id": food_id}],
        }))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url + "/recipes?sort=name")
        group = page.get_by_role("combobox", name="Food group", exact=True)
        ingredient = page.get_by_role("combobox", name="Ingredient", exact=True)
        recipes = page.locator(".recipe-table").get_by_role("link")
        expect(group.locator("option")).to_have_text(["All food groups", "Dairy", "Produce", "Spices", "Uncategorized"])
        expect(ingredient).to_be_disabled()
        expect(recipes).to_have_count(5)
        group.select_option(label="Produce")
        expect(ingredient.locator("option")).to_have_text(["All ingredients", "Apple (Cooked)", "Apple (Raw)", "Pear"])
        expect(recipes).to_have_text(["Cooked recipe", "Raw recipe"])
        ingredient.select_option(label="Apple (Raw)")
        expect(recipes).to_have_text(["Raw recipe"])
        page.reload()
        expect(group).to_have_value("value:Produce")
        expect(ingredient).to_have_value(raw.id)
        expect(recipes).to_have_text(["Raw recipe"])

        group.select_option(label="Dairy")
        expect(ingredient).to_have_value("")
        expect(ingredient.locator("option")).to_have_text(["All ingredients", "Milk"])
        expect(recipes).to_have_text(["Milk recipe"])
        group.select_option(label="Spices")
        expect(ingredient.locator("option")).to_have_text(["All ingredients", "Unused spice"])
        expect(page.get_by_text("No recipes match these filters.", exact=True)).to_be_visible()
        group.select_option(label="Uncategorized")
        expect(recipes).to_have_text(["Salt recipe"])
        page.get_by_role("button", name="Clear", exact=True).click()
        expect(group).to_have_value("")
        expect(ingredient).to_be_disabled()
        expect(recipes).to_have_count(5)
        page.set_viewport_size({"width": 380, "height": 720})
        group.select_option(label="Produce")
        expect(ingredient).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


def test_recipe_actions_add_to_new_and_existing_cookbooks(local_app, workspace, saved, sample):
    url, channel = local_app
    other_recipe = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **sample, "id": str(uuid4()), "name": "Earlier cookbook recipe",
    }))
    existing = workspace.builder.define("Existing cookbook", [str(other_recipe.id)], 2)

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 360, "height": 720}, is_mobile=True, has_touch=True)
        recipe_url = f"{url}/recipes/{saved.id}"
        page.goto(recipe_url)
        trigger = page.get_by_role("button", name="Recipe actions", exact=True)
        menu = page.get_by_role("group", name="Recipe actions", exact=True)
        save = page.get_by_role("button", name="Save", exact=True)
        expect(trigger).to_have_attribute("aria-expanded", "false")
        expect(save).to_be_visible()
        expect(save).to_have_text("")
        expect(save).to_be_disabled()
        trigger.press("Enter")
        expect(menu.get_by_role("button")).to_have_text([
            "Cooking mode", "Print PDF", "Generate shopping list", "Add to cookbook", "Delete recipe",
        ])
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        trigger.press("Tab")
        expect(menu.get_by_role("button", name="Cooking mode", exact=True)).to_be_focused()
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        expect(trigger).to_be_focused()

        recipe_name = page.get_by_label("Recipe name", exact=True)
        recipe_name.fill("Unsaved recipe name")
        expect(save).to_be_enabled()
        recipe_action(page, "Add to cookbook").click()
        dialog = page.get_by_role("dialog", name="Add to cookbook", exact=True)
        destination = dialog.get_by_label("Cookbook", exact=True)
        title = dialog.get_by_label("Cookbook title", exact=True)
        create = dialog.get_by_role("button", name="Create cookbook", exact=True)
        expect(create).to_be_disabled()
        title.fill(existing.title)
        create.click()
        expect(dialog.get_by_text("A cookbook named 'Existing cookbook' already exists.", exact=False)).to_be_visible()
        title.fill("New cookbook from recipe")
        create.click()
        expect(dialog).to_be_hidden()
        expect(page.get_by_role("status").filter(has_text="Recipe added to New cookbook from recipe.")).to_be_visible()
        created = next(book for book in workspace.books.list() if book.title == "New cookbook from recipe")
        assert created.entries == (saved.id,)

        recipe_action(page, "Add to cookbook").click()
        destination.select_option(str(existing.id))
        expect(title).to_have_count(0)
        dialog.get_by_role("button", name="Add to cookbook", exact=True).click()
        expect(dialog).to_be_hidden()
        expect(page.get_by_role("status").filter(has_text="Recipe added to Existing cookbook.")).to_be_visible()
        assert workspace.books.get(str(existing.id)).entries == (*existing.entries, saved.id)
        expect(page).to_have_url(recipe_url)
        expect(recipe_name).to_have_value("Unsaved recipe name")
        assert workspace.recipes.get(saved.id).name == saved.name
        browser.close()


def test_cookbook_preview_jumps_to_numbered_placements(local_app, workspace, saved):
    double = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Double layout",
    }))
    last = workspace.recipes.create(workspace.recipes.contracts.recipe({
        **saved.document(), "id": str(uuid4()), "name": "Finale",
    }))
    workspace.settings.set_design(double.id, CardDesign(layout="double"), token=None)
    order = [str(saved.id)] * 100 + [str(double.id)] + [str(saved.id)] * 10 + [str(last.id)]
    book = workspace.builder.define("Numbered print order", order, 1)

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(viewport={"width": 375, "height": 720}, is_mobile=True, has_touch=True)
        page.goto(f"{url}/cookbooks/{book.id}")
        page_number = page.get_by_label("Sheet number", exact=True)
        pager = page.get_by_role("group", name="Cookbook sheets", exact=True)
        expect(page_number).to_have_value("1", timeout=25000)
        expect(pager).to_contain_text("/ 38")
        page_number.fill("38")
        page_number.press("Enter")
        sheet = page.frame_locator('iframe[title="Cookbook sheet"]')
        expect(sheet.locator("main")).to_have_attribute("aria-label", "Page 38")
        expect(sheet.get_by_role("heading", name="Finale", exact=True)).to_be_visible()
        expect(sheet.locator(".card.double")).to_have_count(0)
        expect(page.get_by_role("button", name="Next sheet", exact=True)).to_be_disabled()

        double_row = page.locator(".placement-list > li").nth(100)
        ordinal = double_row.locator(".placement-number")
        expect(ordinal).to_have_text("101.")
        ordinal.scroll_into_view_if_needed()
        assert ordinal.evaluate("""marker => {
            const range = document.createRange();
            range.selectNodeContents(marker);
            const text = range.getBoundingClientRect();
            const list = marker.closest('ol').getBoundingClientRect();
            return text.left >= list.left && text.right <= list.right;
        }""")
        double_row.get_by_role("button", name="Preview sheet 34 for Double layout", exact=True).click()
        expect(page_number).to_have_value("34")
        expect(sheet.locator("main")).to_have_attribute("aria-label", "Page 34")
        expect(sheet.locator(".card.double").get_by_role("heading", name="Double layout", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        remove = double_row.get_by_role("button", name="Remove Double layout", exact=True)
        remove.scroll_into_view_if_needed()
        expect(remove).to_be_in_viewport()
        remove.tap()
        expect(page.locator(".placement-list > li")).to_have_count(111)
        expect(pager).to_contain_text("/ 37", timeout=25000)
        jump_to_finale = page.get_by_role("button", name="Preview sheet 37 for Finale", exact=True)
        jump_to_finale.scroll_into_view_if_needed()
        jump_to_finale.tap()
        expect(page_number).to_have_value("37")
        expect(sheet.locator("main")).to_have_attribute("aria-label", "Page 37")
        expect(sheet.get_by_role("heading", name="Finale", exact=True)).to_be_visible()
        browser.close()


def test_recipe_editor_navigates_filtered_list_across_pages(local_app, workspace, contracts, sample):
    recipes = [workspace.recipes.create(contracts.recipe({
        **sample, "id": str(uuid4()), "name": f"Batch recipe {index:02}", "slug": f"batch-recipe-{index:02}",
    })) for index in range(25)]
    outside = workspace.recipes.create(contracts.recipe({
        **sample, "id": str(uuid4()), "name": "A different recipe", "slug": "a-different-recipe",
    }))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url)
        page.goto("/recipes?q=Batch+recipe&sort=name&direction=desc&size=24")
        expect(page.get_by_role("link", name=recipes[24].name, exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=recipes[0].name, exact=True)).to_have_count(0)
        page.get_by_role("link", name=recipes[1].name, exact=True).click()

        navigation = page.get_by_role("navigation", name="Recipe navigation")
        previous = navigation.get_by_role("button", name="Previous recipe", exact=True)
        following = navigation.get_by_role("button", name="Next recipe", exact=True)
        name = page.get_by_label("Recipe name", exact=True)
        expect(navigation).to_be_in_viewport()
        expect(previous).to_have_attribute("title", recipes[2].name)
        expect(following).to_have_attribute("title", recipes[0].name)
        expect(name).to_have_value(recipes[1].name)
        name.fill("Unsaved name")

        page.once("dialog", lambda dialog: dialog.dismiss())
        with page.expect_event("dialog") as confirmation:
            following.click()
        assert confirmation.value.message == "Discard your unsaved changes?"
        expect(name).to_have_value("Unsaved name")
        expect(page).to_have_url(f"{url}/recipes/{recipes[1].id}")

        page.once("dialog", lambda dialog: dialog.accept())
        following.press("Enter")
        expect(name).to_have_value(recipes[0].name)
        expect(following).to_be_disabled()
        previous.click()
        expect(name).to_have_value(recipes[1].name)
        expect(previous).to_have_attribute("title", recipes[2].name)

        page.goto(f"/recipes/{outside.id.hex.upper()}")
        expect(previous).to_be_disabled()
        expect(following).to_have_attribute("title", recipes[0].name)
        page.goto("/recipes/new")
        expect(navigation).to_have_count(0)
        browser.close()


def test_recipe_carousel_keeps_filters_and_supports_drag_and_swipe(local_app, workspace, contracts, sample):
    recipes = [workspace.recipes.create(contracts.recipe({
        **sample, "id": str(uuid4()), "name": f"Carousel recipe {index:02}", "slug": f"carousel-recipe-{index:02}",
        "ingredients": [{**sample["ingredients"][0], "original_text": f"Ingredient {line}"} for line in range(18)]
        if index == 2 else sample["ingredients"],
    })) for index in range(25)]
    workspace.recipes.create(contracts.recipe({
        **sample, "id": str(uuid4()), "name": "Carousel recipe too slow", "slug": "carousel-recipe-too-slow", "time": 30,
    }))
    workspace.settings.set_design(recipes[0].id, CardDesign(layout="double"), token=None)
    url, channel = local_app
    path = "/recipes?q=Carousel+recipe&time_lt=20&sort=name&direction=desc&size=24"

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1360, "height": 1000})
        page.goto(path + "&page=1")
        carousel = page.get_by_role("button", name="Carousel", exact=True)
        expect(page.get_by_text("More", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="Assign default courses")).to_have_count(0)
        expect(page.get_by_role("button", name="Import recipe JSON")).to_be_visible()
        carousel.click()
        expect(carousel).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("searchbox", name="Search recipes")).to_have_value("Carousel recipe")
        expect(page.get_by_role("table")).to_have_count(0)
        gallery = page.get_by_role("region", name="Carousel", exact=True)
        title = gallery.get_by_role("heading").get_by_role("link")
        position = gallery.get_by_role("textbox", name="Recipe number")
        track = gallery.get_by_role("group", name="Recipe cards")
        expect(title).to_have_text(recipes[0].name)
        expect(position).to_have_value("25")
        expect(gallery.get_by_role("button", name="Next recipe")).to_be_disabled()
        assert track.evaluate("el => el.dispatchEvent(new WheelEvent('wheel', {deltaY: 100, cancelable: true}))")
        active_frame = gallery.locator('.recipe-carousel-slide[aria-hidden="false"] iframe')
        active_window = gallery.locator('.recipe-carousel-slide[aria-hidden="false"] .paper-window')
        full_card = gallery.get_by_role("link", name="Double card · View full card", exact=True)
        expect(active_frame.content_frame.get_by_text("Whisk ingredients until smooth.")).to_be_visible()
        assert active_frame.bounding_box()["width"] == pytest.approx(210 * 96 / 25.4, abs=1)
        assert active_frame.bounding_box()["height"] == pytest.approx(198 * 96 / 25.4, abs=1)
        assert active_window.bounding_box()["height"] == pytest.approx(99 * 96 / 25.4, abs=1)
        track_height = track.bounding_box()["height"]
        full_card.click()
        expect(page.get_by_role("button", name="Show editor", exact=True)).to_be_visible()
        expect(page.get_by_text("210 × 198 mm", exact=True)).to_be_visible()
        page.locator(".page-heading").get_by_role("link", name="Recipes", exact=True).click()
        expect(title).to_have_text(recipes[0].name)

        position.fill("23")
        position.press("Enter")
        expect(title).to_have_text(recipes[2].name)
        expect(active_frame.content_frame.locator(".card.double")).to_be_visible()
        expect(full_card).to_be_visible()
        expect(gallery.locator('.recipe-carousel-slide[aria-hidden="false"]')).to_have_css("opacity", "1")
        assert active_window.bounding_box()["height"] == pytest.approx(99 * 96 / 25.4, abs=1)
        assert track.bounding_box()["height"] == pytest.approx(track_height, abs=1)

        position.fill("13")
        position.press("Enter")
        expect(title).to_have_text(recipes[12].name)
        expect(full_card).to_have_count(0)
        assert track.bounding_box()["height"] == pytest.approx(track_height, abs=1)
        stack = gallery.locator(".recipe-carousel-slide")
        expect(stack.locator("iframe")).to_have_count(7)
        assert stack.evaluate_all("""cards => {
          const [farLeft, left, front, right, farRight] = cards.slice(1, -1);
          const opacity = card => Number(getComputedStyle(card).opacity);
          const bounds = card => card.getBoundingClientRect();
          return opacity(front) === 1 && opacity(left) > opacity(farLeft) && opacity(farLeft) > 0
            && opacity(right) > opacity(farRight) && opacity(farRight) > 0
            && bounds(farLeft).left < bounds(left).left && bounds(left).left < bounds(front).left
            && bounds(farRight).right > bounds(right).right && bounds(right).right > bounds(front).right;
        }""")

        front = active_window.bounding_box()
        track_bounds = track.bounding_box()
        neighbor = track.get_by_role("button", name=f"Preview {recipes[11].name}", exact=True).bounding_box()
        visible_right = min(neighbor["x"] + neighbor["width"], track_bounds["x"] + track_bounds["width"])
        neighbor_x = (front["x"] + front["width"] + visible_right) / 2
        neighbor_y = neighbor["y"] + neighbor["height"] / 2
        page.mouse.click(front["x"] + front["width"] / 2, neighbor_y)
        expect(title).to_have_text(recipes[12].name)
        page.mouse.move(neighbor_x, neighbor_y)
        page.mouse.down()
        page.mouse.move(neighbor_x - 10, neighbor_y)
        page.mouse.up()
        expect(title).to_have_text(recipes[12].name)
        page.mouse.click(neighbor_x, neighbor_y)
        expect(title).to_have_text(recipes[11].name)
        expect(gallery.locator(".recipe-photo-name")).to_have_text(recipes[11].name)
        track.get_by_role("button", name=f"Preview {recipes[12].name}", exact=True).press("Enter")
        expect(title).to_have_text(recipes[12].name)

        track.hover()
        page.mouse.wheel(0, 100)
        expect(title).to_have_text(recipes[11].name)
        expect(gallery.locator(".recipe-photo-name")).to_have_text(recipes[11].name)
        page.mouse.wheel(0, -100)
        expect(title).to_have_text(recipes[12].name)

        position.fill("1")
        position.press("Enter")
        expect(title).to_have_text(recipes[24].name)
        bounds = track.bounding_box()
        x, y = bounds["x"] + .8 * bounds["width"], bounds["y"] + 80

        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 9, y)
        page.mouse.move(x - 2, y)
        page.mouse.up()
        expect(position).to_have_value("1")

        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 32, y, steps=6)
        page.wait_for_function("""Number(document.querySelector('.recipe-carousel-slide[aria-hidden=false]')
          .style.getPropertyValue('--recipe-depth')) < 0""")
        page.wait_for_timeout(110)
        page.mouse.up()
        expect(position).to_have_value("2")
        expect(title).to_have_text(recipes[23].name)
        expect(gallery.locator('.recipe-carousel-slide[aria-hidden="false"]')).to_have_css("opacity", "1")

        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - .42 * bounds["width"], y, steps=2)
        page.mouse.up()
        page.wait_for_function("Number(document.querySelector('[aria-label=\"Recipe number\"]').value) >= 4")
        assert gallery.locator("iframe").count() <= 7

        position.fill("24")
        position.press("Enter")
        expect(title).to_have_text(recipes[1].name)
        title.click()
        expect(page.get_by_role("heading", name=recipes[1].name)).to_be_visible()
        page.get_by_role("button", name="Next recipe").click()
        expect(page.get_by_role("heading", name=recipes[0].name)).to_be_visible()
        page.locator(".page-heading").get_by_role("link", name="Recipes", exact=True).click()
        expect(title).to_have_text(recipes[0].name)
        carousel.click()
        expect(page.get_by_role("table")).to_be_visible()
        expect(page.get_by_role("link", name=recipes[0].name, exact=True)).to_be_visible()

        mobile = browser.new_page(base_url=url, viewport={"width": 375, "height": 780}, is_mobile=True, has_touch=True)
        mobile.goto(path + "&view=carousel")
        mobile_gallery = mobile.get_by_role("region", name="Carousel", exact=True)
        expect(mobile_gallery.get_by_role("link")).to_have_text(recipes[24].name)
        mobile_track = mobile_gallery.get_by_role("group", name="Recipe cards")
        mobile_frame = mobile_gallery.locator('.recipe-carousel-slide[aria-hidden="false"] iframe')
        expect(mobile_frame.content_frame.get_by_text("Whisk ingredients until smooth.")).to_be_visible()
        mobile_track.scroll_into_view_if_needed()
        bounds = mobile_track.bounding_box()
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert mobile_frame.bounding_box()["width"] <= bounds["width"]
        client = mobile.context.new_cdp_session(mobile)
        touch_y = bounds["y"] + bounds["height"] / 2
        for step in range(9):
            client.send("Input.dispatchTouchEvent", {
                "type": "touchStart" if step == 0 else "touchMove",
                "touchPoints": [{"x": bounds["x"] + bounds["width"] * (.88 - step * .09), "y": touch_y}],
            })
        mobile.wait_for_timeout(140)
        client.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        expect(mobile_gallery.get_by_role("link")).to_have_text(recipes[23].name)

        mobile.get_by_role("searchbox", name="Search recipes").fill("missing recipe")
        expect(mobile.get_by_text("No recipes match these filters.")).to_be_visible()
        expect(mobile_gallery).to_have_count(0)

        imported_id = str(uuid4())
        with page.expect_file_chooser() as chooser:
            page.get_by_role("button", name="Import recipe JSON").click()
        chooser.value.set_files({"name": "import.json", "mimeType": "application/json", "buffer": json.dumps({
            **sample, "id": imported_id, "name": "Imported carousel fixture", "slug": "imported-carousel-fixture",
        }).encode("utf-8")})
        expect(page).to_have_url(f"{url}/recipes/{imported_id}")
        browser.close()


def test_recipe_photo_carousel_browses_independently_and_selects_cards(local_app, workspace, contracts, sample, photo):
    asset = workspace.assets.optimize_photo(photo.relative_to(workspace.assets.root).as_posix(), "right")
    for index in range(1, 10):
        workspace.recipes.create(contracts.recipe({
            **sample, "id": str(uuid4()), "name": f"Photo recipe {index}", "slug": f"photo-recipe-{index}",
            "images": [{"asset_id": asset}] if index != 8 else [],
        }))

    url, channel = local_app
    path = "/recipes?q=Photo+recipe&sort=name&view=carousel"
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url, viewport={"width": 1440, "height": 960})
        page.goto(path)
        gallery = page.get_by_role("region", name="Carousel", exact=True)
        cards = gallery.get_by_role("group", name="Recipe cards", exact=True)
        photos = gallery.get_by_role("group", name="Browse recipe photos")
        caption = gallery.locator(".recipe-photo-name")
        title = gallery.get_by_role("link")
        number = gallery.get_by_role("textbox", name="Recipe number")
        number.fill("5")
        number.press("Enter")
        expect(title).to_have_text("Photo recipe 5")
        expect(caption).to_have_text("Photo recipe 5")
        expect(photos.locator('button[aria-current=true] img')).to_be_visible()
        assert photos.bounding_box()["x"] < cards.bounding_box()["x"]
        expect(photos.get_by_role("button")).to_have_count(5)
        expect(photos.get_by_role("button", name="Preview Photo recipe 3")).to_have_css("opacity", "0.26")
        expect(photos.get_by_role("button", name="Preview Photo recipe 4")).to_have_css("opacity", "0.63")
        rail = photos.bounding_box()
        upper = photos.get_by_role("button", name="Preview Photo recipe 3").bounding_box()
        lower = photos.get_by_role("button", name="Preview Photo recipe 7").bounding_box()
        front = photos.get_by_role("button", name="Preview Photo recipe 5").bounding_box()
        previous = photos.get_by_role("button", name="Preview Photo recipe 4").bounding_box()
        assert 0 <= upper["y"] - rail["y"] < 10
        assert 0 <= rail["y"] + rail["height"] - lower["y"] - lower["height"] < 10
        assert front["y"] - previous["y"] > front["height"] * .45

        photos.hover()
        page.mouse.wheel(0, 100)
        expect(caption).to_have_text("Photo recipe 6")
        expect(title).to_have_text("Photo recipe 5")
        expect(photos.get_by_role("button", name="Preview Photo recipe 6")).to_have_css("opacity", "1")

        bounds = photos.bounding_box()
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x, y - 28, steps=6)
        page.wait_for_timeout(120)
        page.mouse.up()
        expect(caption).to_have_text("Photo recipe 7")
        expect(title).to_have_text("Photo recipe 5")
        expect(photos.get_by_role("button", name="Preview Photo recipe 7")).to_have_css("opacity", "1")

        # An exposed edge of a faded photo also selects its full card.
        eighth = photos.get_by_role("button", name="Preview Photo recipe 8")
        expect(eighth.locator("svg")).to_be_visible()
        bounds = eighth.bounding_box()
        page.mouse.click(bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] - 5)
        expect(title).to_have_text("Photo recipe 8")
        expect(caption).to_have_text("Photo recipe 8")

        photos.press("ArrowUp")
        photos.press("ArrowUp")
        expect(caption).to_have_text("Photo recipe 6")
        expect(title).to_have_text("Photo recipe 8")
        gallery.get_by_role("button", name="Next recipe").click()
        expect(title).to_have_text("Photo recipe 9")
        expect(caption).to_have_text("Photo recipe 9")
        photos.press("ArrowUp")
        photos.press("Enter")
        expect(title).to_have_text("Photo recipe 8")

        mobile = browser.new_page(base_url=url, viewport={"width": 375, "height": 820}, is_mobile=True, has_touch=True)
        mobile.goto(path)
        mobile_gallery = mobile.get_by_role("region", name="Carousel", exact=True)
        mobile_photos = mobile_gallery.get_by_role("group", name="Browse recipe photos")
        mobile_cards = mobile_gallery.get_by_role("group", name="Recipe cards", exact=True)
        mobile_caption = mobile_gallery.locator(".recipe-photo-name")
        expect(mobile_caption).to_have_text("Photo recipe 1")
        mobile_photos.scroll_into_view_if_needed()
        bounds = mobile_photos.bounding_box()
        assert bounds["y"] > mobile_cards.bounding_box()["y"]
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        client = mobile.context.new_cdp_session(mobile)
        for step in range(7):
            client.send("Input.dispatchTouchEvent", {
                "type": "touchStart" if step == 0 else "touchMove",
                "touchPoints": [{"x": bounds["x"] + bounds["width"] / 2, "y": bounds["y"] + bounds["height"] / 2 - step * 6}],
            })
        mobile.wait_for_timeout(120)
        client.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        expect(mobile_caption).to_have_text("Photo recipe 2")
        expect(mobile_gallery.get_by_role("link")).to_have_text("Photo recipe 1")
        mobile_photos.get_by_role("button", name="Preview Photo recipe 2").tap()
        expect(mobile_gallery.get_by_role("link")).to_have_text("Photo recipe 2")
        browser.close()


def test_recipe_catalog_headers_sort_across_pages(local_app, workspace, contracts, sample):
    for index in range(104):
        workspace.recipes.create(contracts.recipe({
            **sample, "id": str(uuid4()), "name": f"Sort recipe {index:03}", "slug": f"sort-recipe-{index:03}",
            "calories": None if index == 103 else index * 10 + .9,
            "difficulty": None if index == 103 else 5 if index == 102 else 2,
        }))

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url)
        page.goto(url + "/recipes")
        table = page.locator(".recipe-table")
        names = table.locator(".recipe-cell a")
        calories = table.get_by_role("columnheader", name="Calories", exact=True)
        difficulty = table.get_by_role("columnheader", name="Difficulty", exact=True)
        expect(names).to_have_count(50)
        pagers = page.get_by_role("group", name="Result pages", exact=True)
        expect(pagers).to_have_count(2)
        page_number = pagers.first.get_by_label("Page number", exact=True)
        expect(pagers.first).to_contain_text("/ 3")
        page_number.fill("3")
        page_number.press("Enter")
        expect(names).to_have_text([f"Sort recipe {index:03}" for index in range(100, 104)])
        expect(pagers.last.get_by_label("Page number", exact=True)).to_have_value("3")
        page.get_by_label("Items per page").select_option("100")
        expect(names).to_have_count(100)
        calories.get_by_role("button").click()
        expect(calories).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_text("Sort recipe 000")
        expect(table.get_by_role("cell", name="0 kcal", exact=True)).to_be_visible()
        pagers.last.get_by_role("button", name="Next results", exact=True).click()
        expect(names).to_have_text([f"Sort recipe {index:03}" for index in range(100, 104)])
        last_cells = table.get_by_role("row").last.get_by_role("cell")
        expect(last_cells.nth(5)).to_have_text("—")
        expect(last_cells.nth(6)).to_have_text("—")
        calories.get_by_role("button").click()
        expect(calories).to_have_attribute("aria-sort", "descending")
        expect(calories.get_by_role("button")).to_be_focused()
        expect(names.first).to_have_text("Sort recipe 102")
        expect(table.get_by_role("cell", name="1020 kcal", exact=True)).to_be_visible()

        difficulty.get_by_role("button").click()
        expect(difficulty).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_text("Sort recipe 000")
        difficulty.get_by_role("button").click()
        expect(difficulty).to_have_attribute("aria-sort", "descending")
        expect(names.first).to_have_text("Sort recipe 102")
        expect(table.get_by_role("cell", name="5 / 5", exact=True)).to_be_visible()

        page.get_by_role("link", name="Visualizations", exact=True).click()
        expect(page.get_by_role("group", name="Result pages", exact=True)).to_contain_text("/ 6")
        page_number = page.get_by_label("Page number", exact=True)
        page_number.fill("6")
        page_number.press("Enter")
        report_rows = page.locator(".results-heading + .table-scroll tbody tr")
        expect(report_rows).to_have_count(4)
        expect(report_rows.last.get_by_role("link")).to_have_text("Sort recipe 103")
        expect(report_rows.first.get_by_role("cell").nth(3)).to_have_text("1000")
        page.get_by_role("button", name="Recipe measures", exact=True).click()
        expect(page.get_by_role("heading", name="Total time", exact=True)).to_be_visible()
        page.locator(".chart-select select").select_option("calories")
        legend = page.locator(".numeric-legend")
        expect(legend.locator("dd")).to_have_text(["103", "1", "0", "510", "510", "1,020"])
        expect(page.locator(".chart-plot .main-svg").first).to_be_visible()
        assert page.locator(".chart-plot").evaluate("el => el.data[0].x.every(Number.isInteger)")
        browser.close()


def test_asset_grid_list_and_page_size(local_app, workspace):
    directory = workspace.assets.root / "img/optimized/icons"
    directory.mkdir(parents=True)
    for index in range(1, 106):
        Image.new("RGB", (index + 12, 118 - index), "#475a37").save(directory / f"icon-{index:03}.png")

    url, channel = local_app
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel=channel, timeout=10000)
        except BrowserError as exc:
            pytest.skip(f"Install the browser used by Playwright or set COOKBOOK_TEST_BROWSER. {exc}")
        page = browser.new_page(base_url=url)
        page.goto(url + "/assets?kind=icon")
        page_size = page.get_by_label("Items per page")
        tiles = page.locator(".asset-tile")
        expect(tiles).to_have_count(50)
        expect(tiles.first).to_have_text("Icon 001")
        expect(tiles.first.locator("img")).to_have_attribute("loading", "lazy")
        assert "size=160" in tiles.first.locator("img").get_attribute("src")
        pagers = page.get_by_role("group", name="Result pages", exact=True)
        expect(pagers).to_have_count(2)
        page_number = pagers.first.get_by_label("Page number", exact=True)
        expect(pagers.first).to_contain_text("/ 3")
        page_number.fill("99")
        page_number.press("Enter")
        expect(tiles).to_have_count(5)
        expect(tiles.first).to_have_text("Icon 101")
        expect(page_number).to_have_value("3")
        expect(pagers.last.get_by_label("Page number", exact=True)).to_have_value("3")
        page_size.select_option("100")
        expect(tiles).to_have_count(100)

        page.get_by_role("button", name="List", exact=True).click()
        table = page.get_by_role("table", name="Assets list", exact=True)
        width = table.get_by_role("columnheader", name="Width", exact=True)
        height = table.get_by_role("columnheader", name="Height", exact=True)
        names = table.locator("tbody .asset-row-link")
        expect(names).to_have_count(100)
        expect(names.first).to_have_text("Icon 001")
        width.get_by_role("button").click()
        width.get_by_role("button").click()
        expect(width).to_have_attribute("aria-sort", "descending")
        expect(names.first).to_have_text("Icon 105")
        expect(table.get_by_role("cell", name="117 px", exact=True)).to_be_visible()
        pagers.last.get_by_role("button", name="Next results", exact=True).click()
        expect(names).to_have_text([f"Icon {index:03}" for index in range(5, 0, -1)])
        expect(page_number).to_have_value("2")
        height.get_by_role("button").click()
        expect(height).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_text("Icon 105")

        names.first.click()
        detail = page.get_by_role("dialog", name="Icon 105", exact=True)
        expect(detail).to_be_visible()
        detail.get_by_role("button", name="Close dialog").click()
        page.reload()
        expect(page.get_by_role("button", name="List", exact=True)).to_have_attribute("aria-pressed", "true")
        expect(page_size).to_have_value("100")
        expect(names).to_have_count(100)
        browser.close()
