import { useEffect, useState } from "react";
import { useResource } from "./api";
import type { AmountRange, RecipeNutrition } from "./foodCatalog";
import type { Recipe } from "./types";

type CalorieIssue = "unlinked" | "missing_food" | "missing_energy" | "quantity" | "unit" | "density";
type IngredientCalories = { amount: AmountRange | null; issue: CalorieIssue | null; grams: AmountRange | null };
type CaloriePreview = {
  total: AmountRange | null; ingredients: IngredientCalories[]; card_text: string; nutrition: RecipeNutrition;
};
export type CalorieState = { data?: CaloriePreview; lastData?: CaloriePreview; pending: boolean; failed: boolean };

export function useRecipeCalories(recipe: Recipe | undefined, revision: number): CalorieState {
  const [refresh, setRefresh] = useState(0);
  const manual = recipe?.calories;
  const body = recipe ? JSON.stringify({
    calories: manual != null && Number.isFinite(manual) && manual >= 0 ? manual : null,
    language: recipe.language,
    ingredients: recipe.ingredients.map(({ food_id, quantity, unit }) => ({ food_id, quantity, unit })),
  }) : null;
  const preview = useResource<CaloriePreview>(body === null ? null : "/previews/calories?include_nutrition=true", revision + refresh,
    { body: body ?? undefined });
  useEffect(() => {
    const reload = () => setRefresh(previous => previous + 1);
    window.addEventListener("focus", reload);
    return () => window.removeEventListener("focus", reload);
  }, []);
  return { data: preview.data, lastData: preview.lastData, pending: preview.pending, failed: preview.error != null };
}
