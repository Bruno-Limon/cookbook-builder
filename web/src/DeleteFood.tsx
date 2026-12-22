import { useRef, useState } from "react";
import { ApiError, json, request, useResource } from "./api";
import { foodName, foodPath, type Food, type FoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import type { Saved } from "./types";
import { Dialog, ErrorBox } from "./ui";

export function DeleteFoodDialog({ foods, token, trigger, onClose, onDeleted }: {
  foods: FoodChoice[]; token?: string; trigger: HTMLButtonElement; onClose: () => void; onDeleted: (ids: string[]) => void;
}) {
  const { t } = useLanguage();
  const single = foods.length === 1;
  const ids = foods.map(food => food.id);
  const savedToken = single ? token : undefined;
  const versions = useResource<{ items: Saved<Food>[] }>(savedToken === undefined ? "/nutrition/versions" : null, 0,
    { body: JSON.stringify({ ids }) });
  const records = versions.data?.items;
  const currentFoods = records?.map(item => item.record) ?? foods;
  const tokens = savedToken !== undefined ? { [ids[0]]: savedToken }
    : records && Object.fromEntries(records.map(item => [item.record.id, item.token]));
  const ready = tokens !== undefined && Object.keys(tokens).length === ids.length && ids.every(id => Object.hasOwn(tokens, id));
  const cancel = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const stale = error instanceof ApiError && (error.status === 404 || error.status === 409);

  function close() {
    if (busy) return;
    onClose();
    requestAnimationFrame(() => trigger.focus({ preventScroll: true }));
  }

  async function remove() {
    if (!tokens || !ready || busy || stale) return;
    setBusy(true);
    setError(undefined);
    try {
      if (single) await request(foodPath(ids[0]), json({ token: tokens[ids[0]] }, "DELETE"));
      else await request("/nutrition/bulk-delete", json({ tokens }));
      onDeleted(ids);
    } catch (problem) {
      setError(problem);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t(single ? "deleteFood" : "deleteFoodsTitle")} initialFocus={cancel} onClose={close} actions={<>
    <button ref={cancel} type="button" className="button" disabled={busy} onClick={close}>{t("cancel")}</button>
    <button type="button" className="button danger" disabled={!ready || busy || stale} onClick={() => void remove()}>
      {t(busy ? "deleting" : single ? "deleteFood" : "deleteFoods", { count: foods.length })}
    </button>
  </>}>
    {single ? <p>{t("deleteFoodPrompt", { name: foodName(currentFoods[0]) })}</p> : <>
      <p>{t("deleteFoodsPrompt", { count: foods.length })}</p>
      <ul className="delete-food-list">{currentFoods.map(food => <li key={food.id}>{foodName(food)}</li>)}</ul>
    </>}
    <p className="muted">{t("deleteFoodScope")}</p>
    {versions.pending && <p role="status">{t("loadingFoods")}</p>}
    <ErrorBox error={error ?? versions.error} />
  </Dialog>;
}
