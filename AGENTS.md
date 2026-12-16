# AGENTS.md — Cookbook repository instructions

## Read before changing code

Read `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, and `schemas/recipe.schema.json`. Respect existing files and decisions; inspect the current tree and Git status before modifying it. This scaffold is a starting point, not a completed application. Do not assume previous session outputs exist locally.

## Non-negotiable boundaries

- Keep domain models, repositories, importers, application services, renderers and UI separate. Do not tie domain logic to JSON paths, HTML, React or database details.
- Use one UUID per recipe and stable asset IDs. Recipe filenames use `slug--UUID.json` or `UUID.json`. The UUID stays stable when the slug or filename prefix changes. Cookbooks reference current recipes by UUID.
- Recipe content is independent of visual layout. Use `assets/`, never introduce a parallel `resources/` directory. Resolve images via manifest/asset adapter.
- JSON Schema Draft 2020-12 is the portable contract; keep typed models and validators compatible. When changing the contract, document compatibility, migrations and test fixtures. Do not silently rewrite old data.
- Preserve original source wording and ordering. Never invent quantities, origins, dietary claims, flags, rights, or missing instructions. Use null/empty fields as specified.
- Author and maintain recipes as JSON. Automated source extraction is deferred. Never overwrite user originals or bulk-delete data without explicit authorization.
- Do not silently truncate recipe cards. Detect overflow; use an alternate layout or explicit user approval for shortened content. Nominal size is 210 × 99 mm, with three per A4 portrait sheet; document margin/bleed trade-offs.
- Never put secrets, private recipe data, uploaded PPTX files, large original assets, generated PDFs, databases or caches in Git unless explicitly approved. Do not download or bundle copyrighted media/fonts without rights.

## Development workflow

1. Identify the requested milestone and inspect affected code/contracts. Keep changes scoped; preserve unrelated user changes.
2. Implement the smallest end-to-end useful behavior. No speculative microservices, authentication, databases or frontend scaffolding unless required by the milestone.
3. Prefer clear typed Python, pathlib, UTF-8, structured errors, explicit configuration and deterministic rendering. Pin dependencies once selected. Prefer established libraries to custom parsers. Avoid platform-specific absolute paths.
4. Add tests for normal and failure cases, including cross-field validation and stable IDs. Use synthetic or licensed fixtures, not private recipes. Add regression tests for fixed defects.
5. Run relevant tests and validation; report actual results, commands, limitations and any skipped checks. Do not claim a test passed unless executed. Update docs for changed behavior.
6. Do not push, publish, deploy, delete originals, or perform destructive migrations unless the user specifically asks. No external service calls without a clear need and appropriate permission.

## Recipe authoring

- Write new and revised recipes for one serving. Set `servings` to 1 and scale every ingredient accordingly. Store measured quantities in grams, keep scaled household measures in `original_text` for print, and put preparation directions in the method.
- Use the source's total time in minutes. Include `calories` in kcal for the single serving, using null when the value is unknown.
- Include `vegetarian`, `vegan`, `gluten_free` and `dairy_free` under `dietary`. Use null where the ingredients or source leave a value uncertain. Cards marked vegetarian use the registered leaf icon after the origin flags.

## Testing expectations

- Schema tests: valid examples, invalid difficulty, negative times, malformed UUIDs, unknown fields and missing required keys. Service tests cover range order, duplicate IDs, reference existence and publication checks.
- Repository tests: create/get/list/update/delete, UTF-8 round-trip, atomic write failures, safe paths and collision handling.
- Rendering tests: physical dimensions, A4 page count, font/image readiness, long content, overflow, Unicode, missing assets and deterministic PDF exports. Verify actual PDF properties.

## Decisions and handover

Document significant changes in `docs/` or the architecture document, with reason and alternatives. If ambiguity cannot be resolved from evidence, make a reversible assumption and disclose it; ask only when the choice is consequential or destructive. End each task with a concise summary of changed files, tests, assumptions and unresolved issues. Update roadmap status only after acceptance criteria are met.
