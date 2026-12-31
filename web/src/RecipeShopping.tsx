import { useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, json, useResource } from "./api";
import { shoppingListDate } from "./display";
import { useLanguage } from "./i18n";
import { parsePortionAmount } from "./PortionPicker";
import type { Saved, ShoppingList, ShoppingSummary } from "./types";
import { Dialog, ErrorBox } from "./ui";

const endpoint = "/shopping-lists";

export function RecipeShoppingDialog({ sourceName, recipeIds, cookbook = false, servings: initialServings, dirty, saveError, prepare, onClose, onSaved }: {
  sourceName: string; recipeIds: readonly string[]; cookbook?: boolean; servings?: number; dirty: boolean; saveError: unknown;
  prepare: () => Promise<boolean>; onClose: () => void; onSaved: (id: string) => void;
}) {
  const { t, language } = useLanguage();
  const formId = useId();
  const [revision, setRevision] = useState(0);
  const lists = useResource<{ items: ShoppingSummary[] }>(endpoint, revision);
  const [destination, setDestination] = useState("");
  const [name, setName] = useState(sourceName.trim().slice(0, 160));
  const [servings, setServings] = useState(String(initialServings ?? ""));
  const servingsInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const working = useRef(false);
  const amount = parsePortionAmount(servings);
  const selected = lists.data?.items.find(list => list.id === destination);
  const valid = recipeIds.length > 0 && amount !== undefined && (destination ? !!selected : !!name.trim());
  const action = destination ? (dirty ? "shoppingSaveAndAdd" : "shoppingAddToList")
    : (dirty ? "shoppingSaveAndGenerate" : "shoppingGenerate");

  function reload() {
    setDestination("");
    setError(undefined);
    setRevision(value => value + 1);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid || amount === undefined || working.current) return;
    working.current = true;
    setBusy(true);
    setError(undefined);
    try {
      if (!await prepare()) throw new Error(t(cookbook ? "shoppingCookbookSaveFailed" : "shoppingRecipeSaveFailed"));
      const portions = Array.from(new Set(recipeIds), recipe_id => ({ recipe_id, servings: amount }));
      const result = selected
        ? await api<Saved<ShoppingList>>(endpoint + "/" + selected.id + "/portions", json({ portions, token: selected.token }))
        : await api<Saved<ShoppingList>>(endpoint, json({ name: name.trim(), portions }));
      onSaved(result.record.id);
    } catch (reason) {
      setError(reason);
    } finally {
      working.current = false;
      setBusy(false);
    }
  }

  return <Dialog title={t("shoppingGenerate")} className="shopping-dialog" initialFocus={cookbook ? servingsInput : undefined}
    onClose={() => { if (!busy) onClose(); }} actions={<>
    <button type="button" className="button" disabled={busy} onClick={onClose}>{t("cancel")}</button>
    {error instanceof ApiError && destination && (error.status === 409 || error.status === 404) &&
      <button type="button" className="button" onClick={reload}>{t("shoppingReload")}</button>}
    <button className="button primary" type="submit" form={formId} disabled={!valid || busy}>
      {t(busy ? "saving" : action)}
    </button>
  </>}>
    <form id={formId} className="form-stack" onSubmit={submit}>
      <strong>{sourceName}</strong>
      <label>{t(cookbook ? "shoppingServingsPerRecipe" : "servings")}
        <input ref={servingsInput} type="number" min="0" step="any" value={servings} required disabled={busy}
          onChange={event => setServings(event.target.value)} aria-invalid={servings !== "" && amount === undefined || undefined} />
      </label>
      {cookbook && <p className="muted">{t("shoppingCookbookPortions")}</p>}
      <label>{t("shoppingLists")}<select aria-label={t("shoppingLists")} value={destination} disabled={busy || lists.pending} onChange={event => {
        setDestination(event.target.value);
        setError(undefined);
      }}>
        <option value="">{t("shoppingNew")}</option>
        {lists.data?.items.map(list => <option key={list.id} value={list.id}>{list.name} · {shoppingListDate(list, language)}</option>)}
      </select></label>
      {lists.pending && <p className="muted" role="status">{t("shoppingLoading")}</p>}
      <ErrorBox error={lists.error} />
      {lists.error != null && <button type="button" className="button" onClick={reload}>{t("shoppingReload")}</button>}
      {!destination && <label>{t("shoppingName")}<input value={name} required maxLength={160} disabled={busy}
        onChange={event => setName(event.target.value)} /></label>}
      <ErrorBox error={saveError ?? error} />
    </form>
  </Dialog>;
}
