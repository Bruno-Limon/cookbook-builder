# Cookbook — Implementation roadmap

Status key: **planned**, **in progress**, **complete** (acceptance criteria verified), **deferred** (outside current scope). The [backend guide](backend.md) describes the current workflow and verification.

## Phase 0 — Source asset preparation (in progress / prior work)

Extract original left-hand recipe photos from existing PPTX files, excluding introductions, endings and separators. Preserve source quality, filename/slide mapping and previously extracted folders. Inventory assets and record unknown licensing. Acceptance: report per-presentation recipe, skipped and ambiguous slide counts; reconcile each selected image with its source slide; keep originals unchanged. Prior extraction completion must be verified in the actual workspace.

## Phase 1 — Data foundation (complete)

The recipe contract, typed records, JSON repository, asset manifest and CLI are implemented. Tests cover round-trips, validation, failed writes and unresolved references.

Create repository tree, architecture, agent instructions, roadmap and recipe schema. Implement typed models, JSON repository, asset manifest reader and semantic validation. Add fixtures and CLI commands to validate, save and export JSON. Acceptance: schema checks; sample round-trip retains Unicode, ordering and nulls; invalid data rejected; duplicate IDs fail cleanly; unresolved asset references reported; no absolute storage paths in records. No DB server needed.

## Phase 2 — Automated recipe extraction (deferred)

Recipes are authored and maintained manually as JSON for the current milestone. Revisit automated PDF and PPTX extraction after the core authoring and print workflows.

## Phase 3 — Printable recipe card (in progress)

The card and A4 sheet have passed software checks and visual inspection. Physical print review at 100% and design approval remain open.

Prove a small vertical slice with the sample JSON and a licensed/test image. Recreate reference layout in HTML/CSS; render individual 210 × 99 mm card and three-card A4 portrait sheet, add image fit, font readiness and overflow checks. Acceptance: PDF page sizes checked programmatically (within 0.5 mm); exactly three nominal cards on full-bleed A4; home-printer inset mode clearly labeled if supported; no clipped text; long-title/long-recipe fixtures flagged or rendered in alternate layout; real print test at 100% scale reviewed by user. Source design fidelity and readable font size approved.

## Phase 4 — Recipe management (planned)

Implement local web API and React/TypeScript UI for browsing, filtering, creating/editing recipes, image management and live card preview. Use service validation. Decide whether JSON is still appropriate or migrate to SQLite if transaction/query needs justify it. Acceptance: user can create, edit and search recipes and generate a card without editing files manually; validation errors actionable; data survives restarts; backup and restore preserve recipes and images; no silent data loss.

## Phase 5 — Cookbook builder (in progress)

The book contract stores an ordered list of recipe UUIDs and uses the current recipe for each entry when building. It supports repeated placements and paginates single- and double-height cards across A4 sheets in one PDF. Chapters, covers and contents remain planned.

Card and book exports accept `--language` for manually authored translations stored in the recipe file. The export checks coverage before rendering. The Italian proof uses a regular card and a double card on the same A4 sheet.

Define cookbook schema and repository, ordered chapters, cover, contents, themes, recipe selection and page composition. Acceptance criteria include reusing recipes across books by UUID, preserving chapter and recipe order, verifying layout and contents, and producing repeatable exports from the same inputs.

## Phase 6 — Commercial expansion (planned; separate release gates)

Validate market and deployment requirements before choosing infrastructure. Add PostgreSQL, object storage, multi-tenant authentication/authorization, secure uploads, migrations, backup/restore, observability, usage limits and privacy controls. License recipes/images/fonts and review relevant commercial requirements. Acceptance: tenant isolation tested, private exports/deletions work, concurrent writes safe, restore tested, data migration reconciled, security and rights review complete. Decide on monetization only after core experience is validated.

## Deferred features

Serving scaling, shopping lists, nutrition and verified allergens, recipe variants, sharing, Schema.org Recipe interchange, AI-assisted imports, custom themes and cloud sync. Model for portability now; implement only against a validated use case.

## First implementation ticket

The local JSON-to-print workflow uses the current recipes and writes one PDF per export. Physical print review remains open.

Build the minimal sample JSON -> validation -> asset resolution -> classic HTML -> PDF vertical slice. Start with repository and renderer boundaries, without FastAPI or React if a CLI is enough. Deliver one printable card and one three-card A4 proof with test results, then iterate with user feedback before processing the entire library.
