# Cookbook — Architecture

**Status** — The local CLI and browser app share the JSON workspace, asset pipeline, print templates, and analytics service. [Web app guide](web-app.md) · [Backend guide](backend.md)
**Scope:** local web application with selectable user spaces, with a path to a commercial multi-user service.

## 1. Product and guiding principles

The product manages a reusable recipe library and renders printable recipe cards, digital views and complete cookbooks. The first end-to-end milestone is a validated recipe plus an associated image rendered as a 210 × 99 mm card, matching the existing reference layout, with three cards per nominal A4 portrait sheet.

- Content, persistence, assets, presentation and export are separate concerns.
- Keep a modular monolith; do not introduce distributed services until a demonstrated need.
- Prefer simple local persistence and deterministic output. Avoid premature infrastructure.
- Preserve source content, unknown values and provenance; never silently fabricate or truncate recipe data.
- Stable IDs and explicit contracts outlive any storage engine or framework.

## 2. Logical architecture and boundaries

```text
           Browser UI    CLI
                 |        |
            HTTP adapter  |
                  \      /
          Application services
           /       |         \
RecipeRepository  AssetStore  CookbookRepository
           |       |                  |
        JSON     local files       JSON definitions
                 |
     validated recipe + resolved asset + template
                 |
             HTML/CSS renderer -> browser preview or PDF
```

| Layer | Responsibility | Must not do |
|---|---|---|
| `src/models` | Typed domain model, semantic validation | File I/O or presentation |
| `src/repositories` | Persistence, lookup, atomic writes, asset resolution | HTML |
| `src/services` | Orchestrate recipe editing, review, exports and library analytics | Depend on concrete storage paths |
| `src/renderers` | Render view models, detect overflow, export | Modify canonical recipe content |
| `src/web` | Local HTTP composition and routes, export jobs | Reimplement recipe or print validation |
| `web/src` | Browser navigation, forms, previews and charts | Bypass service validation |

Dependencies point inward toward the domain. Instantiate concrete adapters at an application composition root. Keep an explicit boundary between API DTOs, domain models and persistence records if they diverge.

## 3. Initial technology choices

The CLI uses Python, Pydantic models, Pillow for image inspection and derivatives, and HTML/CSS with Playwright/Chromium for rendering. The local FastAPI server serves a React/TypeScript build and the same-origin API on loopback. Vite builds the frontend. Plotly loads with the visualizations route. The test suite uses pytest and Playwright.

Use JSON Schema Draft 2020-12 (`schemas/recipe.schema.json`) as the portable interchange contract. Pydantic implementation must conform to it; add parity tests so validation does not diverge. Do not hand-maintain inconsistent contracts.

## 4. Recipe data contract

Store one UTF-8 JSON file per recipe as `<slug>--<uuid>.json` or `<uuid>.json` directly in `data/recipes/` or in one named library subfolder. The UUID identifies the record and stays stable across filename and folder changes. UUIDs are generated once. Use UUIDv4 initially. A recipe's language uses BCP 47. A country's code uses ISO 3166-1 alpha-2 when known. Multiple origin entries support shared culinary origins and region is free text. A recipe has ordered ingredients and instructions, descriptive metadata, image references, provenance and review status.

Difficulty is an integer from 1 to 5 or null for an unknown rating. The template draws five circles. An original source rating may be recorded in provenance.

Recipes can carry optional `translations` maps at the recipe, ingredient, and instruction levels. Keys are two lowercase letters. Keeping translated lines on the original rows lets ingredient amounts and step order live in one place. The recipe-level entry provides the title, description, and display labels for existing groups and regions. Older recipe files can be read as written.

An instruction's optional `timers` array stores cooking-mode presets with positive integer durations in seconds and optional names. The presets travel with the instruction's authored text when a step is reordered. Each cooking session keeps countdown deadlines, pause state, extensions and extra timers in the browser. The printable recipe projection selects the method's text and group. [Cooking mode guide](web-app.md#cook-a-recipe)

The `images` array holds at most one photo reference. An optional `icons` array contains ordered asset IDs for attached icons and any explicitly placed dietary badges. Dietary declarations add their standard badges when available, and the artwork editor can order them alongside other icons. The input adapter reads earlier artwork fields and supplies the same format to the editor, print renderer, and analytics service. [Artwork compatibility](backend.md#recipe-artwork-format)

Write new and revised recipes for one serving. Record the source's total time in whole minutes under `time`. A number in `calories` overrides the calculation for the recipe as written. Null or omission enables automatic calculation. Zero is explicit. Replace the former `times` object with `time` when editing older recipes. `quantity` is the measured amount in `unit` (grams when omitted or null). It can be a number, a numeric range, or null. `unit` can identify a weight, volume, or count such as a clove or piece. The optional `grams_override` is a positive number or range for the whole ingredient line as written, taking precedence over the catalog conversion. Existing recipes retain their stored measurement semantics. Keep the one-serving wording in `original_text` and put preparation directions in the method. Ingredient and instruction group labels support multi-component recipes. Category, course and tags are separate.

The `dietary` object requires exactly four flags named `vegetarian`, `vegan`, `gluten_free` and `dairy_free`. Each value is `true`, `false` or `null` for unknown. Migrate recipes that use the former `labels`, `allergens` and `review_status` fields before validating or printing them. Review dietary declarations before publication. Each `true` flag displays its corresponding registered icon on the card.

Creation and update timestamps use UTC ISO 8601 strings and may be null in a new recipe file. The repository assigns timestamps on save. Preserve originals and report unsupported values. Validation checks structure and cross-field invariants including range order, asset references, valid country and language codes, unique IDs, timestamps and publication completeness. Drafts may be incomplete. The Classic template requires a resolved portrait for a published recipe.

## 5. Storage

Start with `JsonRecipeRepository` implementing `get(id)`, `list(filters, pagination)`, `create(recipe)`, `update(recipe)`, `delete(id)`. Repository contracts define not-found, conflict, validation and I/O errors. Asset lookup is a separate `AssetStore` interface. Use UUID-based filenames, deterministic JSON serialization, UTF-8 and safe path resolution. Write via a temporary file in the same directory, then replace atomically under a process-safe lock to avoid partial updates. The last successful save is the current record.

Local spaces use `data/spaces/<id>/`, `assets/spaces/<id>/`, and `output/spaces/<id>/`. The space's `.space.json` holds its stable ID and display name. FastAPI selects the repositories, preview state, and export jobs for each `/spaces/<id>/` URL. The bare URL and CLI use `default` after provisioning. Creating `default` copies the earlier local library and preserves recipe and asset IDs. Subsequent startups open the saved copy. Space URLs are intended for trusted local access. Hosted access requires an authenticated identity and verified space membership on every private request. [Create and switch users](web-app.md#create-and-switch-users)

The recipe and cookbook repositories check new names and renames inside their write locks. The recipe namespace spans the root and all library folders. The cookbook namespace covers cookbook definitions. Comparison normalizes case, whitespace, and Unicode, and the JSON stores the entered spelling. Existing duplicate names can be resolved in the editor.

The recipe list, filter choices, and category picker reuse in-memory data keyed by the file path, identity, and timestamps. Each browse checks the directory for new, moved, and removed files. Opening a recipe for editing reads the current JSON for its content token.

The web app's recipe deletion locks recipes and then cookbooks. It validates every target and removes cookbook references before unlinking the recipe files. Cookbook and library saves hold the recipe lock while checking references. Library changes move existing files within the recipe tree and reverse completed moves on write failure. Library change tokens are computed from the current folder's membership and name, so changes to either are detected on save.

The food database stores one `nutrition-catalog.json` per space under `data/spaces/<id>/`. Entries have stable IDs and unique name and form combinations. `JsonFoodRepository` locks and atomically replaces the catalog for adds, edits, and deletes. The editor uses a separate content token for each ingredient. Bulk deletion validates every selected ingredient's token under the same lock, then writes the catalog once.

The [food catalog schema](../schemas/nutrition-catalog.schema.json) describes amounts per 100 g of edible food by default. An optional `as_purchased` flag marks forms weighed with discarded parts such as shells included in the weight. Those entries store edible nutrient amounts already adjusted to the gross weight using a documented yield. Calculations use the listed values directly. Existing records can omit the flag. Values may be null or be nonnegative numbers. The catalog records USDA FoodData Central IDs, source descriptions, the dataset release, and the original CSV location when available. Supplementary references can name the nutrients they supply. Approximate matches and ingredients awaiting a reference stay visible in the editor.

The food list endpoint returns the identifiers and nutrient amounts needed to browse. The database table requests `include_nutrients=true` to receive each food's complete flat `nutrient_amounts` map and uses the existing `/api/nutrition/fields` groups for its category tabs. The browser filters and sorts the chosen columns across the full list before paginating. A comparison loads the two full food records and their shared field definitions and shows a signed difference for each pair of known values.

The on-demand `GET /api/nutrition/{food_id}/recipes` endpoint verifies the catalog entry and returns the current recipe names and UUIDs that reference its exact `food_id`, once per recipe, across the active space's libraries. It reuses the repository's browse cache rather than maintaining a second index, and does not infer links from ingredient text.

The recipe list and its metadata facets support `food_group` (`value:<group>` or `missing` for uncategorized entries) and `food_id` filters. The service resolves the selected group and/or ID to current catalog IDs before matching recipe links, sorting, and paging. The browser builds the cascading dropdowns from the full space's food catalog, so even unused foods can be selected. A group and specific ingredient must match the same catalog entry.

The Diet Planner keeps an optional adult reference profile and dated entries in a local `diet-planner.json` per space. Each entry has its own UUID and stores either `recipe_id` with `servings` or `food_id` with `grams`. Ingredient portions and shortcuts can also store a `measurement` containing the count `unit`, `quantity` and the selected catalog `grams_per_unit` at the time of addition. The saved grams must match that conversion. Earlier gram-based portions and recipe-only files load as written under the [plan schema](../schemas/diet-planner.schema.json). The profile can store custom daily references keyed by catalog nutrient. Earlier profiles can omit this field. The repository saves under a lock with a content token. The nutrition service reads current recipes and one food catalog snapshot to build reports for the requested period. Both the planner and the card calculator use the same ingredient weight conversion for recipes. Deleted recipes and catalog foods remain removable in the plan and contribute unknown amounts.

The planner's add pickers can request one catalog nutrient when browsing recipes or foods. Recipe ordering uses filtered candidates and the shared recipe nutrition calculation before pagination. Food ordering uses the chosen catalog value per 100 g. Planner reports, previews and nutrient breakdowns share one portion calculation and total aggregation. Reports return the combined totals, the nutrient totals of each planned entry keyed by its UUID, and the totals for each date from the same evaluation. For the rolling calendar, a weekly report can accept the explicit first date of the seven-day window. Weekly requests without that option use the calendar week. The browser renders the selected day's rows from the report and scales chart references by the report's day count. Daily charts use entry contributions and weekly charts use the date totals, with a consistent color per weekday. Weekly breakdowns reuse each date's entry contributions, while daily breakdowns request the recipe ingredient details. Picker selections use the existing plan save endpoint directly. A recipe built from planned standalone ingredients starts as an unsaved editor draft with their catalog IDs and measured quantities. The read-only preview API continues to return the current, added and projected totals and each proposed portion's contribution for existing API clients.

The optional `hotbar` array in the same file stores ordered recipe and ingredient portions by stable ID. Legacy files open with an empty hotbar, and saves that omit the field preserve any stored shortcuts. The API resolves names from the current space. Selecting a shortcut creates a dated entry with its own UUID. Deleted catalog items can still be removed from the hotbar.

Shopping lists store independent ingredient snapshots as UUID-named JSON files in each space's `shopping-lists/` directory, under the [shopping list schema](../schemas/shopping-list.schema.json). The shopping service reuses the planner's portion types and date range selection, the recipe weight conversion, and the shared range aggregation. Linked ingredients combine by catalog ID and retain their food group and form. Unlinked named ingredients combine by their normalized name. Explicit counts from recipes and standalone ingredient portions scale and aggregate in their recorded units. When there is one unambiguous mapped count unit, the service converts weight-based contributions to estimated counts and adds them to the explicit counts. With multiple possible units it preserves the separate amounts. Each grouped amount stores its exact range with optional `counted` and `estimated` flags. The grocery checklist rounds counted quantities upward after aggregation. Measured legacy units with no available gram conversion remain in their recorded units, and unresolved amounts retain the original text. The snapshot contains the chosen recipe and ingredient portions, grouped amounts, and stable item IDs for checkbox updates. Creating a list from the planner reads the saved plan using its token and leaves the schedule available for further editing. The repository atomically saves each list with a content token, and regenerating changed portions preserves checked items whose amounts are unchanged.

The shopping repository also stores per-space exclusions in `pantry-staples.json` using the [pantry staples schema](../schemas/pantry-staples.schema.json). Missing files supply editable default name rules for salt, seasoning pepper and olive oil with exact common-name variants. Catalog additions refer to stable food IDs and their saved name can match an unlinked ingredient. The shared shopping calculation excludes staples from each new generation or portion update. Existing lists retain their saved snapshot. Appending portions from a recipe editor seeds the aggregation with the existing items and adds new quantities by stable item ID, so previously saved recipe quantities and checks on unaffected items are preserved. Both list and pantry writes use content tokens and atomic file replacement.

SQLite is an optional next step for durable transactional local editing and richer queries. PostgreSQL is the preferred default for hosted multi-user persistence when needed. Keep structured arrays in relational child tables or JSON columns according to query needs; preserve order and IDs. JSON remains a first-class portable interchange format. An eventual export package includes recipe JSON, asset manifest and actual image bytes; JSON alone cannot transport images.

## 6. Asset management

`assets/shared/` supplies the starter artwork. Provisioning copies the country flags, recipe icons, and print effects into the new space. It preserves asset IDs and fills any missing country entries from the bundled public-domain flag archive. Existing spaces receive the starter artwork once, with local files taking precedence. The asset catalog and renderer both use the space's own asset root. Individual spaces can add regional flags for their recipes.

`assets/img/original/` stores imported JPEG and PNG bytes unchanged. The photo upload path converts still AVIF and WebP to JPEG or PNG before storage. `optimized/` and `thumbnails/` hold regenerable derivatives. Preserve existing extracted image folders until a deliberate migration maps them to asset IDs. `assets/manifest.json` maps registered asset IDs to storage-relative paths, media types, hashes, dimensions and rights metadata. The icon and flag lists come from valid PNG and JPEG files currently in those folders. Files that match a manifest entry reuse the registered ID and metadata. Other folder assets have deterministic IDs and can be used directly. A registered photo appears in the asset list when its original or print portrait is available. Recipe records reference asset IDs so multiple recipes can share the same artwork. Deduplicate identical stored originals by checksum using human-readable filenames with collision-resistant suffixes. Generate variants by explicit size and quality profiles. Respect EXIF orientation, strip private metadata from distributed derivatives, validate decoded image sizes, and track copyright and attribution. Preserve native image quality when generating derivatives. Distribute flags and fonts only with the applicable rights. Later object storage can use the same logical asset IDs through an adapter.

The in-memory manifest index resolves older recipe photo IDs from their portrait filenames. A recipe card selects flag files by its saved origins before inspecting their images. Asset listings still discover files dropped into the space's flag and icon folders.

Photo import saves the original and one optimized portrait in the regular card's photo proportions. The same framing controls work during import and in the card preview. A new adjustment samples from the oriented original and replaces the optimized portrait at its existing path under the manifest lock. The stable asset ID links the updated portrait to every recipe that uses it.

Asset imports and explicit deletions use the manifest lock. Asset deletion takes the recipe lock first and removes the asset ID from current icon lists and older source symbol lists before removing the registration and matching files. Shared files used by other registrations stay available. A failed deletion restores any affected recipe files, and a failed manifest write restores the removed asset files.

Replacing an icon updates its file metadata and checksum under the manifest lock while keeping its asset ID. This lets saved recipe references and legacy source symbols resolve the updated artwork through the same ID. The current checksum guards against competing edits, and a failed manifest write restores the previous image.

## 7. Recipe entry

Recipes are entered in the web form or authored as JSON and saved through the CLI. The web editor offers the configured courses and one editable country/region pair. It shows any additional saved origins separately and preserves them on save. The web editor sends updates with a content token. The repository checks the token under the write lock so a save cannot unknowingly overwrite another edit. Source coordinates and attribution can be kept as provenance. [Web authoring workflow](web-app.md#write-and-edit-recipes)

A recipe ingredient can store `food_id` for a specific entry in the active space's food catalog. The picker uses the catalog's name, form and food group. A selection writes the ID and the catalog's base `name`. `original_text`, quantities and translations are edited on the recipe line. Files without a food ID still load as authored and require no migration. If a link is unavailable in the active space, the editor shows the saved name and lets the author choose a replacement. A portable recipe file can therefore carry its ID when copied to another space, even before that space has the food entry. An optional `print_mode` stores the editor's measured or weight-based wording preference. The weight-based mode uses the shared calorie preview's resolved grams. The printable content is still stored in `original_text`, and earlier files can omit `print_mode` without migration.

The editor, print renderer, recipe rankings and planner share the ingredient measurement and nutrient calculation in `src/services/recipe_calories.py`. The editor retrieves the full recipe totals and the individual ingredient readouts in one request. Cooking mode scales those resolved gram bounds alongside the recorded amount and the recognizable quantity in the authored ingredient line. `web/src/NutritionOverview.tsx` provides the shared overview for the editor and planner, and `web/src/foodCatalog.ts` owns nutrient labels, units and number formatting. Automatic values are derived at request time, and the cookbook preview cache includes the catalog version. The optional food fields `grams_per_ml` and `grams_per_unit` enable volume and count conversion. The latter maps count unit IDs to positive estimated grams of the selected food form. Existing food files can omit both fields, and earlier numeric recipe calories remain valid manual overrides. Calorie displays use the integer floor of each amount or range bound. Stored calories, catalog data and nutrition calculations retain full numerical precision.

## 8. Rendering and print

The workspace stores card design preferences and course color overrides in `data/card-settings.json`, keyed by recipe UUID and course. Recipe JSON keeps the same schema. With no saved settings, automatic fit, photo placement, built-in course colors, and visible linked ingredient forms apply. The card settings repository writes the file atomically and checks tokens for individual recipes and the palette independently. The browser previews unsaved card settings and saves them through the editor. The preview, web export, and CLI use the same print card projection.

The card preview applies unsaved adjustments in the browser. After save, preview and PDF read the same optimized portrait. The double layout takes its square crop from the center of that portrait.

Templates consume immutable recipe records and resolved artwork. Odd-numbered pages place portraits left, right, left and even-numbered pages mirror that pattern. The approved card uses a bold uppercase title, accents based on the first stored course, and a torn-paper texture on the inside photo edge. The course color appears in a 2.4 mm strip along the card edge beside the text, with orange accents for recipes without a recognized course. The metadata row shows country and region, optional time and calories, five difficulty circles, and attached and dietary icons. A description and two columns follow. Template files control layout and decoration. Escape user text, use local assets and fonts, and wait for fonts and images before measuring physical dimensions or exporting.

The regular card trim is 210 × 99 mm, and the double card trim is 210 × 198 mm. A4 is 210 × 297 mm and holds three 99 mm slots. The renderer fills the slots in recipe order and starts a new sheet when the next card needs more room. Typical home printers have nonprintable margins. Use an inset layout or larger stock when needed and distinguish nominal from scaled dimensions. Verify PDF MediaBox and page count. Embed licensed fonts, retain vector text, and aim for source images sufficient for approximately 300 ppi at final crop where practical. The attached reference is a visual guide, not a source of licensed font files or original image bytes.

Measure overflow after layout at fixed type sizes. Keep recipe titles at 40 pt with a common first-line baseline and wrap longer titles as needed. Switch directly to the double card when content overflows the regular card. Overflow on the double card reports the affected regions and stops the export. The PDF uses the authored wording by default. An explicit `--language` picks the text before layout, and a cookbook checks coverage for each distinct recipe before rendering. Missing image, unresolved metadata, long title, long instructions and international characters require deterministic handling and tests. A local export writes one PDF for the requested card or cookbook. Preserve that PDF for exact reproduction.

A card preview sends the primary and double layouts in one isolated frame. The browser applies the same fit check used by the PDF renderer at 210 mm width before scaling the preview. The book preview and PDF both use the same headless layout batches, including unfinished sheets carried to the next batch. Book previews cache the exact sheet assignments for the current placement order, recipe files, card settings, flags, and icons. The layout pass measures cards with their fixed photo frames. Only the selected sheet loads its photos and returns HTML, along with the total and the sheet number of each placement. A single local worker runs PDF exports and publishes complete files via atomic writes.

## 9. Cookbooks, analytics and future services

Cookbook definitions store a UUID, title and ordered recipe UUIDs. The CLI can save an ordered selection from explicit UUIDs, recipe filters or the entire library. Filtered selections use the same matching and order as the recipe list. The chosen IDs are saved at creation time, and each build uses the current recipe files for those IDs. Deleting a recipe removes all of its placements. The schema accepts an empty list in a saved cookbook so it can be refilled later. A new cookbook and a print export each require at least one recipe. The web app deletes a selected definition by UUID under the cookbook write lock. Keep the exported PDF when a particular print copy matters. Chapters, template selection and Schema.org Recipe adapters are possible future features.

Named libraries are direct subfolders of `data/recipes/`. Folder names identify them in the editor, and `.library.json` stores a stable library UUID for links. The recipe files in a folder determine its membership. This keeps one canonical file per recipe and lets file moves update the catalog, library filters and analytics through the same repository. Earlier workspaces can explicitly convert their existing library definitions. [Convert older libraries](backend.md#convert-older-libraries)

The analytics service consumes validated `Recipe` records and returns an `AnalyticsReport` with count buckets, numeric summaries, cross-tabulations, coverage and rows keyed by recipe UUID. It reuses the established repository for data loading and recipe filters. The browser and notebook draw charts from this report. [Analytics guide](analytics.md)

For a hosted service, introduce tenant/user ownership at the persistence boundary, enforce authorization for every read/write and asset request, use transactional database updates and object storage, implement backups and restore tests, account export/deletion, rate limits, secure upload processing and monitoring. Keep private user data out of Git. Do not claim allergens, nutrition, licensing or food safety information is verified without evidence. Commercial licensing and privacy review are release gates.

## 10. Repository conventions

`src/` code; `schemas/` interchange contracts; `data/` user/local data; `assets/` media; `templates/` presentation; `tests/` test suites; `examples/` explicitly synthetic examples; `output/` generated deliverables; `docs/` additional decisions. Runtime data and generated files are ignored by default; only reviewed, licensed fixtures should be committed. See [repository instructions](../AGENTS.md) and the [roadmap](ROADMAP.md) for milestone acceptance criteria.
