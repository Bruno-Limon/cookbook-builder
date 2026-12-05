# Backend and print workflow

The CLI composes a local recipe library, an asset store and a cookbook builder. Write recipes as JSON, save them in the library with the CLI and select their UUIDs to build a print proof. The [README](../README.md) walks through the workflow.

## Commands

Run `python -m src.cli --help` from the checkout. Put the optional `--workspace DIRECTORY` before the command to use a separate library. Schemas and templates come from the application checkout. Paths in recipes and asset manifests remain portable.

| Command | Behavior |
| --- | --- |
| `optimize img/original/photo.jpg [--focus right] [--crop-box LEFT TOP RIGHT BOTTOM]` | Register the original and write a named JPEG. Returns `asset_id` for the recipe's primary image and `file` for the JPEG's path. Use a path relative to `assets/` with forward slashes. |
| `validate FILE` | Check the recipe contract and semantic rules. Drafts can return `asset_issues`. Unresolved references on a reviewed or published record cause an error. |
| `create FILE` | Store a new recipe with the supplied UUID. The repository assigns UTC timestamps. |
| `list [--query TEXT] [--offset N] [--limit N]` | List recipe IDs, names, and statuses. The query searches recipe names case-insensitively. |
| `get UUID [--out NEW_FILE]` | Read the current record or export it to a new UTF-8 interchange file. |
| `update FILE` | Replace the saved recipe with the edited JSON after validation. Preserves the UUID and creation time. |
| `make-book --title TITLE --recipe UUID [--recipe UUID ...] [--copies N]` | Generate a cookbook JSON file from existing recipe IDs for scripts and demos. `--copies` repeats the entire sequence. |
| `card RECIPE_UUID --out NEW_FILE.pdf [--browser-channel chrome]` | Export one 210 × 99 mm card PDF. |
| `build BOOK_FILE_OR_UUID --out NEW_FILE.pdf [--browser-channel chrome]` | Export one paginated A4 cookbook PDF from a saved JSON file or a cookbook UUID. |

Commands return JSON. Each PDF command returns the output path and accepts an installed Chrome, Edge or Playwright Chromium. Expected validation, input and rendering failures write an error to stderr and return exit code 2. Application code can delete a recipe by UUID through the repository.

The CLI list validates the three fields it displays and checks that each file has a unique, matching recipe ID. Use `validate` to check the complete recipe. `make-book` checks the referenced recipe records' summaries. `card` and `build` validate the recipe content used for print and require a resolved primary photo. A category such as `"Salad"` fails full validation because category keys are lowercase. Exports can proceed while that library metadata is being edited. The category schema expresses the same rule with a clearer error and requires no data migration.

## Authoring and editing recipes

Start with the [example recipe](../examples/recipe.example.json) and assign a new UUID. Enter the ingredients and instructions in order. Use `source.type: "manual"` for an original recipe and preserve known provenance when transcribing from a source. Keep unknown quantities or times as `null` and preserve ingredient wording in `original_text`. Run `validate` to check the file and `create` to save it.

To edit a saved recipe, export it with `get UUID --out NEW_FILE`, edit the copy, then run `update FILE`.

## Records, storage and recovery

The [recipe contract](../schemas/recipe.schema.json) uses JSON Schema Draft 2020-12. Interchange enters through `Contracts.recipe`, which runs the portable schema with format checking before constructing an immutable Pydantic domain record. Semantic checks include quantity range ordering, UTC timestamp ordering, language and country codes, primary-image requirements and duplicate references. Application services resolve the referenced optimized media. Publication requires a saved reviewed recipe with the same editorial content.

| Location | Contents |
| --- | --- |
| `data/recipes/<slug>--<uuid>.json` | One canonical UTF-8 recipe. Books reference its UUID. |
| `data/cookbooks/` | A JSON file per book with a title, a book UUID, and an ordered list of recipe UUIDs in `entries`. Use `<uuid>.json` or `<label>--<uuid>.json` for lookup by UUID. [Cookbook schema](../schemas/cookbook.schema.json) |
| `assets/manifest.json` | Content-derived IDs, relative original and derivative paths, byte counts, media types, dimensions, checksums and known rights or attribution. |
| `assets/img/optimized/` | Ready-to-print portrait JPEGs. |
| `output/` | Card and cookbook PDFs. |

New recipes with a slug use the first 100 characters of that slug as a filename prefix. Files named `<uuid>.json` also work, including recipes with a null slug. The repository finds recipes by the UUID suffix and rejects duplicate files for one UUID. Updates preserve the current filename. You can rename the prefix manually while keeping the same lowercase UUID suffix and one file per recipe. Register photos explicitly with `optimize` before saving a recipe that references them.

Edit a cookbook file directly to change the title or the order of its `entries`. Repeat an entry to print a recipe more than once. Give `build` the file path to select that exact book. Each build reads the latest saved recipe for each UUID. Keep exported PDFs for exact print copies. Back up the recipe and cookbook directories, the asset manifest and its referenced originals and derivatives together.

## Images and print

The visible photo in the top reference card measures approximately 184.5 × 277 PDF points. The template uses that 2:3 portrait proportion throughout. Its frame is 66 × 99 mm. The first and third slots place it against the left edge and the middle slot places it against the right edge.

The optimizer applies EXIF orientation, crops with a declared left, center or right focus, resamples with Lanczos and strips source metadata. The portrait limit is 800 × 1200 px, about 308 ppi at trim size. Small originals produce a smaller exact 2:3 pixel grid. If a JPEG re-encode grows the file at full color resolution, the optimizer tries chroma subsampling and lower quality. The renderer verifies the optimized file's checksum and dimensions before reading it. Restore a missing portrait by rerunning `optimize` with the same original and focus.

The JPEG filename uses `<photo-name>--img-<SHA-256>-portrait-v1-<focus>.jpg`. Use the returned `asset_id` (the filename without `.jpg`) in a recipe. Older references can still use the stable `img-<SHA-256>` ID. For a deck that already defines a crop, `--crop-box` fits the specified pixel bounds of the oriented original into the 2:3 print frame. The Salade périgourdine pilot uses `--focus right --crop-box 878 0 1900 1200`. Include the same pixel bounds when restoring that portrait.

For the existing deck photos, the crop comes from the matching PowerPoint picture's saved crop percentages. Include any clipping at the slide boundary and round to source pixels within the original photo. This preserves the deck's framing in the rectangular print image.

The primary recipe image is the only artwork on a new card. Text and difficulty come from the structured recipe fields. Notes, including source links recorded there, stay in the recipe JSON. Existing `source.symbols` values are accepted as historical metadata. The original artwork can be stored with other originals in `assets/img/original/` using its normal manifest entry.

The [sheet template](../templates/books/classic.html) and [card styles](../templates/cards/classic.css) define the layout. The reusable [torn-paper PNG](../assets/img/effects/torn-paper.png) masks the photo at print time and mirrors on the right-hand slot. JPEGs stay rectangular for reuse. User text is escaped. Headless Chromium runs offline, waits for the images and fonts and measures each card. The body starts at 11 pt and can step down to 9 pt. Persistent overflow reports the recipe and offending region and stops the build before publishing any files.

The font stack tries the reference faces, Bebas Neue and Didact Gothic, if installed. It then tries suitable local faces. PDF text includes Unicode mappings.

Three 99 mm bands exactly fill a 297 mm A4 sheet. The proof uses edge-to-edge trim, with page numbers on book sheets. Home printer margins can affect the result. For the physical acceptance test, print at 100% on borderless A4 or on larger stock and trim. Measure a card and check the smallest type and the inner photo edge.

## Verification and scope

Run the following commands with the project interpreter.

~~~text
python -m pytest -q
python -m pip check
python -m src.cli validate examples/recipe.example.json
~~~

The tests use synthetic JSON and artwork. They cover schema validation, UTF-8 round-trips, atomic write failures, asset metadata and pixel limits, publication checks, crop size, missing derivatives and overflow. Print tests open the generated PDFs to check physical page boxes, alternating photo placement, circle counts, Unicode and pagination across more than one sheet. Repeated builds with the same inputs are compared byte for byte in the same environment.

The initial release is a local CLI proof. The roadmap tracks an HTTP interface, library editing UI, chapter and contents pages, hosted storage and a full publication archive. Automated source extraction is deferred. Physical print approval and source rights review are still open.
