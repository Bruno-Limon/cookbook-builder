import { languageOrder, type Localizer } from "./i18n";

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

export function nutrientFormatter(unit: string, format: (value: number) => string) {
  return unit === "kcal" ? (value: number) => format(Math.floor(value)) : format;
}
