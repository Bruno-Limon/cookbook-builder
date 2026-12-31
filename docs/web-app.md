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

On first launch, the app copies the existing library into the **Default** space. On later launches, the app opens that space at the usual address. To open another space at the bare address, use `--space ID`.

Use `--workspace` to open a different data folder. The folder should contain `data/` and `assets/`. The checkout supplies the schemas and print templates. `--port 8766` is useful if another local program is already listening on the default port.

~~~powershell
.\.venv\Scripts\python.exe -m src.web --workspace "D:\My Cookbook" --port 8766 --browser-channel chrome
~~~

## Reload the app

Save any open recipe or cookbook edits before reloading the browser tab. Use the same Cookbook address you opened when you started the server.

| What changed | How to see it |
| --- | --- |
| A recipe, cookbook, or library JSON file | Press **Ctrl+R** on the app's browser tab to read the current files. |
| PNG or JPEG files added to, replaced in, or removed from the icon or flag folder | Open **Assets** or the recipe's **Add icon** picker. If the list is already open, select **Refresh assets** to see the current files. Reload the tab with **Ctrl+R** to refresh an already open card or cookbook preview. |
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
| **Recipes** | Search names or choose a library, course, or editorial status. Open **Filters** for country, region, tag, category, difficulty, dietary declarations, and time or calorie ranges. Select rows to add them to a cookbook or move them to a library. Use a row's trash button to delete its recipe. |
| **Cookbooks** | Create or open a book. **Add recipes** opens the same search and filters. Choose individual recipes or **Add all matches**. Drag a card or use its move buttons to change order. Use the repeat button to place another copy. To delete a saved book, use its trash button in the list and confirm. |
| **Libraries** | Create a named folder and add recipes from the picker. On save, added recipes move into that folder. **Browse recipes** opens its members in the main catalog. **Remove from library** moves a recipe back to the root when you save. The trash button deletes the recipe from the workspace. |
| **Assets** | Browse Photos, Icons, and Flags. Import an image, inspect its original and portrait when available, and see the recipes that reference it. |
| **Visualizations** | Filter a library, choose a chart, and open a recipe from the results. Click supported chart marks to narrow the results table. |
| **Food and Nutrient Database** | Filter and sort ingredients, compare two foods, and delete entries with the trash button next to each name. Open an ingredient to edit it or use **Add ingredient** to create one. |
| **Diet Planner** | Plan individual days using a rolling seven-day calendar and compare daily or weekly nutrition totals with adult dietary references. |
| **Shopping list** | Create saved grocery checklists from recipes and ingredients, or generate one from a planned day or week. |

### Manage the food and nutrient database

Open the food database and search by ingredient name. Combine the **Food group**, **Food form**, and **Source match** dropdowns, or open **Filters** to set a minimum or maximum for any catalog nutrient. Foods without a group appear under **Uncategorized**. A nutrient range searches known amounts and includes either bound. [Food and Nutrient Database](http://127.0.0.1:8765/nutrition)

Choose **Overview** above the table for calories, protein, fat, carbohydrates, fiber, omega-3, and omega-6. Switch to **Energy and composition**, **Fatty acids**, **Minerals**, or **Vitamins** to see every nutrient in that category. All amounts use the catalog's per-100 g basis. Select any column heading to sort all matching ingredients, then select it again to reverse the order. The category tabs and column headings stay visible while scrolling the table. Use the horizontal scrollbar above the columns or below the table to reach additional nutrients. Unknown nutrient amounts appear last in either direction. Search, filters and selected ingredients carry across categories. Use the page control above or below the table and choose 24, 50, or 100 entries per page.

Check as many ingredient rows as you need. Picks stay selected while you change pages or filters. **Compare ingredients** is available when exactly two are selected. The comparison shows all 62 nutrient measures per 100 g, with the first selection on the left. The difference is the second value minus the first. Green and `+` indicate a higher value in the second food, and red and `−` indicate a lower value. A dash means a value is unknown. A stored zero appears as `0`.

Select ingredients and click **Used in recipes** to see a list of linked recipes for each selected ingredient, including a count and links to the recipe editor. The lookup covers the current space's libraries and matches the exact catalog ID, not ingredient names or other food forms. Recipes without a catalog link are not included. The page size, action buttons, pagination, and selected ingredient chips remain visible while scrolling the list. Use **Clear selection** to deselect all ingredients.

Open an ingredient to see its USDA link and the filename and line number when the food appears in the original CSV. A reference can identify the particular nutrient values it supplies. Approximate entries point to a comparable food and show the source description in **Notes**. Check the food form before using those values. [USDA FoodData Central datasets](https://fdc.nal.usda.gov/download-datasets/)

Nutrient amounts are per 100 g of the selected food form. For a shell-on entry, use its weight with the shell included. Nutrient amounts are estimated from the edible yield, which is recorded in the ingredient notes. Leave an unknown value blank and enter zero when the source reports zero. To create a food, choose **Add ingredient**, enter its name and form, add any reference links and amounts, and click **Save**. You can rename an ingredient or edit its amount fields from the same screen.

To remove multiple entries from the active space's catalog, select their rows and choose **Delete selected**. Review the ingredient names and forms in the confirmation before deleting them together. Use the trash button next to an ingredient name or choose **Delete ingredient** in the editor to remove a single entry. Recipes linked to deleted entries need replacements for automatic nutrition totals.

Enter **Density (g/mL)** when you have a source for the food's mass per milliliter. The editor and nutrition calculators use it for volume amounts, including measuring spoons. Record the source in the food entry.

The Default catalog includes conversions for matching olive, peanut, sesame, walnut, and safflower oils and for cider, balsamic, red wine, and distilled white vinegars. The conversion divides each source's tablespoon weight by 15 mL. [USDA oil weights](https://ods.od.nih.gov/pubs/usdandb/EPA-Food.pdf#page=115) · [USDA vinegar weights](https://www.ars.usda.gov/ARSUserFiles/80400525/Data/SR27/reports/sr27fg02.pdf#page=150) · [FDA household measures](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/guidance-industry-guidelines-determining-metric-equivalents-household-measures)

Under **Unit weights**, choose **Add unit weight** and enter a count unit such as `piece`, `clove`, or `slice` and its estimated **Grams per unit**. You can store several units for a single food. The weight describes one unit of the selected food form, including discarded parts for shell-on entries. Garlic has an initial working estimate of 5 g per clove in the Default catalog. Click **Save** to make a unit available to linked recipes.

### Plan nutrition

Open **Diet Planner**. The seven calendar cards initially center on the current date. Choose a card to open that day's plan. The arrows slide the entire seven-day window by one day. Open the date field's calendar to jump to a date or use its **Today** option. Choosing a date in the calendar centers the seven cards on that date.

Click **+ Add recipe or ingredient** in the plan, choose the type, and select from the recipe or nutrition catalog. The selected recipes or ingredient are saved directly to the chosen date and immediately contribute to the nutrition totals. Ingredient quantities start at 100 g and recipe quantities at one serving. Changes to servings or ingredient amounts save automatically after a brief pause. Press **Enter** to apply a portion edit immediately. You can add the same recipe or ingredient several times.

If the selected ingredient has **Unit weights** in the food catalog, choose a unit such as a piece, clove, or slice under **Unit** and enter the number of units. The count starts at one, supports fractions, and shows the estimated weight in grams. For example, two pieces of a banana weighing 118 g each add 236 g to the plan. The planned row keeps the selected unit and an editable count with the equivalent weight beside it. Editing the count updates the weight and nutrition totals. The entry uses the unit weight saved when it was added. Use `g` to enter weight directly.

In either add picker, choose a nutrient under **Order by**. Recipe matches show the nutrient total for the whole recipe and ingredient matches use the catalog's per-100 g values. The highest known amounts come first by default. Use the adjacent direction button to reverse the order. All search terms and filters stay active. Recipe ranges sort by their upper end, **Partial** identifies a known subtotal, and unknown amounts appear last in either direction.

Each planned item has its own compact row, with a matching color at both ends, servings for recipes and the catalog food group and selected measurement for ingredients. The row shows its calories, protein, carbs and fat at the planned quantity. Its color identifies its contribution to every nutrient bar and wheel in Daily view. The **+** row uses the next available color. There are twelve main palette colors, ordered to distinguish neighboring rows, and additional shades for longer plans. Remove an entry with its **×** button. Choose **Clear day** and confirm the selected date to remove all entries for that day.

In **Nutritional values**, use **Period** to choose **Daily** for the selected date or **Weekly** for the sum of all seven displayed dates. Every reference scales to the period, so a daily protein target of 100 g becomes 700 g in Weekly view, even when some dates have no entries. Wheel values change from the theme's yellow/orange toward green as a minimum reference is approached. Values within their reference range are green, and values above a maximum or tolerable upper limit are red. A wheel without a reference shows the amount and its colored segments represent shares of that total. The outer ring covers known intake beyond 100% of a reference. Daily bars and wheels use the entry colors. Weekly bars and wheels use up to seven colors, one per date, matching the colors on the calendar cards. The bars have green minimum-reference markers and red maximum and upper-limit markers. Hover over a bar segment to see that recipe, ingredient or date's nutrient amount.

Check the rows you want to use, or choose **Select all** to select all of the current day's rows. Click **Build recipe from ingredients** to open a new, unsaved recipe containing the selected standalone ingredients, linked catalog entries and gram quantities already filled in. If a catalog entry is unavailable, the draft carries its saved ID and quantity for review. Selecting a different date clears the selection. Enter the recipe name and remaining details, then save as usual.

Click **Generate shopping list** at the start of the plan to create a grocery list for the selected **Day** or the seven dates in the current **Week**. The generated list includes every saved recipe serving and standalone ingredient amount in the chosen dates. It opens in the Shopping list section.

The **Hotbar** above the plan keeps frequently used items for the active local user space. Choose **Pin recipes** or **Pin ingredient**. Recipe shortcuts use one serving. For an ingredient, enter grams or choose one of its catalog units when pinning it, and pin the ingredient again if you want to update that amount. Select a shortcut to add its saved measurement to the chosen date. Press **×** on a shortcut to unpin it. Drag a shortcut onto another to reorder them, or focus its grip and press the left or right arrow key. The planner saves the order when you move a shortcut.

Choose **Nutrition profile** to enter age, sex for the reference equations, height, weight, and activity level. The smoking and vegetarian options adjust vitamin C and iron. References apply to adults 19 and older outside pregnancy and breastfeeding. The profile and schedule live in the active local user space.

Choose **Set macros** at the top right of the planner to edit daily calorie, protein, carbohydrate, fat and fiber targets together. Enter a minimum, maximum, or both, then choose **Save macros**. Existing custom macro amounts appear in their corresponding fields. Set up your nutrition profile first if you have not created one.

Open **Custom references** in your nutrition profile to choose other nutrient targets. The planner labels your overrides **custom**. Clear both amounts or remove the custom reference to restore the default value when one is available.

A custom calorie target is used for the **Energy** reference. When you clear both calorie amounts, Energy updates from the protein, carbohydrate, and fat targets at 4, 4, and 9 kcal per gram, respectively. If the targets include a range, the planner calculates each end of the energy range using the corresponding daily amounts. A single target counts toward both ends.

**Nutritional values** shows energy, protein, carbs, fat, and fiber at the top, followed by nutrient wheels and the detailed comparison bars. Find caffeine and alcohol in the detailed **Energy and composition** chart. When a reference has a minimum and a maximum, 100% means you reached the minimum. A wheel labeled **Of maximum** shows how much of a maximum-only reference has been used. Intake ranges show percentages for both ends of the range. Stripes identify totals based on partial catalog data.

Switch between **Energy and composition**, **Fatty acids**, **Minerals**, and **Vitamins**. The nutrient tabs and **Period** filter apply to both the wheels and comparison bars. Each bar starts at zero and scales to fit its intake and reference bounds. The tick marks move toward the left as a high intake stretches the scale. A striped bar compares the known subtotal when data is missing, and the amount column gives the number of affected entries. Open **Nutrition targets** for your daily values, the meaning of the reference markers, and the original sources. [USDA DRI calculator](https://www.nal.usda.gov/human-nutrition-and-food-safety/dri-calculator) · [U.S. and Canadian DRI tables](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables.html) · [National Academies energy equations](https://www.nationalacademies.org/read/26818/chapter/7#100)

The planner shows dietary fiber and **Vitamin D**, which combines D2 and D3. Nutritional values hides the individual oleic acid, alpha-linolenic acid (ALA) and linoleic acid measures. The food catalog retains their values along with starch, soluble fiber, insoluble fiber, arachidonic acid, D2, and D3.

Hover over or select a nutrient wheel or an amount in the detailed chart to see its contributions. In Weekly view, the popup shows the period total followed by all seven dates. Each date has a matching color, a daily subtotal, and the recipes and standalone ingredients contributing to that subtotal. In Daily view, the popup also shows each recipe's contributing ingredients. Wheel popups show percentages of the period reference, or shares of the known total when a reference is unavailable. The detailed chart's amount popup shows exact nutrient quantities and measured ingredient weights. Recipes and standalone ingredients are ordered from highest to lowest contribution, using the upper end of each range. Dates appear in calendar order.

Hover over or focus the filled portion of a comparison bar to see the intake amount. Hover over or focus a tick to read that individual reference value. Each tooltip uses the same units and period as the table.

#### Vitamin and mineral upper intake levels

With an adult profile, the **Vitamins** and **Minerals** tabs show tolerable upper intake levels (ULs) alongside intake targets. The planner uses U.S. and Canadian Dietary Reference Intakes for healthy adults aged 19 and older. A UL applies to habitual daily intake. The risk of adverse effects can increase above it. Sodium uses its chronic disease risk reduction reference (CDRR). Potassium and vitamins B1, B2, B5, B7, B12, and K have intake targets only. [DRI definitions](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables.html) · [Vitamin tables](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/reference-values-vitamins.html) · [Mineral tables](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/reference-values-elements.html)

A UL for total intake gets its own tick and an above-limit or crossing indicator when the logged amount warrants it. Custom targets can appear alongside the published UL. Weekly charts compare the seven-day totals with seven days of total-intake limits. Limits for a particular form or source appear as daily values for reference because the catalog records combined nutrient amounts.

| Nutrient | Adult UL per day | Applies to |
| --- | --- | --- |
| Vitamin A | 3,000 µg RAE | Preformed vitamin A |
| Vitamin C | 2,000 mg | Total intake |
| Vitamin D | 100 µg | Total intake |
| Vitamin E | 1,000 mg | Alpha-tocopherol from supplements or fortified foods. [NIH vitamin E guidance](https://ods.od.nih.gov/factsheets/VitaminE-HealthProfessional/) |
| Niacin (B3) | 35 mg | Synthetic niacin from supplements or fortified foods |
| Vitamin B6 | 100 mg | Total intake |
| Folate (B9) | 1,000 µg | Folic acid from supplements or fortified foods, measured as folic acid |
| Calcium | 2,500 mg at ages 19–50, 2,000 mg at 51 and older | Total intake |
| Chloride | 3,600 mg | Total intake |
| Copper | 10 mg | Total intake |
| Fluoride | 10,000 µg | Total intake |
| Iron | 45 mg | Total intake |
| Magnesium | 350 mg | Magnesium from supplements or medicines |
| Manganese | 11 mg | Total intake |
| Molybdenum | 2,000 µg | Total intake |
| Phosphorus | 4,000 mg at ages 19–70, 3,000 mg at 71 and older | Total intake |
| Selenium | 400 µg | Total intake |
| Zinc | 40 mg | Total intake |

#### Supplemental adult references

The planner keeps the existing U.S. and Canadian DRIs where available. Supplemental references link to their source beside the value. Percentages convert to grams using the profile’s estimated energy. The ANSES oleic acid range uses that budget as non-alcohol energy. Food-label references and the alcohol avoidance guide use neutral comparison bars. Approximate references use the regular comparison colors. The chart turns green at or above the vitamin estimates and at or below the sugar estimates.

| Catalog measure | Additional reference | Source |
| --- | --- | --- |
| Saturated and trans fats | Upper guidelines of 10% and 1% of energy, respectively | [WHO fat guidance](https://www.who.int/news/item/17-07-2023-who-updates-guidelines-on-fats-and-carbohydrates) |
| Total polyunsaturated fat, omega-3, and omega-6 | 6–11%, 0.5–2%, and 2.5–9% of energy, respectively. Linoleic acid is the basis for the FAO omega-6 range. | [FAO expert report, table 2.1](https://www.fao.org/4/i1953e/i1953e00.pdf#page=26) |
| Oleic acid, EPA, and DHA | Oleic acid 15–20% of non-alcohol energy. EPA and DHA 250 mg per day each. | [ANSES fatty acid references](https://www.anses.fr/en/article/fats) |
| Added sugars | Upper guideline of 6% of energy | [American Heart Association](https://www.heart.org/en/healthy-living/healthy-eating/eat-smart/sugar/added-sugars) |
| Total sugars and cholesterol | Food-label comparison values of 90 g and 300 mg per day, respectively | [EU label reference intakes](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=oj%3AJOC_2018_196_R) · [FDA Daily Values](https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels) |
| Caffeine | 400 mg per day for healthy, nonpregnant adults | [EFSA caffeine assessment](https://www.efsa.europa.eu/en/topics/topic/caffeine) |
| Alcohol | 0 g as a guide for avoiding alcoholic drinks | [European Code Against Cancer](https://cancer-code-europe.iarc.who.int/wp-content/uploads/2025/10/European-Code-Against-Cancer-5th-edition.pdf) |
| Folate | Approximately 400 µg per day in catalog units. The published target accounts for how well folic acid is absorbed. | [NIH folate guidance](https://ods.od.nih.gov/factsheets/Folate-HealthProfessional/) |
| Niacin | Approximately 14 mg per day for women and 16 mg for men in catalog units. The published target includes niacin the body makes from tryptophan. | [NIH niacin guidance](https://ods.od.nih.gov/factsheets/Niacin-HealthProfessional/) |
| Sucrose, glucose, and fructose | Approximate upper comparison marks of 56 g, 19 g, and 22 g per day, respectively. | [NutriNet-Santé study](https://doi.org/10.1093/ajcn/nqaa246) |
| Lactose, maltose, and galactose | Approximate upper comparison marks of 14 g, 2.5 g, and 0.3 g per day, respectively. | [NutriNet-Santé study](https://doi.org/10.1093/ajcn/nqaa246) |
| Total sugar alcohols | Approximate upper comparison mark of 20 g per day based on EU tolerability evidence for polyols in solid foods. | [EU polyol regulation](https://eur-lex.europa.eu/eli/reg/2021/1175/oj/eng) |

The individual sugar estimates use rounded 75th-percentile intakes from the French NutriNet-Santé adult cohort. Each describes observed intake for that sugar. Use the sugar marks individually as planning comparisons. [NutriNet-Santé study](https://doi.org/10.1093/ajcn/nqaa246)

Fatty acid categories overlap, and each reference applies to its own measure. Check intake on individual days when using daily limits, especially for caffeine.

#### Measures without a comparable adult reference

| Catalog measure | Why the reference is blank |
| --- | --- |
| Total monounsaturated fat | Nordic guidance gives 10–20% of energy for cis-monounsaturated fat. The catalog’s total combines source data without a consistent cis-only basis. [Nordic Nutrition Recommendations](https://pub.norden.org/nord2023-003/recommendations.html) · [USDA documentation](https://fdc.nal.usda.gov/Foundation_Foods_Documentation/) |
| DPA | The general adult guidance covers total omega-3 and provides targets for specific fatty acids such as ALA. [FAO expert report, chapter 2](https://www.fao.org/4/i1953e/i1953e00.pdf#page=31) |

### Make a shopping list

Open **Shopping list** and choose **New shopping list**. Give the list a name, add as many recipes and individual ingredients as needed, and set each recipe's servings or each ingredient's amount in grams or an available catalog unit. Click **Generate shopping list** to save the grocery checklist. You can also generate a named list directly from the Diet Planner for the chosen day or seven-day calendar window.

The Shopping list overview shows one row per saved list, with its date and progress. Sort the rows by date, number of items, items remaining or name, and use the direction button to reverse the sort. Select a list name to open it or use the trash button to delete it after confirmation.

Choose **Pantry staples** on the overview to manage ingredients you normally keep at home. Salt, pepper and olive oil start as exclusions, including common varieties such as sea salt, black pepper and extra-virgin olive oil. Use **Add ingredient** to choose a catalog entry. Remove entries with the × button and save the exclusions. The preferences apply per local user space when generating lists or adding and changing portions.

In the recipe editor’s **Recipe actions** menu, select **Generate shopping list**, enter the servings, and choose a new or existing shopping list. If the recipe has unsaved changes, the confirmation button saves them before adding the ingredients. Adding to an existing list combines quantities with the previously saved groceries, keeps their date range, and clears the checks for items that need additional amounts.

In the cookbook editor, choose **Generate shopping list**. Enter the number of servings to use for each recipe, then choose a new or existing shopping list. Repeated print copies count once. A new list starts with the cookbook title, which you can edit. Adding to an existing list combines quantities with its saved groceries. The confirmation saves any unsaved cookbook changes before opening the checklist.

Each list combines matching catalog ingredients and groups them by food group. Recipe quantities scale from the recipe's recorded servings to the requested servings. Linked food forms retain their separate identities. Grid and touch-friendly checklist rows show the ingredient name and combined amounts, including ranges. Counted foods are added together before the checklist rounds up to whole units. A list showing 2.5 cloves required displays 3 cloves to buy. The `≈` symbol identifies quantities estimated from weights using an unambiguous catalog unit. Exact quantities are retained for subsequent additions. Unlinked foods appear under **Uncategorized**. Legacy measured units stay visible when a weight conversion is unavailable. An amount needing review carries the original ingredient wording.

Tap an ingredient's checkbox or row to mark it as purchased, and tap again to uncheck it. Progress is saved for each list, including when you reopen it on a phone. Choose **Edit list** to rename the list, add or remove sources, or change quantities. Updating the portions refreshes the ingredient totals and keeps the checks on matching items whose amounts and unresolved quantities are the same. Items with changed amounts become unchecked. A saved list captures the portions and ingredient amounts at creation or update, so later diet plan edits do not change a grocery trip in progress.

### Change the interface language

Select the globe and language code at the bottom of the sidebar to choose **English**, **Italiano**, or **Español**. English is the default. The interface switches immediately, including while you edit a recipe, and the browser remembers your choice at the same address. Recipe content, saved names, artwork and theme names are shown as authored. Card previews and PDFs keep using the recipe's print language.

Interface messages live in [the frontend message catalog](../web/src/messages.ts). When adding a message, supply all three versions and keep the same placeholders for values such as names and counts.

### Change the theme

Select the color ribbon at the bottom of the sidebar to see the active theme and choose **Blueberries and Cream**, **Burnt Honey**, **Dark Passionfruit**, or **Light Passionfruit**. Blueberries and Cream is the default. The palette applies immediately, and your browser remembers it the next time you open Cookbook at the same address. If you had Passionfruit Tart selected, it now appears as Dark Passionfruit. Card and A4 preview artwork and exported PDFs use the print templates.

### Create and switch users

Open **User space** using the user icon at the bottom of the sidebar. Enter a name, then select **Create user**. Cookbook assigns a space ID, creates its folders, and opens it at `/spaces/<id>/recipes`. To return to an existing space, choose it under **User** and select **Change user**. Reload a space URL to open that same space again.

Every new space starts with its own copies of the country flags, base recipe icons, and print effects. Add regional flags as needed for that space. Changes to the starter pack apply to future spaces. Photos, artwork, recipes, and cookbooks belong to the space open in that tab. Anyone who can reach the local server can open its spaces.

### Write and edit recipes

Select **Carousel** on **Recipes** to preview the printable cards for the current search and filters. Double cards show their top half at the same height as single cards. Select **Double card · View full card** to open the expanded preview. Click or tap a faded neighboring card to bring it to the front. Swipe, drag, use the arrows, or enter a recipe number to browse. On desktop, you can also turn the mouse wheel over the cards. Select the recipe title to open its editor. Select **Carousel** again to return to the table.

Browse the vertical photo stack with a swipe, mouse drag, or mouse wheel. The name follows the centered photo while the full card stays in place. Select any visible photo to show its full card. Moving the full-card carousel also brings the photo stack to that recipe. With the photo stack focused, use the up and down arrow keys to browse and **Enter** to preview.

Use **Previous recipe** and **Next recipe** at the top of a saved recipe to move through the list you opened it from on **Recipes**, including its filters and sort order across pages. From a direct link, the buttons follow **All recipes** in its default order. The editor asks before discarding unsaved changes.

1. Select **New recipe**. Under **Save in library**, keep **All recipes** to save in the active space's recipe folder, choose a named folder, or select **New library…** to create one here. Enter the recipe's name. The editor starts with an English draft for one serving.
2. Fill in **Details**. The **Category** dropdown lists categories used by saved recipes across all libraries. To add one, choose **Other category…**, enter a lowercase key such as `summer-salad`, and save the recipe. That category will be available when you open another recipe. The **Course** dropdown lists the configured courses, which control the card accent. Leave unknown values blank or choose **Unknown** where available.
3. Use **Ingredients** and **Method** for the ordered lists. Ingredients and steps start collapsed and show the text that prints. Click a line to open or close its fields. You can leave several lines open and use the move arrows and remove button on any line. **Add ingredient** and **Add step** stay visible as you scroll their lists, and new rows open ready to edit. Choose the **Measurement unit** and enter one serving's amount. Put preparation directions in **Method**. Include household measures in **Print** where appropriate.
4. In **Origin** under **Details**, select a country. The **Region** field suggests regions with flag artwork for that country and accepts a new name. Older recipes with additional recorded origins list them below the editable pair. In **Artwork**, use **Add photo** to attach the recipe's single photo or **Change photo** to replace it. Use the up and down arrows in **Attached icons** to set the order for icons and dietary badges on the card.
5. Click the **Save** icon beside the three-bar **Recipe actions** menu. Ingredients and steps can be reordered with their existing translations. Notes and source fields are accessible under **Source, notes, and additional details**. To publish under the existing editorial workflow, save the content as **Reviewed** first.

In **Method**, hover over the center of the gap before a step to reveal the small **+**. Tap the visible **+** on a touch screen. The editor inserts and opens a new step at that position, including before the first step. **Add step** at the top appends a step as before.

Open a method step and use its **Timers** section above **Group** to add reusable timers. Choose **Add timer**, optionally name it, enter its minutes and seconds, and confirm with **Add timer**. Use the pencil or remove button to change existing presets. A collapsed step shows the saved duration or number of timers. Click the recipe's **Save** to store the presets with their steps. They follow their steps when reordered.

Open **Choose ingredient** on a recipe line to search the active space's food catalog by name or form. Start with **All food groups** or choose a group to browse its entries. Foods without a group appear under **Uncategorized** and in the full search. The picker and the selected field show the form, such as **Chicken Breast (Skinless, Raw)**. The recipe saves that form's catalog ID and the base name. Edit **Print** to control the card wording. A line with an older ingredient name can be linked when you edit it. If a catalog entry is deleted or unavailable after importing a recipe, choose another entry to repair its link.

For a counted ingredient, select a unit such as **clove** and enter the count. The linked food's conversion fills **Weight (g)** automatically. If you measured a different weight, enter the total for this line in **Weight override (g)**. Clear the override to use the catalog conversion again. Ranges can have minimum and maximum weights. Selecting a different measurement unit lets you enter its amount, or uses the resolved weight when switching to grams.

Beside **Print**, choose **Use measured amount** to generate wording such as `2 garlic cloves`, or **Use weight** to use the resolved grams, such as `10 g garlic`. The highlighted choice follows subsequent amount or weight edits and is saved with the ingredient. Type directly in **Print** to use handwritten wording. Changing a count also updates recognizable counted amounts in handwritten lines, including any accompanying preparation wording. Earlier ingredient records remain editable with their stored wording.

Card previews and PDFs show linked food forms in smaller, lighter parentheses, for example `150 g milk (Whole)`. Use **Show ingredient varieties** in the card preview controls to hide or show these labels, then save the recipe to keep that choice for its card and cookbook PDFs. The card also formats simple household amounts using fractions such as `1/2 teaspoon` and `1 1/2 teaspoons`. The numeric fields and saved print wording stay as entered. Gram and milliliter amounts keep their decimal formatting.

Calories, protein, fat, and carbs sit beside the collapsed line for the entered portion. Quantity ranges show nutrition ranges, and a dash marks an unknown nutrient value. Open the line and click the selected name next to **Ingredient name** to see its catalog entry in a new tab. The card adds the calories across the recipe as written, including optional ingredients. An incomplete line makes the card say **Calories pending**. Volumes calculate weight when the linked food has a density. Counts calculate weight when the linked food has a matching unit weight. The measured weight override can supply either conversion.

The card preview recalculates as you edit ingredients and amounts. In **Details**, leave **Calories (kcal)** blank to use the calculation. Enter a value to override the total printed on the card. Existing saved calorie values act as overrides. Clear the field to return to the calculated total. Individual ingredient amounts and the calculated total remain visible in the editor while an override is active. All calorie readouts use whole kcal rounded down, including the nutrition database, planner, recipe lists, analytics and printable cards. For example, 546.65 kcal displays as 546 kcal. Calculations use the original precision, and other nutrients keep their existing decimal formatting.

Open **Nutrition** beside **Artwork** to display **Nutrition at a glance** for the whole recipe on the right, in place of the card preview. Keep any editor tab open on the left. On **Ingredients**, change measured amounts or linked foods and follow the totals as you edit. Switch nutrient groups for amounts in grams, milligrams, or micrograms. **Partial** means the total uses known contributions, and a dash means the amount is unknown. A calorie override appears as **Manual calories**. Select **Close nutrition** to return to the card preview with your current edits.

The preview loads when you open a recipe. It refreshes after a short pause while you type. If the current edit fails preview validation, the app identifies the issue and labels the last valid preview. **Expand** gives the card the full workspace width. Editor forms and the preview use authored recipe text. Existing translation maps and original source fields are carried through saves.

Use the **Import recipe JSON** upload icon beside **New recipe** to add a JSON file with its own UUID. **Recipe JSON** in the saved recipe editor downloads the current record.

Recipe names are unique across the workspace, including named library folders. Cookbook titles are unique in the cookbook folder. Creating or renaming through the app or CLI checks for conflicts, ignoring case, extra whitespace, and equivalent Unicode spellings. Open either record to rename a duplicate that predates this rule.

### Cook a recipe

Open a recipe and choose **Cooking mode** from **Recipe actions**. The screen uses the current recipe, including any edits you have open. Change **Servings** with the plus and minus buttons or enter a positive amount directly. Counts, weights, volumes, and recognizable leading amounts in the printed wording scale relative to the recorded servings. The right-hand amount shows the resolved weight in grams when available. For example, a recipe with 1 garlic clove at 5 g shows 2 garlic cloves and 10 g when doubled. Written phrases without scalable amounts, such as ingredients to taste, remain available as a reference. A recipe with no recorded servings starts at one, with a message identifying that assumption.

Tap the ingredient rows to check them off. Choose **View method** to read the instructions one at a time in large text, and use **Previous step** and **Next step** to navigate. On a phone, the **Ingredients**, **Method** and **Timers** tabs remain accessible while you scroll.

Cooking mode loads every timer defined within the recipe's method. Current-step presets are ready to start, and on a phone they also appear beneath the instruction. Tap the play button when you begin that part of the recipe. Running and paused timers stay at the top of the compact **Timers** list, followed by the current step's ready timers. Expand **Upcoming timers** or **Other step timers** to access presets from the other steps. **Completed timers** opens when a timer expires and can be collapsed afterward.

Choose **+ Add timer** for an additional timer during the current session. Enter minutes and seconds, optionally give it a name, and choose **Add**. Tap the play button when you want to start the timer. Each timer shows its method step, status and countdown, with buttons to pause, resume, reset or remove it. Select **+1 min** to extend the countdown by one minute. A paused or ready timer keeps its status, and a completed timer starts an extra minute immediately. Reset restores the timer's starting duration. When a countdown finishes, the screen shows an alert and plays a chime if browser audio is available. Timers keep counting while you switch steps and tabs.

Cooking mode requests **Keep screen awake** when you open it. Toggle the control if you want to allow the display to sleep. It reacquires the screen wake lock when you return to the tab when the browser permits it. If the status says **Screen may sleep**, the browser or device has denied or does not support the request. The wake lock typically requires localhost or a secure HTTPS address.

The serving changes, checkmarks, step position and timer activity belong to the current cooking session. Opening a new session loads the recipe's preset durations again. Closing cooking mode or reloading the page ends the session and releases its wake lock. The recipe editor and its current edits are available again when you close cooking mode.

### Design a recipe card

In **Details**, highlight any part of the **Recipe name** and choose **Accent selection**. The card preview colors the selected text using the card's accent color. **Automatic** uses the standard title coloring. **No accent** displays the entire title in the regular text color. Click **Save** to use the selection in the recipe card and cookbook PDFs. If you edit the title so the selection no longer matches, the title uses **Automatic**.

Use **Card preview** to compare layouts while you edit. **Photo position** has **Left**, **Right**, and **Automatic**. Automatic puts the photo on the left for an individual card and follows the sheet's alternating pattern in cookbooks.

Select **Adjust photo** to edit the image directly on the card. Drag the photo to move it inside the frame. Drag a corner handle to zoom and crop, or drag an edge handle to stretch horizontally or vertically. When a photo or handle has keyboard focus, the arrow keys make the same adjustments. **Center photo** restores a centered crop from the editing source. **Cancel** restores the framing from before you opened the editor. **Done** hides the handles. Click **Save** to use the framing in the recipe preview, cookbook sheets, and PDFs.

Each edit opens the original centered. **Save** replaces the optimized portrait at the same path, so every recipe using that photo sees the new version. Double cards show the center square of that portrait. If a legacy photo is missing its original, attach the original to adjust it again.

**Card size** has **Single** (210 × 99 mm), **Double** (210 × 198 mm), and **Automatic**. Automatic starts with Single and switches to Double if the content needs more room. An explicit size stays selected so you can see exactly where content overflows. If it overflows, choose a size that fits before printing.

**Card accent** follows the first course by default. Choose **Custom color** to set this card's accent. Drag on the color wheel, adjust the sliders, or enter a six-digit hex value such as `#427651`. The wheel, sliders, hex field, and card preview show the same color. Click **Save** to use the recipe's selected settings in its PDF and wherever that recipe appears in a cookbook.

Select **Edit course colors** to open the workspace palette. Choose a course, adjust its color, and click **Save course colors**. **Reset color** restores the original color for the selected course. **Back to recipe** returns to the editor with your draft intact. Saved course colors apply to cards using **Use course color**.

### Filter recipes

Choose a **Library**, then open **Filters** for **Country**, **Region**, **Tag**, **Category**, **Difficulty**, and dietary declarations. **Course** and **Status** are available above the list. **All recipes** uses the entire workspace.

Choose a **Food group** to find recipes containing any linked ingredient in that group. The adjacent **Ingredient** dropdown then lists all catalog entries in the selected group, including their food forms. Choosing a specific ingredient matches its exact ID. Changing the group clears the ingredient selection, and **Uncategorized** includes linked catalog entries without a group. The filters combine with the other recipe filters and work in recipe pickers too; unlinked ingredient text is not treated as a catalog reference.

The recipe metadata dropdowns show choices from saved recipes that match the search and the other active filters. For example, choosing a country with no tagged recipes leaves **Any tag** as the only Tag choice. Difficulty shows the ratings recorded by the matching recipes. Country and region match the same recorded origin. To broaden the results, select **Any** in a filter or use **Clear**. Switching libraries keeps metadata selections available in the new library; the food dropdowns always show the current space's full catalog.

### Sort recipes

Click any data column header in **Recipes** to sort across all matching pages. Click it again to reverse the order. The list shows **Calories** in kcal and **Difficulty** out of five. Unknown values appear at the end in either direction.

### Select recipes

Use **Per page** to show 24, 50, or 100 recipes. The default is 50. Changing the page size returns to the first page and keeps your filters, sort order, and selections.

Recipes and Assets show the current page and total above and below the results. Type a page number and press **Enter** to jump there, or use the arrows. The same control is available in recipe and asset pickers and the matching recipes table in Visualizations.

Use the checkbox above the recipe rows to select or clear all recipes on the displayed page. Selections on other pages stay selected as you page through the results. The same checkbox is available in the catalog, the cookbook and library recipe pickers, and the library editor. In a picker, **Add all matches** uses every recipe that matches the current filters across all pages.

### Delete recipes

Use the trash button in the **Recipes** list or on a member row in **Libraries**. In the recipe editor, choose **Delete recipe** from **Recipe actions**. Select two or more recipes in either list to show **Delete selected**. The confirmation shows which recipes will be deleted from the workspace.

Deletion also removes their saved cookbook placements and library memberships. A cookbook whose last card is removed stays available as an empty definition. Add recipes to it before previewing or printing. Exported PDFs and registered assets are stored separately.

### Import photos, icons, and flags

The **Assets** screen opens in a compact **Grid** with names and small thumbnails. Select **List** for separate **Width** and **Height** columns. Click either header to sort numerically across all pages for the current asset type and search. **Per page** offers 24, 50, or 100 assets, with 50 as the default. Open any item to view its original dimensions and artwork.

- **Photo.** **Import photo** opens a centered portrait with the same drag and resize handles as **Card preview**. You can upload JPEG, PNG, and still AVIF or WebP. The space saves JPEG and PNG uploads as supplied in `img/original/`. It converts AVIF and WebP to JPEG, or PNG if the photo has transparency, before saving. The selected portrait goes in `img/optimized/`. You can import from **Assets** or from **Add photo** and **Change photo** in a recipe's **Artwork** tab.
- **Icon.** Select **Import icon**, or copy a PNG or JPEG into `assets/spaces/<id>/img/optimized/icons/`. **Add icon** in **Artwork** shows both custom and base icons. Selecting a standard dietary badge sets the corresponding declaration in **Details** to **Yes**. Removing that badge sets a **Yes** declaration to **Unknown**. **No** suppresses its badge on the card.
- **Flag.** **Add flag to Assets** and **Import flag** add artwork to the current space. The recipe dialog starts with the current country and region. Clear **Region** for a country flag, or enter the region for a regional flag. To replace a country flag through the app, delete that space's copy before importing the replacement. To add files directly, use `assets/spaces/<id>/img/optimized/flags/` and a filename such as `IT.png` or `IT_Piemonte.png`. The card shows the origin's text when artwork is unavailable.

Add attribution and rights when you know them. An import records this information in the manifest. Keep folder-added files at their existing names once a recipe references them. The workspace shares one default print portrait per original. To prepare it from Assets, open the photo's detail view and select **Prepare centered print portrait**. Images are limited to 32 MiB and 24 million pixels, including after upload conversion. Icons, flags, and files added directly to asset folders use JPEG or PNG.

### Replace an icon

Open the icon under **Assets → Icons** and select **Replace icon**. Choose the revised JPEG or PNG and confirm the preview. The icon keeps its name, position in each recipe, and asset ID, so all linked recipes use the new artwork. Enter updated attribution and rights when needed. Reload any open card or cookbook previews to see the replacement.

### Delete assets

Open an item in **Assets**, select **Delete asset**, and confirm. This removes its files, its registration in `assets/manifest.json`, and its ID from saved recipe icon lists, including older source symbol lists. The confirmation shows how many recipes use the artwork. New imports are recorded in the manifest.

### Build and print

A standalone recipe uses a 210 × 99 mm card or a 210 × 198 mm double card. The layout check follows the saved card size. In Automatic, it tries the double card when the regular card overflows. An overflowing explicit size or double card blocks export and reports the affected sections. A standalone PDF requires a print portrait. Cookbook sheets can include recipes with a blank photo area.

A cookbook stores ordered recipe IDs. Its sheet preview sits beside the print order on wide screens and below it on narrower screens. It follows the PDF's A4 pagination, using alternating photo placement for cards set to Automatic and honoring individual card designs. A regular card occupies one of the three 99 mm slots on a side, and a double card occupies two consecutive slots.

From a saved recipe, open **Recipe actions** and choose **Add to cookbook**. Enter a title to create a new cookbook, or choose an existing cookbook to append the recipe to its print order. The recipe stays open and any edits remain available to save separately.

The sheet control displays the current sheet and the total. Type a sheet number and press **Enter** to jump directly to it, or use the arrows. Each entry in **Print order** has a clickable page number. Repeated recipes show the sheet for that particular placement.

The recipe picker keeps **Add selected recipes** and **Add all matches** visible below the scrolling list in both cookbooks and libraries.

The trash button on the **Cookbooks** list removes the selected definition from the active space after confirmation. Generated PDFs are stored separately under `output/spaces/<id>/`.

Open **Print PDF** from **Recipe actions** for a recipe or from the cookbook editor for a book. Keep the registered portrait or select a resolution, and choose **Generate PDF**. If the record has unsaved edits, use **Save & print**. The optional JPEG quality is 1–95. A custom PPI is an alternative to the Low, Medium, and High presets. The result appears at the top of the app when the export is ready. **Open PDF** opens it in the browser's PDF viewer and **Download** saves a copy. The app writes one named PDF in `output/spaces/<id>/`.

Use the PDF viewer's **Actual size** or **100%** setting for a physical print check. Typical printers need a margin. Use borderless A4 or larger paper trimmed to size for the nominal 210 mm width. Save a copy of the PDF if you need to reproduce a particular print after the recipes change.

### Explore visualizations

Choose a library and the same recipe filters, then select **Overview & origins**, **Recipe measures**, **Ingredients**, or **Coverage & history**. Within a section, the **Chart** selector changes the view. Course, country, tag, status, ingredient, difficulty, dietary, and scatter views support recipe drill-down where a plotted mark can identify the matching records. The table links to the recipe editor.

Counts come from the same Python report used by the notebook. The report retains unknown declarations and missing values. Numerical charts show the number of known values, and ingredient coverage uses ingredient lines as its denominator. One recipe can contribute to several course or origin buckets. [Counting rules and notebook workflow](analytics.md)

## Workspace and recovery

| Location in the workspace | Contents |
| --- | --- |
| `data/spaces/<id>/` | Space name, recipes and library folders, cookbooks, card settings, nutrition catalog, diet plan, and shopping lists. |
| `assets/spaces/<id>/` | Original photos, print portraits, flags and icons, print effects, and the space's asset manifest. |
| `assets/shared/` | Starter artwork copied into new spaces. |
| `output/spaces/<id>/` | Generated PDFs. |

To back up a space, stop edits and copy its data and asset folders. Copy its output folder for any PDFs you want to keep. Back up `assets/shared/` if you want to reuse your customized starter artwork in future spaces. To verify a restore, place the folders at the same relative paths inside a new directory, launch with `--workspace` pointing there, and open the space and one of its recipe photos.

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

### Maintain the web palettes

The full palette lives in CSS as **design tokens**, which are named colors with a job. A panel asks for `var(--surface)`, a button asks for `var(--primary)` and `var(--on-primary)`, and changing the theme supplies new values for those same roles. The charts read their series colors from CSS too. This keeps the values versioned with the app, while the selector lets you judge the colors on real pages. [Palette source](../web/src/themes.css) · [How CSS custom properties work](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Cascading_variables/Using_custom_properties)

| Role | Token | Blueberries and Cream | Burnt Honey | Dark Passionfruit | Light Passionfruit |
| --- | --- | --- | --- | --- | --- |
| Page background | `--background` | `#202334` | `#231D20` | `#21262B` | `#F4EACE` |
| Navigation background | `--sidebar` | `#171A28` | `#19161C` | `#171B20` | `#F8EDCF` |
| Panels and tables | `--surface` | `#292F44` | `#30262C` | `#2A3239` | `#FFFAF0` |
| Inputs and dropdowns | `--field` | `#1B2030` | `#20191E` | `#1B2126` | `#FFFDF7` |
| Preview surround | `--proof` | `#181C2B` | `#20191E` | `#191E23` | `#DDE2E6` |
| Text | `--ink` | `#FFF4E1` | `#FFF0DA` | `#F4EACE` | `#36281C` |
| Secondary text | `--muted` | `#E1D3B6` | `#DFCAB8` | `#DDE2E6` | `#675941` |
| Primary action fill | `--primary` | `#F6C46D` | `#F1A54E` | `#F19A34` | `#F19A34` |
| Accent text and outlines | `--accent-ink` | `#F6C46D` | `#F1A54E` | `#F19A34` | `#884713` |
| Links | `--link` | `#A9C9E8` | `#FFCB83` | `#BDD59F` | `#3E5932` |
| Keyboard focus | `--focus` | `#F6C46D` | `#F1A54E` | `#F9D68A` | `#884713` |
| Selection marker | `--selection-edge` | `#3D5F82` | `#C67E10` | `#8BAB6A` | `#8BAB6A` |
| Errors and destructive actions | `--danger` | `#FFAB9C` | `#FFAB9C` | `#FFADA5` | `#982F30` |

To adjust a palette, edit its values in `web/src/themes.css` and rebuild. The first theme in `Theme.tsx` matches the default `:root` palette in CSS. To add a choice, give it a stable ID in `Theme.tsx` and add a matching `:root[data-theme="your-id"]` block in the stylesheet. When updating the default background, carry its value over to the initial browser toolbar color in `web/index.html`. [Sidebar controls](../web/src/SidebarControls.tsx)

Check color pairs as they appear on screen, including links on selected rows, text on filled buttons, field borders, and focus rings. Aim for at least 4.5:1 for normal text and 3:1 for the visual cues needed to identify controls and their states. Test the picker with the keyboard and check the palette in a dialog and on the Visualizations page. [WCAG text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [WCAG non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html)

### API and verification

The API description is at `/api/openapi.json`. The app uses the following resources.

| Resource | Operations |
| --- | --- |
| `/api/recipes` | `GET` finds and pages recipes with their calories and difficulty. Use `sort` with `name`, `course`, `origin`, `time`, `calories`, `difficulty`, or `status`, and `direction` with `asc` or `desc`. Supply a catalog `nutrient` key to order by whole-recipe nutrient totals and include `nutrient_total` in each row. `POST` creates a recipe. `/import` accepts a JSON file and `/assign-courses` checks or applies the default mapping. |
| `/api/previews/calories` | `POST` calculates recipe and ingredient calories from a draft's food IDs and amounts. It accepts measurement units, optional `grams_override` values, and partial ranges and returns resolved ingredient grams and card text. With `include_nutrition=true`, the same calculation supplies whole-recipe nutrient totals and the ingredient protein, fat and carbohydrate amounts. |
| `/api/recipes/{id}` | `GET` reads the editor record, `PUT` saves it, and `DELETE` removes it and its references. `/json` downloads it and `/preview` returns the saved card HTML. |
| `/api/recipes/{id}/card-design` | `GET` reads the photo side, size, accent color, title accent, and `show_ingredient_forms` (defaults to `true`). `PUT` saves them with a change token. `title_accent` defaults to `auto`. Use `none` or a selection object with its zero-based Unicode `start` position and exact `text`. |
| `/api/course-colors` | `GET` reads the current palette and original colors. `PUT` sets workspace overrides with a change token. |
| `/api/recipes/bulk-delete` | `POST` a JSON object with an `ids` array to remove the selected recipes and their references together. Both recipe deletion endpoints return the deleted UUIDs and the before and after tokens of affected libraries. |
| `/api/cookbooks`, `/api/libraries` | `GET` lists and `POST` creates. `GET` or `PUT` an individual record by its UUID. |
| `/api/libraries/{id}/recipes` | `POST` a new recipe to save it directly inside that library folder. |
| `/api/cookbooks/{id}` | `DELETE` removes one saved definition by UUID and returns HTTP 204. |
| `/api/previews/card`, `/api/previews/book` | `POST` the current document to preview it. For cards, use the `image_side`, `layout`, `accent_color`, and `title_accent` query parameters to preview a design override. Send a selection object as JSON in `title_accent`. For books, set `sheet` for a particular A4 side. The response includes the selected sheet HTML, `sheet_count`, and a `placement_sheets` array in print order. Set `clamp=true` to use the last sheet when the requested sheet is beyond the book. |
| `/api/assets` | `GET` lists registered and folder-added artwork with up to 100 items per request. Use `sort=name`, `sort=width`, or `sort=height` and `direction=asc` or `direction=desc`. `POST /import` sends the original JPEG or PNG bytes. For photo framing, send `framing` as a JSON object in the query with fractional `left`, `top`, `right`, and `bottom` edges. |
| `/api/assets/{id}/portrait` | `PUT` sends the fractional crop edges in a JSON body and replaces the optimized portrait using the original. |
| `/api/assets/{id}` | `DELETE` removes the selected asset files, manifest entry, and any entries in saved recipe symbol lists. It returns HTTP 204. |
| `/api/assets/{id}/image` | `GET` serves the original, print portrait, or thumbnail. For thumbnails, use `size` to set the longest edge in pixels from 48 to 320. `PUT` replaces an icon with JPEG or PNG bytes and keeps the existing asset ID. Send the icon's current `expected_sha256` in the query, with optional `attribution` and `rights`. |
| `/api/options` | `GET` returns the country and course choices for the editor and categories in use across all saved recipes. |
| `/api/options/artwork` | `GET` returns the standard dietary icon IDs and available flag regions grouped by country code. |
| `/api/options/recipes` | `GET` accepts the recipe search and filter parameters, including `library`. It returns the choices for each dropdown after applying the other filters. Omit the library ID for the entire workspace. |
| `/api/analytics` | `GET` returns the report for the current search and library scope. |
| `/api/nutrition` | `GET` lists catalog entries and `POST` creates one. Supply a catalog `nutrient` key to order by its per-100 g value and include `nutrient_amount` in each row. `/fields` describes the nutrient groups and 100 g basis. |
| `/api/nutrition/{id}` | `GET` reads the full entry and its token. `PUT` saves the edited fields with that token. `DELETE` accepts a JSON body with the token and returns HTTP 204. |
| `/api/nutrition/versions` | `POST` reads the current full records and tokens for an `ids` array. |
| `/api/nutrition/bulk-delete` | `POST` accepts a `tokens` object mapping selected food IDs to their current tokens. All entries are checked before one catalog update. Returns HTTP 204. |
| `/api/diet-planner` | `GET` reads the plan record, token, and current hotbar names. `PUT` saves the profile, dated portions, and hotbar. |
| `/api/diet-planner/report` | `GET` accepts `date` and `period`. For `weekly`, the optional `week_start` gives the first of exactly seven consecutive dates containing `date`. With it omitted, weekly reports follow Monday through Sunday. The response includes nutrient totals, entry names and food groups, coverage, daily references, any `daily_upper_limits` with their sources and intake scopes, per-entry nutrient totals in `contributions` keyed by planned entry UUID, and `daily_totals` keyed by ISO date. Days with no planned entries have zero totals. `/api/diet-planner/sources` gives the general reference links. |
| `/api/diet-planner/preview` | `POST` accepts `date`, `period`, the current plan `token`, and a list of proposed `portions` with recipe servings or food grams. It returns `current`, `added`, and `projected` nutrient totals and one nutrient-total map per portion in `contributions`, in request order, without saving the portions. |
| `/api/diet-planner/breakdown` | `GET` accepts a `date` and catalog `nutrient` key and returns that day's total and its recipe and ingredient contributions, including any known weight bounds in grams. |
| `/api/shopping-lists` | `GET` lists saved checklists, progress and content tokens. `POST` takes a `name` and recipe or ingredient `portions` and saves a generated shopping list. |
| `/api/shopping-lists/pantry-staples` | `GET` reads the per-space staple entries and token. `PUT` takes the updated `record` with its `items` and current token, which is null before the first save. |
| `/api/shopping-lists/from-plan` | `POST` takes a list name, `date`, daily or weekly `period`, optional explicit `week_start`, and the diet plan token. It generates and saves the groceries for that date range. |
| `/api/shopping-lists/{id}` | `GET` returns the saved list and token. `PUT` takes a name, portions and token to update the list. `DELETE` takes its token. |
| `/api/shopping-lists/{id}/portions` | `POST` takes additional portions and the current list token. It combines new grocery quantities with the saved snapshot and returns the updated list and token. |
| `/api/shopping-lists/{id}/items/{item_id}` | `PATCH` takes `checked` and the current list token and returns the updated list and token. |
| `/api/exports/{kind}/{id}` | `POST` starts a card or book export. Read its status at `/api/exports/{job_id}` and the finished PDF at its `/file` URL. |

The editor reads a `record` and its `token` from the API. Updates send both in a JSON object. A stale token or duplicate name produces HTTP 409. Field problems include a path in `issues` when the validator can identify a field. Asset endpoints use the asset store to resolve IDs from the manifest and artwork folders.

To verify a change, build the interface and run pytest from the project root. Use a short temporary directory on Windows. The browser test uses Chrome by default on Windows, or set `COOKBOOK_TEST_BROWSER` to `msedge` or `chromium`. The test writes to a synthetic workspace.

~~~powershell
pnpm.cmd --dir web build
.\.venv\Scripts\python.exe -m pytest -q --basetemp=tmp/test
~~~

The tests cover recipe round-trips, saved edit conflicts, asset import, library membership, ordered and repeated cookbook placements, real browser editing and preview, and actual single-card and A4 PDF dimensions. The broader renderer suite also checks double cards, batch boundaries, and overflow.
