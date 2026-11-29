# Cookbook

Cookbook turns manually maintained JSON recipes into printable cookbooks. The local Python backend includes a recipe library, an image optimizer and an HTML-to-PDF renderer. One recipe can occupy several positions in a book.

The classic sheet fits three 210 × 99 mm cards on portrait A4. Photos alternate left, right and left. Each uses a 66 × 99 mm portrait from `assets/img/optimized/`. Difficulty uses five circles.

## Run locally

Use Python 3.12 from the checkout root. On this Windows checkout the prepared interpreter is `.\.venv\Scripts\python.exe`. For a fresh environment, install the pinned packages and a browser.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r docs/requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m src.cli validate examples/recipe.example.json
.\.venv\Scripts\python.exe -m pytest -q
~~~

An installed Chrome or Edge also works. On macOS or Linux, use the interpreter under `.venv/bin/`. The application runs offline after installation.

## Export a card or cookbook

Copy `examples/recipe.example.json` to a working file outside `data/recipes/`, enter your recipe and give it a new UUID (PowerShell's `[guid]::NewGuid()` can generate one). Set a readable slug such as `demo-pancakes` so the saved file starts with that name. Place its original photo under `assets/img/` and register it to get its asset ID.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
$photo = & $python -m src.cli optimize img/original/your-photo.jpg --focus right | ConvertFrom-Json
$photo.asset_id
~~~

The printed ID is the optimized JPEG's filename without `.jpg`. Add it to your JSON file's `images` array as an entry with `"role": "primary"` and that ID as `"asset_id"`. Validate and save the recipe.

~~~powershell
$file = Read-Host 'Path to your recipe JSON'
& $python -m src.cli validate $file
$recipe = & $python -m src.cli create $file | ConvertFrom-Json
~~~

For one trim-size card, run:

~~~powershell
& $python -m src.cli card $recipe.id --out output/card.pdf
~~~

For a three-card A4 sheet, run:

~~~powershell
$book = & $python -m src.cli make-book --title 'Three-card proof' --recipe $recipe.id --copies 3 | ConvertFrom-Json
& $python -m src.cli build $book.id --out output/cookbook.pdf
~~~

Each export writes one PDF to a new filename. Select **Actual size / 100%** for a physical print.

The [backend guide](docs/backend.md) covers commands, data contracts, image processing, recovery and testing. The [architecture](docs/ARCHITECTURE.md), [roadmap](docs/ROADMAP.md), [repository instructions](AGENTS.md) and [recipe schema](schemas/recipe.schema.json) record project decisions. Runtime recipes, source artwork, optimized images, manifests and generated books stay local. The sample in `examples/` is synthetic.
