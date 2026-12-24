import { useRef, useState } from "react";
import { query, useResource } from "./api";
import { foodName, type FoodChoice, type FoodFields, type RankedFoodChoice } from "./foodCatalog";
import { useLanguage, type Localizer } from "./i18n";
import { unitLabel } from "./ingredientAmounts";
import { IngredientPicker } from "./IngredientPicker";
import type { NutrientSortDirection } from "./NutrientOrder";
import type { CountMeasurement, IngredientPortion, Portion } from "./types";
import { ErrorBox } from "./ui";

export function portionAmount(portion: Portion) {
  return "grams" in portion ? portion.measurement?.quantity ?? portion.grams : portion.servings;
}

export function parsePortionAmount(value: string | number) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount > 0 ? amount : undefined;
}

function makeIngredientPortion(foodId: string, amount: number, unitWeight?: Pick<CountMeasurement, "unit" | "grams_per_unit">): IngredientPortion | undefined {
  const grams = parsePortionAmount(amount * (unitWeight?.grams_per_unit ?? 1));
  if (grams === undefined) return undefined;
  return { food_id: foodId, grams, ...(unitWeight && { measurement: { ...unitWeight, quantity: amount } }) };
}

export function editPortionAmount<T extends Portion>(portion: T, value: string | number): T | undefined {
  const amount = parsePortionAmount(value);
  if (amount === undefined) return undefined;
  if (amount === portionAmount(portion)) return portion;
  if ("grams" in portion) {
    const updated = makeIngredientPortion(portion.food_id, amount, portion.measurement ?? undefined);
    return updated && { ...portion, ...updated };
  }
  return { ...portion, servings: amount };
}

export function portionAmountLabel(portion: Portion, { t, language }: Pick<Localizer, "t" | "language">) {
  if (!("grams" in portion)) return t("plannerServings");
  return portion.measurement ? `${t("amount")} (${unitLabel(portion.measurement.unit, language, true)})` : t("plannerIngredientGrams");
}

export function PortionWeight({ portion }: { portion?: Portion }) {
  const { t, smallNumber } = useLanguage();
  return <output className="muted" aria-label={t("ingredientWeight")}>
    {portion && "grams" in portion ? `≈ ${smallNumber(portion.grams)} g` : "—"}
  </output>;
}

export function IngredientPortionDialog({ label, busy, error, onAdd, onClose, nutrientFields, initialGrams = "" }: {
  label: string; busy: boolean; error: unknown; onAdd: (portion: IngredientPortion, food: FoodChoice) => void; onClose: () => void;
  nutrientFields?: FoodFields; initialGrams?: string;
}) {
  const { t, language, smallNumber } = useLanguage();
  const [picked, setPicked] = useState<FoodChoice>();
  const [quantity, setQuantity] = useState(initialGrams);
  const [unit, setUnit] = useState("g");
  const [revision, setRevision] = useState(0);
  const [nutrient, setNutrient] = useState("");
  const [direction, setDirection] = useState<NutrientSortDirection>("desc");
  const amountInput = useRef<HTMLInputElement>(null);
  const catalog = useResource<{ items: RankedFoodChoice[] }>("/nutrition" + query({ nutrient, direction: nutrient ? direction : undefined }), revision);
  const unitWeights = Object.entries(picked?.grams_per_unit ?? {});
  const unitWeight = unit === "g" ? 1 : unitWeights.find(([name]) => name === unit)?.[1];
  const amount = parsePortionAmount(quantity);
  const portion = picked && amount !== undefined && unitWeight !== undefined ? makeIngredientPortion(picked.id, amount,
    unit === "g" ? undefined : { unit, grams_per_unit: unitWeight }) : undefined;

  function pickFood(food: FoodChoice) {
    if (unit !== "g" && (food.id !== picked?.id || !Object.hasOwn(food.grams_per_unit ?? {}, unit))) {
      setUnit("g");
      setQuantity(initialGrams);
    }
    setPicked(food);
    amountInput.current?.focus();
  }

  function changeUnit(next: string) {
    setUnit(next);
    if (next === "g") setQuantity(portion?.grams.toString() ?? "");
    else if (unit === "g") setQuantity("1");
  }

  return <IngredientPicker title={label} selectedId={picked?.id} onClose={onClose}
    catalog={{ foods: (catalog.data ?? catalog.lastData)?.items, pending: catalog.pending, error: catalog.error, refresh: () => setRevision(value => value + 1) }}
    nutrientOrder={nutrientFields && { fields: nutrientFields, value: nutrient, onChange: setNutrient, direction, onDirectionChange: setDirection }}
    onPick={pickFood} actions={
      <form className="portion-ingredient-form" onSubmit={event => {
        event.preventDefault();
        if (picked && portion && !busy) onAdd(portion, picked);
      }}>
        <ErrorBox error={error} />
        <div className="portion-ingredient-selection">
          <strong>{picked ? foodName(picked) : t("chooseIngredient")}</strong>
          {unit !== "g" && <PortionWeight portion={portion} />}
        </div>
        <label>{t(unit === "g" ? "plannerIngredientGrams" : "amount")}<input type="number" ref={amountInput} min="0" step="any" required
          value={quantity} onChange={event => setQuantity(event.target.value)} /></label>
        {unitWeights.length > 0 && <label className="portion-unit">{t("unit")}<select aria-label={t("unit")} value={unit}
          onChange={event => changeUnit(event.target.value)}>
          <option value="g">g</option>
          {unitWeights.map(([name, weight]) => <option key={name} value={name}>
            {unitLabel(name, language)} ({smallNumber(weight)} g)
          </option>)}
        </select></label>}
        <button type="submit" className="button primary" disabled={!portion || busy}>{label}</button>
      </form>
    } />;
}
