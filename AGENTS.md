# AGENTS.md — Cookbook repository instructions

## Start with the requested change

- Check Git status and read the affected code first. Preserve existing behavior and unrelated user changes. Consult `docs/ARCHITECTURE.md` for changes to application boundaries, `docs/ROADMAP.md` for milestone work, and the relevant JSON schema for changes to data contracts.
- Use existing components and services. Keep calculations, formatting and validation in their shared owners so a rule can be changed in one place. Consolidate demonstrably duplicated logic and remove obsolete paths when they can be retired safely.
- Prefer the smallest useful implementation. Limit investigations, edits and documentation to the task. Avoid speculative features, abstractions, dependencies and infrastructure. If a small request spreads across several components, identify the reason early and resolve duplication where practical.

## Non-negotiable boundaries

- Keep domain models, repositories, importers, application services, renderers and UI separate. Do not tie domain logic to JSON paths, HTML, React or database details.
- Use one UUID per recipe and stable asset IDs. Recipe filenames use `slug--UUID.json` or `UUID.json`. The UUID stays stable when the slug or filename prefix changes. Cookbooks reference current recipes by UUID.
- Recipe content is independent of visual layout. Use `assets/`, never introduce a parallel `resources/` directory. Resolve images via manifest/asset adapter.
- JSON Schema Draft 2020-12 is the portable contract. Keep typed models and validators compatible. Document compatibility for contract changes and preserve existing data.
- Preserve original source wording and ordering. Never invent quantities, origins, dietary claims, flags, rights, or missing instructions. Use null/empty fields as specified.
- Author and maintain recipes as JSON. Automated source extraction is deferred. Never overwrite user originals or bulk-delete data without explicit authorization.
- Do not silently truncate recipe cards. Detect overflow; use an alternate layout or explicit user approval for shortened content. Nominal size is 210 × 99 mm, with three per A4 portrait sheet; document margin/bleed trade-offs.
- Never put secrets, private recipe data, uploaded PPTX files, large original assets, generated PDFs, databases or caches in Git unless explicitly approved. Do not download or bundle copyrighted media/fonts without rights.

## Development and verification

- Prefer direct, readable typed code, pathlib, UTF-8, structured errors and deterministic rendering. Reuse established libraries and pin dependencies. Keep paths portable.
- For visual or formatting changes, use the existing component or formatter and run the frontend build and a focused visual or regression check as applicable. Preserve the precision of source data used in calculations.
- For new behavior, run focused integration tests covering the affected flow. For changes to calculations, contracts, repositories or PDF rendering, include the relevant unit and integration checks for normal and failure cases. Use synthetic or licensed fixtures. Add regression tests when existing coverage misses the defect.
- Build once after related edits and rerun checks affected by later changes. Use broader suites when the change crosses application boundaries or the user requests them. Report actual results and meaningful verification gaps.
- Update the relevant user guide for changed workflows and document significant architectural or contract decisions. Routine presentation changes rarely require architecture or roadmap edits.
- Do not push, publish, deploy, delete originals, or perform destructive migrations unless the user specifically asks. No external service calls without a clear need and appropriate permission.

## Recipe authoring

- Write new and revised recipes for one serving. Set `servings` to 1 and scale every ingredient accordingly. Store weights in grams and use `quantity` with an explicit `unit` for counted ingredients. Link the food catalog to resolve their edible weight, or enter a measured `grams_override` for the whole line. Keep the one-serving wording in `original_text` for print and put preparation directions in the method.
- Use the source's total time in minutes. Include `calories` in kcal for the single serving, using null when the value is unknown.
- Include `vegetarian`, `vegan`, `gluten_free` and `dairy_free` under `dietary`. Use null where the ingredients or source leave a value uncertain. Cards marked vegetarian use the registered leaf icon after the origin flags.

## Decisions and handover

Resolve routine decisions using the existing code and project conventions. Disclose assumptions and ask only about consequential or destructive choices. Summarize the result, verification and outstanding issues concisely.
