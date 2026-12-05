<h1 align="center">🍴 Cookbook</h1>

<p align="center"><strong>Turn a recipe collection into printable cards and A4 cookbooks.</strong></p>

<p align="center">
  <a href="#get-started">Get started</a> ·
  <a href="#print-the-demo">Print the demo</a> ·
  <a href="#add-your-own-recipe">Add a recipe</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<p align="center">
  <img src="docs/images/demo-card.png" width="760" alt="The Demo Pancakes PDF card, with a pancake photo, five difficulty circles, an ingredient list, and cooking steps">
</p>

<p align="center"><em>The bundled demo recipe exported as a Classic card</em></p>

Cookbook runs on your computer. You write recipes in plain-text **JSON** files, choose a photo, and run a command to make a PDF. After setup, you can work offline.

| Make | What you get |
| --- | --- |
| **One recipe card** | One 210 × 99 mm PDF with a portrait photo and a five-circle difficulty scale. Long recipes automatically use a 210 × 198 mm card. |
| **An A4 cookbook** | One PDF with three 99 mm slots per portrait page. A double card uses two consecutive slots. Choose the order, reuse a recipe, or repeat an entire selection. |

## Get started

This walkthrough uses **Windows PowerShell** and **Python 3.12**. Run the commands in the same PowerShell window, from the folder that contains `README.md`. [macOS and Linux setup](#macos-and-linux)

### 1. Open the project folder in PowerShell

1. If you need a copy of the project, choose **Code → Download ZIP** on GitHub, then right-click the ZIP in File Explorer and choose **Extract All**. [GitHub download instructions](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)
2. In File Explorer, open the extracted folder that directly contains `README.md`, `docs`, and `src`.
3. Click the File Explorer address bar, type `powershell`, and press **Enter**. This opens a command window in that folder.

Paste each command into that window and press **Enter**. Wait for the prompt to return before continuing.

~~~powershell
Get-Location
~~~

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

## Print the demo

Use the bundled pancakes recipe and photo to make two PDFs. You can paste the commands as written. Run the blocks in order and keep the same PowerShell window open so names such as `$demo` and `$saved` stay available.

### 1. Prepare the sample

`$demo` holds the name of a new, dated folder inside `output`. `New-Item` creates the photo folder, and `Out-Null` hides the directory listing. `Copy-Item` copies the bundled photo there.

~~~powershell
$demo = "output/demo-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Path "$demo/assets/img/original" -ErrorAction Stop | Out-Null
Copy-Item examples/demo-pancakes.jpg "$demo/assets/img/original/demo-pancakes.jpg"
~~~

The next four lines prepare a printable recipe. On the Cookbook commands in this demo, `--workspace $demo` keeps the photo and recipes in the demo folder's own library.

1. `optimize` registers the photo and makes a print-ready copy. `ConvertFrom-Json` lets PowerShell read the returned photo ID through `$photo.asset_id`.
2. `Get-Content` loads a copy of the example recipe into `$recipe`.
3. The `$recipe.images` line sets the optimized photo as the main image.
4. `ConvertTo-Json` and `Set-Content` write the prepared recipe to `recipe.json` in the demo folder.

~~~powershell
$photo = .\.venv\Scripts\python.exe -m src.cli --workspace $demo optimize img/original/demo-pancakes.jpg | ConvertFrom-Json
$recipe = Get-Content examples/recipe.example.json -Raw -Encoding UTF8 | ConvertFrom-Json
$recipe.images = @(@{ asset_id = $photo.asset_id; role = 'primary' })
$recipe | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 "$demo/recipe.json"
~~~

### 2. Save the recipe and export both PDFs

`validate` checks the prepared file. When `asset_issues` is empty, `create` saves the recipe so Cookbook can look it up by its ID.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli --workspace $demo validate "$demo/recipe.json"
$saved = .\.venv\Scripts\python.exe -m src.cli --workspace $demo create "$demo/recipe.json" | ConvertFrom-Json
~~~

`card` exports one card. For this automated demo, `make-book` saves a book in the demo folder, and `--copies 3` places the demo recipe three times. `build` turns that saved book into one A4 PDF. On both export commands, `--out` gives the PDF its filename.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli --workspace $demo card $saved.id --out "$demo/card.pdf"
$demoBook = .\.venv\Scripts\python.exe -m src.cli --workspace $demo make-book --title 'Demo pancakes' --recipe $saved.id --copies 3 | ConvertFrom-Json
.\.venv\Scripts\python.exe -m src.cli --workspace $demo build $demoBook.id --out "$demo/sheet.pdf"
~~~


## Add your own recipe

These commands use your regular recipe library in `data/recipes/`. The demo used its own library through `--workspace`.

### 1. Make a recipe file

Run these commands in PowerShell. The first generates a **UUID**, the unique ID for your recipe. The remaining lines set the save path and display it alongside the ID.

~~~powershell
$recipeId = [guid]::NewGuid().ToString()
$recipeFile = "data/recipes/lemon-pasta--$recipeId.json"
$recipeFile
~~~

Open `examples/recipe.example.json` in Notepad or another plain-text editor. Paste the printed ID between the quotes after `"id":` and use **File → Save As** to save your new recipe at the printed path inside the project folder. In Notepad, choose **All files** and **UTF-8**. You can replace `lemon-pasta` with your own short label in the second command before saving. Keep the same UUID in the filename and inside the recipe.

| In the recipe file | What to enter |
| --- | --- |
| `name`, `slug`, `description` | The title, a short label for the saved filename such as `lemon-pasta`, and an optional description. |
| `ingredients` | One entry per ingredient in the order you want it printed. `original_text` is the line shown on the card. |
| `instructions` | One `text` entry for each cooking step, in order. |
| `classification.category` | A lowercase category such as `salad`, or `null` if unknown. |
| `difficulty`, `servings` | Use a whole number from 1 to 5 for difficulty or `null` for unrated. Scale ingredient quantities and display text to `servings: 1`. |
| `time`, `calories` | Enter the source's total time in minutes and the calories in kcal for one serving. Use `null` for unknown values. |
| `dietary` | Include `vegetarian`, `vegan`, `gluten_free` and `dairy_free` as `true`, `false` or `null`. The registered leaf appears when `vegetarian` is `true`. |
| `notes` and other sample details | Notes are for your recipe file. Use `null` where a field allows an unknown value and `[]` for an empty list. Keep `"status": "draft"` as you work. |

Keep the field names from the example. JSON uses double quotes around text and commas *between* items. The recipe validator points to fields that need attention. [Example recipe](examples/recipe.example.json) · [Recipe format](schemas/recipe.schema.json)

### 2. Attach a photo

Copy a JPEG into `assets/img/original/` and name the copy `my-photo.jpg`. `optimize` looks inside `assets/`, so the path in the command starts with `img/`. The `--focus` option tells Cookbook which part to keep in a tall crop. It accepts `left`, `center`, or `right`.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli optimize img/original/<PHOTO.jpg> --focus center
~~~

In your recipe, replace the `"images": [],` line with this block. Replace `PASTE_ASSET_ID_HERE` with the returned `asset_id` value, leaving the quotes in place.

~~~json
"images": [
  {
    "asset_id": "<PASTE_ASSET_ID_HERE>",
    "role": "primary"
  }
],
~~~

### 3. Check and export

Run `validate` first and look for `"asset_issues": []`. Cookbook reads your saved recipe directly from `data/recipes/`. In the same PowerShell window, run `card` to export it by ID. If `output/my-card.pdf` already exists, choose a new filename after `--out`.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli validate $recipeFile
.\.venv\Scripts\python.exe -m src.cli card $recipeId --out output/cards/<CARD>.pdf
~~~

## Assemble and print a cookbook

Open your cookbook JSON file under `data/cookbooks/` in a plain-text editor. In `entries`, put the recipe IDs in the order you want them printed. Repeat an ID to print that recipe again. Keep the book's `id` when you edit it. The PDF uses the `title` inside the file.

<details>
<summary>Find a recipe ID or start a new cookbook file</summary>

Run `list` in PowerShell from the project folder. This example finds recipes whose names contain `salad` and shows up to ten matches. Copy each recipe's `id` from the results.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli list --query 'salad' --limit 10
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

</details>

Save the JSON and run this one command from the project folder. Replace the path after `build` with the exact path to your cookbook file. `--out` names the PDF. Choose a new PDF filename for each export.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli build "data/cookbooks/kitchen-favorites.json" --out "output/books/kitchen-favorites.pdf"
~~~

`build` uses the latest saved version of every recipe. Keep the exported PDF when you want to reprint that exact version.

In your PDF viewer's print dialog, choose **Actual size** or **100%**. For a cookbook on A4 paper, choose **A4** and **Portrait**. A regular card measures **210 × 99 mm** and a double card measures **210 × 198 mm**. The layout reaches the edges of the sheet, so use borderless A4 or print at 100% on larger paper and trim if your printer has margins.

## Edit a saved recipe

To edit a draft, open its JSON file in `data/recipes/`. Edit and save that file, keeping its ID and filename. When PowerShell asks for the path, enter it relative to the project folder, starting with `data/recipes/`. `validate` checks the saved file.

~~~powershell
$recipeFile = Read-Host 'Enter the recipe file path'
.\.venv\Scripts\python.exe -m src.cli validate $recipeFile
~~~

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `py` opens the Store, is unrecognized, or can't find 3.12 | Install the Python Install Manager, reopen PowerShell, and follow [step 2](#2-set-up-python). If `python --version` already shows 3.12, you can use `python -m venv .venv` to create the environment. |
| `No module named 'src'` or the requirements file can't be found | Run `Get-Location`. Open PowerShell in the folder that holds `README.md`, `src`, and `docs`. |
| `No module named ...` for an installed package | Re-run the package installation in [step 3](#3-install-the-packages-and-pdf-browser), then use the Python executable under `.venv`. |
| `cannot start Chromium` | Run the Chromium install command in [step 3](#3-install-the-packages-and-pdf-browser). To select an installed browser, add `--browser-channel chrome` or `--browser-channel msedge` at the end of the `card` or `build` command. |
| Invalid JSON or a specific recipe field is flagged | Check the field named in the error. Look for missing quotes or commas, and compare the entry with the [example recipe](examples/recipe.example.json). |
| `validate` flags `classification.category` | Use a lowercase key such as `"salad"`, or `null` if unknown. The category is library metadata. You can export the card or cookbook while fixing the category separately. |
| A primary photo is missing | Check for a single `primary` entry in `images` and copy the exact ID returned by `optimize`. If the optimized image is missing, rerun `optimize` with the same original and crop settings. |
| `choose a new PDF file` | Give `--out` a new name ending in `.pdf`, such as `output/card-v2.pdf`. |
| `Print overflow` | The recipe exceeded the double card at 9 pt. The error names the recipe and the sections to review. |
| A Windows file error shows a very long path | Try putting the project in a shallower folder. For tests, use the short scratch folder in [Project checks](#project-checks). |

## Where Cookbook keeps your files

| Folder or file | Contents |
| --- | --- |
| `data/recipes/` | Your saved recipe JSON files, named with their IDs. |
| `data/cookbooks/` | Saved book titles and ordered lists of recipe IDs. |
| `assets/img/original/` | Original photos that you copy into the project. |
| `assets/img/optimized/` and `assets/manifest.json` | Print-ready portraits and the index connecting photo IDs to files. |
| `output/` | Your exported PDFs and separate demo folders. |

To back up your library, copy `data/` and `assets/` together. Keep any final PDFs you want to reprint. Keep private recipes, original photos, and generated PDFs out of Git commits.

## Project checks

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
| [Backend guide](docs/backend.md) | The full command reference, asset handling, and print details. |
| [Architecture](docs/ARCHITECTURE.md) | How the recipe library, photo storage, and renderer fit together. |
| [Roadmap](docs/ROADMAP.md) | Project status and plans for a graphical editor, covers, and contents pages. |
| [Repository instructions](AGENTS.md) | Development, testing, and data-handling conventions. |
