import { Plus, X } from "lucide-react";
import { useRef, useState } from "react";
import { api, ApiError, json, useResource } from "./api";
import { foodName, type FoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { IngredientPicker } from "./IngredientPicker";
import type { PantryStaple, SavedPantry } from "./types";
import { Dialog, ErrorBox } from "./ui";

const endpoint = "/shopping-lists/pantry-staples";

function nameKey(name: string) {
  return name.normalize("NFC").trim().replace(/\s+/g, " ").toLowerCase();
}

function PantryEditor({ saved, onClose, onReload }: {
  saved: SavedPantry; onClose: () => void; onReload: () => void;
}) {
  const { t } = useLanguage();
  const [items, setItems] = useState(saved.record.items);
  const [name, setName] = useState("");
  const [picking, setPicking] = useState(false);
  const [catalogRevision, setCatalogRevision] = useState(0);
  const catalog = useResource<{ items: FoodChoice[] }>(picking ? "/nutrition" : null, catalogRevision);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const saving = useRef(false);
  const dirty = JSON.stringify(items) !== JSON.stringify(saved.record.items);
  const ids = new Set(items.flatMap(item => item.food_id ? [item.food_id] : []));
  const canAddName = !!name.trim() && !items.some(item => !item.food_id && nameKey(item.name) === nameKey(name));

  function add(item: PantryStaple) {
    setItems(current => [...current, item]);
    setError(undefined);
  }

  async function save() {
    if (!dirty || saving.current) return;
    saving.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await api<SavedPantry>(endpoint, json({ record: { items }, token: saved.token }, "PUT"));
      onClose();
    } catch (reason) {
      setError(reason);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return <>
    <Dialog title={t("shoppingPantry")} className="shopping-dialog" onClose={() => { if (!busy) onClose(); }} actions={<>
      <button type="button" className="button" disabled={busy} onClick={onClose}>{t("cancel")}</button>
      {error instanceof ApiError && error.status === 409 &&
        <button type="button" className="button" onClick={onReload}>{t("shoppingPantryReload")}</button>}
      <button type="button" className="button primary" disabled={!dirty || busy} onClick={() => void save()}>{t(busy ? "saving" : "save")}</button>
    </>}>
      <div className="form-stack">
        <p className="muted">{t("shoppingPantryHint")}</p>
        <button type="button" className="button shopping-pantry-picker" disabled={busy} onClick={() => setPicking(true)}>
          <Plus size={16} aria-hidden="true" />{t("addIngredient")}
        </button>
        <form className="shopping-pantry-add-name" onSubmit={event => {
          event.preventDefault();
          if (!canAddName || busy) return;
          add({ name: name.trim(), food_id: null });
          setName("");
        }}>
          <label>{t("ingredientName")}<input value={name} onChange={event => setName(event.target.value)} maxLength={512} disabled={busy} /></label>
          <button type="submit" className="button" disabled={!canAddName || busy}>{t("shoppingPantryAddByName")}</button>
        </form>
        {items.length > 0 ? <ul className="shopping-pantry-items">{items.map((item, index) =>
          <li key={item.food_id ? "food:" + item.food_id : "name:" + nameKey(item.name)}>
            <span>{item.name}</span>
            <button type="button" className="icon-button remove" aria-label={t("removeNamed", { name: item.name })} disabled={busy}
              onClick={() => setItems(current => current.filter((_, position) => position !== index))}><X size={17} aria-hidden="true" /></button>
          </li>)}
        </ul> : <p className="muted">{t("shoppingPantryEmpty")}</p>}
        <ErrorBox error={error} />
      </div>
    </Dialog>
    {picking && <IngredientPicker onClose={() => setPicking(false)} title={t("chooseIngredient")}
      catalog={{ foods: catalog.data?.items.filter(food => !ids.has(food.id)), pending: catalog.pending, error: catalog.error,
        refresh: () => setCatalogRevision(value => value + 1) }}
      onPick={food => { add({ name: foodName(food), food_id: food.id }); setPicking(false); }} />}
  </>;
}

export function PantryStaplesDialog({ onClose }: { onClose: () => void }) {
  const { t } = useLanguage();
  const [revision, setRevision] = useState(0);
  const pantry = useResource<SavedPantry>(endpoint, revision);
  return pantry.data ? <PantryEditor key={revision} saved={pantry.data} onClose={onClose} onReload={() => setRevision(value => value + 1)} />
    : <Dialog title={t("shoppingPantry")} className="shopping-dialog" onClose={onClose}>
      {pantry.pending && <p className="muted" role="status">{t("loadingFoods")}</p>}
      <ErrorBox error={pantry.error} />
      {pantry.error != null && <button className="button" type="button" onClick={() => setRevision(value => value + 1)}>{t("shoppingPantryReload")}</button>}
    </Dialog>;
}
