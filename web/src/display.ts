import type { Translate } from "./i18n";
import type { MessageKey } from "./messages";
import type { AssetKind, Dietary, Source, Status } from "./types";

export const statuses = ["draft", "reviewed", "published", "archived"] as const;
export const dietaryFields = ["vegetarian", "vegan", "gluten_free", "dairy_free"] as const satisfies readonly (keyof Dietary)[];
export const sourceTypes = ["manual", "website", "book", "presentation", "file", "other"] as const satisfies readonly Source["type"][];
export const recipeStatusLabels = {
  draft: "draftRecipe", reviewed: "reviewedRecipe", published: "publishedRecipe", archived: "archivedRecipe",
} as const satisfies Record<Status, MessageKey>;

const classifications: Readonly<Record<string, MessageKey | undefined>> = {
  appetizer: "appetizer", beverage: "beverage", brunch: "brunch", dessert: "dessert", "first-course": "firstCourse",
  main: "mainCourse", salad: "salad", "salad-and-bowl": "saladAndBowl", sandwich: "sandwich",
  sauce: "sauce", side: "side", soup: "soup",
};

export const importAssetLabels = {
  photo: "importPhoto", icon: "importIcon", flag: "importFlag",
} as const satisfies Record<AssetKind, MessageKey>;

export function humanize(value: string) {
  const spaced = value.replace(/[-_]/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function classificationLabel(t: Translate, value: string) {
  const key = value.toLowerCase();
  const message = Object.hasOwn(classifications, key) ? classifications[key] : undefined;
  return message ? t(message) : humanize(value);
}

export function recipeCount(t: Translate, count: number) {
  return t(count === 1 ? "oneRecipe" : "manyRecipes", { count });
}

export function cardCount(t: Translate, count: number) {
  return t(count === 1 ? "oneCard" : "manyCards", { count });
}
