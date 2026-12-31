# Backend and print workflow

The CLI composes a local recipe library, an asset store and a cookbook builder. Write recipes as JSON, save them in the library with the CLI and select their UUIDs to build a print proof. The local web app uses the same workspace files and services. [CLI walkthrough](../README.md) · [Web app guide](web-app.md)

## Commands

Run `python -m src.cli --help` from the checkout. Put `--workspace DIRECTORY` before the command to use a different installation folder, or `--space ID` to select a space inside it. Schemas and templates come from the application checkout. Paths in recipes and asset manifests remain portable.

| Command | Behavior |
| --- | --- |
| `init-space ID` | Create the named space. The first initialization of `default` copies the existing library and keeps the original files. |
| `optimize img/original/photo.jpg [--focus right] [--crop-box LEFT TOP RIGHT BOTTOM]` | Register the original and write a named JPEG. Returns `asset_id` for the recipe's photo and `file` for the JPEG's path. Use a path relative to the active space's asset folder with forward slashes. |
| `validate RECIPE_UUID_OR_FILE` | Check the recipe contract and semantic rules for a saved recipe UUID or a JSON file. Drafts can return `asset_issues`. Unresolved references on a reviewed or published record cause an error. |
| `create FILE` | Store a new recipe with the supplied UUID. The repository assigns UTC timestamps. |
| `organize-libraries` | Move members of older library definitions into named recipe folders. [Convert older libraries](#convert-older-libraries) |
| `list [FILTERS] [--offset N] [--limit N]` | List recipe IDs, names, and statuses for the whole library or a [filtered selection](#recipe-selection). |
| `get UUID [--out NEW_FILE]` | Read the current record or export it to a new UTF-8 interchange file. |
| `update FILE` | Replace the saved recipe with the edited JSON after validation. Preserves the UUID and creation time. |
| `make-book --title TITLE [--copies N]` | Save a cookbook selected by `--all`, repeated `--recipe UUID` options, or [filters](#recipe-selection). `--copies` repeats the entire sequence. |
| `card RECIPE_UUID --out FILE.pdf [--language CODE] [--browser-channel chrome]` | Export one 210 × 99 mm card, or a 210 × 198 mm double card if needed. |
| `build BOOK_UUID_OR_FILE --out FILE.pdf [--language CODE] [--browser-channel chrome]` | Export one paginated A4 cookbook PDF from a saved cookbook UUID or a JSON file. |

Commands return JSON. Each PDF command returns the output path and accepts an installed Chrome, Edge or Playwright Chromium. A successful render replaces an existing PDF at `--out` atomically. Expected validation, input and rendering failures write an error to stderr and return exit code 2. Application code can delete a recipe by UUID through the repository.

The CLI list validates the three fields it displays and checks that each file has a unique, matching recipe ID. Use `validate` to check the complete recipe. `make-book` checks the referenced recipe records' summaries. `card` and `build` validate the recipe content used for print. The `card` command requires a resolved portrait. A category such as `"Salad"` fails full validation because category keys are lowercase. Exports can proceed while that library metadata is being edited. The category schema expresses the same rule with a clearer error and requires no data migration.

Omit `--language` to print the original text. With `--language`, the original text is used when the recipe's language matches the request. Otherwise a complete translation is required. `build` checks each distinct recipe for that language before rendering, and missing translations are reported in the JSON error's `recipes` list.

## Local user spaces

Run these commands from the project folder. `init-space default` copies any legacy recipes, library folders, cookbook definitions, card settings, and photos on its first run. The web launcher also does this automatically. After that, CLI commands open `default` by default. Each new space receives its own copy of the country flags, base recipe icons, and print effects. Existing spaces receive a one-time merge when opened.

```powershell
.\.venv\Scripts\python.exe -m src.cli init-space default
.\.venv\Scripts\python.exe -m src.cli --space default list
```

Use the space ID from the app's `/spaces/<id>/` URL with `--space`. The files under `data/spaces/<id>/` and `assets/spaces/<id>/` are the active copies. The starter country PNGs in `assets/shared/img/optimized/flags/` cover all 249 country and territory entries in the recipe picker. Provisioning can also use `assets/shared/country-flags.zip` to fill gaps in a starter folder. The additional flags use the original aspect ratios from Flagpedia's 640 px public-domain download. [Create and switch users](web-app.md#create-and-switch-users) · [Flagpedia download and reuse terms](https://flagpedia.net/download/images)

## Recipe selection

`list` and `make-book` accept the same filters. A recipe must satisfy every supplied filter.

| Options | Match |
| --- | --- |
| `--query TEXT` | Recipe names containing the text, case-insensitively. |
| `--country IT`, `--region Sicily` | Exact country code and region, case-insensitively. When both are set, one origin must match both. |
| `--category appetizer` | Exact classification category, case-insensitively. |
| `--difficulty 2` | Exact difficulty rating from 1 to 5. |
| `--vegetarian`, `--vegan`, `--gluten-free`, `--dairy-free` | The corresponding dietary flag. Pass `true` or `false`. A flag used by itself means `true`. Unknown values match neither. |
| `--time-gt 10`, `--time-lt 30` | Total time in minutes, strictly above or below the threshold. Only known times can match. |
| `--calories-gt 200`, `--calories-lt 450` | Stored calories in kcal, strictly above or below the threshold. Only known calorie values can match. |

With `--all`, both commands select every saved recipe. `list` also does this by default and applies `--offset` and `--limit` after filtering in recipe filename order. `make-book` requires an explicit selection. Use `--all`, one or more filters, or repeated `--recipe UUID` options to choose an explicit order. It reports an error for an empty selection. A filtered cookbook stores the matching recipe IDs in the same order as `list` without pagination. Run `make-book` again to refresh the selection after library edits.

The cookbook schema and model allow more than 300 recipe placements so that `--all` can include larger libraries. Existing cookbook JSON files still validate under the same format, and the 4 MiB JSON file size limit applies. The CLI tests include a synthetic 301-recipe library.

Analytics use the same search and metadata filters through `JsonRecipeRepository.list`, which loads and validates the full records used by the report. The service builds typed summaries and drill-down rows for either the notebook or a future frontend. See the [analytics guide](analytics.md).

## Authoring and editing recipes

Start with the [example recipe](../examples/recipe.example.json) and assign a new UUID. Enter the ingredients and instructions in order. Use `source.type: "manual"` for an original recipe and preserve known provenance when transcribing from a source. Normalize ingredient quantities to one serving. Omit `unit` for gram amounts or set it to a count or volume unit, for example `"quantity": 1, "unit": "clove"`. Put preparation directions in the method. Keep the one-serving wording in `original_text`, which the card displays. The optional `print_mode` records the web editor's selected wording format (`"measured"` or `"weight"`). Use `null` for explicitly handwritten wording. Existing files can omit the field. Leave unknown quantities as `null`. Run `validate` to check the file and `create` to save it.

Enter the source's total time in whole minutes in `time`. A number in `calories` is a manual kcal override for the recipe as written. For example, `"time": 20` renders as `20 min` and `"calories": 650` renders as `650 kcal`. Use `null` or omit `calories` to calculate it from the linked ingredients. Replace a legacy `times` object with the source's total duration in `time` before printing.

The calculation multiplies each ingredient's weight in grams by its catalog energy per 100 g, then divides by 100. An omitted or null `unit` means grams. `mg`, `g`, and `kg` amounts convert directly. `ml`, `l`, `teaspoon` (5 mL), and `tablespoon` (15 mL) use the linked food's positive `grams_per_ml`. The food's `grams_per_unit` map supplies estimated weights of its selected form for count units, for example `{"clove": 5}`. An optional positive `grams_override` number or range gives the measured total weight of the ingredient line as written and takes priority over an automatic conversion. Existing files can be opened as written. A range uses both of its bounds. The card totals the entered amounts, including optional ingredients. Both calculated and manual calories display as whole kcal rounded down. Totals use the full precision of the ingredient amounts before flooring. Any incomplete line yields **Calories pending** unless the recipe has a manual calorie override.

The Diet Planner multiplies each whole-recipe nutrient total by planned servings divided by saved recipe servings. If the recipe's serving count is unknown, one planned serving uses the recipe as written. Manual calories supply the recipe energy field. For a standalone ingredient, the planner scales each catalog value per 100 g by the planned grams divided by 100. Counted portions also store the unit, count and saved conversion weight. The model validates that the gram amount agrees with the count and conversion weight, and the browser recalculates both amounts when editing the count. Unknown values produce partial totals with a count of affected plan entries. Reference values are daily and the report supplies calendar bounds and the number of days for the browser to calculate period totals or daily averages. [Diet Planner guide](web-app.md#plan-nutrition)

The report derives `daily_upper_limits` from the saved adult profile. Each value carries the amount in catalog mass units, the published source and an intake scope. The browser compares catalog totals to limits with `scope: "total"` and displays the daily value of each form-specific or source-specific limit. Custom references set planning targets independently of these published limits. [Vitamin and mineral upper intake levels](web-app.md#vitamin-and-mineral-upper-intake-levels)

The recipe and print contracts require `vegetarian`, `vegan`, `gluten_free` and `dairy_free` under `dietary`. Use `true` or `false` when supported and `null` when unknown. To migrate a recipe with `labels`, `allergens` and `review_status`, replace its `dietary` object with the four flags directly in the saved JSON file, then run `validate` on that file.

To edit a saved recipe, export it with `get UUID --out NEW_FILE`, edit the copy, then run `update FILE`.

Optional translation maps use two lowercase letters as keys. Recipe-level entries provide a title, description, and any group or origin-region labels. Ingredient entries provide `display_text` and instruction entries provide `text`. Supplied translations are checked by full recipe validation, which accepts incomplete translations while they are being written. See the [README examples](../README.md#print-in-another-language).

Each method step can also have an optional `timers` array for cooking mode. An entry has a positive whole-number `duration_seconds` (up to 2,147,483,647) and an optional `name`. For example, `"timers": [{"name": "Boil the pasta", "duration_seconds": 600}]` supplies a ten-minute preset. An omitted or empty array means the step has no presets. Existing recipe JSON files validate as written. Print projection uses the step's authored text and group.

## Records, storage and recovery

The [recipe contract](../schemas/recipe.schema.json) uses JSON Schema Draft 2020-12. Interchange enters through `Contracts.recipe`, which runs the portable schema with format checking before constructing an immutable Pydantic domain record. Semantic checks include quantity range ordering, UTC timestamp ordering, language and country codes, publication photo requirements and duplicate references. Application services resolve the referenced optimized media. Publication requires a saved reviewed recipe with the same editorial content.

### Recipe artwork format

The `images` array holds zero or one photo. Its entry contains an `asset_id` and may include `alt_text`. The optional `icons` array gives the display order for attached icons and explicitly positioned dietary badges. True values in `dietary` add their standard badges if they are available. Badges with no explicit position appear after the saved icon order.

When reading a saved recipe with several photos, the app and CLI keep the photo previously used for the card. This is the former primary photo when designated, or the first photo in a record saved with an ordered list. The next recipe save writes just that single photo reference. You can select the other photos from Assets. Icon IDs from the former `source.symbols` field join the existing `icons` list once each. Card flags come from `origins`. Missing icon references can be removed or replaced in the editor.

Lookups in the saved recipe library adapt older artwork in memory. The [JSON Schema](../schemas/recipe.schema.json) validates the current format directly. API tests exercise legacy reads and preview, verify that new submissions with multiple photos fail, and check that a replacement photo and an edited icon list round-trip.

| Location | Contents |
| --- | --- |
| `data/recipes/<slug>--<uuid>.json` | One canonical UTF-8 recipe. Books reference its UUID. |
| `data/cookbooks/` | A JSON file per book with a title, a book UUID, and an ordered list of recipe UUIDs in `entries`. Add recipes to an empty saved book before building it. [Cookbook schema](../schemas/cookbook.schema.json) |
| `data/recipes/<library name>/` | A named library. Its recipe files determine membership. The `.library.json` file holds the library UUID for stable links. |
| `assets/manifest.json` | Content-derived IDs, relative original and derivative paths, byte counts, media types, dimensions, checksums and known rights or attribution. |
| `assets/img/original/` | Imported JPEG and PNG source bytes. |
| `assets/img/optimized/` | One current print portrait per original, shared by every recipe using the photo. |
| `output/` | Card and cookbook PDFs. |

New recipes with a slug use the first 100 characters of that slug as a filename prefix. Files named `<uuid>.json` also work, including recipes with a null slug. The repository finds recipes by the UUID suffix and rejects duplicate files for one UUID. Updates preserve the current filename. You can rename the prefix manually while keeping the same lowercase UUID suffix and one file per recipe. Register photos explicitly with `optimize` before saving a recipe that references them.

`make-book` saves new books as `<title-slug>--<uuid>.json`. The prefix uses lowercase ASCII letters, digits and hyphens, with a limit of 100 characters. On Windows, the prefix may be shorter to fit the full path. `Veneto appetizers` becomes `veneto-appetizers`. If the title yields an empty prefix, the filename uses `cookbook`.

Edit a cookbook file directly to change the title or the order of its `entries`. Repeat an entry to print a recipe more than once. `build` looks for the cookbook UUID in filenames such as `<uuid>.json` or `<label>--<uuid>.json` first. It can also find the UUID in the `id` field of a file such as `kitchen-favorites.json`. If multiple files match at either step, pass the path to the specific book you want to build. Each build reads the latest saved recipe for each UUID. Keep exported PDFs for exact print copies. Back up the recipe and cookbook directories, the asset manifest and its referenced originals and derivatives together.

### Convert older libraries

Older workspaces stored library membership in `data/libraries/`. To convert an older workspace, stop its server and run this from the project folder.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli organize-libraries
~~~

For a separate workspace, pass `--workspace DIRECTORY` before `organize-libraries`. The command moves recipe files into the matching named folders, preserves the recipe and library UUIDs, and reports the counts. The old definitions remain available as a record of the previous membership. Running the command again skips converted library UUIDs. If a recipe belongs to several old libraries, choose one folder before converting so that each recipe still has a single file.

## Images and print

The web editor saves photo side, card size, and accent overrides in `data/card-settings.json`. Web and CLI builds read the same workspace settings. Automatic photo placement keeps the normal sheet pattern. Automatic sizing tries Single and then Double. An explicit Single or Double size must fit at the standard type size before export. A custom accent replaces the course color on that recipe. The workspace palette can override the default color of each configured course. Copy the settings file with the rest of `data/` to retain the print design in a backup. [Card design workflow](web-app.md#design-a-recipe-card)

The web editor saves portraits in the proportions of the 60 × 99 mm regular card photo frame. A double card displays the center 60 × 60 mm square of the same portrait. Existing 2:3 portraits also use a centered crop. Photos on odd-numbered pages alternate left, right, left. On even-numbered pages they alternate right, left, right. The pattern follows the page number in the finished PDF across rendering batches. The dividing line on a double card meets the bottom edge of the photo, with ingredients and steps across the full width below. The torn-paper mask textures the photo edge facing the text. Both layouts use the same column proportions, bullet style and spacing for ingredients and method steps.

The app samples the chosen rectangle from the oriented original. Each subsequent adjustment replaces the optimized file in place and updates its manifest metadata under the same asset ID. The renderer can apply crop settings from the earlier recipe editor in memory until a new portrait is saved for that photo.

Cookbook builds keep this photo area blank when a recipe has no available portrait. The recipe uses the same text layout and card sizes as recipes with photos.

The optimizer applies EXIF orientation, crops with a declared left, center or right focus, resamples with Lanczos and strips source metadata. The portrait limit is 800 × 1200 px, about 308 ppi at trim size. Small originals produce a smaller exact 2:3 pixel grid. If a JPEG re-encode grows the file at full color resolution, the optimizer tries chroma subsampling and lower quality. The renderer verifies the optimized file's checksum and dimensions before reading it. Restore a missing portrait by rerunning `optimize` with the same original and focus.

The JPEG filename uses `<photo-name>--img-<SHA-256>-portrait-v1-<focus>.jpg`. Use the returned stable `img-<SHA-256>` asset ID in the recipe. Saved references to the portrait filename stem still resolve. For a deck that already defines a crop, `--crop-box` fits the specified pixel bounds of the oriented original into the 2:3 print frame. The Salade périgourdine pilot uses `--focus right --crop-box 878 0 1900 1200`. Include the same pixel bounds when restoring that portrait.

For the existing deck photos, the crop comes from the matching PowerPoint picture's saved crop percentages. Include any clipping at the slide boundary and round to source pixels within the original photo. This preserves the deck's framing in the rectangular print image.

The metadata row starts with country and region flags from `origins`, then shows total time with a charcoal clock, calories, five difficulty circles and recipe icons. Uniform vertical dividers separate these groups. The renderer reads `torn-paper.png`, `clock.png`, and `difficulty-0.png` through `difficulty-5.png` under the active space's `img/effects/`. The first entry in `classification.course` supplies the color for the title accent, difficulty circles, bullets and double-card group headings. A 2.4 mm course-colored strip runs along the card edge on the text side, opposite the photo. Orange is the fallback accent for recipes without a recognized course. Flags resolve by country and region from the space's manifest and `img/optimized/flags/`. An origin with no available flag appears as text. Available attached icons print in order. A `true` dietary declaration adds the standard icon once, and `false` suppresses it. The standard files are `vegetarian.png`, `vegan.png`, `gluten-free.png` and `dairy-free.png`. Use `validate` to check attached icon availability. [Course color settings](../README.md#course-colors-and-assignments)

The [sheet template](../templates/books/classic.html), [shared ingredient and method columns](../templates/cards/columns.html) and [card styles](../templates/cards/classic.css) define the layout. The mask mirrors on the right-hand side and clears the straight boundary of the photo frame. JPEGs stay rectangular for reuse. User text is escaped. Headless Chromium runs offline, waits for the images and fonts and measures each card. Both layouts use fixed sizes of 40 pt for titles, 9.75 pt for metadata and 11 pt for the description and body. A recipe that overflows a regular card uses a double card at the same text sizes. A recipe that overflows the double card stops the build and reports the affected sections.

Titles use Georgia and body text uses Segoe UI when available. Both have local fallbacks. PDF text includes Unicode mappings.

Three 99 mm slots fill a 297 mm A4 sheet. A double card uses two consecutive slots. When the next double card cannot fit on the current sheet, it starts the next sheet to preserve recipe order. Horizontal rules mark cuts between cards. Home printer margins can affect the result. For the physical acceptance test, print at 100% on borderless A4 or on larger stock and trim. Measure a card and check the smallest type and the inner photo edge.

Large cookbook builds load recipes and photos in small batches. Each batch adds up to 18 cards and can end sooner based on the artwork's encoded size and pixel count. The renderer carries an unfinished page into the next batch so it can fill its remaining slots. It validates each group of printed pages and merges them into one A4 PDF in recipe order. Each PDF page is one printed side.

## Photo settings for PDF exports

Both `card` and `build` accept `--photo-resolution` or `--ppi`. Each is a way to cap the pixel dimensions of photos, and the renderer preserves their 2:3 ratio. A source below the cap prints at its native pixel dimensions.

| `--photo-resolution` | Maximum pixels | Approximate PPI on a regular 99 mm card |
| --- | --- | --- |
| `low` | 480 × 720 | 185 |
| `medium` | 640 × 960 | 246 |
| `high` | 800 × 1200 | 308 |

Use a positive whole number with `--ppi` to set a custom target based on the regular card's 99 mm photo height. For example, `--ppi 200` caps photos at 518 × 777 pixels. Choose either `--ppi` or `--photo-resolution` for an export.

Set `--jpeg-quality` from 1 to 95 independently of either size option. A smaller value compresses detail more aggressively, usually saving bytes and making fine textures softer. The encoder uses 4:2:0 color sampling for re-encoded JPEGs. Resized JPEGs default to quality 88. PNG crops are resized as PNG so they retain transparency. The PDF embeds the selected crop or shared portrait by default. Export resolution and quality settings resample that image in memory.

Compare two exports at the same resolution by giving them distinct `--out` paths and varying `--jpeg-quality`.

~~~powershell
.\.venv\Scripts\python.exe -m src.cli build $bookId --photo-resolution medium --jpeg-quality 88 --out output/books/medium-q88.pdf
.\.venv\Scripts\python.exe -m src.cli build $bookId --photo-resolution medium --jpeg-quality 85 --out output/books/medium-q85.pdf
~~~

## Verification and scope

Run the following commands with the project interpreter.

~~~text
python -m pytest -q
python -m pip check
python -m src.cli validate examples/recipe.example.json
~~~

The tests use synthetic JSON and artwork. They cover schema validation, UTF-8 round-trips, atomic write failures, asset metadata and pixel limits, publication checks, crop size, missing derivatives and overflow. Print tests open the generated PDFs to check physical page boxes, alternating photo placement, circle counts, Unicode and pagination across batch boundaries. Repeated builds with the same inputs are compared byte for byte in the same environment.

The [local web app](web-app.md) uses these same services and templates. The roadmap tracks chapter and contents pages, hosted storage and automatic source preparation. Physical print approval and source rights review are still open.
