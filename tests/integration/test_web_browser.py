import os
from pathlib import Path
import re
import socket
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
from PIL import Image
from pypdf import PdfReader

pytest.importorskip("fastapi")
uvicorn = pytest.importorskip("uvicorn")

from playwright.sync_api import Error as BrowserError, expect, sync_playwright

from src.course_settings import COURSE_COLORS
from src.repositories.collections import CollectionRepository
from src.repositories.files import digest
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


def pick_sidebar_option(page, control, name):
    page.get_by_role("button", name=control, exact=True).click()
    page.get_by_role("group", name=control, exact=True).get_by_role("button", name=name, exact=True).click()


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
        page.get_by_role("button", name="Stampa PDF", exact=True).click()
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
        expect(page.get_by_role("heading", name="Nutrición y dieta", exact=True)).to_be_visible()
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
        expect(picker.locator(".theme-chevron")).to_be_visible()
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


def test_web_sidebar_controls_and_placeholder_user_switch(local_app):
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
        expect(panel.get_by_text("Preview accounts", exact=True)).to_be_visible()
        user = panel.get_by_label("User", exact=True)
        change = panel.get_by_role("button", name="Change user", exact=True)
        expect(user.locator("option")).to_have_text(["User 1 (current)", "User 2"])
        expect(change).to_be_disabled()
        user.select_option("2")
        change.click()
        expect(trigger).to_be_focused()
        expect(trigger).to_have_attribute("aria-expanded", "false")
        expect(page).to_have_url(f"{url}/nutrition")
        trigger.click()
        expect(user.locator("option:checked")).to_have_text("User 2 (current)")
        controls.get_by_role("button", name="Theme", exact=True).click()
        expect(panel).to_have_count(0)
        page.get_by_role("heading", name="Nutrition & diet", exact=True).click()
        expect(page.get_by_role("group", name="Theme", exact=True)).to_have_count(0)
        page.reload()
        trigger.click()
        expect(user.locator("option:checked")).to_have_text("User 1 (current)")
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
        page.get_by_role("button", name="Add photo", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        page.get_by_label("JPEG or PNG file").set_input_files(PROJECT / "examples/demo-pancakes.jpg")
        expect(page.get_by_alt_text("Optimized portrait")).to_be_visible()
        page.get_by_role("button", name="Import photo", exact=True).click()
        expect(card.locator(".photo img")).to_be_visible()
        expect(page.get_by_role("button", name="Add photo", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Change photo", exact=True).click()
        page.get_by_role("button", name="Import photo", exact=True).click()
        photo_import = page.get_by_role("dialog", name="Import photo")
        photo_import.get_by_label("JPEG or PNG file").set_input_files(photo)
        expect(photo_import.get_by_alt_text("Optimized portrait")).to_be_visible()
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
        page.get_by_role("button", name="Next results", exact=True).click()
        expect(page_checkbox).not_to_be_checked()
        page_checkbox.check()
        expect(page.get_by_text("26 selected", exact=True)).to_be_visible()
        page.get_by_role("button", name="Previous results", exact=True).click()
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
        page.get_by_role("button", name="Delete recipe", exact=True).click()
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


def test_recipe_catalog_headers_sort_across_pages(local_app, workspace, contracts, sample):
    for index in range(104):
        workspace.recipes.create(contracts.recipe({
            **sample, "id": str(uuid4()), "name": f"Sort recipe {index:03}", "slug": f"sort-recipe-{index:03}",
            "calories": None if index == 103 else index * 10,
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
        page.get_by_label("Items per page").select_option("100")
        expect(names).to_have_count(100)
        calories.get_by_role("button").click()
        expect(calories).to_have_attribute("aria-sort", "ascending")
        expect(names.first).to_have_text("Sort recipe 000")
        expect(table.get_by_role("cell", name="0 kcal", exact=True)).to_be_visible()
        page.get_by_role("button", name="Next results", exact=True).click()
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
        page.get_by_role("button", name="Next results", exact=True).click()
        expect(names).to_have_text([f"Icon {index:03}" for index in range(5, 0, -1)])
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
