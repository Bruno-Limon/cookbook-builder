# Cookbook

Cookbook turns a selected recipe card in a native-text PDF into a reviewable JSON draft and a printable cookbook. The local Python backend includes a versioned recipe library, an image optimizer and an HTML-to-PDF renderer. One recipe can occupy several positions in a book.

The classic sheet fits three 210 × 99 mm cards on portrait A4. Photos alternate left, right and left. Each uses a 66 × 99 mm portrait from `assets/img/optimized/`. Difficulty uses five circles.

## Run locally

Use Python 3.12 from the checkout root. On this Windows checkout the prepared interpreter is `.\.venv\Scripts\python.exe`. For a fresh environment, install the pinned packages and a browser.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m src.cli validate examples/recipe.example.json
.\.venv\Scripts\python.exe -m pytest -q
~~~

An installed Chrome or Edge also works. On macOS or Linux, use the interpreter under `.venv/bin/`. The application runs offline after installation.

## Make a three-card proof

Use a portrait A4 reference PDF with selectable text, a recipe heading and two bulleted columns. Place the original photo in an `assets/img/` collection. The importer matches a title to its filename and reports ambiguous matches. These PowerShell commands select the first card, crop toward the right of the photo and repeat the resulting recipe three times.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
$pdf = Read-Host 'Path to the reference PDF'
& $python -m src.cli stage-pdf $pdf --page 1 --card 1 --language en --focus right --dry-run
$stage = & $python -m src.cli stage-pdf $pdf --page 1 --card 1 --language en --focus right | ConvertFrom-Json
Get-Content -Encoding utf8 (Join-Path $stage.stage_directory 'draft.json')
$recipe = & $python -m src.cli commit $stage.stage_key | ConvertFrom-Json
$book = & $python -m src.cli make-book --title 'Three-card proof' --recipe $recipe.id --copies 3 | ConvertFrom-Json
& $python -m src.cli build $book.id --out (Join-Path 'output/pdf' $book.id)
~~~

Open `cookbook.pdf` for the A4 sheet, `first-card.pdf` for the trim-size card or `preview.html` for the offline browser proof. The same directory contains `edition.json` with input revisions, asset checksums, fonts and measured layout. Select **Actual size / 100%** for a physical print.

The [backend guide](docs/backend.md) covers commands, data contracts, image processing, recovery and testing. The [architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md), [repository instructions](AGENTS.md) and [recipe schema](schemas/recipe.schema.json) record project decisions. Runtime recipes, source artwork, optimized images, manifests and generated books stay local. The sample in `examples/` is synthetic.
