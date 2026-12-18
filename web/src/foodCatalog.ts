export type FoodChoice = { id: string; name: string; form: string | null; food_group: string | null };
export type RankedFoodChoice = FoodChoice & { nutrient_amount?: number | null };
export type Match = "exact" | "approximate" | "unmatched" | "manual";
export type NutrientGroup = "composition" | "fatty_acids" | "minerals" | "vitamins";
type Amounts = Record<string, number | null>;
type Nutrients = Record<string, number | null | Amounts>;
export type FoodReference = {
  name: string; url?: string | null; fdc_id?: number | null; dataset?: string | null; release?: string | null;
  csv_file?: string | null; csv_line?: number | null; nutrients?: string[];
};
export type FoodInput = Omit<FoodChoice, "id"> & {
  grams_per_ml: number | null; notes: string | null; nutrients: Nutrients; references: FoodReference[];
};
export type Food = FoodInput & { id: string; match: Match; edited_nutrients: string[] };
export type FoodFields = { basis: { mass_g: number }; groups: Record<NutrientGroup, string[]> };

export const nutrientColumns = [
  ["energy_kcal", "foodEnergyPer100"],
  ["protein_g", "foodProtein"],
  ["total_fat_g", "foodFat"],
  ["total_carbohydrate_g", "foodCarbohydrates"],
  ["dietary_fiber_g", "foodFiber"],
  ["omega_3_total_g", "foodOmega3"],
  ["omega_6_total_g", "foodOmega6"],
] as const;
export type FoodMeasure = typeof nutrientColumns[number][0];
export type FoodRow = FoodChoice & { match: Match } & Record<FoodMeasure, number | null>;

export const groupTitles = {
  composition: "nutritionComposition", fatty_acids: "nutritionFattyAcids",
  minerals: "nutritionMinerals", vitamins: "nutritionVitamins",
} as const;
export const nutrientKey = (group: NutrientGroup, key: string) => group === "composition" ? key : `${group}.${key}`;
export const matchTitles = {
  exact: "foodMatchExact", approximate: "foodMatchApproximate", unmatched: "foodMatchUnmatched", manual: "foodMatchManual",
} as const;

export const foodName = ({ name, form }: Pick<FoodChoice, "name" | "form">) => form ? `${name} (${form})` : name;
export const foodPath = (id: string) => "/nutrition/" + encodeURIComponent(id);
export const foodFacetKey = (value: string | null) => value === null ? "missing" : "value:" + value;

export const foodSearchKey = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
export const foodSearchTerms = (query: string) => foodSearchKey(query).match(/[\p{L}\p{N}]+/gu) ?? [];

export function fieldAmount(nutrients: Nutrients, group: NutrientGroup, key: string): number | null {
  const scope = group === "composition" ? nutrients : nutrients[group];
  if (!scope || typeof scope !== "object") return null;
  const value = scope[key];
  return typeof value === "number" ? value : null;
}
