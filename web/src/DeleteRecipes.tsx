import { useState } from "react";
import { api, json } from "./api";
import { useLanguage } from "./i18n";
import { Dialog, ErrorBox } from "./ui";

export type RecipeToDelete = { id: string; name: string };
export type RecipeRemoval = {
  deleted_ids: string[];
  libraries: { id: string; previous_token: string; token: string }[];
};

export function DeleteRecipesDialog({ recipes, onClose, onDeleted }: {
  recipes: RecipeToDelete[]; onClose: () => void; onDeleted: (result: RecipeRemoval) => void;
}) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const single = recipes.length === 1;

  async function remove() {
    setBusy(true);
    setError(undefined);
    try {
      const result = await (single
        ? api<RecipeRemoval>("/recipes/" + recipes[0].id, { method: "DELETE" })
        : api<RecipeRemoval>("/recipes/bulk-delete", json({ ids: recipes.map(recipe => recipe.id) })));
      onDeleted(result);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t(single ? "deleteRecipeTitle" : "deleteRecipesTitle")}
    onClose={() => { if (!busy) onClose(); }} actions={<>
      <button type="button" className="button" disabled={busy} onClick={onClose}>{t("cancel")}</button>
      <button type="button" className="button danger" disabled={busy} onClick={() => void remove()}>
        {t(busy ? "deleting" : single ? "deleteRecipe" : "deleteRecipes", { count: recipes.length })}
      </button>
    </>}>
    {single ? <p>{t("deleteWorkspaceItem", { name: recipes[0].name })}</p> : <>
      <p>{t("deleteWorkspaceRecipes", { count: recipes.length })}</p>
      <ul className="delete-recipe-list">{recipes.map(recipe => <li key={recipe.id}>{recipe.name}</li>)}</ul>
    </>}
    <p className="muted delete-recipe-scope">{t("deleteRecipeScope")}</p>
    <ErrorBox error={error} />
  </Dialog>;
}
