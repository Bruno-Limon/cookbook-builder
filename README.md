<h1 align="center">🍴 Cookbook</h1>

<p align="center"><strong>Turn a recipe collection into printable cards and A4 cookbooks.</strong></p>

<p align="center">
  <a href="#open-the-web-app">Open the web app</a> ·
  <a href="#get-started">Set up the CLI</a> ·
  <a href="#add-recipes">Add a recipe</a> ·
  <a href="#explore-recipe-analytics">Explore analytics</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<p align="center">
  <img src="docs/images/demo-card.png" width="760" alt="The Demo Pancakes PDF card, with a pancake photo, five difficulty circles, an ingredient list, and cooking steps">
</p>

<p align="center"><em>The bundled demo recipe exported as a Classic card</em></p>

Cookbook runs on your computer. Use the **web app** to edit recipes and see their cards, manage libraries and artwork, arrange cookbooks, and explore your collection. The command-line interface works with the same JSON files and print templates. After setup, you can work offline.

| Make | What you get |
| --- | --- |
| **One recipe card** | One 210 × 99 mm or 210 × 198 mm PDF with a portrait photo and a five-circle difficulty scale. Automatic sizing uses the larger card when the recipe needs it. |
| **An A4 cookbook** | One PDF with three 99 mm slots per portrait page. A double card uses two consecutive slots. Choose the order, reuse a recipe, or repeat an entire selection. |
| **Recipe library analytics** | Interactive charts and tables for the whole library or a filtered selection in **Visualizations** and the Jupyter notebook. |

# Open the web app

Follow the [web app setup guide](docs/web-app.md#set-up-on-windows) to install the Python packages and build the frontend. Then run this command in PowerShell from the project folder.

~~~powershell
.\.venv\Scripts\python.exe -m src.web
~~~

Open [Cookbook](http://127.0.0.1:8765/) while the command is running. The app opens the current workspace and starts in **Recipes**. The guide covers each screen, asset imports, printing, backups, and troubleshooting. [Web app guide](docs/web-app.md)

## Reload the web app

- **New icons or flags.** Under `assets/spaces/<id>/`, copy a PNG or JPEG into `img/optimized/icons/` or `img/optimized/flags/`. Use `default` for the Default space. Choose **Refresh assets** in Assets or the recipe picker. For example, name a national flag `IT.png` and a regional flag `IT_Piemonte.png`. Save your edits and reload with **Ctrl+R** to refresh an open preview.
- **Changes under `web/`.** From the project folder run the command below to rebuild the browser interface, then reload the tab. If PowerShell cannot find pnpm, complete the [Node.js and pnpm setup](docs/web-app.md#set-up-on-windows) and reopen your terminal.
- **Python, schema, or print-template changes.** Press **Ctrl+C** in the same terminal that is running Cookbook. Restart it with `.\.venv\Scripts\python.exe -m src.web` and any startup options you used before. Then reload the tab. If Windows reports **port 8765 is already in use** and you cannot find that terminal, use the [port recovery commands](docs/web-app.md#restart-when-port-8765-is-in-use).

~~~powershell
pnpm.cmd --dir web build
~~~

For changes that touch the frontend and backend, rebuild, restart, and then reload the tab. [Reload and restart guide](docs/web-app.md#reload-the-app)

# Get started

This walkthrough uses **Windows PowerShell** and **Python 3.12**. Run the commands in the same PowerShell window, from the folder that contains `README.md`

### 1. Open the project folder in PowerShell

1. If you need a copy of the project, choose **Code → Download ZIP** on GitHub, then right-click the ZIP in File Explorer and choose **Extract All**. [GitHub download instructions](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)
2. In File Explorer, open the extracted folder that directly contains `README.md`, `docs`, and `src`.
3. Click the File Explorer address bar, type `powershell`, and press **Enter**. This opens a command window in that folder.

### 2. Set up Python

If this copy already has a working `.venv` folder, you can go to step 3. Otherwise, check for Python 3.12.

~~~powershell
py -3.12 --version
~~~

If it prints `Python 3.12.x` (where `x` is a patch number), continue below. If PowerShell can't find Python 3.12, download and open the **Python Install Manager** for Windows. [Python downloads](https://www.python.org/downloads/windows/)

Reopen PowerShell in the project folder after installing the manager. Run `py install 3.12` to download Python 3.12, then repeat the version check.

~~~powershell
py install 3.12
~~~

Now create the **virtual environment**. The `venv` command makes a `.venv` folder that keeps Cookbook's Python packages together. Later commands use its Python directly.

~~~powershell
py -3.12 -m venv .venv
~~~

### 3. Install the packages and PDF browser

`pip install -r` reads the package list in `docs/requirements.txt` and installs those versions into `.venv`. This step needs internet access.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r docs/requirements.txt
~~~

Cookbook uses a browser in the background to turn the card layout into a PDF. The next command downloads Chromium. If you already have Google Chrome or Microsoft Edge installed, you can try printing with that browser first. Cookbook tries them automatically when Chromium is unavailable. [Playwright browser setup](https://playwright.dev/python/docs/browsers)

~~~powershell
.\.venv\Scripts\python.exe -m playwright install chromium
~~~

### 4. Check the setup

`-m src.cli` starts Cookbook's command-line interface. `validate` reads the sample recipe and checks its fields. A successful response includes `"status": "draft"` and `"asset_issues": []`.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli validate examples/recipe.example.json
~~~

# Add recipes

These commands use your regular recipe library in `data/recipes/`. The demo used its own library through `--workspace`.

### 1. Make a recipe file

Run these commands in PowerShell. The first generates a **UUID**, the unique ID for your recipe. The remaining lines set the save path and display it alongside the ID.

~~~powershell
$recipeId = [guid]::NewGuid().ToString()
$recipeFile = "data/recipes/<RECIPE-NAME>--$recipeId.json"
$recipeFile
~~~

Open `examples/recipe.example.json` in Notepad or another plain-text editor. Paste the printed ID between the quotes after `"id":` and use **File → Save As** to save your new recipe at the printed path inside the project folder. In Notepad, choose **All files** and **UTF-8**. Replace `<RECIPE-NAME>` with your own short label in the second command before saving. Keep the same UUID in the filename and inside the recipe.

| In the recipe file | What to enter |
| --- | --- |
| `name`, `slug`, `description` | The title, a short label for the saved filename such as `lemon-pasta`, and an optional description. |
| `ingredients` | One entry per ingredient in print order. Enter `quantity` in grams, or use an explicit `unit` such as `piece` or `clove`. The linked food's unit weight supplies grams for nutrition. Optional `grams_override` records the total measured weight of the line. `original_text` is the line shown on the card. |
| `instructions` | One `text` entry for each cooking step, in order. |
| `classification.category` | A lowercase category such as `salad`, or `null` if unknown. |
| `classification.course` | A list containing the course for print, such as `["appetizer"]`. See [Course colors and assignments](#course-colors-and-assignments). |
| `difficulty`, `servings` | Use a whole number from 1 to 5 for difficulty or `null` for unrated. Scale ingredient quantities and display text to `servings: 1`. |
| `time`, `calories` | Enter the source's total time in minutes. Enter a manual kcal override for the recipe, or use `null` to calculate calories from its ingredient amounts. |
| `dietary` | Include `vegetarian`, `vegan`, `gluten_free` and `dairy_free` as `true`, `false` or `null`. The registered leaf appears when `vegetarian` is `true`. |
| `notes` and other sample details | Notes are for your recipe file. Use `null` where a field allows an unknown value and `[]` for an empty list. Keep `"status": "draft"` as you work. |

Keep the field names from the example. JSON uses double quotes around text and commas *between* items. The recipe validator points to fields that need attention. [Example recipe](examples/recipe.example.json) · [Recipe format](schemas/recipe.schema.json)

### 2. Attach a photo

Copy a JPEG into `assets/img/original/` and name the copy `my-photo.jpg`. `optimize` looks inside `assets/`, so the path in the command starts with `img/original`. The `--focus` option tells Cookbook which part to keep in a tall crop. It accepts `left`, `center`, or `right`.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli optimize img/original/<PHOTO-NAME>.jpg --focus center
~~~

In your recipe, replace the `"images": [],` line with this block. Replace `PASTE_ASSET_ID_HERE` with the returned `asset_id` value, leaving the quotes in place.

~~~json
"images": [
  {
    "asset_id": "<PASTE_ASSET_ID_HERE>"
  }
],
~~~

Use one entry in `images` for the printed photo, or an empty list for a recipe without a photo.

### 3. Check and export

Run `validate` with the recipe ID and look for `"asset_issues": []`. In the same PowerShell window, use that ID with `card` to export the recipe. A successful export replaces an existing PDF at the `--out` path.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli validate $recipeId
.\.venv\Scripts\python.exe -m src.cli card $recipeId --out output/cards/<CARD-NAME>.pdf
~~~

You can also pass a JSON file path to `validate` to check a recipe before adding it to the library.

# Assemble and print a cookbook

### Select recipes with filters

These options work with both `list` and `make-book`. Each recipe must match every filter you supply. With `--all`, skip the filters.

| Filter | Example | What it selects |
| --- | --- | --- |
| `--all` | `--all` | Every saved recipe. This is also the default for `list`. |
| `--query TEXT` | `--query 'salad'` | Recipe names containing the text, ignoring case. |
| `--country CODE` | `--country IT` | An origin with the given two-letter country code. |
| `--region REGION` | `--region "Valle d'Aosta"` | An exact origin region, ignoring case. |
| `--category CATEGORY` | `--category appetizer` | An exact category, ignoring case. |
| `--difficulty 1-5` | `--difficulty 2` | The exact difficulty rating out of five. |
| `--vegetarian [true or false]` | `--vegetarian` | Recipes marked vegetarian. |
| `--vegan [true or false]` | `--vegan false` | Recipes explicitly marked as non-vegan. |
| `--gluten-free [true or false]` | `--gluten-free true` | Recipes marked gluten-free. |
| `--dairy-free [true or false]` | `--dairy-free true` | Recipes marked dairy-free. |
| `--time-gt MINUTES` | `--time-gt 10` | Total time greater than 10 minutes. |
| `--time-lt MINUTES` | `--time-lt 30` | Total time less than 30 minutes. |
| `--calories-gt KCAL` | `--calories-gt 200` | Stored calories greater than 200 kcal. |
| `--calories-lt KCAL` | `--calories-lt 450` | Stored calories less than 450 kcal. |

Country matching ignores case. If you give both a country and a region, the same origin entry must match both. Each dietary flag accepts `true` or `false` and means `true` when used alone. Recipes with an unknown dietary value, time, or calorie count are excluded when you filter on that field. Time and calorie bounds exclude the endpoints.

| Command | Option | Example | What it does |
| --- | --- | --- | --- |
| `list` | `--offset N` | `--offset 10` | Skip the first ten matches. |
| `list` | `--limit N` | `--limit 10` | Show up to ten matches after any offset. |
| `make-book` | `--title TITLE` | `--title 'Veneto appetizers'` | Set the cookbook title. Required. |
| `make-book` | `--recipe UUID` | `--recipe 550e8400-e29b-41d4-a716-446655440000` | Choose a saved recipe by ID. Replace the example ID with one from `list`. Repeat the option to set the print order. |
| `make-book` | `--copies N` | `--copies 2` | Repeat the entire selection twice. Defaults to one copy. |

For `make-book`, pick one way to select recipes. Use `--all`, one or more filters, or explicit `--recipe` IDs. A filtered cookbook includes all matches in the same order as the unpaginated `list` results.

Run `list` to preview the matching recipe IDs. Pass the same filters to `make-book` to save those recipes as a cookbook. A book titled `Veneto appetizers` is saved as `data/cookbooks/veneto-appetizers--<uuid>.json`. Use the returned cookbook ID to export the PDF. If a recipe has no available portrait, the cookbook prints it with a blank photo area.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli list --country IT --category appetizer --region Veneto
$book = .\.venv\Scripts\python.exe -m src.cli make-book --title '<COOKBOOK TITLE>' --country IT --category appetizer --region Veneto | ConvertFrom-Json
.\.venv\Scripts\python.exe -m src.cli build $book.id --out output/books/veneto-appetizers.pdf
~~~

Use `--all` to save a cookbook with every recipe in the library.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli make-book --title 'All recipes' --all | ConvertFrom-Json
~~~

You can combine region, difficulty, dietary flags, time, and calories with country and category. For example, `--region Sicily --vegetarian true --time-lt 30` selects vegetarian Sicilian recipes that take less than 30 minutes. See the [full filter reference](docs/backend.md#recipe-selection).

You can also bundle filters into a single definition, e.g.

~~~powershell
$filters = @('--country', 'IT', '--category', 'appetizer', '--region', 'Veneto')
.\.venv\Scripts\python.exe -m src.cli list @filters
$book = .\.venv\Scripts\python.exe -m src.cli make-book --title 'Veneto appetizers' @filters | ConvertFrom-Json
.\.venv\Scripts\python.exe -m src.cli build $book.id --out output/books/veneto-appetizers.pdf
~~~

# Course colors and assignments

By default, the classic template uses the first entry in `classification.course` to color the title accent, difficulty circles, bullets, and the 2.4 mm strip at the outside trim edge. The strip sits beside the text, on the left for a right-side photo and on the right for a left-side photo. Recipes with an empty list or a course outside the palette use orange by default.

In the recipe editor, choose **Custom color** to set one card's accent, or **Edit course colors** to change the workspace palette. Web and CLI PDFs use the saved colors. [Card design workflow](docs/web-app.md#design-a-recipe-card)

To change automatic course assignments, edit `COURSE_BY_CATEGORY` in [`src/course_settings.py`](src/course_settings.py). For example, change `"soup": "first-course"` to `"soup": "appetizer"` to assign soups to the appetizer course. Use a course key from `COURSE_COLORS`.

Run the first command to see how many saved recipes would change. Run the second to write the assignments.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli assign-courses --dry-run
.\.venv\Scripts\python.exe -m src.cli assign-courses
~~~

`assign-courses` replaces `classification.course` with a one-item list for each recipe whose category is in the mapping. It reports categories outside the mapping under `unmapped`. To set an individual recipe's course, edit its list directly. Reapplying the default mapping sets that recipe back to its category's mapped course.

# Print in another language

Run `card` or `build` with `--language` and a two-letter lowercase code such as `it`, `en`, `es`, `de`, or `fr`. Omit the option to print each recipe in its original wording. When the requested code matches a recipe's `language`, the command uses the original wording for that recipe.

Run these commands from the project folder. The first uses the saved ID for Acciughe al verde. For the second, substitute your cookbook JSON path or its UUID.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli card fe8310f3-215e-422b-a456-e53c6b1fdc9b --language it --out output/cards/acciughe-al-verde-it.pdf
.\.venv\Scripts\python.exe -m src.cli build data/cookbooks/your-book.json --language it --out output/books/your-book-it.pdf
~~~

The export stops if a selected recipe is missing text for the requested language. The error lists which recipe files and fields need attention. For example, `ingredients[0].translations.it.display_text` points to the printable Italian wording for the first ingredient. A cookbook reports all recipes with missing text in the selection.

### Add a translation to a recipe

Open the existing recipe JSON in `data/recipes/` and add a `translations` object at each level shown below. Leave the recipe's `language` set to the language of its original text.

| Where to add it | Example for Italian |
|---|---|
| At the top level, for the title and any description | `"translations": {"it": {"name": "Acciughe al verde", "description": "Acciughe sotto sale…"}}` |
| Inside each ingredient, for the whole line printed on the card | `"translations": {"it": {"display_text": "3/4 di spicchio d’aglio"}}` |
| Inside each step in `instructions` | `"translations": {"it": {"text": "Sciacqua le acciughe, diliscale e asciugale."}}` |

If the recipe has ingredient or step groups, add their labels once under the top-level `translations.it.group_labels`, for example `"group_labels": {"Marinade": "Marinata"}`. For named origin regions use `translations.it.region_labels`, for example `"region_labels": {"Piedmont": "Piemonte"}`. Use the original group or region spelling as the key. To add another language, add its code alongside `it` in the relevant objects.

Run `validate` to check the edited recipe JSON, then use `card --language it` to check that the Italian text is complete and fits the card. The same recipe file supplies the quantities, photos, and step order for every language.

# Manage output quality

Use with src.cli `build` or `card`

| `--photo-resolution` | Maximum pixels | Approx. PPI on a regular card |
|---|---:|---:|
| `low` | 480 × 720 | 185 |
| `medium` | 640 × 960 | 246 |
| `high` | 800 × 1200 | 308 |

Use either a preset or a custom target like `--ppi` 200. Both preserve the 2:3 ratio, and smaller photos keep their native dimensions. `--jpeg-quality` accepts 1–95 independently. Resized JPEGs default to 88.

~~~powershell
$book = .\.venv\Scripts\python.exe -m src.cli make-book --title 'all' --all | ConvertFrom-Json
.\.venv\Scripts\python.exe -m src.cli build $book.id --photo-resolution low --jpeg-quality 85 --out output/books/all.pdf
~~~

# Edit the cookbook JSON by hand

Open your cookbook JSON file under `data/cookbooks/` in a plain-text editor. In `entries`, put the recipe IDs in the order you want them printed. Repeat an ID to print that recipe again. Keep the book's `id` when you edit it. The PDF uses the `title` inside the file.

### Find a recipe ID or start a new cookbook file

Run `list` in PowerShell from the project folder. This example finds recipes whose names contain `salad` and shows up to 50 matches. Copy each recipe's `id` from the results.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli list --query 'salad' --limit 50
~~~

For a new cookbook, save a plain-text UTF-8 file such as `data/cookbooks/kitchen-favorites.json`. Use `[guid]::NewGuid().ToString()` in PowerShell to generate the book's own ID. Replace the three placeholders below with that ID and two recipe IDs.

~~~json
{
  "id": "PASTE_NEW_BOOK_ID_HERE",
  "title": "Kitchen favorites",
  "entries": [
    "PASTE_FIRST_RECIPE_ID_HERE",
    "PASTE_SECOND_RECIPE_ID_HERE"
  ]
}
~~~

Save the JSON and run these commands from the project folder. When prompted, enter the cookbook's `id` from its JSON file. `--out` names the PDF to write or replace.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli build $bookId --out output/books/kitchen-favorites.pdf
~~~

`build` uses the latest saved version of every recipe. You can also give it a JSON file path to select a specific cookbook file. Keep the exported PDF when you want to reprint that exact version.

In your PDF viewer's print dialog, choose **Actual size** or **100%**. For a cookbook on A4 paper, choose **A4** and **Portrait**. A regular card measures **210 × 99 mm** and a double card measures **210 × 198 mm**. The layout reaches the edges of the sheet, so use borderless A4 or print at 100% on larger paper and trim if your printer has margins.

# Explore recipe analytics

Run these commands from the project folder in PowerShell after creating `.venv`. The first installs the optional notebook packages into that environment. The second opens the notebook in JupyterLab.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r docs/requirements-notebook.txt
.\.venv\Scripts\python.exe -m jupyterlab notebooks/recipe_library_analytics.ipynb
~~~

Select **Run → Run All Cells**. The first table shows the selection size and how many recipes have recorded time, calories, photo references, or translations. Edit **Selection** and run the notebook again to compare a subset. See the [analytics guide](docs/analytics.md) for all views and the Python API.

# Troubleshooting

| What you see | What to do |
| --- | --- |
| `py` opens the Store, is unrecognized, or can't find 3.12 | Install the Python Install Manager, reopen PowerShell, and follow [step 2](#2-set-up-python). If `python --version` already shows 3.12, you can use `python -m venv .venv` to create the environment. |
| `No module named 'src'` or the requirements file can't be found | Run `Get-Location`. Open PowerShell in the folder that holds `README.md`, `src`, and `docs`. |
| `No module named ...` for an installed package | Re-run the package installation in [step 3](#3-install-the-packages-and-pdf-browser), then use the Python executable under `.venv`. |
| `cannot start Chromium` | Run the Chromium install command in [step 3](#3-install-the-packages-and-pdf-browser). To select an installed browser, add `--browser-channel chrome` or `--browser-channel msedge` at the end of the `card` or `build` command. |
| Invalid JSON or a specific recipe field is flagged | Check the field named in the error. Look for missing quotes or commas, and compare the entry with the [example recipe](examples/recipe.example.json). |
| `validate` flags `classification.category` | Use a lowercase key such as `"salad"`, or `null` if unknown. The category is library metadata. You can export the card or cookbook while fixing the category separately. |
| `missing 'it' translation` | Open the recipe files listed in the error and add the indicated fields. Use [Print in another language](#print-in-another-language) for examples. |
| The card photo is missing | Check the entry in `images` and use the exact ID returned by `optimize`. If the optimized image is missing, rerun `optimize` with the same original and crop settings. |
| `Print overflow` | The recipe exceeded the double card at the fixed text sizes. The error names the recipe and the sections to review. |
| A Windows file error shows a very long path | Try putting the project in a shallower folder. For tests, use the short scratch folder in [Project checks](#project-checks). |

# Where Cookbook keeps your files

| Folder or file | Contents |
| --- | --- |
| `data/recipes/` | Your saved recipe JSON files, named with their IDs. |
| `data/cookbooks/` | Saved book titles and ordered lists of recipe IDs. |
| `data/recipes/<library name>/` | One folder per named library. **All recipes** saves directly in `data/recipes/` and browses both root and library recipes. |
| `notebooks/recipe_library_analytics.ipynb` | Interactive local report on saved recipes. |
| `assets/img/original/` | Original photos that you copy into the project. |
| `assets/img/optimized/` and `assets/manifest.json` | Print-ready portraits and the index connecting photo IDs to files. |
| `output/` | Your exported PDFs and separate demo folders. |

To back up your library, copy `data/` and `assets/` together. Keep any final PDFs you want to reprint. Keep private recipes, original photos, and generated PDFs out of Git commits.

# Project checks

Run these from the project folder. `pip check` checks that the installed packages agree on their requirements. `pytest` checks recipe validation, storage, and PDF output. It uses a fresh test folder under `output` to keep scratch paths short on Windows.

~~~powershell
.\.venv\Scripts\python.exe -m pip check
$testFolder = "output/pytest-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
.\.venv\Scripts\python.exe -m pytest -q --basetemp $testFolder
~~~

To see all Cookbook commands and their options, start with `--help`. Put `--help` after a command such as `card` to see its options.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli --help
.\.venv\Scripts\python.exe -m src.cli card --help
~~~

## Documentation

| Read | For |
| --- | --- |
| [Web app guide](docs/web-app.md) | Setup, screen-by-screen workflows, local API, and recovery. |
| [Backend guide](docs/backend.md) | The full command reference, asset handling, and print details. |
| [Analytics guide](docs/analytics.md) | Notebook setup, chart inventory, counting rules, and the Python API. |
| [Architecture](docs/ARCHITECTURE.md) | How the recipe library, photo storage, and renderer fit together. |
| [Roadmap](docs/ROADMAP.md) | Project status, print review, and plans for covers and contents pages. |
| [Repository instructions](AGENTS.md) | Development, testing, and data-handling conventions. |
