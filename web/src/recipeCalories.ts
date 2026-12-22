import { useEffect, useState } from "react";
import { api, json, useResource } from "./api";
import type { AmountRange, RecipeNutrition } from "./foodCatalog";
import { generatedWeightLine } from "./ingredientAmounts";
import type { Recipe } from "./types";

type CalorieIssue = "unlinked" | "missing_food" | "missing_energy" | "quantity" | "unit" | "density";
type IngredientCalories = { amount: AmountRange | null; issue: CalorieIssue | null; grams: AmountRange | null };
type CaloriePreview = {
  total: AmountRange | null; ingredients: IngredientCalories[]; card_text: string; nutrition: RecipeNutrition;
};
export type CalorieState = { data?: CaloriePreview; lastData?: CaloriePreview; pending: boolean; failed: boolean };

const previewPath = "/previews/calories?include_nutrition=true";

function caloriePreviewBody(recipe: Recipe) {
  const manual = recipe.calories;
  return {
    calories: manual != null && Number.isFinite(manual) && manual >= 0 ? manual : null,
    language: recipe.language,
    ingredients: recipe.ingredients.map(({ food_id, quantity, unit, grams_override }) => ({ food_id, quantity, unit, grams_override })),
  };
}

export function recipeWithWeightPrintLines(recipe: Recipe, preview: CaloriePreview): Recipe {
  const ingredients = recipe.ingredients.map((row, index) => {
    if (row.print_mode !== "weight") return row;
    const text = generatedWeightLine(row, preview.ingredients[index]?.grams, recipe.language);
    return text && text !== row.original_text ? { ...row, original_text: text } : row;
  });
  return ingredients.some((row, index) => row !== recipe.ingredients[index]) ? { ...recipe, ingredients } : recipe;
}

export function previewRecipeCalories(recipe: Recipe) {
  return api<CaloriePreview>(previewPath, json(caloriePreviewBody(recipe)));
}

export function useRecipeCalories(recipe: Recipe | undefined, revision: number): CalorieState {
  const [refresh, setRefresh] = useState(0);
  const body = recipe ? JSON.stringify(caloriePreviewBody(recipe)) : null;
  const preview = useResource<CaloriePreview>(body === null ? null : previewPath, revision + refresh,
    { body: body ?? undefined });
  useEffect(() => {
    const reload = () => setRefresh(previous => previous + 1);
    window.addEventListener("focus", reload);
    return () => window.removeEventListener("focus", reload);
  }, []);
  return { data: preview.data, lastData: preview.lastData, pending: preview.pending, failed: preview.error != null };
}
