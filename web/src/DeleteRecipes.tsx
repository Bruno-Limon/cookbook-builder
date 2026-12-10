import { useState } from "react";
import { api, json } from "./api";
import { Dialog, ErrorBox } from "./ui";

export type RecipeToDelete = { id: string; name: string };
export type RecipeRemoval = {
  deleted_ids: string[];
  libraries: { id: string; previous_token: string; token: string }[];
};

export function DeleteRecipesDialog({ recipes, onClose, onDeleted }: {
  recipes: RecipeToDelete[]; onClose: () => void; onDeleted: (result: RecipeRemoval) => void;
}) {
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

  return <Dialog title={single ? "Delete recipe?" : "Delete recipes?"}
    onClose={() => { if (!busy) onClose(); }} actions={<>
      <button type="button" className="button" disabled={busy} onClick={onClose}>Cancel</button>
      <button type="button" className="button danger" disabled={busy} onClick={() => void remove()}>
        {busy ? "Deleting…" : single ? "Delete recipe" : "Delete " + recipes.length + " recipes"}
      </button>
    </>}>
    {single ? <p>Delete <strong>{recipes[0].name}</strong> from this workspace?</p> : <>
      <p>Delete these {recipes.length} recipes from this workspace?</p>
      <ul className="delete-recipe-list">{recipes.map(recipe => <li key={recipe.id}>{recipe.name}</li>)}</ul>
    </>}
    <p className="muted delete-recipe-scope">Deleting recipes also removes their cookbook placements and library memberships.</p>
    <ErrorBox error={error} />
  </Dialog>;
}
