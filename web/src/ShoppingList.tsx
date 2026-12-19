import { Pencil, Plus, Trash2, X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, json, request, useResource } from "./api";
import { RecipePicker } from "./Catalog";
import { foodName, rangeText } from "./foodCatalog";
import { useLanguage, type Localizer } from "./i18n";
import { IngredientPortionDialog, parsePortionAmount, portionAmount } from "./PortionPicker";
import type { Portion, Saved, ShoppingItem, ShoppingList, ShoppingSource, ShoppingSummary } from "./types";
import { Dialog, ErrorBox, PageHeading, useDirtyGuard } from "./ui";
import "./shopping-list.css";

const endpoint = "/shopping-lists";

function listDate(record: Pick<ShoppingList, "start" | "end" | "created_at">, language: Localizer["language"]) {
  if (record.start && record.end) {
    const format = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" });
    const start = format.format(new Date(record.start + "T00:00:00Z"));
    return record.start === record.end ? start : start + " – " + format.format(new Date(record.end + "T00:00:00Z"));
  }
  return new Intl.DateTimeFormat(language, { dateStyle: "medium" }).format(new Date(record.created_at));
}

function ShoppingProgress({ checked, total }: { checked: number; total: number }) {
  const { t } = useLanguage();
  const label = t("shoppingProgress", { checked, total });
  return <div className="shopping-progress">
    <span>{label}</span>
    <progress max={Math.max(total, 1)} value={checked} aria-label={label} />
  </div>;
}

function ShoppingListsIndex() {
  const { t, language } = useLanguage();
  const lists = useResource<{ items: ShoppingSummary[] }>(endpoint);
  return <div className="shopping-page">
    <PageHeading title={t("shoppingLists")} actions={<Link className="button primary" to={endpoint + "/new"}>
      <Plus size={19} aria-hidden="true" />{t("shoppingNew")}</Link>} />
    <ErrorBox error={lists.error} />
    {lists.pending && <p role="status" className="muted">{t("shoppingLoading")}</p>}
    {lists.data && (lists.data.items.length ? <ul className="shopping-list-cards">
      {lists.data.items.map(list => <li key={list.id}><Link to={endpoint + "/" + list.id} className="shopping-list-card">
        <h2>{list.name}</h2><span className="muted">{listDate(list, language)}</span>
        <ShoppingProgress checked={list.checked_count} total={list.item_count} />
      </Link></li>)}
    </ul> : <p className="notice">{t("shoppingEmpty")}</p>)}
  </div>;
}

type DraftSource = ShoppingSource & { key: string; amount: string };

function draftSource(source: ShoppingSource): DraftSource {
  return { ...source, key: crypto.randomUUID(), amount: String(portionAmount(source.portion)) };
}

function sourceName(source: ShoppingSource, t: Localizer["t"]) {
  return source.name ?? t("food_id" in source.portion ? "foodEntryUnavailable" : "plannerDeletedRecipe");
}

function ShoppingBuilder({ existing, onSaved, onCancel, onReload }: {
  existing?: Saved<ShoppingList>; onSaved: (list: Saved<ShoppingList>) => void;
  onCancel: () => void; onReload: () => void;
}) {
  const { t } = useLanguage();
  const [name, setName] = useState(existing?.record.name ?? t("shoppingLists"));
  const [sources, setSources] = useState(() => (existing?.record.sources ?? []).map(draftSource));
  const [picker, setPicker] = useState<"recipes" | "ingredient">();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const originalSources = existing?.record.sources ?? [];
  const dirty = name !== (existing?.record.name ?? t("shoppingLists")) || sources.length !== originalSources.length ||
    sources.some((source, index) => {
      const original = originalSources[index];
      return !original || JSON.stringify(source.portion) !== JSON.stringify(original.portion) ||
        parsePortionAmount(source.amount) !== portionAmount(original.portion);
    });
  const allowNavigation = useDirtyGuard(dirty);
  const valid = !!name.trim() && sources.length > 0 && sources.every(source => parsePortionAmount(source.amount) !== undefined);

  function add(next: ShoppingSource[]) {
    setSources(current => [...current, ...next.map(draftSource)]);
    setPicker(undefined);
  }

  function discard(action: () => void) {
    if (busy || (dirty && !window.confirm(t("discardChanges")))) return;
    allowNavigation();
    action();
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid || saving.current) return;
    saving.current = true;
    setBusy(true);
    setError(undefined);
    const portions: Portion[] = sources.map(({ portion, amount }) =>
      "food_id" in portion ? { ...portion, grams: Number(amount) } : { ...portion, servings: Number(amount) });
    try {
      const path = existing ? endpoint + "/" + existing.record.id : endpoint;
      const result = await api<Saved<ShoppingList>>(path, json({
        name: name.trim(), portions, ...(existing ? { token: existing.token } : {}),
      }, existing ? "PUT" : "POST"));
      allowNavigation();
      onSaved(result);
    } catch (reason) {
      setError(reason);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <>
    <form className="shopping-builder" onSubmit={submit}>
      <label>{t("shoppingName")}<input value={name} onChange={event => setName(event.target.value)} disabled={busy} required maxLength={160} /></label>
      <div className="section-heading">
        <h2>{t("shoppingSources")}</h2>
        <div className="actions">
          <button type="button" className="button small" onClick={() => setPicker("recipes")} disabled={busy}>
            <Plus size={16} aria-hidden="true" />{t("addRecipes")}</button>
          <button type="button" className="button small" onClick={() => setPicker("ingredient")} disabled={busy}>
            <Plus size={16} aria-hidden="true" />{t("plannerAddIngredient")}</button>
        </div>
      </div>
      {sources.length ? <ul className="shopping-sources">
        {sources.map(source => {
          const ingredient = "food_id" in source.portion;
          const title = sourceName(source, t);
          return <li key={source.key}>
            <div className="shopping-source-name"><strong>{title}</strong>
              {ingredient && source.food_group && <span className="muted">{source.food_group}</span>}</div>
            <label>{t(ingredient ? "plannerIngredientGrams" : "plannerServings")}
              <input type="number" value={source.amount} min="0" step="any" required
                disabled={busy}
                aria-invalid={parsePortionAmount(source.amount) === undefined || undefined}
                onChange={event => setSources(rows => rows.map(row =>
                  row.key === source.key ? { ...row, amount: event.target.value } : row))} />
            </label>
            <button type="button" className="icon-button remove" aria-label={t("removeNamed", { name: title })} disabled={busy}
              onClick={() => setSources(rows => rows.filter(row => row.key !== source.key))}><X size={17} aria-hidden="true" /></button>
          </li>;
        })}
      </ul> : <p className="muted">{t("shoppingAddSources")}</p>}
      <ErrorBox error={error} />
      <div className="actions shopping-builder-actions">
        <button type="button" className="button" disabled={busy} onClick={() => discard(onCancel)}>{t("cancel")}</button>
        {error instanceof ApiError && error.status === 409 && existing &&
          <button type="button" className="button" onClick={() => discard(onReload)}>{t("shoppingReload")}</button>}
        <button type="submit" className="button primary" disabled={!valid || busy}>
          {t(busy ? "saving" : existing ? "shoppingUpdate" : "shoppingGenerate")}
        </button>
      </div>
    </form>
    {picker === "recipes" && <RecipePicker onClose={() => setPicker(undefined)} onAdd={rows =>
      add(rows.map(row => ({ portion: { recipe_id: row.id, servings: 1 }, name: row.name, food_group: null })))} />}
    {picker === "ingredient" && <IngredientPortionDialog label={t("plannerAddIngredient")} initialGrams="100"
      busy={false} error={undefined} onClose={() => setPicker(undefined)}
      onAdd={(portion, food) => add([{ portion, name: foodName(food), food_group: food.food_group }])} />}
  </>;
}

function ShoppingChecklist({ list, busy, onCheck }: {
  list: ShoppingList; busy: boolean; onCheck: (item: ShoppingItem, checked: boolean) => void;
}) {
  const { t, smallNumber } = useLanguage();
  const groups = new Map<string | null, ShoppingItem[]>();
  for (const item of list.items) {
    const category = item.food_group || null;
    const entries = groups.get(category) ?? [];
    entries.push(item);
    groups.set(category, entries);
  }
  const checked = list.items.filter(item => item.checked).length;
  return <section aria-label={t("shoppingLists")} className="shopping-checklist">
    <div className="shopping-checklist-progress"><ShoppingProgress checked={checked} total={list.items.length} /></div>
    {!list.items.length && <p className="notice">{t("shoppingNoItems")}</p>}
    <div className="shopping-categories">
      {[...groups].map(([group, items]) => <section key={group ?? ""} className="shopping-category">
        <header><h2>{group ?? t("uncategorizedFoodGroup")}</h2>
          <span className="muted">{items.filter(item => item.checked).length}/{items.length}</span></header>
        <ul>{items.map(item => {
          const name = item.name ?? t(item.missing_recipe ? "plannerDeletedRecipe" : "foodEntryUnavailable");
          const amount = item.amounts.map(({ unit, quantity }) => `${rangeText(quantity, smallNumber)} ${unit}`).join(" + ");
          const needsReview = item.missing_recipe || item.unmeasured.length > 0;
          return <li key={item.id}>
            <label className="shopping-item" data-checked={item.checked || undefined}>
              <input type="checkbox" checked={item.checked} disabled={busy} aria-label={name}
                onChange={event => onCheck(item, event.target.checked)} />
              <span className="shopping-item-name"><strong>{name}</strong>
                {needsReview && <span className="shopping-review">
                  {t(item.missing_recipe ? "plannerDeletedRecipe" : "shoppingAmountReview")}
                  {item.unmeasured.filter(Boolean).length > 0 && <small>{item.unmeasured.filter(Boolean).join(" · ")}</small>}
                </span>}
              </span>
              <strong className="shopping-item-amount">{amount || "—"}</strong>
            </label>
          </li>;
        })}</ul>
      </section>)}
    </div>
  </section>;
}

function ShoppingListDetail({ id }: { id: string }) {
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const creating = id === "new";
  const [revision, setRevision] = useState(0);
  const current = useResource<Saved<ShoppingList>>(creating ? null : endpoint + "/" + id, revision);
  const [saved, setSaved] = useState<Saved<ShoppingList>>();
  const [editing, setEditing] = useState(creating);
  const [busy, setBusy] = useState(false);
  const applying = useRef(false);
  const [error, setError] = useState<unknown>();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const loaded = saved ?? current.data;
  const list = loaded?.record;

  function reload() {
    setSaved(undefined);
    setEditing(false);
    setError(undefined);
    setRevision(value => value + 1);
  }

  async function check(item: ShoppingItem, checked: boolean) {
    if (!loaded || applying.current) return;
    applying.current = true;
    setBusy(true);
    setError(undefined);
    setSaved({ ...loaded, record: { ...loaded.record, items: loaded.record.items.map(row =>
      row.id === item.id ? { ...row, checked } : row) } });
    try {
      setSaved(await api<Saved<ShoppingList>>(endpoint + "/" + id + "/items/" + item.id,
        json({ checked, token: loaded.token }, "PATCH")));
    } catch (reason) {
      setSaved(loaded);
      setError(reason);
    } finally {
      applying.current = false;
      setBusy(false);
    }
  }

  async function remove() {
    if (!loaded || applying.current) return;
    applying.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await request(endpoint + "/" + id, json({ token: loaded.token }, "DELETE"));
      void navigate(endpoint, { replace: true });
    } catch (reason) {
      setError(reason);
    } finally {
      applying.current = false;
      setBusy(false);
    }
  }

  return <div className="shopping-page">
    <PageHeading title={list?.name ?? t(creating ? "shoppingNew" : "shoppingLists")}
      back={{ to: endpoint, label: t("shoppingBack") }} context={list ? listDate(list, language) : undefined}
      actions={list && !editing && <>
        <button className="button" type="button" disabled={busy} onClick={() => { setError(undefined); setEditing(true); }}>
          <Pencil size={17} aria-hidden="true" />{t("shoppingEdit")}</button>
        <button className="button remove" type="button" disabled={busy} onClick={() => { setError(undefined); setConfirmDelete(true); }}>
          <Trash2 size={17} aria-hidden="true" />{t("shoppingDelete")}</button>
      </>} />
    <ErrorBox error={current.error ?? (confirmDelete ? undefined : error)} />
    {error instanceof ApiError && error.status === 409 && !confirmDelete &&
      <button className="button" type="button" onClick={reload}>{t("shoppingReload")}</button>}
    {current.pending && !creating && <p role="status" className="muted">{t("shoppingLoading")}</p>}
    {(creating || editing && loaded) ? <ShoppingBuilder existing={loaded} onReload={reload}
      onCancel={() => creating ? void navigate(endpoint) : setEditing(false)}
      onSaved={result => {
        if (creating) void navigate(endpoint + "/" + result.record.id, { replace: true });
        else { setSaved(result); setEditing(false); }
      }} /> : list && <ShoppingChecklist list={list} busy={busy} onCheck={check} />}
    {confirmDelete && list && <Dialog title={t("shoppingDelete")} onClose={() => { if (!busy) setConfirmDelete(false); }}
      actions={<>
        <button type="button" className="button" disabled={busy} onClick={() => setConfirmDelete(false)}>{t("cancel")}</button>
        <button type="button" className="button danger" disabled={busy} onClick={() => void remove()}>{t("shoppingDelete")}</button>
      </>}>
      <p>{t("shoppingDeletePrompt", { name: list.name })}</p>
      <ErrorBox error={error} />
    </Dialog>}
  </div>;
}

export default function ShoppingListPage() {
  const { id } = useParams();
  return id ? <ShoppingListDetail key={id} id={id} /> : <ShoppingListsIndex />;
}
