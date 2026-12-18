import { BookPlus, FolderPlus, Plus, Search, Trash2, Upload } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, query, useDebounced, useResource } from "./api";
import { DeleteRecipesDialog, type RecipeRemoval, type RecipeToDelete } from "./DeleteRecipes";
import { classificationLabel, dietaryFields, recipeCount, statuses } from "./display";
import { foodFacetKey, foodName, type FoodChoice, type FoodFields } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { NutrientOrder } from "./NutrientOrder";
import { nutrientFormatter, nutrientLabel, nutrientUnit } from "./nutritionLabels";
import { calorieAmountText, type NutrientTotals } from "./recipeCalories";
import type { BookRow, LibraryRow, Paged, Recipe, RecipeFilterOptions, RecipeRow, Saved } from "./types";
import {
  defaultPageSize, Dialog, ErrorBox, PageHeading, PageSizeSelect, Pagination, readPageSize,
  SelectRecipePage, SortableHeader, Thumbnail,
} from "./ui";

export type Filters = Record<string, string>;
const filterKeys = ["q", "library", "status", "course", "country", "region", "category", "difficulty",
  ...dietaryFields, "time_gt", "time_lt", "calories_gt", "calories_lt", "tag", "language", "ingredient", "food_group", "food_id"];
const recipeColumns = [["name", "recipe"], ["course", "course"], ["origin", "origin"], ["time", "time"],
  ["calories", "calories"], ["difficulty", "difficulty"], ["status", "status"]] as const;
type RecipeSortField = typeof recipeColumns[number][0];
type RecipeSortDirection = "asc" | "desc";
type RankedRecipeRow = RecipeRow & { nutrient_total?: NutrientTotals[string] };

export function useFilters() {
  const [params, setParams] = useSearchParams();
  const filters = Object.fromEntries([...params].filter(([key]) => filterKeys.includes(key)));
  const set = (filters: Filters) => {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      for (const key of filterKeys) {
        if (filters[key]) next.set(key, filters[key]);
        else next.delete(key);
      }
      next.delete("page");
      return next;
    }, { replace: true });
  };
  return { filters, set, params, setParams };
}

function filterValues(options: RecipeFilterOptions): Record<string, string[]> {
  return {
    country: options.countries.map(country => country.code),
    region: options.regions,
    tag: options.tags,
    category: options.categories,
    difficulty: options.difficulties.map(String),
    course: options.courses,
    status: statuses.filter(status => options.statuses.includes(status)),
    ...Object.fromEntries(Object.entries(options.dietary).map(([field, values]) => [field, values.map(String)])),
  };
}

function findChoice(field: string, value: string, choices?: string[]) {
  if (field === "country" || field === "region" || field === "category") {
    return choices?.find(choice => choice.toLowerCase() === value.toLowerCase());
  }
  return choices?.find(choice => choice === value);
}

function availableFilters(filters: Filters, options: RecipeFilterOptions): Filters {
  const choices = filterValues(options);
  const country = findChoice("country", filters.country ?? "", choices.country);
  if (country) choices.region = options.regions_by_country[country] ?? [];
  const next = { ...filters };
  for (const [field, values] of Object.entries(choices)) {
    if (!filters[field]) continue;
    const value = findChoice(field, filters[field], values);
    if (value) next[field] = value;
    else delete next[field];
  }
  return Object.keys(choices).every(field => next[field] === filters[field]) ? filters : next;
}

function RecipeFoodFilters({ filters, onChange, revision }: {
  filters: Filters; onChange: (filters: Filters) => void; revision: number;
}) {
  const { t, language } = useLanguage();
  const { data, error } = useResource<{ items: FoodChoice[] }>("/nutrition", revision);
  const group = filters.food_group ?? "";
  const ingredient = filters.food_id ?? "";
  const uncategorized = t("uncategorizedFoodGroup");
  const groupLabel = (key: string) => key === "missing" ? uncategorized : key.replace(/^value:/, "");
  const collator = new Intl.Collator(language, { numeric: true, sensitivity: "base" });
  const groups = [...new Set(data?.items.map(food => foodFacetKey(food.food_group)))];
  groups.sort((a, b) => collator.compare(groupLabel(a), groupLabel(b)));
  const foods = (data?.items ?? []).filter(food => foodFacetKey(food.food_group) === group)
    .sort((a, b) => collator.compare(foodName(a), foodName(b)));

  function changeGroup(value: string) {
    const next = { ...filters };
    delete next.food_id;
    if (value) next.food_group = value;
    else delete next.food_group;
    onChange(next);
  }

  function changeIngredient(value: string) {
    const next = { ...filters };
    if (value) next.food_id = value;
    else delete next.food_id;
    onChange(next);
  }

  return <>
    <div className="filter-toolbar recipe-food-filters">
      <label className="compact-label">{t("foodGroup")}
        <select value={group} disabled={!data} onChange={event => changeGroup(event.target.value)}>
          <option value="">{t("allFoodGroups")}</option>
          {group && !groups.includes(group) && <option value={group} disabled>{groupLabel(group)}</option>}
          {groups.map(key => <option key={key} value={key}>{groupLabel(key)}</option>)}
        </select>
      </label>
      <label className="compact-label recipe-food-filter-ingredient">{t("ingredient")}
        <select value={ingredient} disabled={!data || !group} onChange={event => changeIngredient(event.target.value)}>
          <option value="">{t("allIngredients")}</option>
          {ingredient && !foods.some(food => food.id === ingredient) &&
            <option value={ingredient} disabled>{t("unknown")}</option>}
          {foods.map(food => <option key={food.id} value={food.id}>{foodName(food)}</option>)}
        </select>
      </label>
    </div>
    <ErrorBox error={error} />
  </>;
}

export function FilterBar({ filters, onChange, onClear, analytics = false, revision = 0 }: {
  filters: Filters; onChange: (filters: Filters) => void; onClear: () => void; analytics?: boolean; revision?: number;
}) {
  const { t, country } = useLanguage();
  const { data: libraries } = useResource<LibraryRow[]>("/libraries");
  const [expanded, setExpanded] = useState(false);
  const scopeQuery = query({ library: filters.library });
  const scope = useResource<RecipeFilterOptions>("/options/recipes" + scopeQuery, revision);
  const current = scope.data ? availableFilters(filters, scope.data) : filters;
  const choiceQuery = query(current);
  const settledQuery = useDebounced(choiceQuery, 150);
  const recipeChoices = useResource<RecipeFilterOptions>(
    scope.data && choiceQuery !== scopeQuery && choiceQuery === settledQuery ? "/options/recipes" + choiceQuery : null,
    revision,
  );
  const options = choiceQuery === scopeQuery ? scope.data : recipeChoices.data;
  const choices = options ? filterValues(options) : undefined;
  const visible = new Set(["q", "library", "status", "course", "food_group", "food_id"]);
  const extra = Object.keys(filters).filter(key => !visible.has(key)).length;
  useEffect(() => {
    if (current !== filters) onChange(current);
  }, [current, filters, onChange]);

  function change(field: string, value: string) {
    const next = { ...current };
    if (value) next[field] = value;
    else delete next[field];
    onChange(next);
  }

  function dropdown(field: string, title: string, any: string, display = (value: string) => value, className?: string) {
    const values = choices?.[field];
    const active = current[field] ?? "";
    const selected = findChoice(field, active, values);
    return <label className={className} key={field}>{title}
      <select aria-label={title} value={selected ?? active} disabled={!choices}
        onChange={event => change(field, event.target.value)}>
        <option value="">{any}</option>
        {active && !selected && <option value={active} disabled>{display(active)}</option>}
        {values?.map(value => <option value={value} key={value}>{display(value)}</option>)}
      </select>
    </label>;
  }

  const text = (field: string, title: string) => <label key={field}>{title}
    <input value={filters[field] ?? ""} onChange={event => change(field, event.target.value)} />
  </label>;
  const number = (field: string, title: string) => <label key={field}>{title}
    <input type="number" min="0" step={field.startsWith("time") ? 1 : "any"} value={filters[field] ?? ""}
      onChange={event => change(field, event.target.value)} />
  </label>;
  const classification = (value: string) => classificationLabel(t, value);
  return <div className="filters">
    <div className="filter-toolbar">
      <label className="search-field"><span className="sr-only">{t("searchRecipes")}</span><Search size={17} />
        <input type="search" placeholder={t("searchRecipeTitles")} value={filters.q ?? ""}
          onChange={event => change("q", event.target.value)} /></label>
      <label className="compact-label">{t("library")}
        <select aria-label={t("library")} value={filters.library ?? ""} onChange={event => change("library", event.target.value)}>
          <option value="">{t("allRecipes")}</option>
          {libraries?.map(group => <option value={group.id} key={group.id}>{group.name}</option>)}
        </select>
      </label>
      {dropdown("course", t("course"), t("allCourses"), classification, "compact-label")}
      {dropdown("status", t("status"), t("allStatuses"), value => t(statuses.find(status => status === value) ?? "unknown"), "compact-label")}
      <button type="button" className="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {extra ? t("activeFilters", { count: extra }) : t("filters")}
      </button>
      {!!Object.keys(filters).length && <button type="button" className="button plain" onClick={onClear}>{t("clear")}</button>}
    </div>
    <ErrorBox error={scope.error ?? recipeChoices.error} />
    {!analytics && <RecipeFoodFilters filters={current} onChange={onChange} revision={revision} />}
    {expanded && <div className="filter-grid">
      {dropdown("country", t("country"), t("anyCountry"), code =>
        country(code, scope.data?.countries.find(option => option.code === code)?.name))}
      {dropdown("region", t("region"), t("anyRegion"))}
      {dropdown("tag", t("tag"), t("anyTag"))}
      {dropdown("category", t("category"), t("anyCategory"), classification)}
      {dropdown("difficulty", t("difficulty"), t("anyRating"))}
      {number("time_gt", t("overMinutes"))}
      {number("time_lt", t("underMinutes"))}
      {number("calories_gt", t("overCalories"))}
      {number("calories_lt", t("underCalories"))}
      {dietaryFields.map(field => dropdown(field, t(field), t("any"), value => t(value === "true" ? "yes" : "no")))}
      {analytics && <>{text("language", t("originalLanguage"))}{text("ingredient", t("ingredientName"))}</>}
    </div>}
  </div>;
}

function RecipeTable({ rows, picked, onPick, onPickPage, picker, onDelete, sortField, direction, onSort, nutrient }: {
  rows: RankedRecipeRow[]; picked: Map<string, RecipeRow>; onPick: (row: RecipeRow) => void; picker?: boolean;
  onPickPage: (rows: RecipeRow[], selected: boolean) => void;
  onDelete?: (row: RecipeRow) => void;
  sortField?: RecipeSortField;
  direction?: RecipeSortDirection;
  onSort?: (field: RecipeSortField) => void;
  nutrient?: string;
}) {
  const { t, country, quantity, number, language } = useLanguage();
  const nutrientNumber = nutrientFormatter(nutrientUnit(nutrient ?? ""), value => value > 0 && value < .01 ? `<${number(.01)}` : number(value));
  return <div className="table-scroll">
    <table className="recipe-table">
      <thead><tr><th scope="col"><SelectRecipePage total={rows.length}
        selected={rows.filter(row => picked.has(row.id)).length}
        onChange={selected => onPickPage(rows, selected)} /></th>
        {recipeColumns.map(([field, title]) => <Fragment key={field}>
          <SortableHeader title={t(title)}
            order={sortField === field ? (direction === "desc" ? "descending" : "ascending") : undefined}
            onSort={onSort && (() => onSort(field))} />
          {field === "name" && nutrient && <th scope="col" aria-sort="descending" className="recipe-nutrient-order">
            {nutrientLabel(nutrient, language)}<small className="muted">{t("recipeNutritionTotal")}</small>
          </th>}
        </Fragment>)}
        {onDelete && <th scope="col" className="recipe-table-actions"><span className="sr-only">{t("actions")}</span></th>}
      </tr></thead>
      <tbody>{rows.map(row => <tr key={row.id} className={picked.has(row.id) ? "selected-row" : ""}>
        <td><input aria-label={t("selectNamed", { name: row.name })} type="checkbox" checked={picked.has(row.id)} onChange={() => onPick(row)} /></td>
        <td><div className="recipe-cell"><Thumbnail id={row.photo} />
          {picker ? <button className="text-button" type="button" onClick={() => onPick(row)}>{row.name}</button>
            : <Link to={"/recipes/" + row.id}>{row.name}</Link>}</div></td>
        {nutrient && <td className="nowrap recipe-nutrient-order">
          {row.nutrient_total?.amount ? `${calorieAmountText(row.nutrient_total.amount, nutrientNumber)} ${nutrientUnit(nutrient)}` : "—"}
          {!!row.nutrient_total?.amount && row.nutrient_total.missing_entries > 0 &&
            <small className="muted">{t("recipeNutritionPartial")}</small>}
        </td>}
        <td>{row.courses.map(value => classificationLabel(t, value)).join(", ") || "—"}</td>
        <td>{row.origins.map(origin => [origin.region, origin.country && country(origin.country)]
          .filter(Boolean).join(", ")).filter(Boolean).join(" · ") || "—"}</td>
        <td className="nowrap">{row.time == null ? "—" : t("minutesValue", { value: quantity(row.time) })}</td>
        <td className="nowrap">{row.calories == null ? "—" : t("caloriesValue", { value: quantity(Math.floor(row.calories)) })}</td>
        <td className="nowrap">{row.difficulty == null ? "—" : row.difficulty + " / 5"}</td>
        <td><span className={"status status-" + row.status}>{t(row.status)}</span></td>
        {onDelete && <td className="recipe-table-actions">
          <button type="button" className="icon-button remove" aria-label={t("deleteNamed", { name: row.name })} title={t("deleteRecipe")}
            onClick={() => onDelete(row)}><Trash2 size={16} /></button>
        </td>}
      </tr>)}</tbody>
    </table>
  </div>;
}

function selectRows(current: Map<string, RecipeRow>, rows: RecipeRow[], selected: boolean) {
  const result = new Map(current);
  for (const row of rows) {
    if (selected) result.set(row.id, row);
    else result.delete(row.id);
  }
  return result;
}

export function RecipePicker({ onClose, onAdd, initialLibrary, title, nutrientFields, onPreview, suspended }: {
  onClose: () => void; onAdd: (rows: RecipeRow[]) => void; initialLibrary?: string; title?: string;
  nutrientFields?: FoodFields; onPreview?: (rows: RecipeRow[]) => void; suspended?: boolean;
}) {
  const { t } = useLanguage();
  const [filters, setFilters] = useState<Filters>(initialLibrary ? { library: initialLibrary } : {});
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(defaultPageSize);
  const [picked, setPicked] = useState(() => new Map<string, RecipeRow>());
  const [error, setError] = useState<unknown>();
  const [adding, setAdding] = useState(false);
  const [nutrient, setNutrient] = useState("");
  const selection = useDebounced(query(filters), 180);
  const criteria = { ...Object.fromEntries(new URLSearchParams(selection)), nutrient };
  const results = useResource<Paged<RankedRecipeRow>>("/recipes" + query({ ...criteria, offset: page * pageSize, limit: pageSize }));
  const lastPage = results.data ? Math.max(0, Math.ceil(results.data.total / pageSize) - 1) : page;
  useEffect(() => { if (page > lastPage) setPage(lastPage); }, [page, lastPage]);

  async function allMatches() {
    setAdding(true);
    setError(undefined);
    try {
      const response = await api<Paged<RecipeRow>>("/recipes" + query(criteria));
      onAdd(response.items);
    } catch (reason) {
      setError(reason);
    } finally {
      setAdding(false);
    }
  }
  if (suspended) return null;
  return <Dialog title={title ?? t("chooseRecipes")} onClose={onClose} actions={<>
    <Pagination page={page} size={pageSize} total={results.lastData?.total} onPage={setPage} />
    <button className="button" type="button" disabled={adding || results.pending || !results.data?.total}
      onClick={() => void allMatches()}>{t("addAllMatches")}</button>
    {onPreview && <button className="button" type="button" disabled={adding || !picked.size}
      onClick={() => onPreview([...picked.values()])}>{t("seePreview")}</button>}
    <button className="button primary" type="button" disabled={adding || !picked.size}
      onClick={() => onAdd([...picked.values()])}>{t("addSelectedRecipes", { count: picked.size })}</button>
  </>}>
    <FilterBar filters={filters} onChange={next => {
      setFilters(next);
      setPage(0);
    }} onClear={() => { setFilters({}); setPage(0); }} />
    <ErrorBox error={results.error ?? error} />
    <div className="list-heading">
      <p className="muted" role="status">{results.pending ? t("findingRecipes") : results.data ? recipeCount(t, results.data.total) : ""}</p>
      {nutrientFields && <NutrientOrder fields={nutrientFields} value={nutrient}
        onChange={value => { setNutrient(value); setPage(0); }} />}
      <PageSizeSelect size={pageSize} onChange={size => { setPageSize(size); setPage(0); }} />
    </div>
    {results.data?.total === 0 && <p className="empty small-empty">{t("noMatchingFilters")}</p>}
    {!!results.data?.items.length && <RecipeTable picker rows={results.data.items} picked={picked} nutrient={nutrient}
      onPick={row => setPicked(current => selectRows(current, [row], !current.has(row.id)))}
      onPickPage={(rows, selected) => setPicked(current => selectRows(current, rows, selected))} />}
  </Dialog>;
}

function AddTo({ kind, rows, close }: { kind: "libraries" | "cookbooks"; rows: RecipeRow[]; close: () => void }) {
  const { t } = useLanguage();
  const results = useResource<(LibraryRow | BookRow)[]>("/" + kind);
  const [target, setTarget] = useState("new");
  const navigate = useNavigate();
  const library = kind === "libraries";
  return <Dialog title={t(library ? "moveToLibrary" : "addToCookbook")} onClose={close}>
    <ErrorBox error={results.error} />
    <label>{t(library ? "library" : "cookbook")}
      <select value={target} onChange={event => setTarget(event.target.value)}>
        <option value="new">{t(library ? "newLibrary" : "newCookbook")}</option>
        {results.data?.map(item => <option key={item.id} value={item.id}>{"name" in item ? item.name : item.title}</option>)}
      </select>
    </label>
    <footer className="dialog-actions">
      <button className="button primary" type="button" onClick={() =>
        void navigate("/" + kind + "/" + target, { state: { selection: rows } })}>{t("continueSelected", { count: rows.length })}</button>
    </footer>
  </Dialog>;
}

export function RecipesPage() {
  const { t } = useLanguage();
  const navigate = useNavigate();
  const { filters, set, params, setParams } = useFilters();
  const requestedPage = Number(params.get("page"));
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 0;
  const pageSize = readPageSize(params.get("size"));
  const sortField = recipeColumns.find(([field]) => field === params.get("sort"))?.[0];
  const direction = params.get("direction") === "desc" ? "desc" : "asc";
  const search = useDebounced(query(filters), 180);
  const [picked, setPicked] = useState(() => new Map<string, RecipeRow>());
  const [destination, setDestination] = useState<"libraries" | "cookbooks">();
  const [toDelete, setToDelete] = useState<RecipeToDelete[]>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [runCourses, setRunCourses] = useState(false);
  const [revision, setRevision] = useState(0);
  const results = useResource<Paged<RecipeRow>>("/recipes" + query({ ...Object.fromEntries(new URLSearchParams(search)),
    sort: sortField, direction: sortField ? direction : undefined, limit: pageSize, offset: page * pageSize }), revision);
  const lastPage = results.data ? Math.max(0, Math.ceil(results.data.total / pageSize) - 1) : page;
  useEffect(() => {
    if (page <= lastPage) return;
    setParams(previous => {
      const next = new URLSearchParams(previous);
      if (lastPage) next.set("page", String(lastPage));
      else next.delete("page");
      return next;
    }, { replace: true });
  }, [page, lastPage, setParams]);

  function sortBy(field: RecipeSortField) {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      next.set("sort", field);
      next.set("direction", field === sortField && direction === "asc" ? "desc" : "asc");
      next.delete("page");
      return next;
    }, { replace: true });
  }

  function afterDelete(result: RecipeRemoval) {
    setPicked(current => {
      const next = new Map(current);
      result.deleted_ids.forEach(id => next.delete(id));
      return next;
    });
    setToDelete(undefined);
    setRevision(current => current + 1);
  }

  async function importRecipe(file: File) {
    setBusy(true);
    setError(undefined);
    try {
      const saved = await api<Saved<Recipe>>("/recipes/import", { method: "POST", body: file });
      void navigate("/recipes/" + saved.record.id);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }
  const pagination = <Pagination page={page} total={results.lastData?.total} size={pageSize} onPage={next => setParams(previous => {
    const value = new URLSearchParams(previous);
    if (next) value.set("page", String(next));
    else value.delete("page");
    return value;
  }, { replace: true })} />;

  return <>
    <PageHeading title={t("recipes")} actions={<>
      <details className="menu">
        <summary className="button">{t("more")}</summary>
        <div className="popover actions-menu">
          <label className="button"><Upload size={15} />{t(busy ? "importing" : "importRecipe")}
            <input className="sr-only" type="file" accept=".json,application/json" disabled={busy} onChange={event => {
              const file = event.target.files?.[0];
              if (file) void importRecipe(file);
              event.target.value = "";
            }} /></label>
          <button type="button" className="button" onClick={() => setRunCourses(true)}>{t("assignCourses")}</button>
        </div>
      </details>
      <Link to="/recipes/new" className="button primary"><Plus size={18} />{t("newRecipe")}</Link>
    </>} />
    <FilterBar filters={filters} onChange={set} onClear={() => set({})} revision={revision} />
    <ErrorBox error={error ?? results.error} />
    <div className="list-heading">
      <div className="actions">
        <p className="muted" role="status">{results.pending ? t("findingRecipes") : results.data ? recipeCount(t, results.data.total) : ""}</p>
        <PageSizeSelect size={pageSize} onChange={size => setParams(previous => {
          const next = new URLSearchParams(previous);
          if (size === defaultPageSize) next.delete("size");
          else next.set("size", String(size));
          next.delete("page");
          return next;
        }, { replace: true })} />
        {!!picked.size && <>
          <span>{t("selected", { count: picked.size })}</span>
          <button type="button" className="button small" onClick={() => setDestination("libraries")}><FolderPlus size={16} />{t("moveToLibrary")}</button>
          <button type="button" className="button small" onClick={() => setDestination("cookbooks")}><BookPlus size={16} />{t("addToCookbook")}</button>
          {picked.size >= 2 && <button type="button" className="button small remove"
            onClick={() => setToDelete([...picked.values()])}><Trash2 size={16} />{t("deleteSelected")}</button>}
          <button type="button" className="button plain small" onClick={() => setPicked(new Map())}>{t("clearSelection")}</button>
        </>}
      </div>
      {pagination}
    </div>
    {results.data?.total === 0 && <div className="empty">{t("noMatchingFilters")}</div>}
    {(results.pending || results.data) && <RecipeTable rows={results.data?.items ?? []} picked={picked}
      onPick={row => setPicked(current => selectRows(current, [row], !current.has(row.id)))}
      onPickPage={(rows, selected) => setPicked(current => selectRows(current, rows, selected))}
      onDelete={row => setToDelete([row])} sortField={sortField} direction={direction} onSort={sortBy} />}
    {pagination}
    {destination && <AddTo kind={destination} rows={[...picked.values()]} close={() => setDestination(undefined)} />}
    {toDelete && <DeleteRecipesDialog recipes={toDelete} onClose={() => setToDelete(undefined)} onDeleted={afterDelete} />}
    {runCourses && <AssignCourses close={() => setRunCourses(false)} onApply={() => setRevision(revision + 1)} />}
  </>;
}

function AssignCourses({ close, onApply }: { close: () => void; onApply: () => void }) {
  const { t } = useLanguage();
  const [count, setCount] = useState<number>();
  const [applied, setApplied] = useState(false);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  async function run(dryRun: boolean) {
    setBusy(true);
    setError(undefined);
    try {
      const result = await api<{ would_update?: number; updated?: number }>("/recipes/assign-courses" + query({ dry_run: dryRun }), { method: "POST" });
      setCount(dryRun ? result.would_update : result.updated);
      setApplied(!dryRun);
      if (!dryRun) onApply();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }
  return <Dialog title={t("assignCourses")} onClose={close}>
    <p>{t("assignCoursesHelp")}</p>
    <ErrorBox error={error} />
    {count !== undefined && <p role="status">{applied
      ? t(count === 1 ? "oneRecipeUpdated" : "recipesUpdated", { count })
      : t(count === 1 ? "oneRecipeWouldChange" : "recipesWouldChange", { count })}</p>}
    <footer className="dialog-actions">
      <button className="button" type="button" disabled={busy} onClick={() => void run(true)}>{t("checkChanges")}</button>
      <button className="button primary" type="button" disabled={busy || !count || applied} onClick={() => void run(false)}>{t("applyMapping")}</button>
    </footer>
  </Dialog>;
}
