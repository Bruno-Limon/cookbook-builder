import { BookPlus, FolderPlus, Plus, Search, Trash2, Upload } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, query, useDebounced, useResource } from "./api";
import { DeleteRecipesDialog, type RecipeRemoval, type RecipeToDelete } from "./DeleteRecipes";
import type { BookRow, LibraryRow, Options, Paged, Recipe, RecipeRow, Saved } from "./types";
import { Dialog, dietaryLabels, ErrorBox, label, PageHeading, Pagination, SelectRecipePage, statuses, Thumbnail } from "./ui";

export type Filters = Record<string, string>;
const pageSize = 24;
const filterKeys = ["q", "library", "status", "course", "country", "region", "category", "difficulty",
  ...Object.keys(dietaryLabels), "time_gt", "time_lt", "calories_gt", "calories_lt", "tag", "language", "ingredient"];

export function useFilters() {
  const [params, setParams] = useSearchParams();
  const filters = Object.fromEntries([...params].filter(([key]) => filterKeys.includes(key)));
  const set = (key: string, value: string) => {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      if (value) next.set(key, value);
      else next.delete(key);
      next.delete("page");
      return next;
    }, { replace: true });
  };
  return { filters, set, params, setParams };
}

export function FilterBar({ filters, onChange, onClear, analytics = false }: {
  filters: Filters; onChange: (field: string, value: string) => void; onClear: () => void; analytics?: boolean;
}) {
  const { data: libraries } = useResource<LibraryRow[]>("/libraries");
  const { data: choices } = useResource<Options>("/options");
  const courseList = useId();
  const [expanded, setExpanded] = useState(false);
  const visible = new Set(["q", "library", "status", "course"]);
  const extra = Object.keys(filters).filter(key => !visible.has(key)).length;
  const text = (field: string, title: string) => <label key={field}>{title}
    <input value={filters[field] ?? ""} onChange={event => onChange(field, event.target.value)} />
  </label>;
  const number = (field: string, title: string) => <label key={field}>{title}
    <input type="number" min="0" step={field.startsWith("time") ? 1 : "any"} value={filters[field] ?? ""}
      onChange={event => onChange(field, event.target.value)} />
  </label>;
  return <div className="filters">
    <div className="filter-toolbar">
      <label className="search-field"><span className="sr-only">Search recipes</span><Search size={17} />
        <input type="search" placeholder="Search recipe titles" value={filters.q ?? ""}
          onChange={event => onChange("q", event.target.value)} /></label>
      <label className="compact-label">Library
        <select aria-label="Library" value={filters.library ?? ""} onChange={event => onChange("library", event.target.value)}>
          <option value="">All recipes</option>
          {libraries?.map(group => <option value={group.id} key={group.id}>{group.name}</option>)}
        </select>
      </label>
      <label className="compact-label">Course<input list={courseList} placeholder="All courses"
        value={filters.course ?? ""} onChange={event => onChange("course", event.target.value)} /></label>
      <datalist id={courseList}>{choices?.courses.map(course => <option value={course} key={course} />)}</datalist>
      <label className="compact-label">Status<select value={filters.status ?? ""} onChange={event => onChange("status", event.target.value)}>
        <option value="">All statuses</option>
        {statuses.map(status => <option value={status} key={status}>{label(status)}</option>)}
      </select></label>
      <button type="button" className="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>Filters{extra ? " (" + extra + ")" : ""}</button>
      {!!Object.keys(filters).length && <button type="button" className="button plain" onClick={onClear}>Clear</button>}
    </div>
    {expanded && <div className="filter-grid">
      <label>Country<select value={filters.country ?? ""} onChange={event => onChange("country", event.target.value)}>
        <option value="">Any country</option>
        {choices?.countries.map(country => <option value={country.code} key={country.code}>{country.name}</option>)}
      </select></label>
      {text("region", "Region")}
      {text("category", "Category")}
      <label>Difficulty<select value={filters.difficulty ?? ""} onChange={event => onChange("difficulty", event.target.value)}>
        <option value="">Any rating</option>
        {[1, 2, 3, 4, 5].map(level => <option value={level} key={level}>{level}</option>)}
      </select></label>
      {number("time_gt", "Over (minutes)")}
      {number("time_lt", "Under (minutes)")}
      {number("calories_gt", "Over (kcal)")}
      {number("calories_lt", "Under (kcal)")}
      {Object.entries(dietaryLabels).map(([field, title]) => <label key={field}>{title}
        <select value={filters[field] ?? ""} onChange={event => onChange(field, event.target.value)}>
          <option value="">Any</option><option value="true">Yes</option><option value="false">No</option>
        </select></label>)}
      {analytics && <>{text("tag", "Tag")}{text("language", "Original language")}{text("ingredient", "Ingredient name")}</>}
    </div>}
  </div>;
}

function RecipeTable({ rows, picked, onPick, onPickPage, picker, onDelete }: {
  rows: RecipeRow[]; picked: Map<string, RecipeRow>; onPick: (row: RecipeRow) => void; picker?: boolean;
  onPickPage: (rows: RecipeRow[], selected: boolean) => void;
  onDelete?: (row: RecipeRow) => void;
}) {
  return <div className="table-scroll">
    <table className="recipe-table">
      <thead><tr><th scope="col"><SelectRecipePage total={rows.length}
        selected={rows.filter(row => picked.has(row.id)).length}
        onChange={selected => onPickPage(rows, selected)} /></th><th scope="col">Recipe</th>
        <th scope="col">Course</th><th scope="col">Origin</th><th scope="col">Time</th><th scope="col">Status</th>
        {onDelete && <th scope="col" className="recipe-table-actions"><span className="sr-only">Actions</span></th>}
      </tr></thead>
      <tbody>{rows.map(row => <tr key={row.id} className={picked.has(row.id) ? "selected-row" : ""}>
        <td><input aria-label={"Select " + row.name} type="checkbox" checked={picked.has(row.id)} onChange={() => onPick(row)} /></td>
        <td><div className="recipe-cell"><Thumbnail id={row.photo} />
          {picker ? <button className="text-button" type="button" onClick={() => onPick(row)}>{row.name}</button>
            : <Link to={"/recipes/" + row.id}>{row.name}</Link>}</div></td>
        <td>{row.courses.map(label).join(", ") || "—"}</td>
        <td>{row.origins.map(origin => [origin.region, origin.country].filter(Boolean).join(", ")).filter(Boolean).join(" · ") || "—"}</td>
        <td className="nowrap">{row.time == null ? "—" : row.time + " min"}</td>
        <td><span className={"status status-" + row.status}>{label(row.status)}</span></td>
        {onDelete && <td className="recipe-table-actions">
          <button type="button" className="icon-button remove" aria-label={"Delete " + row.name} title="Delete recipe"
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

export function RecipePicker({ onClose, onAdd, initialLibrary, buttonText = "Add selected recipes" }: {
  onClose: () => void; onAdd: (rows: RecipeRow[]) => void; initialLibrary?: string; buttonText?: string;
}) {
  const [filters, setFilters] = useState<Filters>(initialLibrary ? { library: initialLibrary } : {});
  const [page, setPage] = useState(0);
  const [picked, setPicked] = useState(() => new Map<string, RecipeRow>());
  const [error, setError] = useState<unknown>();
  const [adding, setAdding] = useState(false);
  const selection = useDebounced(query(filters), 180);
  const results = useResource<Paged<RecipeRow>>("/recipes" + query({ ...Object.fromEntries(new URLSearchParams(selection)),
    offset: page * pageSize, limit: pageSize }));

  async function allMatches() {
    setAdding(true);
    setError(undefined);
    try {
      const response = await api<Paged<RecipeRow>>("/recipes" + selection);
      onAdd(response.items);
    } catch (reason) {
      setError(reason);
    } finally {
      setAdding(false);
    }
  }
  return <Dialog title="Choose recipes" onClose={onClose} actions={<>
    <button className="button" type="button" disabled={adding || results.pending || !results.data?.total}
      onClick={() => void allMatches()}>Add all matches</button>
    <button className="button primary" type="button" disabled={adding || !picked.size}
      onClick={() => onAdd([...picked.values()])}>{buttonText} ({picked.size})</button>
  </>}>
    <FilterBar filters={filters} onChange={(key, value) => {
      const next = { ...filters };
      if (value) next[key] = value;
      else delete next[key];
      setFilters(next);
      setPage(0);
    }} onClear={() => { setFilters({}); setPage(0); }} />
    <ErrorBox error={results.error ?? error} />
    {results.pending && <p role="status" className="muted">Finding recipes…</p>}
    {results.data?.total === 0 && <p className="empty small-empty">No recipes match these filters.</p>}
    {!!results.data?.items.length && <RecipeTable picker rows={results.data.items} picked={picked}
      onPick={row => setPicked(current => selectRows(current, [row], !current.has(row.id)))}
      onPickPage={(rows, selected) => setPicked(current => selectRows(current, rows, selected))} />}
    <Pagination page={page} size={pageSize} total={results.data?.total ?? 0} onPage={setPage} />
  </Dialog>;
}

function AddTo({ kind, rows, close }: { kind: "libraries" | "cookbooks"; rows: RecipeRow[]; close: () => void }) {
  const results = useResource<(LibraryRow | BookRow)[]>("/" + kind);
  const [target, setTarget] = useState("new");
  const navigate = useNavigate();
  const type = kind === "libraries" ? "library" : "cookbook";
  return <Dialog title={kind === "libraries" ? "Move to library" : "Add to cookbook"} onClose={close}>
    <ErrorBox error={results.error} />
    <label>{label(type)}
      <select value={target} onChange={event => setTarget(event.target.value)}>
        <option value="new">New {type}</option>
        {results.data?.map(item => <option key={item.id} value={item.id}>{"name" in item ? item.name : item.title}</option>)}
      </select>
    </label>
    <footer className="dialog-actions">
      <button className="button primary" type="button" onClick={() =>
        void navigate("/" + kind + "/" + target, { state: { selection: rows } })}>Continue with {rows.length} selected</button>
    </footer>
  </Dialog>;
}

export function RecipesPage() {
  const navigate = useNavigate();
  const { filters, set, params, setParams } = useFilters();
  const page = Math.max(0, Math.floor(Number(params.get("page")) || 0));
  const search = useDebounced(query(filters), 180);
  const [picked, setPicked] = useState(() => new Map<string, RecipeRow>());
  const [destination, setDestination] = useState<"libraries" | "cookbooks">();
  const [toDelete, setToDelete] = useState<RecipeToDelete[]>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [runCourses, setRunCourses] = useState(false);
  const [revision, setRevision] = useState(0);
  const results = useResource<Paged<RecipeRow>>("/recipes" + query({ ...Object.fromEntries(new URLSearchParams(search)),
    limit: pageSize, offset: page * pageSize }), revision);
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
  return <>
    <PageHeading title="Recipes" actions={<>
      <details className="menu">
        <summary className="button">More</summary>
        <div className="popover actions-menu">
          <label className="button"><Upload size={15} />{busy ? "Importing…" : "Import recipe JSON"}
            <input className="sr-only" type="file" accept=".json,application/json" disabled={busy} onChange={event => {
              const file = event.target.files?.[0];
              if (file) void importRecipe(file);
              event.target.value = "";
            }} /></label>
          <button type="button" className="button" onClick={() => setRunCourses(true)}>Assign default courses</button>
        </div>
      </details>
      <Link to="/recipes/new" className="button primary"><Plus size={18} />New recipe</Link>
    </>} />
    <FilterBar filters={filters} onChange={set} onClear={() => setParams({}, { replace: true })} />
    <ErrorBox error={error ?? results.error} />
    <div className="list-heading">
      <p className="muted" role="status">{results.pending ? "Finding recipes…" : results.data ? results.data.total + " recipes" : ""}</p>
      {!!picked.size && <div className="actions">
        <span>{picked.size} selected</span>
        <button type="button" className="button small" onClick={() => setDestination("libraries")}><FolderPlus size={16} />Move to library</button>
        <button type="button" className="button small" onClick={() => setDestination("cookbooks")}><BookPlus size={16} />Add to cookbook</button>
        {picked.size >= 2 && <button type="button" className="button small remove"
          onClick={() => setToDelete([...picked.values()])}><Trash2 size={16} />Delete selected</button>}
        <button type="button" className="button plain small" onClick={() => setPicked(new Map())}>Clear selection</button>
      </div>}
    </div>
    {results.data?.total === 0 && <div className="empty">No recipes match these filters.</div>}
    {!!results.data?.items.length && <RecipeTable rows={results.data.items} picked={picked}
      onPick={row => setPicked(current => selectRows(current, [row], !current.has(row.id)))}
      onPickPage={(rows, selected) => setPicked(current => selectRows(current, rows, selected))}
      onDelete={row => setToDelete([row])} />}
    {results.data && <Pagination page={page} total={results.data.total} size={pageSize} onPage={next => setParams(previous => {
      const value = new URLSearchParams(previous);
      if (next) value.set("page", String(next));
      else value.delete("page");
      return value;
    }, { replace: true })} />}
    {destination && <AddTo kind={destination} rows={[...picked.values()]} close={() => setDestination(undefined)} />}
    {toDelete && <DeleteRecipesDialog recipes={toDelete} onClose={() => setToDelete(undefined)} onDeleted={afterDelete} />}
    {runCourses && <AssignCourses close={() => setRunCourses(false)} onApply={() => setRevision(revision + 1)} />}
  </>;
}

function AssignCourses({ close, onApply }: { close: () => void; onApply: () => void }) {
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
  return <Dialog title="Assign default courses" onClose={close}>
    <p>Apply the project’s category-to-course mapping to the workspace.</p>
    <ErrorBox error={error} />
    {count !== undefined && <p role="status">{applied ? count + " recipes updated." : count + " recipes would change."}</p>}
    <footer className="dialog-actions">
      <button className="button" type="button" disabled={busy} onClick={() => void run(true)}>Check changes</button>
      <button className="button primary" type="button" disabled={busy || !count || applied} onClick={() => void run(false)}>Apply mapping</button>
    </footer>
  </Dialog>;
}
