import { useEffect, useState } from "react";
import { api } from "./api";
import type { Recipe } from "./types";

export type CalorieAmount = { min: number; max: number };
export type NutrientTotals = Record<string, { amount: CalorieAmount | null; missing_entries: number }>;
export type RecipeNutrition = { totals: NutrientTotals; manual_energy: boolean };
type CalorieIssue = "unlinked" | "missing_food" | "missing_energy" | "quantity" | "unit" | "density";
type IngredientCalories = { amount: CalorieAmount | null; issue: CalorieIssue | null; grams: CalorieAmount | null };
type CaloriePreview = {
  total: CalorieAmount | null; ingredients: IngredientCalories[]; card_text: string; nutrition?: RecipeNutrition;
};
export type CalorieState = { data?: CaloriePreview; lastData?: CaloriePreview; pending: boolean; failed: boolean };

export function useRecipeCalories(recipe: Recipe | undefined, revision: number, includeNutrition = false): CalorieState {
  const [refresh, setRefresh] = useState(0);
  const [response, setResponse] = useState<{ key: string; data?: CaloriePreview }>();
  const manual = recipe?.calories;
  const body = recipe ? JSON.stringify({
    calories: manual != null && Number.isFinite(manual) && manual >= 0 ? manual : null,
    language: recipe.language,
    ingredients: recipe.ingredients.map(({ food_id, quantity, unit }) => ({ food_id, quantity, unit })),
  }) : null;
  const path = includeNutrition ? "/previews/calories?include_nutrition=true" : "/previews/calories";
  const key = body === null ? null : [path, revision, refresh, body].join("/");
  useEffect(() => {
    const reload = () => setRefresh(previous => previous + 1);
    window.addEventListener("focus", reload);
    return () => window.removeEventListener("focus", reload);
  }, []);
  useEffect(() => {
    if (key === null || body === null) return;
    const controller = new AbortController();
    api<CaloriePreview>(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: controller.signal, body,
    }).then(data => {
      if (!controller.signal.aborted) setResponse({ key, data });
    }, () => {
      if (!controller.signal.aborted) setResponse({ key });
    });
    return () => controller.abort();
  }, [body, key, path]);
  const current = response?.key === key ? response : undefined;
  return { data: current?.data, lastData: response?.data, pending: key !== null && !current, failed: !!current && !current.data };
}

export function calorieAmountText(amount: CalorieAmount, quantity: (value: number) => string) {
  const lower = quantity(amount.min);
  const upper = quantity(amount.max);
  return lower === upper ? lower : `${lower}–${upper}`;
}
