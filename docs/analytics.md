# Recipe library analytics

Open **Visualizations** in the local web app to explore the report with a library selector, charts, and links to matching recipes. The notebook below exposes the same report for Python analysis. [Web app setup](web-app.md)

The report reads the current saved recipes from `data/recipes/`. It includes draft, reviewed, published and archived records by default. Each recipe is identified by its UUID. All charts and tables use the saved metadata of the matching recipes, so a recipe selected by one origin can also appear under its other recorded origins.

## Open the notebook

In Windows PowerShell, go to the folder containing `README.md`. Create `.venv` first if you are setting up the project for the first time. [Project setup](../README.md#get-started)

```powershell
.\.venv\Scripts\python.exe -m pip install -r docs/requirements-notebook.txt
.\.venv\Scripts\python.exe -m jupyterlab notebooks/recipe_library_analytics.ipynb
```

The install command adds the pinned notebook packages to the project environment. The launch command opens JupyterLab in your browser. Select **Run → Run All Cells** to populate the charts and tables. In VS Code with Jupyter support, open the notebook and select `.venv\Scripts\python.exe` as the kernel. [Notebook](../notebooks/recipe_library_analytics.ipynb) · [Plotly notebook rendering](https://plotly.com/python/renderers/#plotly_mimetype)

Edit **Selection** to explore a subset. For example, set `FILTERS = RecipeFilters(country="IT", time_lt=45)` and `ANALYTICS_FILTERS = AnalyticsFilters(course="dessert")`, then run all cells again. `QUERY` searches recipe names. `RecipeFilters` accepts the same country, region, category, difficulty, dietary, time and calorie filters as the CLI. `AnalyticsFilters` adds status, course, tag, original language and normalized ingredient name. The filters are combined. [Recipe filter reference](backend.md#recipe-selection)

Keep `WORKSPACE = project` to read this checkout, or set `WORKSPACE` to a `Path` for another workspace with a `data/recipes/` directory. Raise `TOP` to show more ranked categories and include more ingredients in the pair analysis. Change `SORT_BY` and `PREVIEW_ROWS` near the end to inspect matching recipes. If a saved recipe fails validation, use the filename and field in the error to fix the JSON, then rerun the notebook. Clear cell outputs before saving for Git because results may include private recipe data.

## Analytics and visualizations

| Area | Measures | Notebook view |
| --- | --- | --- |
| Overview | Recipes in the selection, recorded time and calories, recipes with photos, translated recipes, ingredient lines, distinct named ingredients and known origin countries. | Summary table. |
| Library composition | Counts by status, category, course and tag. | Ranked bars. |
| Culinary origins | Counts by country and by region within a country, plus recipe counts for each country and course combination. | Ranked country and region bars and a country-by-course heatmap. |
| Time, calories and size | Known and missing counts, minimum, median, mean and maximum for total minutes, recorded kcal, servings, ingredient lines and instruction steps. | Statistics table and five distributions with sample sizes. Up to 12 distinct values are shown as exact counts, and wider distributions use histograms. The time-versus-calories scatter plot labels recipes that have both values. |
| Difficulty | Counts on the five-point scale and by course, with unknown ratings shown when present. | Ordered bars and a difficulty-by-course heatmap. |
| Dietary declarations | True, false and unknown counts for vegetarian, vegan, gluten-free and dairy-free. | Stacked bars. |
| Ingredients | Recipes containing each named ingredient, ingredient line counts by unit and recipe counts for pairs among the top ingredients. | Ranked ingredient-name and unit bars and an ingredient-pair heatmap. |
| Language, source and artwork metadata | Counts by original language tag, language with translated text, source type, attached icon ID and number of photos per recipe. | Ranked bars. |
| Dates | Recipe creation and latest update counts by UTC month. | Grouped bars. |
| Data coverage | Present and missing values across recipe metadata and ingredient fields. This includes classification, origins, dietary flags, time, calories, serving and yield information, content, translations, images, dates and provenance. Ingredient coverage includes name, quantity, unit, preparation, group and optional flag. | Two stacked bar charts with recipe and ingredient-line denominators. |
| Recipe drill-down | Matching recipe UUID, title, status, category, courses, country codes, difficulty, recorded time and calories, ingredient and instruction counts, named ingredients, translation languages and missing fields. | Sortable data in a pandas table with a configurable preview. Set `SHOW_DETAILS = True` for the named ingredients and missing field lists. |

### Counting rules

- Recipes with multiple courses, tags, origins, translation languages or attached icons contribute once to each bucket they match. Country counts ignore repeated regions within a single country. Regions use their authored text and the recorded country code. Their counts can overlap across recipes.
- Empty single-value fields and missing course, tag or country assignments appear in the relevant **Unknown** bucket. Coverage shows the presence of regions, translation text, photo and icon references, and timestamps. Numeric summaries use known values, including zero. Calorie summaries use the saved kcal value as authored.
- Ingredient names are grouped by Unicode normalization, case folding and collapsed spaces. The grouping preserves distinctions between spellings and translations. Repeated names within a recipe count once. Unit and ingredient-field coverage count individual lines. An ingredient pair counts once per recipe, in either order. The pair matrix uses the top 12 names by default, with alphabetical ties.
- Translation language counts require at least one piece of authored text in the recipe, ingredients or instructions. The print workflow checks whether a selected translation can render. Image counts come from recipe references. Source rights coverage measures the presence of the authored field. [Print workflows](backend.md)
- Coverage counts a field as present when it has a value. Empty lists and blank text count as missing. Zero, `false` and a quantity range all count as present. Dates use the saved creation and latest update timestamps, one of each per recipe.

## Python API

Run this example from the checkout with the project's Python. The service can also take a list of validated recipes supplied by another adapter.

```python
from pathlib import Path

from src.models.analytics import AnalyticsFilters
from src.models.recipe import RecipeFilters
from src.repositories.assets import AssetStore
from src.repositories.contracts import Contracts
from src.repositories.recipes import JsonRecipeRepository
from src.services.analytics import analyze_recipes

contracts = Contracts(Path("schemas"), assets=AssetStore(Path("assets")))
repo = JsonRecipeRepository(Path("data/recipes"), contracts)
selection = repo.list(filters=RecipeFilters(country="IT"))
report = analyze_recipes(selection, filters=AnalyticsFilters(course="dessert"), pair_limit=12)
payload = report.model_dump(mode="json")
```

`AnalyticsReport` provides the selection and ingredient-line totals, typed `recipes` for drill-down, `counts` for one-dimensional charts, `regions` keyed by country and region, `dietary`, `numeric`, `coverage`, and `ingredient_coverage`. `course_by_country` uses course as `x` and country as `y`. `difficulty_by_course` uses rating as `x` and course as `y`. Cross-tabs and `ingredient_pairs` contain nonzero entries. Use `pair_ingredients` for the pair matrix axes and zero-fill absent combinations. Missing bucket values serialize as JSON `null`. Retrieve the full recipe with `repo.get(row.id)` when needed.

The analytics service operates on the repository's validated recipe models. This keeps the counting rules reusable for Python callers and allows the notebook to choose chart layout and filtering controls. The backend uses the project's existing dependencies. Install the optional notebook requirements for the JupyterLab, pandas and Plotly presentation layer.
