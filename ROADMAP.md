# Cookbook — Implementation roadmap

Status key: **planned**, **in progress**, **complete** (acceptance criteria verified). The project scaffold and initial contract are provided; no application implementation is implied.

## Phase 0 — Source asset preparation (in progress / prior work)

Extract original left-hand recipe photos from existing PPTX files, excluding introductions, endings and separators. Preserve source quality, filename/slide mapping and previously extracted folders. Inventory assets and record unknown licensing. Acceptance: report per-presentation recipe, skipped and ambiguous slide counts; reconcile each selected image with its source slide; keep originals unchanged. Prior extraction completion must be verified in the actual workspace.

## Phase 1 — Data foundation (in progress)

Create repository tree, architecture, agent instructions, roadmap and versioned recipe schema. Implement typed models, JSON repository, asset manifest reader and semantic validation. Add fixtures and command-line validation/import-export. Acceptance: schema checks; sample round-trip retains Unicode, ordering and nulls; invalid data rejected; duplicate IDs and stale revisions fail cleanly; unresolved asset references reported; no absolute storage paths in records. No DB server needed.

## Phase 2 — Recipe ingestion (planned)

Implement PPTX adapter, source fingerprint and slide diagnostics, candidate mapping to existing extracted image folders, and staged draft generation. Support batch dry-run, duplicate detection, manual review and explicit commit. Acceptance: representative presentation yields expected recipe count and skipped reasons; titles, ordered text, difficulty and verified geography correctly preserved; no invented missing values; each image link resolves or is flagged; repeat run produces no unapproved duplicate/overwrite. Verify source flags before interpreting them. Enforce file/ZIP/image limits.

## Phase 3 — Printable recipe card (planned; first visible vertical slice)

Before full batch ingestion or UI work, prove a small vertical slice with the sample JSON and a licensed/test image. Recreate reference layout in HTML/CSS; render individual 210 × 99 mm card and three-card A4 portrait sheet, add image fit, font readiness and overflow checks. Acceptance: PDF page sizes checked programmatically (within 0.5 mm); exactly three nominal cards on full-bleed A4; home-printer inset mode clearly labeled if supported; no clipped text; long-title/long-recipe fixtures flagged or rendered in alternate layout; real print test at 100% scale reviewed by user. Source design fidelity and readable font size approved. Then connect batch ingestion output to renderer.

## Phase 4 — Recipe management (planned)

Implement local web API and React/TypeScript UI for browsing, filtering, creating/editing recipes, image management, import review and live card preview. Use service validation and optimistic revision checks. Decide whether JSON is still appropriate or migrate to SQLite if transaction/query needs justify it. Acceptance: user can create/edit/search/import and generate a card without editing files manually; validation errors actionable; data survives restarts; backup/export/import restores equivalent recipes and images; no silent data loss.

## Phase 5 — Cookbook builder (planned)

Define cookbook schema and repository, ordered chapters, cover, contents, themes, recipe selection and page composition. Support repeatable export and immutable edition snapshots. Acceptance: recipes reused across books by ID, chapter/order preserved, page layout and TOC verified, export reproducible from pinned inputs, published book unaffected by later recipe edits.

## Phase 6 — Commercial expansion (planned; separate release gates)

Validate market and deployment requirements before choosing infrastructure. Add PostgreSQL, object storage, multi-tenant authentication/authorization, secure uploads, migrations, backup/restore, observability, usage limits and privacy controls. License recipes/images/fonts and review relevant commercial requirements. Acceptance: tenant isolation tested, private exports/deletions work, concurrent writes safe, restore tested, data migration reconciled, security and rights review complete. Decide on monetization only after core experience is validated.

## Deferred features

Serving scaling, shopping lists, nutrition and verified allergens, translations, recipe variants, sharing, Schema.org Recipe interchange, AI-assisted imports, custom themes and cloud sync. Model for portability now; implement only against a validated use case.

## First implementation ticket

Build the minimal sample JSON -> validation -> asset resolution -> classic HTML -> PDF vertical slice. Start with repository and renderer boundaries, without FastAPI or React if a CLI is enough. Deliver one printable card and one three-card A4 proof with test results, then iterate with user feedback before processing the entire library.
