# Cookbook web app

The browser app manages a single local workspace. The browser and CLI share the recipe JSON, cookbook definitions, and asset manifest. Start in **Recipes** to open a card or create a recipe.

## Set up on Windows

Run these commands in PowerShell from the folder that contains `README.md`. Use Python 3.12 and Node.js 24. This project uses pnpm 11.25.0. If pnpm is already available, go to the Python install step.

~~~powershell
node --version
npm.cmd install --global pnpm@11.25.0
pnpm --version
~~~

The first command checks Node.js. The second installs the frontend package manager. Reopen PowerShell if the package manager is missing from the command path after installation.

If the checkout already has `.venv`, use it. For a fresh checkout, create the environment from the project folder.

~~~powershell
py -3.12 -m venv .venv
~~~

Install the project's Python packages, including the web server and the existing print tools.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r docs/requirements-web.txt
~~~

Printing uses local Chromium. With Chrome or Edge already installed, you can select it when starting the app. To install Playwright's own Chromium, run the following command.

~~~powershell
.\.venv\Scripts\python.exe -m playwright install chromium
~~~

Build the browser interface. The first command moves into its source directory, the second installs the exact versions in the lockfile, and the third type-checks and builds the app into `web/dist/`. The final command returns to the project folder.

~~~powershell
Set-Location web
pnpm install --frozen-lockfile
pnpm build
Set-Location ..
~~~

The install and browser-download commands need internet access. Once setup is complete, the app can browse, edit, chart, preview, and print using local files and packages.

## Start and stop

From the project folder, start the app and leave the PowerShell window open.

~~~powershell
.\.venv\Scripts\python.exe -m src.web
~~~

Open [Cookbook](http://127.0.0.1:8765/). This address is on your computer. Press **Ctrl+C** in PowerShell to stop the app. Use `--browser-channel chrome` or `--browser-channel msedge` to choose an installed browser for PDF generation and cookbook sheet previews.

Use `--workspace` to open a different data folder. The folder should contain `data/` and `assets/`. The checkout supplies the schemas and print templates. `--port 8766` is useful if another local program is already listening on the default port.

~~~powershell
.\.venv\Scripts\python.exe -m src.web --workspace "D:\My Cookbook" --port 8766 --browser-channel chrome
~~~

## Use the app

| Section | Workflow |
| --- | --- |
| **Recipes** | Search names or choose a library, course, or editorial status. Open **Filters** for country, region, category, difficulty, dietary declarations, and time or calorie ranges. Select rows to add them to a cookbook or library. Use a row's trash button to delete its recipe. |
| **Cookbooks** | Create or open a book. **Add recipes** opens the same search and filters. Choose individual recipes or **Add all matches**. Drag a card or use its move buttons to change order. Use the repeat button to place another copy. To delete a saved book, use its trash button in the list and confirm. |
| **Libraries** | Create a named group and add recipes from the picker. **Browse recipes** opens its members in the main catalog. Use **Remove from library** to edit membership or the trash button to delete the recipe from the workspace. |
| **Assets** | Browse Photos, Icons, and Flags. Import an image, inspect its original and portrait when available, and see the recipes that reference it. |
| **Visualizations** | Filter a library, choose a chart, and open a recipe from the results. Click supported chart marks to narrow the results table. |
| **Nutrition & diet** | Reserved for future tools. Edit the existing calorie and dietary fields in Recipes. |

### Write and edit recipes

1. Select **New recipe** and enter its name. The editor starts with an English draft for one serving. It opens saved recipes with their authored values.
2. Fill in **Details**. The **Course** dropdown lists the configured courses, which control the card accent. Leave unknown values blank or choose **Unknown** where available.
3. Use **Ingredients** and **Method** for the ordered lists. Ingredients and steps start collapsed and show the text that prints. Click a line to edit its fields, move it, or remove it. **Add ingredient** and **Add step** stay visible as you scroll their lists, and new rows open ready to edit. Enter measured quantities for one serving in grams or milliliters. Include household measures in **Line that prints** where appropriate.
4. Use **Artwork** to choose a primary portrait and attach icons. In **Origin** under Details, select a country and enter a region if known. The renderer resolves flags from those values. Older recipes with additional recorded origins list them below the editable pair.
5. Click **Save**. Ingredients and steps can be reordered with their existing translations. Notes and source fields are accessible under **Source, notes, and additional details**. To publish under the existing editorial workflow, save the content as **Reviewed** first.

The preview loads when you open a recipe. It refreshes after a short pause while you type. If the current edit fails preview validation, the app identifies the issue and labels the last valid preview. **Expand** gives the card the full workspace width. Editor forms and the preview use authored recipe text. Existing translation maps and original source fields are carried through saves.

Use **More → Import recipe JSON** on the recipe list to add a JSON file with its own UUID. **Recipe JSON** in the saved recipe editor downloads the current record. To apply the project's category-to-course mapping, open **More → Assign default courses**, run **Check changes**, and use **Apply mapping** when the count matches your intent. This operates on the whole workspace.

Recipe names are unique within the workspace's recipe folder, and cookbook titles are unique within its cookbook folder. Creating or renaming through the app or CLI checks for conflicts, ignoring case, extra whitespace, and equivalent Unicode spellings. Open either record to rename a duplicate that predates this rule.

### Delete recipes

Use the trash button in the **Recipes** list or on a member row in **Libraries**. In the recipe editor, **Delete recipe** is beside **Save**. Select three or more recipes to show **Delete selected**. The confirmation shows which recipes will be deleted from the workspace.

Deletion also removes their saved cookbook placements and library memberships. A cookbook whose last card is removed stays available as an empty definition. Add recipes to it before previewing or printing. Exported PDFs and registered assets are stored separately.

### Import photos, icons, and flags

- **Photo.** Select **Import photo** and choose a JPEG or PNG. The browser shows the original and the generated 2:3 portrait. Choose left, center, or right focus. For a specific crop, open **Set crop coordinates** and enter all four edges in pixels on the oriented original. The app preserves the original and registers the optimized portrait. Open the recipe to check the frame and torn-paper effect in the card.
- **Icon.** Select **Import icon**, then use **Add icon** under a recipe's **Artwork** tab. Manually attached icons have their own order. Source icons remain visible as provenance. The recipe's dietary fields drive the registered dietary artwork.
- **Flag.** Select **Import flag**, choose its country, and enter a region for a regional flag. Enter the same region name in the recipe's **Origin**. The library associates one flag with each normalized country or region key. If a key has different registered artwork, import reports the conflict. The card uses the origin's text label when artwork is unavailable.

Add attribution and rights when you know them. Reimporting an identical registered file reuses its asset ID. The workspace shares one print portrait per original. For a registered original without a portrait, open its detail view in Assets and select **Prepare centered print portrait**. Asset uploads accept JPEG or PNG up to 32 MiB and 24 million pixels.

### Build and print

A standalone recipe uses a 210 × 99 mm card or a 210 × 198 mm double card. The layout check tries the double card when the regular card overflows and identifies the affected sections if the double card still exceeds the print area. A standalone PDF requires a resolved primary portrait. Cookbook sheets can include recipes with a blank photo area.

A cookbook stores ordered recipe IDs. Its sheet preview follows the PDF's A4 pagination and alternating photo placement. A regular card occupies one of the three 99 mm slots on a side, and a double card occupies two consecutive slots. Use the sheet arrows to inspect the layout.

The recipe picker keeps **Add selected recipes** and **Add all matches** visible below the scrolling list in both cookbooks and libraries.

The trash button on the **Cookbooks** list removes the selected definition from `data/cookbooks/` after confirmation. Generated PDFs are stored separately under `output/`.

Open **Print PDF**, keep the registered portrait or select a resolution, and choose **Generate PDF**. If the record has unsaved edits, use **Save & print**. The optional JPEG quality is 1–95. A custom PPI is an alternative to the Low, Medium, and High presets. The result appears at the top of the app when the export is ready. **Open PDF** opens it in the browser's PDF viewer and **Download** saves a copy. The app writes one named PDF in the workspace's `output/` directory.

Use the PDF viewer's **Actual size** or **100%** setting for a physical print check. Typical printers need a margin. Use borderless A4 or larger paper trimmed to size for the nominal 210 mm width. Save a copy of the PDF if you need to reproduce a particular print after the recipes change.

### Explore visualizations

Choose a library and the same recipe filters, then select **Overview & origins**, **Recipe measures**, **Ingredients**, or **Coverage & history**. Within a section, the **Chart** selector changes the view. Course, country, tag, status, ingredient, difficulty, dietary, and scatter views support recipe drill-down where a plotted mark can identify the matching records. The table links to the recipe editor.

Counts come from the same Python report used by the notebook. The report retains unknown declarations and missing values. Numerical charts show the number of known values, and ingredient coverage uses ingredient lines as its denominator. One recipe can contribute to several course or origin buckets. [Counting rules and notebook workflow](analytics.md)

## Workspace and recovery

| Location in the workspace | Contents |
| --- | --- |
| `data/recipes/` | Current recipe JSON keyed by stable UUID. New form-authored recipes get readable filename prefixes. |
| `data/cookbooks/` | Titles and ordered recipe UUIDs. A book can repeat a UUID. |
| `data/libraries/` | Named libraries with unique member recipe UUIDs. |
| `assets/manifest.json` and `assets/img/` | Asset IDs, source bytes, portrait derivatives, and registered flag and icon files. |
| `output/` | Generated PDFs. |

To back up, stop edits and copy `data/` and `assets/` together. Copy `output/` as well if your saved print files matter. To verify a restore, place the copy in a new folder, launch with `--workspace`, and open a recipe and its photo before using the restored library.

| If you see | What to do |
| --- | --- |
| **Build the UI** | Run `pnpm install --frozen-lockfile` and `pnpm build` inside `web/`, then restart the server from the project folder. |
| **A record changed on disk** | Keep a copy of your edits, then reload the saved record. Recipe editing offers **Reload saved recipe** after a failed save. Reapply the intended changes to the current record. |
| **Missing photo or portrait** | Inspect the referenced photo in Artwork or Assets. Prepare a print portrait or attach an available photo. |
| **Chromium could not render the cards** | Install Playwright Chromium or start the app with `--browser-channel chrome` or `msedge`. |
| **A named JSON file and a validation error** | Fix the specified field or reference. Use the app's preview for printable content and the full recipe editor for the record contract. |
| **Port already in use** | Stop the other local server or pass a different `--port`. |

## Maintain the app

The React/TypeScript source lives in `web/src/`. FastAPI in `src/web/` adapts requests to the Python repositories and services. The same renderer supplies card HTML, A4 sheet previews, and PDFs. The browser runs the shared fit check on card HTML at nominal dimensions. Book previews and exports measure the page using Chromium, with the same slot and page-side calculations. A single background worker serializes print jobs. Save conflicts are checked under the repository's write lock.

The optional recipe `icons` array is an ordered list of manually attached asset IDs. Existing recipes may omit it. The library schema adds separate membership records under `data/libraries/`. Existing cookbook entries and asset manifest formats also work in the app. [Recipe schema](../schemas/recipe.schema.json) · [Library schema](../schemas/library.schema.json) · [Architecture](ARCHITECTURE.md)

For frontend development, start the Python app on port 8765. In a separate PowerShell window, run `pnpm dev` from `web/` and open the local address it prints. Vite provides live updates and forwards API traffic to Python. Run `pnpm build` before using the Python server to serve the frontend.

The API description is at `/api/openapi.json`. The app uses the following resources.

| Resource | Operations |
| --- | --- |
| `/api/recipes` | `GET` finds and pages recipes, `POST` creates one. `/import` accepts a JSON file and `/assign-courses` checks or applies the default mapping. |
| `/api/recipes/{id}` | `GET` reads the editor record, `PUT` saves it, and `DELETE` removes it and its references. `/json` downloads it and `/preview` returns the saved card HTML. |
| `/api/recipes/bulk-delete` | `POST` a JSON object with an `ids` array to remove the selected recipes and their references together. Both recipe deletion endpoints return the deleted UUIDs and the before and after tokens of affected libraries. |
| `/api/cookbooks`, `/api/libraries` | `GET` lists and `POST` creates. `GET` or `PUT` an individual record by its UUID. |
| `/api/cookbooks/{id}` | `DELETE` removes one saved definition by UUID and returns HTTP 204. |
| `/api/previews/card`, `/api/previews/book` | `POST` the current document to preview it. Set `sheet` for a particular A4 side. |
| `/api/assets` | `GET` lists assets, looks up usage by ID, and serves registered image variants. `POST /preview` or `/import` sends the original JPEG or PNG bytes with crop and classification parameters in the query. |
| `/api/analytics` | `GET` returns the report for the current search and library scope. |
| `/api/exports/{kind}/{id}` | `POST` starts a card or book export. Read its status at `/api/exports/{job_id}` and the finished PDF at its `/file` URL. |

The editor reads a `record` and its `token` from the API. Updates send both in a JSON object. A stale token or duplicate name produces HTTP 409. Field problems include a path in `issues` when the validator can identify a field. Asset endpoints serve data through the manifest rather than exposing the workspace as a static directory.

To verify a change, build the interface and run pytest from the project root. Use a short temporary directory on Windows. The browser test uses Chrome by default on Windows, or set `COOKBOOK_TEST_BROWSER` to `msedge` or `chromium`. The test writes to a synthetic workspace.

~~~powershell
Set-Location web
pnpm build
Set-Location ..
.\.venv\Scripts\python.exe -m pytest -q --basetemp=tmp/test
~~~

The tests cover recipe round-trips, saved edit conflicts, asset import, library membership, ordered and repeated cookbook placements, real browser editing and preview, and actual single-card and A4 PDF dimensions. The broader renderer suite also checks double cards, batch boundaries, and overflow.
