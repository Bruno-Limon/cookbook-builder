# Cookbook

Repository scaffold for the recipe library and printable cookbook application. No runtime application or dependencies have been installed yet.

Start with [ARCHITECTURE.md](ARCHITECTURE.md), [AGENTS.md](AGENTS.md), [ROADMAP.md](ROADMAP.md) and [the recipe schema](schemas/recipe.schema.json). `examples/recipe.example.json` is a synthetic schema fixture; the asset manifest is intentionally empty.

Validate the schema and example using Python with `jsonschema` installed:

```bash
python -c "import json; from jsonschema import Draft202012Validator, FormatChecker; s=json.load(open('schemas/recipe.schema.json', encoding='utf-8')); Draft202012Validator.check_schema(s); Draft202012Validator(s, format_checker=FormatChecker()).validate(json.load(open('examples/recipe.example.json', encoding='utf-8'))); print('Valid')"
```

Merge this scaffold into an existing repository only after reviewing conflicts. Do not overwrite or move existing extracted images blindly. Use `assets/img/original/` for originals and maintain a stable asset manifest; populate it during the asset inventory milestone. `data/` and `output/` are local runtime directories; `.gitkeep` files preserve the structure in Git.
