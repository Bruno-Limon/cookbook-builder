# Backend and print workflow

The CLI composes a local recipe library, an asset store and a cookbook builder. The first supported source is a portrait A4 PDF exported from the three-card presentation layout. An operator selects a page and card, inspects the extracted draft, commits it and builds a proof. The [README](../README.md) has a runnable example.

## Commands

Run `python -m src.cli --help` from the checkout. Put the optional `--workspace DIRECTORY` before the command to use a separate library. Schemas and templates come from the application checkout. Paths in recipes and asset manifests remain portable.

| Command | Behavior |
| --- | --- |
| `stage-pdf FILE --page 1 --card 1 --dry-run` | Report counts, source fingerprint, image candidates, warnings, skipped positions and duplicate candidates. Leaves the workspace untouched. Page and card numbers start at one. |
| `stage-pdf FILE [--language en] [--photo img/collection/name.png] [--focus right]` | Save an isolated candidate and report under the returned stage directory. The source hash, position and intake options identify repeat attempts. |
| `commit STAGE_KEY` | Revalidate the draft, verify expected asset bytes, prepare derivatives and create revision 1. Repeating the same source returns the existing recipe. A distinct source with the same title requires an explicit `--allow-same-title` decision. |
| `optimize STAGE_KEY` | Regenerate missing derivatives using the original staged asset plan. Detects conflicting files or a changed original. |
| `validate FILE` | Check the v2 contract and semantic rules. Drafts can return `asset_issues`. Unresolved references on a reviewed or published record cause an error. |
| `create FILE` | Store a new v2 record with the supplied UUID and initial revision 1. The repository assigns UTC timestamps. |
| `list [--query TEXT] [--offset N] [--limit N]` | List a deterministic page of records. The query searches recipe names case-insensitively. |
| `get UUID [--out NEW_FILE]` | Read the current record or export it to a new UTF-8 interchange file. |
| `update FILE --expected-revision N` | Validate the edited record and compare revisions under the write lock. Successful updates preserve the UUID and creation time and increment the revision. |
| `migrate-v1 FILE --out NEW_FILE` | Validate against the archived v1 contract and write a separate v2 copy. Preserves identity, revision, ordering, nulls and timestamps. |
| `make-book --title TITLE --recipe UUID [--recipe UUID ...] [--copies N]` | Save the selection in order, pin current revisions and repeat the entire sequence N times. The result contains the book UUID. |
| `build BOOK_UUID --out NEW_DIRECTORY [--browser-channel chrome]` | Render one trim-size card, the complete paginated book, an offline HTML preview and an edition receipt. Accepts an installed Chrome, Edge or Playwright Chromium. |

Commands return JSON. Expected validation, revision, input and rendering failures write an error to stderr and return exit code 2. The repository also exposes revision-checked deletion for application code. The CLI covers the create, inspect, edit, export and proof workflows.

## Extraction and editorial review

The [PDF adapter](../src/importers/card_pdf.py) reads native word positions. It identifies the title, joins wrapped description and instruction lines and reconstructs the two bullet columns separately. The following card's heading bounds the previous card when wording extends across nominal trim. It rejects missing headings, unmapped text glyphs and ambiguous column structure. The report distinguishes positions outside the requested selection from an unreadable selection.

The importer reads colored vector paths to recover a three- or five-circle score. It records the observed score and scale separately from the current difficulty. Missing or ambiguous marks yield null. Small images in the rating row become ordered source-symbol references. Their meaning stays open until someone verifies the legend.

The draft retains the source basename, SHA-256, one-based page and card, and extracted text with line breaks. Each ingredient also retains its complete original wording. The initial parser separates an explicit scalar amount and recognized unit. Complex quantities and unrecognized units remain available in the wording for review. An operator supplies the content language. Servings, times, origin, authorship, rights and dietary declarations can remain unknown.

The adapter limits PDFs to 24 MiB and 30 pages, checks page geometry and the selected page's text count, and bounds decoded source symbols. The local workflow handles selectable reference PDFs and JSON interchange. Scanned pages, arbitrary magazine layouts, uploaded documents and native PPTX batch ingestion require separate adapters.

## Records, storage and recovery

The [recipe contract](../schemas/recipe.schema.json) uses JSON Schema Draft 2020-12. Interchange enters through `Contracts.recipe`, which runs the portable schema with format checking before constructing an immutable Pydantic domain record. Semantic checks include quantity range ordering, UTC timestamp ordering, language and country codes, primary-image requirements and duplicate references. Application services resolve the referenced optimized media. Publication requires a saved reviewed revision with the same editorial content.

| Location | Contents |
| --- | --- |
| `data/staging/<key>/` | Editable draft, original intake report and extracted symbol images. Edit wording here before committing while preserving identity and source coordinates. |
| `data/recipes/<uuid>.json` | One canonical UTF-8 recipe. Books reference its UUID and revision. |
| `data/cookbooks/<uuid>.json` | Versioned, ordered print definition. Repeated UUIDs are valid placements. See the [cookbook schema](../schemas/cookbook.schema.json). |
| `assets/manifest.json` | Content-derived IDs, relative original and derivative paths, byte counts, media types, dimensions, checksums and known rights or attribution. |
| `assets/img/optimized/` | Ready-to-print portrait JPEGs and small symbol PNGs. |
| `output/` | Local proofs and review evidence. An export becomes visible when its complete temporary directory is renamed. |

Recipes use UUID filenames and one process-safe writer lock around the revision check and atomic replacement. Imports publish the checked asset manifest before the recipe. If the process stops between those writes, rerun `commit` on the same stage. Previously prepared assets can be reused. A failed intake cannot expose a recipe referencing partially installed assets. Separate stage keys support different crop or language choices before commitment. Reimporting an existing source preserves editorial changes. Use an explicit recipe update after review to change an existing record.

The [original v1 contract](../schemas/recipe.v1.schema.json) remains available. The migration maps 1 → 1, 2 → 3 and 3 → 5 to preserve the previous easy, medium and hard positions. It leaves null as null and records a known old value in `source.original_difficulty`. A normal v2 read reports a v1 file and directs the operator to the explicit migration. For a library migration, keep a backup and write converted files under the same UUID filenames in a fresh workspace. Validate the new library and its asset manifest before switching.

Back up the recipe and cookbook directories, the asset manifest and its referenced original files together. Keep staging plans if you need to regenerate derivatives. The optimized files and saved proof directories are also part of an exact edition backup. A later recipe edit makes an old book pin stale. A fresh build reports the conflict, and the previously exported files remain available.

## Images and print

The visible photo in the top reference card measures approximately 184.5 × 277 PDF points. The template uses that 2:3 portrait proportion throughout. Its frame is 66 × 99 mm. The first and third slots place it against the left edge and the middle slot places it against the right edge.

The optimizer applies EXIF orientation, crops with a declared left, center or right focus, resamples with Lanczos and strips source metadata. The portrait limit is 800 × 1200 px, about 308 ppi at trim size. Small originals produce a smaller exact 2:3 pixel grid. Source symbols retain their own aspect ratio and fit within 160 × 160 px. The renderer verifies the optimized file's checksum and dimensions before reading it. A missing derivative reports its path. Restore it with `optimize STAGE_KEY`.

The [sheet template](../templates/books/classic.html) and [card styles](../templates/cards/classic.css) define the warm paper color, orange accents, title, difficulty row, photo edge and two text columns. User text is escaped. Headless Chromium runs offline, waits for the images and fonts and measures each card. The body starts at 11 pt and can step down to 9 pt. Persistent overflow reports the recipe and offending region and stops the build before publishing any files.

The font stack tries the reference faces, Bebas Neue and Didact Gothic, if installed. It then tries suitable local faces. The receipt records the actual fonts, browser version, software versions, template hash, recipe revisions, derivative hashes, measured photo frame and body type size. PDF text includes Unicode mappings. The HTML preview uses the fonts available on the viewing machine.

Three 99 mm bands exactly fill a 297 mm A4 sheet. The proof uses edge-to-edge trim, with page numbers on book sheets. Home printer margins can affect the result. For the physical acceptance test, print at 100% on borderless A4 or on larger stock and trim. Measure a card and check the smallest type and the inner photo edge.

## Verification and scope

Run the following commands with the project interpreter.

~~~text
python -m pytest -q
python -m pip check
python -m src.cli validate examples/recipe.example.json
~~~

The tests generate their own artwork and native-text PDFs. They cover schema and migration cases, UTF-8 round-trips, atomic failures, two writers racing on one revision, source selection, ambiguous assets, repeat intake, metadata and pixel limits, publication checks, crop size, missing derivatives and overflow. Print tests open the actual PDFs to check physical page boxes, alternating photo placement, circle counts, Unicode and pagination across more than one sheet. Repeated builds are compared byte for byte in the same environment.

The initial release is a local CLI proof. The roadmap tracks native PPTX import, an HTTP interface, library editing UI, chapter and contents pages, hosted storage and a full publication archive. Physical print approval and source rights review are still open.
