# Cookbook web app

The browser app manages a single local workspace. The browser and CLI share the recipe JSON, cookbook definitions, and asset manifest. Start in **Recipes** to open a card or create a recipe.

## Set up on Windows

Use Python 3.12, Node.js 24 LTS, and pnpm 11.25.0. Node.js includes npm. If PowerShell cannot find `node`, install Node.js 24 for Windows and open a fresh PowerShell window. [Node.js 24 downloads](https://nodejs.org/dist/latest-v24.x/)

From the folder containing `README.md`, run these commands to check Node.js and install the project's pnpm version. If `pnpm.cmd --version` already shows `11.25.0`, continue to the Python setup.

~~~powershell
node --version
npm.cmd install --global pnpm@11.25.0
pnpm.cmd --version
~~~

The first command should show a version starting with `v24.`. The second installs the frontend package manager, and the third checks its version. If an open terminal still cannot find the command, reopen PowerShell. When using the integrated terminal, close and reopen VS Code so it picks up the updated Windows PATH.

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
pnpm.cmd install --frozen-lockfile
pnpm.cmd build
Set-Location ..
~~~

The install and browser-download commands need internet access. Once setup is complete, the app can browse, edit, chart, preview, and print using local files and packages.

## Start and stop

From the project folder, start the app and leave the PowerShell window open.

~~~powershell
.\.venv\Scripts\python.exe -m src.web
~~~

Open [Cookbook](http://127.0.0.1:8765/). This address is on your computer. To stop the app, press **Ctrl+C** in the same terminal that is running the startup command. A server launched in the background can keep running after you close VS Code or Codex. Use `--browser-channel chrome` or `--browser-channel msedge` to choose an installed browser for PDF generation and cookbook sheet previews.

Use `--workspace` to open a different data folder. The folder should contain `data/` and `assets/`. The checkout supplies the schemas and print templates. `--port 8766` is useful if another local program is already listening on the default port.

~~~powershell
.\.venv\Scripts\python.exe -m src.web --workspace "D:\My Cookbook" --port 8766 --browser-channel chrome
~~~

## Reload the app

Save any open recipe or cookbook edits before reloading the browser tab. Use the same Cookbook address you opened when you started the server.

| What changed | How to see it |
| --- | --- |
| A recipe, cookbook, or library JSON file | Press **Ctrl+R** on the app's browser tab to read the current files. |
| PNG or JPEG files added to the icon or flag folder | Open **Assets** or the recipe's **Add icon** picker. If the list is already open, select **Refresh assets**. Reload the tab with **Ctrl+R** to refresh an already open card or cookbook preview. |
| A flag imported from the recipe's **Add flag to Assets** dialog | The region choices and card preview refresh after import. |
| React, TypeScript, or CSS in `web/` | Run the build below and reload the browser tab. If you use `pnpm.cmd dev`, Vite updates the browser served at its own address automatically. |
| Python, JSON schemas, or print templates and their built-in graphics | Press **Ctrl+C** in the PowerShell window running the server. Restart with the same command and options you used to start it, then reload the tab. |

Rebuild the browser files from the project folder with this PowerShell command.

~~~powershell
pnpm.cmd --dir web build
~~~

The build type-checks the frontend and generates `web/dist/`. If both halves changed, build the frontend first, restart the Python server with `.\.venv\Scripts\python.exe -m src.web` and any matching `--workspace`, `--port`, and `--browser-channel` options, then reload the tab.

### Restart when port 8765 is in use

Windows error **10048** means a process already owns the address. The process ID in the failed startup message belongs to the new attempt. Use the actual listener's process ID to find the running server.

1. In PowerShell, run these commands to see which process owns the port.

   ~~~powershell
   $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue |
       Select-Object -First 1
   if ($listener) {
       Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)" |
           Select-Object ProcessId, CommandLine
   }
   ~~~

2. If the command line shows `-m src.web` for the Cookbook server you want to restart, stop it from the same PowerShell window.

   ~~~powershell
   Stop-Process -Id $listener.OwningProcess
   ~~~

3. From the project folder, start Cookbook again and leave the terminal open. Keep any options you used before. If step 1 returned no listener, go straight to this command.

   ~~~powershell
   .\.venv\Scripts\python.exe -m src.web
   ~~~

4. Copy any unsaved browser edits you want to keep, then press **Ctrl+R** on the Cookbook tab.

## Use the app

| Section | Workflow |
| --- | --- |
| **Recipes** | Search names or choose a library, course, or editorial status. Open **Filters** for country, region, category, difficulty, dietary declarations, and time or calorie ranges. Select rows to add them to a cookbook or move them to a library. Use a row's trash button to delete its recipe. |
| **Cookbooks** | Create or open a book. **Add recipes** opens the same search and filters. Choose individual recipes or **Add all matches**. Drag a card or use its move buttons to change order. Use the repeat button to place another copy. To delete a saved book, use its trash button in the list and confirm. |
| **Libraries** | Create a named folder and add recipes from the picker. On save, added recipes move into that folder. **Browse recipes** opens its members in the main catalog. **Remove from library** moves a recipe back to the root when you save. The trash button deletes the recipe from the workspace. |
| **Assets** | Browse Photos, Icons, and Flags. Import an image, inspect its original and portrait when available, and see the recipes that reference it. |
| **Visualizations** | Filter a library, choose a chart, and open a recipe from the results. Click supported chart marks to narrow the results table. |
| **Nutrition & diet** | Reserved for future tools. Edit the existing calorie and dietary fields in Recipes. |

### Write and edit recipes

1. Select **New recipe**. Under **Save in library**, keep **All recipes** to save directly in `data/recipes/`, choose a named folder, or select **New library…** to create one here. Enter the recipe's name. The editor starts with an English draft for one serving.
2. Fill in **Details**. The **Course** dropdown lists the configured courses, which control the card accent. Leave unknown values blank or choose **Unknown** where available.
3. Use **Ingredients** and **Method** for the ordered lists. Ingredients and steps start collapsed and show the text that prints. Click a line to edit its fields, move it, or remove it. **Add ingredient** and **Add step** stay visible as you scroll their lists, and new rows open ready to edit. Enter measured quantities for one serving in grams or milliliters. Include household measures in **Line that prints** where appropriate.
4. In **Origin** under **Details**, select a country. The **Region** field suggests regions with flag artwork for that country and accepts a new name. Older recipes with additional recorded origins list them below the editable pair. In **Artwork**, use **Add photo** to attach the recipe's single photo or **Change photo** to replace it. Use the up and down arrows in **Attached icons** to set the order for icons and dietary badges on the card.
5. Click **Save**. Ingredients and steps can be reordered with their existing translations. Notes and source fields are accessible under **Source, notes, and additional details**. To publish under the existing editorial workflow, save the content as **Reviewed** first.

The preview loads when you open a recipe. It refreshes after a short pause while you type. If the current edit fails preview validation, the app identifies the issue and labels the last valid preview. **Expand** gives the card the full workspace width. Editor forms and the preview use authored recipe text. Existing translation maps and original source fields are carried through saves.

Use **More → Import recipe JSON** on the recipe list to add a JSON file with its own UUID. **Recipe JSON** in the saved recipe editor downloads the current record. To apply the project's category-to-course mapping, open **More → Assign default courses**, run **Check changes**, and use **Apply mapping** when the count matches your intent. This operates on the whole workspace.

Recipe names are unique across the workspace, including named library folders. Cookbook titles are unique in the cookbook folder. Creating or renaming through the app or CLI checks for conflicts, ignoring case, extra whitespace, and equivalent Unicode spellings. Open either record to rename a duplicate that predates this rule.

### Select recipes

Use the checkbox above the recipe rows to select or clear all recipes on the displayed page. Selections on other pages stay selected as you page through the results. The same checkbox is available in the catalog, the cookbook and library recipe pickers, and the library editor. In a picker, **Add all matches** uses every recipe that matches the current filters across all pages.

### Delete recipes

Use the trash button in the **Recipes** list or on a member row in **Libraries**. In the recipe editor, **Delete recipe** is beside **Save**. Select two or more recipes in either list to show **Delete selected**. The confirmation shows which recipes will be deleted from the workspace.

Deletion also removes their saved cookbook placements and library memberships. A cookbook whose last card is removed stays available as an empty definition. Add recipes to it before previewing or printing. Exported PDFs and registered assets are stored separately.

### Import photos, icons, and flags

- **Photo.** Select **Import photo** and choose a JPEG or PNG. The browser shows the original and the generated 2:3 portrait. Choose left, center, or right focus. For a specific crop, open **Set crop coordinates** and enter all four edges in pixels on the oriented original. The app preserves the original and registers the optimized portrait. In the recipe, **Change photo** selects an existing photo or uploads a replacement. Edit the existing photo's alternative text in **Artwork**.
- **Icon.** Select **Import icon**, or copy a PNG or JPEG into `assets/img/optimized/icons/` in the active workspace. **Add icon** in **Artwork** shows the folder's icons. Selecting a standard dietary badge sets the corresponding declaration in **Details** to **Yes**. Removing that badge sets a **Yes** declaration to **Unknown**. **No** suppresses its badge on the card.
- **Flag.** **Add flag to Assets** at the bottom of **Artwork** and **Import flag** in Assets add artwork to the workspace's shared flag collection. The recipe dialog starts with the current country and region. Clear **Region** for a country flag, or enter the region for a regional flag. The recipe's **Details → Origin** values determine which flags print. To add files directly, use `assets/img/optimized/flags/` with the country code and optional region, such as `IT.png` and `IT_Piemonte.png`. Import reports a conflict if different artwork already exists for that place. The card shows the origin's text when artwork is unavailable.

Add attribution and rights when you know them. An import records this information in the manifest. Keep folder-added files at their existing names once a recipe references them. The workspace shares one print portrait per original. For a registered original without a portrait, open its detail view in Assets and select **Prepare centered print portrait**. Asset uploads and folder discovery accept JPEG or PNG up to 32 MiB and 24 million pixels.

### Build and print

A standalone recipe uses a 210 × 99 mm card or a 210 × 198 mm double card. The layout check tries the double card when the regular card overflows and identifies the affected sections if the double card still exceeds the print area. A standalone PDF requires a print portrait. Cookbook sheets can include recipes with a blank photo area.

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
| `data/recipes/` | Recipe JSON saved in **All recipes**. The catalog also includes recipes in its direct subfolders. |
| `data/recipes/<library name>/` | Recipe JSON in a named library. The `.library.json` file carries the library UUID for saved links. |
| `data/cookbooks/` | Titles and ordered recipe UUIDs. A book can repeat a UUID. |
| `assets/manifest.json` and `assets/img/` | Registered asset IDs and metadata, originals and portrait derivatives, and flag and icon folders. |
| `output/` | Generated PDFs. |

To back up, stop edits and copy `data/` and `assets/` together. Copy `output/` as well if your saved print files matter. To verify a restore, place the copy in a new folder, launch with `--workspace`, and open a recipe and its photo before using the restored library.

When opening an older backup with libraries in `data/libraries/`, organize them into folders before browsing by library. [Convert older libraries](backend.md#convert-older-libraries)

| If you see | What to do |
| --- | --- |
| **PowerShell cannot find pnpm** | Complete the [Windows setup](#set-up-on-windows), then reopen PowerShell or restart VS Code to load the updated PATH. |
| **Build the UI** | Run `pnpm.cmd install --frozen-lockfile` and `pnpm.cmd build` inside `web/`, then restart the server from the project folder. |
| **The preview reports that an image needs a `role`** | The browser has newer files than the running Python server. Keep a copy of unsaved edits, restart the server, and reload the tab. |
| **A record changed on disk** | Keep a copy of your edits, then reload the saved record. Recipe editing offers **Reload saved recipe** after a failed save. Reapply the intended changes to the current record. |
| **Missing photo or portrait** | Inspect the referenced photo in Artwork or Assets. Prepare a print portrait or attach an available photo. |
| **Chromium could not render the cards** | Install Playwright Chromium or start the app with `--browser-channel chrome` or `msedge`. |
| **A named JSON file and a validation error** | Fix the specified field or reference. Use the app's preview for printable content and the full recipe editor for the record contract. |
| **Port already in use** | Identify and stop the existing Cookbook process, or use a free port with `--port`. [Port recovery commands](#restart-when-port-8765-is-in-use) |

## Maintain the app

The React/TypeScript source lives in `web/src/`. FastAPI in `src/web/` adapts requests to the Python repositories and services. The same renderer supplies card HTML, A4 sheet previews, and PDFs. The browser runs the shared fit check on card HTML at nominal dimensions. Book previews and exports measure the page using Chromium, with the same slot and page-side calculations. A single background worker serializes print jobs. Save conflicts are checked under the repository's write lock.

The optional recipe `icons` array holds icon asset IDs in display order, including any dietary badges you move. Older recipes open with the photo used for printing and any old icon references alongside their other attached icons. Saving the recipe writes the current format. The app warns about missing attached icons and renders the card with the available artwork. [Recipe schema](../schemas/recipe.schema.json) · [Artwork compatibility](backend.md#recipe-artwork-format)

For frontend development, start the Python app on port 8765. In a separate PowerShell window, run `pnpm.cmd dev` from `web/` and open the local address it prints. Vite provides live updates and forwards API traffic to Python. Run `pnpm.cmd build` before using the Python server to serve the frontend.

The API description is at `/api/openapi.json`. The app uses the following resources.

| Resource | Operations |
| --- | --- |
| `/api/recipes` | `GET` finds and pages recipes, `POST` creates one. `/import` accepts a JSON file and `/assign-courses` checks or applies the default mapping. |
| `/api/recipes/{id}` | `GET` reads the editor record, `PUT` saves it, and `DELETE` removes it and its references. `/json` downloads it and `/preview` returns the saved card HTML. |
| `/api/recipes/bulk-delete` | `POST` a JSON object with an `ids` array to remove the selected recipes and their references together. Both recipe deletion endpoints return the deleted UUIDs and the before and after tokens of affected libraries. |
| `/api/cookbooks`, `/api/libraries` | `GET` lists and `POST` creates. `GET` or `PUT` an individual record by its UUID. |
| `/api/libraries/{id}/recipes` | `POST` a new recipe to save it directly inside that library folder. |
| `/api/cookbooks/{id}` | `DELETE` removes one saved definition by UUID and returns HTTP 204. |
| `/api/previews/card`, `/api/previews/book` | `POST` the current document to preview it. Set `sheet` for a particular A4 side. |
| `/api/assets` | `GET` lists registered and folder-added artwork, looks up usage by ID, and serves images. `POST /preview` or `/import` sends the original JPEG or PNG bytes with crop and classification parameters in the query. |
| `/api/options/artwork` | `GET` returns the standard dietary icon IDs and available flag regions grouped by country code. |
| `/api/analytics` | `GET` returns the report for the current search and library scope. |
| `/api/exports/{kind}/{id}` | `POST` starts a card or book export. Read its status at `/api/exports/{job_id}` and the finished PDF at its `/file` URL. |

The editor reads a `record` and its `token` from the API. Updates send both in a JSON object. A stale token or duplicate name produces HTTP 409. Field problems include a path in `issues` when the validator can identify a field. Asset endpoints use the asset store to resolve IDs from the manifest and artwork folders.

To verify a change, build the interface and run pytest from the project root. Use a short temporary directory on Windows. The browser test uses Chrome by default on Windows, or set `COOKBOOK_TEST_BROWSER` to `msedge` or `chromium`. The test writes to a synthetic workspace.

~~~powershell
pnpm.cmd --dir web build
.\.venv\Scripts\python.exe -m pytest -q --basetemp=tmp/test
~~~

The tests cover recipe round-trips, saved edit conflicts, asset import, library membership, ordered and repeated cookbook placements, real browser editing and preview, and actual single-card and A4 PDF dimensions. The broader renderer suite also checks double cards, batch boundaries, and overflow.
