# Cookbook — Architecture

**Status** — The local CLI, JSON repositories, photo optimizer and classic print proof support manually maintained recipes. See the [backend guide](backend.md).
**Scope:** local single-user web application, with a path to a commercial multi-user service.

## 1. Product and guiding principles

The product manages a reusable recipe library and renders printable recipe cards, digital views and complete cookbooks. The first end-to-end milestone is a validated recipe plus an associated image rendered as a 210 × 99 mm card, matching the existing reference layout, with three cards per nominal A4 portrait sheet.

- Content, persistence, assets, presentation and export are separate concerns.
- Keep a modular monolith; do not introduce distributed services until a demonstrated need.
- Prefer simple local persistence and deterministic output. Avoid premature infrastructure.
- Preserve source content, unknown values and provenance; never silently fabricate or truncate recipe data.
- Stable IDs and explicit contracts outlive any storage engine or framework.

## 2. Logical architecture and boundaries

```text
         Hand-authored recipe JSON
                 |
          Validate recipe data
                 |
          Application services
           /       |         \
RecipeRepository  AssetStore  CookbookRepository
           |       |                  |
        JSON     local files       JSON definitions
                 |
     validated recipe + resolved asset + template
                 |
             HTML/CSS renderer -> PDF
```

| Layer | Responsibility | Must not do |
|---|---|---|
| `src/models` | Typed domain model, semantic validation | File I/O or presentation |
| `src/repositories` | Persistence, lookup, atomic writes, asset resolution | HTML |
| `src/services` | Orchestrate recipe editing, review and exports | Depend on concrete storage paths |
| `src/renderers` | Render view models, detect overflow, export | Modify canonical recipe content |
| `src/ui` | User interaction, preview, editing | Bypass service validation |

Dependencies point inward toward the domain. Instantiate concrete adapters at an application composition root. Keep an explicit boundary between API DTOs, domain models and persistence records if they diverge.

## 3. Initial technology choices

The CLI uses Python, Pydantic models, Pillow for image inspection and derivatives, and HTML/CSS with Playwright/Chromium for rendering. The test suite uses pytest. FastAPI and React/TypeScript remain options for a later interactive frontend.

Use JSON Schema Draft 2020-12 (`schemas/recipe.schema.json`) as the portable interchange contract. Pydantic implementation must conform to it; add parity tests so validation does not diverge. Do not hand-maintain inconsistent contracts.

## 4. Recipe data contract

Store one UTF-8 JSON file per recipe as `data/recipes/<slug>--<uuid>.json` or `data/recipes/<uuid>.json`. The UUID identifies the record and stays stable across filename changes. UUIDs are generated once. Use UUIDv4 initially. A recipe's language uses BCP 47. A country's code uses ISO 3166-1 alpha-2 when known. Multiple origin entries support shared culinary origins and region is free text. A recipe has ordered ingredients and instructions, descriptive metadata, image references, provenance and review status.

Difficulty is an integer from 1 to 5 or null for an unknown rating. The template draws five circles. An original source rating may be recorded in provenance.

Recipes can carry optional `translations` maps at the recipe, ingredient, and instruction levels. Keys are two lowercase letters. Keeping translated lines on the original rows lets ingredient amounts and step order live in one place. The recipe-level entry provides the title, description, and display labels for existing groups and regions. Older recipe files can be read as written.

Write new and revised recipes for one serving. Record the source's total time in whole minutes under `time` and include `calories` in kcal for that serving. Use null for unknown values. Zero is explicit. Replace the former `times` object with `time` when editing older recipes. Store measured amounts in grams or milliliters and keep scaled household measures in `original_text` for print. Quantity can be a number, a numeric range, or null. Do not infer missing amounts. Ingredient and instruction group labels support multi-component recipes. Category, course and tags are separate.

The `dietary` object requires exactly four flags named `vegetarian`, `vegan`, `gluten_free` and `dairy_free`. Each value is `true`, `false` or `null` for unknown. Migrate recipes that use the former `labels`, `allergens` and `review_status` fields before validating or printing them. Review dietary declarations before publication. Each `true` flag displays its corresponding registered icon on the card.

Creation and update timestamps use UTC ISO 8601 strings and may be null in a new recipe file. The repository assigns timestamps on save. Preserve originals and report unsupported values. Validation checks structure and cross-field invariants including range order, asset references, valid country and language codes, unique IDs, timestamps and publication completeness. Drafts may be incomplete. Published recipes need verified content and a resolved primary image if required by the selected template.

## 5. Storage

Start with `JsonRecipeRepository` implementing `get(id)`, `list(filters, pagination)`, `create(recipe)`, `update(recipe)`, `delete(id)`. Repository contracts define not-found, conflict, validation and I/O errors. Asset lookup is a separate `AssetStore` interface. Use UUID-based filenames, deterministic JSON serialization, UTF-8 and safe path resolution. Write via a temporary file in the same directory, then replace atomically under a process-safe lock to avoid partial updates. The last successful save is the current record.

SQLite is an optional next step for durable transactional local editing and richer queries. PostgreSQL is the preferred default for hosted multi-user persistence when needed. Keep structured arrays in relational child tables or JSON columns according to query needs; preserve order and IDs. JSON remains a first-class portable interchange format. An eventual export package includes recipe JSON, asset manifest and actual image bytes; JSON alone cannot transport images.

## 6. Asset management

`assets/img/original/` stores imported source images unchanged; `optimized/` and `thumbnails/` hold regenerable derivatives. Preserve existing extracted image folders until a deliberate migration maps them to asset IDs. `assets/manifest.json` maps stable asset IDs to storage-relative paths, media types, hashes, sizes/dimensions and rights metadata. Recipe records reference asset IDs, not filenames, local absolute paths or expiring URLs. Multiple recipes may reference the same asset. Deduplicate identical originals by checksum without losing per-source provenance. Use human-readable filenames where safe, with collision-resistant suffixes. Generate variants by explicit size/quality profiles; never overwrite originals. Do not upscale low-resolution images as a substitute for source quality. Respect EXIF orientation, strip private metadata from distributed derivatives, validate decoded image sizes, and track copyright/attribution. Flags and fonts are separately licensed assets; do not distribute unlicensed files. Later object storage uses the same logical asset IDs through an adapter.

## 7. Recipe entry

Recipes are authored as JSON and saved through the CLI. Photos are selected explicitly and registered in the asset manifest. Automated extraction from PDF and PPTX is deferred. Source coordinates and symbol references in older records are accepted as provenance.

## 8. Rendering and print

Templates consume immutable recipe records and resolved artwork. Odd-numbered pages place portraits left, right, left and even-numbered pages mirror that pattern. The approved card uses a bold uppercase title, accents based on the first stored course, and a torn-paper texture on the inside photo edge. The course color appears in a 2.4 mm strip at the fore-edge of each card, with orange accents for recipes without a recognized course. The metadata row shows country and region, optional time and calories, five difficulty circles, and registered source icons. A description and two columns follow. Template files control layout and decoration. Escape user text, use local assets and fonts, and wait for fonts and images before measuring physical dimensions or exporting.

The regular card trim is 210 × 99 mm, and the double card trim is 210 × 198 mm. A4 is 210 × 297 mm and holds three 99 mm slots. The renderer fills the slots in recipe order and starts a new sheet when the next card needs more room. Typical home printers have nonprintable margins. Use an inset layout or larger stock when needed and distinguish nominal from scaled dimensions. Verify PDF MediaBox and page count. Embed licensed fonts, retain vector text, and aim for source images sufficient for approximately 300 ppi at final crop where practical. The attached reference is a visual guide, not a source of licensed font files or original image bytes.

Measure overflow after layout. Try the regular card down to 9 pt and switch to the double card if content still overflows. Overflow on the double card reports the affected regions and stops the export. The PDF uses the authored wording by default. An explicit `--language` picks the text before layout, and a cookbook checks coverage for each distinct recipe before rendering. Missing image, unresolved metadata, long title, long instructions and international characters require deterministic handling and tests. A local export writes one PDF for the requested card or cookbook. Preserve that PDF for exact reproduction.

## 9. Cookbooks and future services

Cookbook definitions store a UUID, title and ordered recipe UUIDs. The CLI can save an ordered selection from explicit UUIDs, recipe filters or the entire library. Filtered selections use the same matching and order as the recipe list. The chosen IDs are saved at creation time, and each build uses the current recipe files for those IDs. Keep the exported PDF when a particular print copy matters. Chapters, template selection and Schema.org Recipe adapters are possible future features.

For a hosted service, introduce tenant/user ownership at the persistence boundary, enforce authorization for every read/write and asset request, use transactional database updates and object storage, implement backups and restore tests, account export/deletion, rate limits, secure upload processing and monitoring. Keep private user data out of Git. Do not claim allergens, nutrition, licensing or food safety information is verified without evidence. Commercial licensing and privacy review are release gates.

## 10. Repository conventions

`src/` code; `schemas/` interchange contracts; `data/` user/local data; `assets/` media; `templates/` presentation; `tests/` test suites; `examples/` explicitly synthetic examples; `output/` generated deliverables; `docs/` additional decisions. Runtime data and generated files are ignored by default; only reviewed, licensed fixtures should be committed. See [repository instructions](../AGENTS.md) and the [roadmap](ROADMAP.md) for milestone acceptance criteria.
