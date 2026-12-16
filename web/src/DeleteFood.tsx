import { useRef, useState } from "react";
import { ApiError, json, request, useResource } from "./api";
import { foodName, foodPath, type Food, type FoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import type { Saved } from "./types";
import { Dialog, ErrorBox } from "./ui";

export function DeleteFoodDialog({ food, token, trigger, onClose, onDeleted }: {
  food: FoodChoice; token?: string; trigger: HTMLButtonElement; onClose: () => void; onDeleted: () => void;
}) {
  const { t } = useLanguage();
  const path = foodPath(food.id);
  const entry = useResource<Saved<Food>>(token === undefined ? path : null);
  const version = token ?? entry.data?.token;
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
    if (!version || busy || stale) return;
    setBusy(true);
    setError(undefined);
    try {
      await request(path, json({ token: version }, "DELETE"));
      onDeleted();
    } catch (problem) {
      setError(problem);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t("deleteFood")} initialFocus={cancel} onClose={close} actions={<>
    <button ref={cancel} type="button" className="button" disabled={busy} onClick={close}>{t("cancel")}</button>
    <button type="button" className="button danger" disabled={!version || busy || stale} onClick={() => void remove()}>
      {t(busy ? "deleting" : "deleteFood")}
    </button>
  </>}>
    <p>{t("deleteFoodPrompt", { name: foodName(entry.data?.record ?? food) })}</p>
    <p className="muted">{t("deleteFoodScope")}</p>
    {entry.pending && <p role="status">{t("loadingFoods")}</p>}
    <ErrorBox error={error ?? entry.error} />
  </Dialog>;
}
