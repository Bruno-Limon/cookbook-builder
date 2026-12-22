import { rangeText, type AmountRange } from "./foodCatalog";
import type { Ingredient, ShoppingAmount } from "./types";

export const countUnits = ["piece", "clove", "head", "bulb", "slice", "leaf", "stalk", "sprig", "bunch", "fillet",
  "sheet", "pod", "stick", "ear"];
const weights = ["g", "mg", "kg"];
const volumes = ["ml", "l", "teaspoon", "tablespoon", "tsp", "tbsp"];
export const recipeUnits = ["g", "ml", "l", "teaspoon", "tablespoon", ...countUnits];

type Forms = readonly [singular: string, plural: string];
const labels: Record<string, Record<string, Forms>> = {
  piece: { en: ["piece", "pieces"], it: ["pezzo", "pezzi"], es: ["pieza", "piezas"] },
  clove: { en: ["clove", "cloves"], it: ["spicchio", "spicchi"], es: ["diente", "dientes"] },
  head: { en: ["head", "heads"], it: ["testa", "teste"], es: ["cabeza", "cabezas"] },
  bulb: { en: ["bulb", "bulbs"], it: ["bulbo", "bulbi"], es: ["bulbo", "bulbos"] },
  slice: { en: ["slice", "slices"], it: ["fetta", "fette"], es: ["rebanada", "rebanadas"] },
  leaf: { en: ["leaf", "leaves"], it: ["foglia", "foglie"], es: ["hoja", "hojas"] },
  stalk: { en: ["stalk", "stalks"], it: ["gambo", "gambi"], es: ["tallo", "tallos"] },
  sprig: { en: ["sprig", "sprigs"], it: ["rametto", "rametti"], es: ["ramita", "ramitas"] },
  bunch: { en: ["bunch", "bunches"], it: ["mazzetto", "mazzetti"], es: ["manojo", "manojos"] },
  fillet: { en: ["fillet", "fillets"], it: ["filetto", "filetti"], es: ["filete", "filetes"] },
  sheet: { en: ["sheet", "sheets"], it: ["foglio", "fogli"], es: ["lámina", "láminas"] },
  pod: { en: ["pod", "pods"], it: ["baccello", "baccelli"], es: ["vaina", "vainas"] },
  stick: { en: ["stick", "sticks"], it: ["bastoncino", "bastoncini"], es: ["palito", "palitos"] },
  ear: { en: ["ear", "ears"], it: ["pannocchia", "pannocchie"], es: ["mazorca", "mazorcas"] },
  teaspoon: { en: ["teaspoon", "teaspoons"], it: ["cucchiaino", "cucchiaini"], es: ["cucharadita", "cucharaditas"] },
  tablespoon: { en: ["tablespoon", "tablespoons"], it: ["cucchiaio", "cucchiai"], es: ["cucharada", "cucharadas"] },
  cup: { en: ["cup", "cups"], it: ["tazza", "tazze"], es: ["taza", "tazas"] },
  pound: { en: ["pound", "pounds"] }, ounce: { en: ["ounce", "ounces"] },
};

export const measurementUnit = (unit?: string | null) => unit?.trim().toLowerCase() || "g";
export const isCountUnit = (unit: string) => !weights.includes(unit) && !volumes.includes(unit);
const languageCode = (language: string | null) => (language ?? "en").toLowerCase().split("-")[0];
const isSingle = (amount: AmountRange) => amount.min === 1 && amount.max === 1;

function englishPlural(word: string) {
  if (/(?:leaf)$/i.test(word)) return word.replace(/f$/i, "ves");
  if (/(?:potato|tomato|ch|sh|x|z)$/i.test(word)) return word + "es";
  if (/[^aeiou]y$/i.test(word)) return word.slice(0, -1) + "ies";
  return /s$/i.test(word) ? word : word + "s";
}

function englishSingular(word: string) {
  if (/leaves$/i.test(word)) return word.replace(/ves$/i, "f");
  if (/(?:potatoes|tomatoes|ches|shes|xes|zes)$/i.test(word)) return word.slice(0, -2);
  if (/[^aeiou]ies$/i.test(word)) return word.slice(0, -3) + "y";
  return /s$/i.test(word) && !/(?:ss|us|is)$/i.test(word) ? word.slice(0, -1) : word;
}

export function unitLabel(unit: string, language: string | null, plural = false): string {
  if (weights.includes(unit) || (volumes.includes(unit) && !Object.hasOwn(labels, unit))) return unit;
  const entry = Object.hasOwn(labels, unit) ? labels[unit] : undefined;
  const forms = entry?.[languageCode(language)] ?? entry?.en;
  const name = unit.replace(/[-_]/g, " ");
  return forms ? forms[plural ? 1 : 0] : plural && languageCode(language) === "en" ? englishPlural(name) : name;
}

export function scaledQuantity(quantity: Ingredient["quantity"] | undefined, factor = 1): AmountRange | undefined {
  const range = typeof quantity === "number" ? { min: quantity, max: quantity } : quantity;
  if (range?.min == null || range.max == null) return undefined;
  const min = range.min * factor;
  const max = range.max * factor;
  return Number.isFinite(min) && Number.isFinite(max) && min > 0 && max >= min ? { min, max } : undefined;
}

export function unitAmount(amount: AmountRange, unit: string, language: string | null, format: (value: number) => string) {
  return `${rangeText(amount, format)} ${unitLabel(unit, language, !isSingle(amount))}`;
}

function wholePurchaseAmount(value: number) {
  const nearest = Math.round(value);
  // Avoid adding an extra item for floating-point noise around a positive whole number.
  return nearest > 0 && Math.abs(value - nearest) <= 4 * Number.EPSILON * Math.max(1, value) ? nearest : Math.ceil(value);
}

export function shoppingAmountText({ unit, quantity, counted, estimated }: ShoppingAmount, language: string,
  format: (value: number) => string) {
  const amount = counted ? { min: wholePurchaseAmount(quantity.min), max: wholePurchaseAmount(quantity.max) } : quantity;
  return (estimated ? "≈ " : "") + unitAmount(amount, unit, language, format);
}

function generatedLine(name: string, amount: AmountRange, unit: string, language: string | null, format: (value: number) => string) {
  const number = rangeText(amount, format);
  const food = name.toLowerCase();
  if (languageCode(language) === "en") {
    if (unit === "piece") {
      const singular = englishSingular(food);
      return `${number} ${isSingle(amount) ? singular : englishPlural(singular)}`;
    }
    if (unit === "clove") return `${number} ${food} ${unitLabel(unit, language, !isSingle(amount))}`;
    if (isCountUnit(unit)) return `${unitAmount(amount, unit, language, format)} of ${food}`;
  }
  return `${unitAmount(amount, unit, language, format)} ${food}`;
}

function recipeNumberFormat(language: string | null) {
  const locale = languageCode(language);
  return new Intl.NumberFormat(/^[a-z]{2,3}$/.test(locale) ? locale : "en", {
    useGrouping: false, maximumFractionDigits: 20,
  }).format;
}

export function generatedIngredientLine(ingredient: Ingredient, language: string | null): string {
  const amount = scaledQuantity(ingredient.quantity);
  if (!ingredient.name || !amount) return "";
  return generatedLine(ingredient.name, amount, measurementUnit(ingredient.unit), language, recipeNumberFormat(language));
}

export function generatedWeightLine(ingredient: Ingredient, grams: AmountRange | null | undefined, language: string | null): string {
  if (!ingredient.name || !grams) return "";
  const format = recipeNumberFormat(language);
  // Keep floating-point conversion noise out of the printed weight.
  return generatedLine(ingredient.name, grams, "g", language, value => format(Number(value.toPrecision(15))));
}

const fractions: Record<string, number> = { "¼": 1 / 4, "½": 1 / 2, "¾": 3 / 4, "⅓": 1 / 3, "⅔": 2 / 3,
  "⅛": 1 / 8, "⅜": 3 / 8, "⅝": 5 / 8, "⅞": 7 / 8 };
const numericText = String.raw`(?:\d+\s+\d+\/\d+|\d+\/\d+|\d*\s*[¼½¾⅓⅔⅛⅜⅝⅞]|\d+(?:[.,]\d+)?)`;
const leadingAmount = new RegExp(String.raw`^(${numericText})(?:\s*[-–—]\s*(${numericText}))?(?:\s+|(?=(?:mg|kg|g|ml|l)\b))(.+)$`, "i");

function printedNumber(text: string): number {
  const unicodeFraction = fractions[text.at(-1) ?? ""];
  if (unicodeFraction !== undefined) return Number(text.slice(0, -1)) + unicodeFraction;
  const fraction = /^(?:(\d+)\s+)?(\d+)\/(\d+)$/.exec(text);
  if (fraction) return Number(fraction[1] ?? 0) + Number(fraction[2]) / Number(fraction[3]);
  return Number(text.replace(",", "."));
}

function leadingUnit(text: string, language: string | null): string | undefined {
  const firstWord = text.split(/\s+/, 1)[0].toLowerCase();
  if (weights.includes(firstWord) || volumes.includes(firstWord)) return firstWord;
  return Object.keys(labels).find(unit => [unitLabel(unit, language), unitLabel(unit, language, true)].includes(firstWord));
}

function unitForms(unit: string, language: string | null) {
  return [unitLabel(unit, language), unitLabel(unit, language, true)];
}

function wordPattern(forms: string[]) {
  const words = forms.sort((a, b) => b.length - a.length).map(form => form.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return new RegExp(`\\b(?:${words.join("|")})\\b`, "i");
}

function simpleCountLine(suffix: string, ingredient: Ingredient, unit: string, language: string | null) {
  if (!ingredient.name) return false;
  const name = ingredient.name.toLowerCase();
  const text = suffix.toLowerCase();
  return unitForms(unit, language).some(form => [ `${form} ${name}`, `${form} of ${name}`, `${name} ${form}` ].includes(text));
}

function inflectFood(text: string, name: string | null, single: boolean): string {
  if (!name) return text;
  const singular = englishSingular(name.toLowerCase());
  const plural = englishPlural(singular);
  return text.replace(wordPattern([singular, plural]), single ? singular : plural);
}

/** Scale the explicit amount in a well-formed printed line for display. Legacy lines may use a
 * household measure alongside a stored weight. Those numbers affect wording only. */
export function cookingIngredientLine(ingredient: Ingredient, factor: number, language: string | null,
  format: (value: number) => string): { text: string; scaled: boolean; detail?: string } {
  const original = ingredient.original_text.trim();
  const unit = measurementUnit(ingredient.unit);
  const amount = scaledQuantity(ingredient.quantity, factor);
  const counted = isCountUnit(unit);
  const generated = amount ? (ingredient.name ? generatedLine(ingredient.name, amount, unit, language, format) :
    unitAmount(amount, unit, language, format)) : "";
  if (factor === 1 && original && !counted) return { text: original, scaled: false };
  const match = leadingAmount.exec(original);
  if (match && original.toLowerCase() !== ingredient.name?.toLowerCase()) {
    const min = printedNumber(match[1]);
    const max = match[2] ? printedNumber(match[2]) : min;
    const authored = scaledQuantity({ min, max }, factor);
    if (authored) {
      let suffix = match[3];
      const writtenUnit = leadingUnit(suffix, language);
      const recordedCount = counted && wordPattern(unitForms(unit, language)).test(suffix);
      const sameUnit = writtenUnit === unit || recordedCount || (unit === "piece" && !writtenUnit);
      const scaled = amount && sameUnit ? amount : authored;
      if (factor === 1 && scaled.min === min && scaled.max === max && (!counted || sameUnit)) {
        return { text: original, scaled: false };
      }
      if (counted && generated && !sameUnit) {
        return { text: generated, scaled: true, detail: original };
      }
      if (counted && generated && simpleCountLine(suffix, ingredient, unit, language)) {
        return { text: generated, scaled: true };
      }
      if (recordedCount) {
        suffix = suffix.replace(wordPattern(unitForms(unit, language)), unitLabel(unit, language, !isSingle(scaled)));
      } else if (writtenUnit && Object.hasOwn(labels, writtenUnit)) {
        suffix = suffix.replace(/^\S+/, unitLabel(writtenUnit, language, !isSingle(scaled)));
      } else if (!writtenUnit && languageCode(language) === "en") {
        suffix = inflectFood(suffix, ingredient.name, isSingle(scaled));
      }
      return { text: `${rangeText(scaled, format)} ${suffix}`, scaled: true };
    }
  }
  if (counted && generated) return { text: generated, scaled: true, detail: original || undefined };
  return { text: original || generated || ingredient.name || "", scaled: false };
}

export function updatedCountLine(ingredient: Ingredient, language: string | null): string {
  const line = cookingIngredientLine(ingredient, 1, language, recipeNumberFormat(language));
  return line.detail ? ingredient.original_text : line.text;
}
