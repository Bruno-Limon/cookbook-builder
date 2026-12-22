import { Columns2, NotebookPen, Plus, Search, Trash2, X } from "lucide-react";
import { useId, useLayoutEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useResource } from "./api";
import { DeleteFoodDialog } from "./DeleteFood";
import { FoodComparison } from "./FoodComparison";
import { FoodRecipeUsage } from "./FoodRecipeUsage";
import {
  foodFacetKey as facetKey, foodName, foodPath, foodSearchTerms, matchesFoodSearch, matchTitles, nutrientColumns,
  nutrientText, nutrientUnit, type FoodRow, type Match,
} from "./foodCatalog";
import { useLanguage } from "./i18n";
import { defaultPageSize, ErrorBox, PageHeading, PageSizeSelect, Pagination, readPageSize, SortableHeader } from "./ui";

const columns = [
  ["name", "ingredientName"], ["form", "foodForm"], ["food_group", "foodGroup"],
  ...nutrientColumns, ["match", "foodReferenceStatus"],
] as const;
const matches = Object.keys(matchTitles) as Match[];
const filters = ["q", "group", "form", "match", "nutrient", "min", "max"];
const missing = "missing";

function amountBound(value: string) {
  const amount = Number(value);
  return value.trim() && Number.isFinite(amount) && amount >= 0 ? amount : null;
}

function FoodFacet({ title, all, unknown, values, active, onChange }: {
  title: string; all: string; unknown: string; values: (string | null)[]; active: string; onChange: (value: string) => void;
}) {
  const { language } = useLanguage();
  const choices = [...new Set(values)].map(value => ({ key: facetKey(value), label: value ?? unknown }));
  choices.sort((a, b) => a.label.localeCompare(b.label, language));
  return <label className="compact-label">{title}<select value={active} onChange={event => onChange(event.target.value)}>
    <option value="">{all}</option>
    {active && !choices.some(choice => choice.key === active) &&
      <option value={active}>{active === missing ? unknown : active.replace(/^value:/, "")}</option>}
    {choices.map(choice => <option value={choice.key} key={choice.key}>{choice.label}</option>)}
  </select></label>;
}

export function NutritionPage() {
  const { t, language, quantity } = useLanguage();
  const [params, setParams] = useSearchParams();
  const [revision, setRevision] = useState(0);
  const { data, error, pending } = useResource<{ items: FoodRow[] }>("/nutrition", revision);
  const [rangeOpen, setRangeOpen] = useState(Boolean(params.get("nutrient")));
  const [picked, setPicked] = useState<FoodRow[]>([]);
  const [comparing, setComparing] = useState(false);
  const [viewingUsage, setViewingUsage] = useState(false);
  const [toDelete, setToDelete] = useState<{ foods: FoodRow[]; trigger: HTMLButtonElement }>();
  const compareButton = useRef<HTMLButtonElement>(null);
  const usageButton = useRef<HTMLButtonElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const listToolbar = useRef<HTMLDivElement>(null);
  const tableRef = useRef<HTMLTableElement>(null);
  const rangeId = useId();
  const search = params.get("q") ?? "";
  const group = params.get("group") ?? "";
  const form = params.get("form") ?? "";
  const match = matches.find(value => value === params.get("match")) ?? "";
  const nutrient = nutrientColumns.find(([key]) => key === params.get("nutrient"))?.[0];
  const min = params.get("min") ?? "";
  const max = params.get("max") ?? "";
  const lower = nutrient ? amountBound(min) : null;
  const upper = nutrient ? amountBound(max) : null;
  const hasRange = lower !== null || upper !== null;
  const sortField = columns.find(([key]) => key === params.get("sort"))?.[0] ?? "name";
  const descending = params.get("direction") === "desc";
  const size = readPageSize(params.get("size"));
  const uncategorized = t("uncategorizedFoodGroup");
  const collator = new Intl.Collator(language, { numeric: true, sensitivity: "base" });
  const all = data?.items ?? [];
  const terms = foodSearchTerms(search);
  const groupItems = all.filter(item => !group || facetKey(item.food_group) === group);
  const items = groupItems.filter(item => {
    if (form && facetKey(item.form) !== form || match && item.match !== match) return false;
    if (!matchesFoodSearch(item.name, terms)) return false;
    if (!nutrient || !hasRange) return true;
    const amount = item[nutrient];
    return amount != null && (lower === null || amount >= lower) && (upper === null || amount <= upper);
  });

  function sortValue(item: FoodRow) {
    if (sortField === "match") return t(matchTitles[item.match]);
    if (sortField === "food_group") return item.food_group ?? uncategorized;
    return item[sortField];
  }

  items.sort((first, second) => {
    const a = sortValue(first);
    const b = sortValue(second);
    if (a == null && b != null) return 1;
    if (b == null && a != null) return -1;
    const order = typeof a === "number" && typeof b === "number" ? a - b : collator.compare(a?.toString() ?? "", b?.toString() ?? "");
    return (descending ? -order : order) || collator.compare(first.name, second.name) || collator.compare(first.form ?? "", second.form ?? "");
  });
  const requestedPage = Math.max(0, Number.parseInt(params.get("page") ?? "1", 10) - 1 || 0);
  const page = Math.min(requestedPage, Math.max(0, Math.ceil(items.length / size) - 1));
  const state = { foodListSearch: params.toString() };
  const filtered = filters.some(key => params.has(key));
  const hasRows = items.length > 0;

  useLayoutEffect(() => {
    const toolbar = listToolbar.current;
    const scroll = tableRef.current?.parentElement;
    const header = tableRef.current?.tHead;
    if (!toolbar || !scroll || !header) return;

    // The horizontal scroll container is the header's sticky ancestor. Adjust its
    // inset as the page scrolls to keep the header just below the sticky toolbar.
    const alignHeader = () => {
      const top = toolbar.getBoundingClientRect().bottom - scroll.getBoundingClientRect().top - scroll.clientTop;
      header.style.top = `${Math.max(0, top)}px`;
    };

    alignHeader();
    const observer = new ResizeObserver(alignHeader);
    observer.observe(toolbar);
    observer.observe(scroll);
    window.addEventListener("scroll", alignHeader, { passive: true });
    window.addEventListener("resize", alignHeader);
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", alignHeader);
      window.removeEventListener("resize", alignHeader);
    };
  }, [hasRows]);

  function updateList(changes: Record<string, string>) {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      next.delete("page");
      for (const [key, value] of Object.entries(changes)) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      return next;
    }, { replace: true });
  }

  function togglePick(item: FoodRow) {
    setPicked(current => {
      if (current.some(value => value.id === item.id)) return current.filter(value => value.id !== item.id);
      return [...current, item];
    });
  }

  function closeComparison() {
    setComparing(false);
    requestAnimationFrame(() => compareButton.current?.focus({ preventScroll: true }));
  }

  function closeUsage() {
    setViewingUsage(false);
    requestAnimationFrame(() => usageButton.current?.focus({ preventScroll: true }));
  }

  function afterDelete(ids: string[]) {
    const deleted = new Set(ids);
    setPicked(current => current.filter(item => !deleted.has(item.id)));
    setToDelete(undefined);
    setRevision(current => current + 1);
    requestAnimationFrame(() => searchInput.current?.focus({ preventScroll: true }));
  }

  const pagination = <Pagination page={page} size={size} total={items.length}
    onPage={next => updateList({ page: next ? String(next + 1) : "" })} />;

  return <>
    <PageHeading title={t("nutrition")} actions={<Link className="button primary" to="/nutrition/new" state={state}>
      <Plus size={17} />{t("addIngredient")}
    </Link>} />
    <div className="filters">
      <div className="filter-toolbar">
        <label className="search-field"><span className="sr-only">{t("foodSearch")}</span><Search size={17} aria-hidden="true" />
          <input ref={searchInput} type="search" placeholder={t("foodSearch")} value={search}
            onChange={event => updateList({ q: event.target.value })} />
        </label>
        <FoodFacet title={t("foodGroup")} all={t("allFoodGroups")} unknown={uncategorized}
          values={all.map(item => item.food_group)} active={group} onChange={value => updateList({ group: value })} />
        <FoodFacet title={t("foodForm")} all={t("allFoodForms")} unknown={t("noFoodForm")}
          values={groupItems.map(item => item.form)} active={form} onChange={value => updateList({ form: value })} />
        <label className="compact-label">{t("foodReferenceStatus")}
          <select value={match} onChange={event => updateList({ match: event.target.value })}>
            <option value="">{t("allFoodMatches")}</option>
            {matches.map(key => <option key={key} value={key}>{t(matchTitles[key])}</option>)}
          </select>
        </label>
        <button type="button" className="button" aria-expanded={rangeOpen} aria-controls={rangeId}
          onClick={() => setRangeOpen(open => !open)}>{hasRange ? t("activeFilters", { count: 1 }) : t("filters")}</button>
        {filtered && <button type="button" className="button plain" onClick={() => updateList(
          Object.fromEntries(filters.map(key => [key, ""])),
        )}>{t("clear")}</button>}
      </div>
      <div className="filter-grid nutrition-range" id={rangeId} hidden={!rangeOpen}>
        <label>{t("foodNutrient")}<select value={nutrient ?? ""}
          onChange={event => updateList({ nutrient: event.target.value, min: "", max: "" })}>
          <option value="">{t("any")}</option>
          {nutrientColumns.map(([key, title]) => <option value={key} key={key}>
            {t(key === "energy_kcal" ? "calories" : title)} ({nutrientUnit(key)})
          </option>)}
        </select></label>
        <label>{t("minimum")}<input type="number" min="0" step="any" value={min} disabled={!nutrient}
          onChange={event => updateList({ min: event.target.value })} /></label>
        <label>{t("maximum")}<input type="number" min="0" step="any" value={max} disabled={!nutrient}
          onChange={event => updateList({ max: event.target.value })} /></label>
      </div>
    </div>
    <ErrorBox error={error} />
    <div className="nutrition-list-toolbar" ref={listToolbar}>
      <div className="list-heading">
        <div className="actions">
          <PageSizeSelect size={size} onChange={next => updateList({ size: next === defaultPageSize ? "" : String(next) })} />
          <button type="button" className="button small" ref={compareButton} aria-haspopup="dialog"
            disabled={picked.length !== 2} onClick={() => setComparing(true)}><Columns2 size={16} aria-hidden="true" />
            {t("compareIngredients")}
          </button>
          <button type="button" className="button small" ref={usageButton} aria-haspopup="dialog"
            disabled={!picked.length} onClick={() => setViewingUsage(true)}><NotebookPen size={16} aria-hidden="true" />
            {t("foodRecipeReferences")}
          </button>
          <button type="button" className="button small remove" aria-haspopup="dialog" disabled={!picked.length}
            onClick={event => setToDelete({ foods: picked, trigger: event.currentTarget })}>
            <Trash2 size={16} aria-hidden="true" />{t("deleteSelected")}
          </button>
          {picked.length > 0 && <>
            <span className="muted">{t("selected", { count: picked.length })}</span>
            <button type="button" className="button plain small" onClick={() => setPicked([])}>{t("clearSelection")}</button>
          </>}
          {picked.length === 0 && all.length > 0 && <span className="muted">{t("selectFoodsForActions")}</span>}
        </div>
        {pagination}
      </div>
      {picked.length > 0 && <div className="food-selection-picks">
        {picked.map(item => <button key={item.id} type="button" className="button small" title={t("removeNamed", { name: foodName(item) })}
          aria-label={t("removeNamed", { name: foodName(item) })} onClick={() => togglePick(item)}>
          {foodName(item)}<X size={14} aria-hidden="true" />
        </button>)}
      </div>}
    </div>
    {pending && <p role="status">{t("loadingFoods")}</p>}
    {data && (hasRows ? <>
      <div className="table-scroll nutrition-table-scroll" tabIndex={0} role="region" aria-label={t("foodBasisPerMass", { mass: 100 })}>
        <table className="nutrition-table" ref={tableRef}>
          <caption>{t("foodBasisPerMass", { mass: 100 })}</caption>
          <thead><tr>{columns.map(([key, title]) => <SortableHeader key={key} title={t(title)}
            order={sortField === key ? descending ? "descending" : "ascending" : undefined}
            onSort={() => updateList({ sort: key, direction: sortField === key && !descending ? "desc" : "asc" })} />)}</tr></thead>
          <tbody>{items.slice(page * size, (page + 1) * size).map(item => {
            const selected = picked.some(value => value.id === item.id);
            return <tr key={item.id} className={selected ? "selected-row" : undefined}>
              <td><div className="nutrition-name-cell">
                <input type="checkbox" checked={selected}
                  aria-label={t("selectNamed", { name: foodName(item) })} onChange={() => togglePick(item)} />
                <Link to={foodPath(item.id)} state={state} aria-label={foodName(item)}>{item.name}</Link>
                <button type="button" className="icon-button remove" title={t("deleteFood")} aria-haspopup="dialog"
                  aria-label={t("deleteNamed", { name: foodName(item) })}
                  onClick={event => setToDelete({ foods: [item], trigger: event.currentTarget })}>
                  <Trash2 size={16} aria-hidden="true" />
                </button>
              </div></td>
              <td>{item.form ?? "—"}</td><td>{item.food_group ?? uncategorized}</td>
              {nutrientColumns.map(([key]) => {
                const unit = nutrientUnit(key);
                const value = item[key];
                return <td className="nutrition-amount" key={key}>
                  {value == null ? "—" : nutrientText(value, unit, quantity) + (unit === "kcal" ? "" : ` ${unit}`)}
                </td>;
              })}
              <td><span className="status">{t(matchTitles[item.match])}</span></td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      {pagination}
    </> : <p className="empty" role="status">{t(filtered ? "noMatchingFoods" : "noFoods")}</p>)}
    {comparing && picked.length === 2 && <FoodComparison firstId={picked[0].id} secondId={picked[1].id} onClose={closeComparison} />}
    {viewingUsage && picked.length > 0 && <FoodRecipeUsage foods={picked} onClose={closeUsage} />}
    {toDelete && <DeleteFoodDialog foods={toDelete.foods} trigger={toDelete.trigger} onClose={() => setToDelete(undefined)}
      onDeleted={afterDelete} />}
  </>;
}
