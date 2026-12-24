import { languageOrder, type Localizer } from "./i18n";

export type FoodChoice = {
  id: string; name: string; form: string | null; food_group: string | null; as_purchased?: boolean;
  grams_per_unit?: Record<string, number>;
};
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
  grams_per_ml: number | null;
  notes: string | null; nutrients: Nutrients; references: FoodReference[];
};
export type Food = FoodInput & { id: string; match: Match; edited_nutrients: string[] };
export type FoodFields = { basis: { mass_g: number }; groups: Record<NutrientGroup, string[]> };
export type AmountRange = { min: number; max: number };
export type NutrientTotal = { amount: AmountRange | null; missing_entries: number };
export type NutrientTotals = Record<string, NutrientTotal>;
export type RecipeNutrition = {
  totals: NutrientTotals; manual_energy: boolean; ingredient_amounts: (Record<string, AmountRange> | null)[];
};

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
export type FoodCatalogRow = FoodRow & { nutrient_amounts: Amounts };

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

const foodSearchKey = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
export const foodSearchTerms = (query: string) => foodSearchKey(query).match(/[\p{L}\p{N}]+/gu) ?? [];

export function matchesFoodSearch(text: string, terms: string[]): boolean {
  const key = foodSearchKey(text);
  return terms.every(term => key.includes(term));
}

export function fieldAmount(nutrients: Nutrients, group: NutrientGroup, key: string): number | null {
  const scope = group === "composition" ? nutrients : nutrients[group];
  if (!scope || typeof scope !== "object") return null;
  const value = scope[key];
  return typeof value === "number" ? value : null;
}

const labels: Record<string, readonly [string, string, string]> = {
  energy_kcal: ["Energy", "Energia", "Energía"],
  protein_g: ["Protein", "Proteine", "Proteínas"],
  total_fat_g: ["Total fat", "Grassi totali", "Grasa total"],
  total_carbohydrate_g: ["Total carbohydrate", "Carboidrati totali", "Carbohidratos totales"],
  water_g: ["Water", "Acqua", "Agua"],
  dietary_fiber_g: ["Dietary fiber", "Fibra alimentare", "Fibra alimentaria"],
  soluble_fiber_g: ["Soluble fiber", "Fibra solubile", "Fibra soluble"],
  insoluble_fiber_g: ["Insoluble fiber", "Fibra insolubile", "Fibra insoluble"],
  starch_g: ["Starch", "Amido", "Almidón"],
  total_sugars_g: ["Total sugars", "Zuccheri totali", "Azúcares totales"],
  added_sugars_g: ["Added sugars", "Zuccheri aggiunti", "Azúcares añadidos"],
  sucrose_g: ["Sucrose", "Saccarosio", "Sacarosa"],
  glucose_g: ["Glucose", "Glucosio", "Glucosa"],
  fructose_g: ["Fructose", "Fruttosio", "Fructosa"],
  lactose_g: ["Lactose", "Lattosio", "Lactosa"],
  maltose_g: ["Maltose", "Maltosio", "Maltosa"],
  galactose_g: ["Galactose", "Galattosio", "Galactosa"],
  total_sugar_alcohols_g: ["Total sugar alcohols", "Polioli totali", "Polialcoholes totales"],
  cholesterol_mg: ["Cholesterol", "Colesterolo", "Colesterol"],
  caffeine_mg: ["Caffeine", "Caffeina", "Cafeína"],
  alcohol_g: ["Alcohol", "Alcol", "Alcohol"],
  saturated_g: ["Saturated fat", "Grassi saturi", "Grasas saturadas"],
  trans_g: ["Trans fat", "Grassi trans", "Grasas trans"],
  monounsaturated_g: ["Monounsaturated fat", "Grassi monoinsaturi", "Grasas monoinsaturadas"],
  polyunsaturated_g: ["Polyunsaturated fat", "Grassi polinsaturi", "Grasas poliinsaturadas"],
  omega_3_total_g: ["Total omega-3", "Omega-3 totali", "Omega-3 totales"],
  omega_6_total_g: ["Total omega-6", "Omega-6 totali", "Omega-6 totales"],
  oleic_acid_g: ["Oleic acid", "Acido oleico", "Ácido oleico"],
  linoleic_acid_g: ["Linoleic acid", "Acido linoleico", "Ácido linoleico"],
  ala_g: ["Alpha-linolenic acid (ALA)", "Acido alfa-linolenico (ALA)", "Ácido alfa-linolénico (ALA)"],
  epa_g: ["EPA", "EPA", "EPA"],
  dpa_g: ["DPA", "DPA", "DPA"],
  dha_g: ["DHA", "DHA", "DHA"],
  arachidonic_acid_g: ["Arachidonic acid", "Acido arachidonico", "Ácido araquidónico"],
  calcium_mg: ["Calcium", "Calcio", "Calcio"],
  iron_mg: ["Iron", "Ferro", "Hierro"],
  potassium_mg: ["Potassium", "Potassio", "Potasio"],
  magnesium_mg: ["Magnesium", "Magnesio", "Magnesio"],
  phosphorus_mg: ["Phosphorus", "Fosforo", "Fósforo"],
  sodium_mg: ["Sodium", "Sodio", "Sodio"],
  zinc_mg: ["Zinc", "Zinco", "Zinc"],
  copper_mg: ["Copper", "Rame", "Cobre"],
  manganese_mg: ["Manganese", "Manganese", "Manganeso"],
  selenium_mcg: ["Selenium", "Selenio", "Selenio"],
  fluoride_mcg: ["Fluoride", "Fluoruro", "Fluoruro"],
  molybdenum_mcg: ["Molybdenum", "Molibdeno", "Molibdeno"],
  chloride_mg: ["Chloride", "Cloruro", "Cloruro"],
  vitamin_a_rae_mcg: ["Vitamin A", "Vitamina A", "Vitamina A"],
  vitamin_c_mg: ["Vitamin C", "Vitamina C", "Vitamina C"],
  vitamin_d_total_mcg: ["Vitamin D", "Vitamina D", "Vitamina D"],
  vitamin_d2_mcg: ["Vitamin D2", "Vitamina D2", "Vitamina D2"],
  vitamin_d3_mcg: ["Vitamin D3", "Vitamina D3", "Vitamina D3"],
  vitamin_e_alpha_tocopherol_mg: ["Vitamin E (alpha-tocopherol)", "Vitamina E (alfa-tocoferolo)", "Vitamina E (alfa-tocoferol)"],
  vitamin_k_phylloquinone_mcg: ["Vitamin K (phylloquinone)", "Vitamina K (fillochinone)", "Vitamina K (filoquinona)"],
  thiamin_b1_mg: ["Thiamin (B1)", "Tiamina (B1)", "Tiamina (B1)"],
  riboflavin_b2_mg: ["Riboflavin (B2)", "Riboflavina (B2)", "Riboflavina (B2)"],
  niacin_b3_mg: ["Niacin (B3)", "Niacina (B3)", "Niacina (B3)"],
  pantothenic_acid_b5_mg: ["Pantothenic acid (B5)", "Acido pantotenico (B5)", "Ácido pantoténico (B5)"],
  vitamin_b6_mg: ["Vitamin B6", "Vitamina B6", "Vitamina B6"],
  biotin_b7_mcg: ["Biotin (B7)", "Biotina (B7)", "Biotina (B7)"],
  folate_total_b9_mcg: ["Total folate (B9)", "Folati totali (B9)", "Folato total (B9)"],
  vitamin_b12_mcg: ["Vitamin B12", "Vitamina B12", "Vitamina B12"],
};

export function nutrientLabel(key: string, language: Localizer["language"]): string {
  const field = key.split(".").at(-1) ?? key;
  return labels[field]?.[languageOrder.indexOf(language)] ?? key;
}

export function nutrientUnit(key: string): string {
  if ((key.split(".").at(-1) ?? key) === "vitamin_a_rae_mcg") return "µg RAE";
  const unit = key.split("_").at(-1) ?? "";
  return unit === "mcg" ? "µg" : unit;
}

export function nutrientDisplayValue(value: number, unit: string): number {
  return unit === "kcal" ? Math.floor(value) : value;
}

export function rangeText(amount: AmountRange, format: (value: number) => string): string {
  const lower = format(amount.min);
  const upper = format(amount.max);
  return lower === upper ? lower : `${lower}–${upper}`;
}

export function nutrientText(amount: number | AmountRange, unit: string, format: (value: number) => string): string {
  const number = (value: number) => format(nutrientDisplayValue(value, unit));
  return typeof amount === "number" ? number(amount) : rangeText(amount, number);
}

const macroLabels = {
  protein_g: "foodProtein", total_carbohydrate_g: "foodCarbs", total_fat_g: "foodFat",
} as const;

export function macroAmountText(field: keyof typeof macroLabels, amount: AmountRange | null | undefined,
  { t, number }: Pick<Localizer, "t" | "number">): string {
  const unit = nutrientUnit(field);
  return t(macroLabels[field]) + " " + (amount ? `${nutrientText(amount, unit, number)} ${unit}` : "—");
}
