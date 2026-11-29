# Cookbook — Architecture

**Status** — The local CLI, staged PDF importer, JSON repositories, optimizer and classic print proof are implemented. See the [backend guide](docs/backend.md).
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
PPTX / JSON / manual entry / future web import
                 |
          Import adapters
                 |
       Normalize + validate + review
                 |
          Application services
           /       |         \
RecipeRepository  AssetStore  CookbookRepository
           |       |                  |
        JSON     local files       JSON definitions
                 |
     validated recipe + resolved asset + template
                 |
       HTML/CSS renderer -> preview -> PDF export
```

| Layer | Responsibility | Must not do |
|---|---|---|
| `src/models` | Typed domain model, semantic validation | File I/O or presentation |
| `src/repositories` | Persistence, lookup, atomic writes, asset resolution | HTML or import parsing |
| `src/importers` | Parse sources into candidate records and diagnostics | Silently publish or overwrite |
| `src/services` | Orchestrate use cases, review, imports, exports | Depend on concrete storage paths |
| `src/renderers` | Render view models, detect overflow, export | Modify canonical recipe content |
| `src/ui` | User interaction, preview, editing | Bypass service validation |

Dependencies point inward toward the domain. Instantiate concrete adapters at an application composition root. Keep an explicit boundary between API DTOs, domain models and persistence records if they diverge.

## 3. Initial technology choices

Python backend, Pydantic models, FastAPI when an HTTP interface is needed, python-pptx for presentations, Pillow for image inspection and derivatives, HTML/CSS and Playwright/Chromium for rendering, React/TypeScript for a later interactive frontend, pytest and Playwright tests. Pin dependency versions when implementation begins. These are baseline proposals, not installed dependencies. Start with a CLI or thin service to prove rendering before building the full UI.

Use JSON Schema Draft 2020-12 (`schemas/recipe.schema.json`) as the portable interchange contract. Pydantic implementation must conform to it; add parity tests so validation does not diverge. Do not hand-maintain inconsistent contracts.

## 4. Recipe data contract

One UTF-8 JSON file per recipe, named by its immutable UUID (`data/recipes/<uuid>.json`). Human-readable slugs are not primary keys; renaming a dish must not break references. UUIDs are generated once; use UUIDv4 initially. A recipe's language uses BCP 47; a country's code uses ISO 3166-1 alpha-2 when known. Multiple origin entries support shared culinary origins; region is free text initially. Flags in source material must not be interpreted without a known legend. A recipe has ordered ingredients and instructions, descriptive metadata, image references, provenance and review status.

Difficulty in recipe schema v2 is an integer from 1 to 5 or null for an unknown rating. The template draws five circles. An explicit v1 migration maps easy, medium and hard to 1, 3 and 5 and retains the old score in provenance. A previously unknown rating stays unknown.

Servings and times are nullable. Zero minutes means explicitly no time. Ingredients retain original wording alongside structured fields. Quantity can be a number, a numeric range, or null. Units use canonical codes where possible (`g`, `kg`, `ml`, `l`, `tsp`, `tbsp`, `piece`, etc.). Do not infer missing amounts. Ingredient and instruction group labels support multi-component recipes. Category, course and tags are separate. Use stable lowercase keys and centralize the taxonomy before bulk import. Dietary/allergen declarations are not safety guarantees and must not be inferred automatically for publication. Unknown and empty arrays are distinguished where meaningful.

Schema version is an integer for migration; recipe revision is separate, incremented on persistent changes. Creation/update timestamps are UTC ISO 8601 strings or null for a staged import with unavailable dates; live persistence assigns timestamps. Preserve originals and report unsupported values. Schema validates structure; service checks cross-field invariants (range order, asset references, revision, valid country/language codes, unique IDs, timestamps, publication completeness). Unknown schema versions are rejected or explicitly migrated, never silently rewritten. Drafts may be incomplete; published recipes need verified content and resolved primary image, if required by the selected template. Schema validation alone is not publication approval.

## 5. Storage and migration

Start with `JsonRecipeRepository` implementing `get(id)`, `list(filters, pagination)`, `create(recipe)`, `update(recipe, expected_revision)`, `delete(id, expected_revision)`. Repository contracts define not-found, conflict, validation and I/O errors, not JSON-specific exceptions. Asset lookup is a separate `AssetStore` interface. Use UUID-based filenames, deterministic JSON serialization, UTF-8 and safe path resolution. Write via temp file in same directory then atomic replace, with a process-safe lock if writes are enabled; avoid read-modify-write races and partial updates. Single-file atomicity is not a multi-file transaction; stage and verify imports before committing, track import diagnostics and recovery. No concurrent multi-user writes in the JSON prototype.

SQLite is an optional next step for durable transactional local editing and richer queries. PostgreSQL is the preferred default for hosted multi-user persistence when needed. Use SQLAlchemy and migrations at that stage, not now. Keep structured arrays in relational child tables or JSON columns according to query needs; preserve order and IDs. Migration: back up, validate input, migrate schema versions, import idempotently by ID, reconcile counts/content/asset hashes, and verify export round-trip before switching. JSON remains a first-class portable interchange format. An eventual export package includes recipe JSON, asset manifest and actual image bytes; JSON alone cannot transport images.

## 6. Asset management

`assets/img/original/` stores imported source images unchanged; `optimized/` and `thumbnails/` hold regenerable derivatives. Preserve existing extracted image folders until a deliberate migration maps them to asset IDs. `assets/manifest.json` maps stable asset IDs to storage-relative paths, media types, hashes, sizes/dimensions and rights metadata. Recipe records reference asset IDs, not filenames, local absolute paths or expiring URLs. Multiple recipes may reference the same asset. Deduplicate identical originals by checksum without losing per-source provenance. Use human-readable filenames where safe, with collision-resistant suffixes. Generate variants by explicit size/quality profiles; never overwrite originals. Do not upscale low-resolution images as a substitute for source quality. Respect EXIF orientation, strip private metadata from distributed derivatives, validate decoded image sizes, and track copyright/attribution. Flags and fonts are separately licensed assets; do not distribute unlicensed files. Later object storage uses the same logical asset IDs through an adapter.

## 7. Import pipeline

Read native PPTX shapes/text and image relationships rather than screenshots where possible. Identify recipe slides by structure, not hardcoded position alone; skip introductions, endings and separators with logged reasons. Preserve source filename, slide number (1-based), raw text and asset attribution when known. Detect missing/multiple left-side image candidates, ambiguous flags, overflowing source text and duplicate recipe candidates. Produce a dry-run report and staged drafts, not a destructive update. Keep parsing deterministic; if AI is used, validate its results and require review for ambiguous values. Treat uploads as untrusted: limit file size, decompressed size, member count, image pixel count and allowed types, reject traversal paths and external fetching by default. Never execute embedded macros or active content. Do not log secrets or private content unnecessarily.

## 8. Rendering and print

Templates consume immutable recipe records and resolved optimized assets. The classic sheet alternates a 2:3 portrait left, right and left across three bands. Each card has a two-tone title, five difficulty markers, the source's printed symbols when available, a description and two columns for ingredients and instructions. Uninterpreted symbols retain their source order and carry no origin or dietary classification. Template files control typography, capitalization, margins and decoration. Escape user text, use local assets and fonts, and wait for fonts and images before measuring physical dimensions or exporting.

Nominal card trim size: 210 × 99 mm; A4: 210 × 297 mm. Three exact cards tile a full-bleed sheet with no gutters. Typical home printers have nonprintable margins; offer a printable inset layout or larger stock/bleed when needed and clearly distinguish nominal from scaled dimensions. Verify PDF MediaBox and page count. Embed licensed fonts, retain vector text, and aim for source images sufficient for approximately 300 ppi at final crop where practical. The attached reference is a visual guide, not a source of licensed font files or original image bytes.

Never silently clip content. Measure overflow after layout, report offending regions, support bounded font resizing to a defined minimum (initial target 9 pt, to be verified in a print test), alternate templates or user-approved abbreviated copy. Preserve the canonical recipe. Missing image, unresolved metadata, long title, long instructions and international characters require deterministic handling and tests. Published exports store template version, renderer version, recipe revision IDs and asset checksums or snapshots; preserve the exported PDF for exact reproduction.

## 9. Cookbooks and future services

Cookbook definitions reference ordered recipe IDs, chapter structure, template, language and page format. Do not duplicate recipe content. A published edition pins recipe revisions and asset versions or contains immutable snapshots so later edits do not change it. Define a separate cookbook schema before implementing cookbook persistence. Schema.org Recipe import/export adapters are a future interoperability feature, not the canonical internal model.

For a hosted service, introduce tenant/user ownership at the persistence boundary, enforce authorization for every read/write and asset request, use transactional database updates and object storage, implement backups and restore tests, account export/deletion, rate limits, secure upload processing and monitoring. Keep private user data out of Git. Do not claim allergens, nutrition, licensing or food safety information is verified without evidence. Commercial licensing and privacy review are release gates.

## 10. Repository conventions

`src/` code; `schemas/` interchange contracts; `data/` user/local data; `assets/` media; `templates/` presentation; `tests/` test suites; `examples/` explicitly synthetic examples; `output/` generated deliverables; `docs/` additional decisions. Runtime data and generated files are ignored by default; only reviewed, licensed fixtures should be committed. See `AGENTS.md` for implementation rules and `ROADMAP.md` for milestone acceptance criteria.
