import type { AmountRange, NutrientTotals } from "./foodCatalog";

export type Status = "draft" | "reviewed" | "published" | "archived";
export type Dietary = Record<"vegetarian" | "vegan" | "gluten_free" | "dairy_free", boolean | null>;
export type Origin = { country: string | null; region: string | null };
export type Classification = { category: string | null; course: string[]; tags: string[] };
export type Ingredient = {
  name: string | null;
  food_id?: string | null;
  quantity: number | { min: number | null; max: number | null } | null;
  unit?: string | null;
  grams_override?: Ingredient["quantity"];
  original_text: string;
  print_mode?: "measured" | "weight" | null;
  preparation?: string | null;
  group: string | null;
  optional: boolean | null;
  translations?: Record<string, unknown>;
};
export type InstructionTimer = { name?: string | null; duration_seconds: number };
export type Instruction = { text: string; group: string | null; timers?: InstructionTimer[]; translations?: Record<string, unknown> };
export type ImageRef = { asset_id: string; alt_text?: string | null };
export type Source = {
  type: "presentation" | "manual" | "website" | "book" | "file" | "other";
  file: string | null;
  slide: number | null;
  url: string | null;
  author: string | null;
  rights: string | null;
  raw_text: string | null;
  page?: number;
  card?: number;
  sha256?: string;
  original_difficulty?: { filled: number; total: 3 | 5 };
};
export type Recipe = {
  id: string;
  slug: string | null;
  name: string;
  alternative_names: string[];
  language: string | null;
  description: string | null;
  translations?: Record<string, unknown>;
  origins: Origin[];
  classification: Classification;
  difficulty: number | null;
  servings: number | null;
  yield: string | null;
  time?: number | null;
  calories?: number | null;
  ingredients: Ingredient[];
  instructions: Instruction[];
  notes: string[];
  images: ImageRef[];
  icons?: string[];
  dietary: Dietary;
  source: Source;
  status: Status;
  created_at: string | null;
  updated_at: string | null;
};
export type RecipeRow = Pick<Recipe, "id" | "name" | "status" | "origins" | "time" | "calories" | "difficulty"> & {
  courses: string[];
  photo: string | null;
};
export type Book = { id: string; title: string; entries: string[] };
export type Library = { id: string; name: string; recipe_ids: string[] };
export type LibraryRow = Pick<Library, "id" | "name"> & { count: number };
export type BookRow = Pick<Book, "id" | "title"> & { count: number };
export type Saved<T> = { record: T; token: string; warnings?: string[]; names?: Record<string, string | null> };
export type Paged<T> = { items: T[]; total: number };
export type UserSpace = { id: string; name: string; path: string };
export type UserSpaces = { current: string; items: UserSpace[] };
export type AssetKind = "photo" | "icon" | "flag";
type ImageFile = { path: string; width: number; height: number; byte_size: number; media_type: string; sha256: string };
export type Asset = ImageFile & {
  id: string;
  label: string;
  kind: AssetKind;
  dietary_field: keyof Dietary | null;
  variants: Record<string, ImageFile>;
  rights: string | null;
  attribution: string | null;
};
export type AssetDetail = Asset & { uses: { id: string; name: string; references: string[] }[] };
export type Options = { countries: { code: string; name: string }[]; courses: string[]; categories: string[] };
export type RecipeFilterOptions = {
  countries: Options["countries"];
  regions: string[];
  regions_by_country: Record<string, string[]>;
  tags: string[];
  categories: string[];
  difficulties: number[];
  courses: string[];
  statuses: Status[];
  dietary: Record<keyof Dietary, boolean[]>;
};
export type ArtworkOptions = { dietary_icons: Partial<Record<keyof Dietary, string>>; regions: Record<string, string[]> };
export type PrintOptions = { resolution?: string; ppi?: number; jpeg_quality?: number };
export type Export = { id: string; status: "rendering" | "ready" | "failed"; filename: string; message: string | null };
export type PhotoLayout = "single" | "double";
export type PhotoCrop = { left: number; top: number; right: number; bottom: number };
export type PhotoSources = { reference: string; id: string; original: string | null };
export type TitleAccentSelection = { start: number; text: string };
export type TitleAccent = "auto" | "none" | TitleAccentSelection;
export type CardDesign = {
  image_side: "auto" | "left" | "right"; layout: "auto" | PhotoLayout; accent_color: string | null; title_accent: TitleAccent;
  show_ingredient_forms: boolean;
};
export type CourseColors = Saved<Record<string, string>> & { defaults: Record<string, string>; fallback: string };
export type Preview = { html: string; height_mm?: number; photo_sources?: PhotoSources; warnings?: string[] };
export type BookPreview = { html: string; sheet: number; sheet_count: number; placement_sheets: number[] };

export type Period = "daily" | "weekly";
export type Activity = "inactive" | "low_active" | "active" | "very_active";
export type CustomReference = { low: number; high: number | null };
export type Profile = {
  age: number; height_cm: number; weight_kg: number; sex: "female" | "male"; activity: Activity;
  smokes: boolean; vegetarian: boolean; custom_references: Record<string, CustomReference>;
};
export type RecipePortion = { recipe_id: string; servings: number };
export type CountMeasurement = { unit: string; quantity: number; grams_per_unit: number };
export type IngredientPortion = { food_id: string; grams: number; measurement?: CountMeasurement | null };
export type Portion = RecipePortion | IngredientPortion;
export type Meal = { id: string; date: string } & Portion;
export type Plan = { profile: Profile | null; entries: Meal[]; hotbar: Portion[] };
export type SavedPlan = { record: Plan; token: string | null; names: Record<string, string | null> };
export type ShoppingSource = { portion: Portion; name: string | null; food_group: string | null };
export type ShoppingAmount = { unit: string; quantity: AmountRange; counted?: boolean; estimated?: boolean };
export type ShoppingItem = {
  id: string; name: string | null; food_id: string | null; food_group: string | null;
  amounts: ShoppingAmount[]; unmeasured: string[]; missing_recipe: boolean; checked: boolean;
};
export type ShoppingList = {
  id: string; name: string; created_at: string; start: string | null; end: string | null;
  sources: ShoppingSource[]; items: ShoppingItem[];
};
export type ShoppingSummary = Pick<ShoppingList, "id" | "name" | "created_at" | "start" | "end"> & {
  item_count: number; checked_count: number; token: string;
};
export type PantryStaple = { name: string; food_id: string | null };
export type SavedPantry = { record: { items: PantryStaple[] }; token: string | null };
export type Reference = CustomReference & {
  kind: "rda" | "ai" | "macros" | "amdr" | "ai_cdrr" | "pri" | "limit" | "benchmark" | "avoid" | "approximate" | "custom";
  source: { name: string; url: string } | null;
};
export type UpperLimit = {
  amount: number;
  source: NonNullable<Reference["source"]>;
  scope: "total" | "preformed_vitamin_a" | "supplemental_alpha_tocopherol" | "synthetic_niacin" | "folic_acid" | "supplemental_magnesium";
};
export type PlannedItem = { meal: Meal; name: string | null; incomplete: boolean; food_name: string | null; food_group: string | null };
export type DietReport = {
  start: string; end: string; days: number; planned_days: number; entries: PlannedItem[];
  totals: NutrientTotals; daily_references: Record<string, Reference>;
  daily_upper_limits: Record<string, UpperLimit>;
  contributions: Record<string, NutrientTotals>;
  daily_totals: Record<string, NutrientTotals>;
};
