import { useRef, useState } from "react";
import { query, useResource } from "./api";
import { foodName, type FoodChoice, type FoodFields, type RankedFoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { IngredientPicker } from "./IngredientPicker";
import type { NutrientSortDirection } from "./NutrientOrder";
import type { IngredientPortion, Portion } from "./types";
import { ErrorBox } from "./ui";

export function portionAmount(portion: Portion) {
  return "grams" in portion ? portion.grams : portion.servings;
}

export function parsePortionAmount(value: string) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount > 0 ? amount : undefined;
}

export function IngredientPortionDialog({ label, busy, error, onAdd, onClose, nutrientFields, initialGrams = "" }: {
  label: string; busy: boolean; error: unknown; onAdd: (portion: IngredientPortion, food: FoodChoice) => void; onClose: () => void;
  nutrientFields?: FoodFields; initialGrams?: string;
}) {
  const { t } = useLanguage();
  const [picked, setPicked] = useState<FoodChoice>();
  const [grams, setGrams] = useState(initialGrams);
  const [revision, setRevision] = useState(0);
  const [nutrient, setNutrient] = useState("");
  const [direction, setDirection] = useState<NutrientSortDirection>("desc");
  const gramsInput = useRef<HTMLInputElement>(null);
  const catalog = useResource<{ items: RankedFoodChoice[] }>("/nutrition" + query({ nutrient, direction: nutrient ? direction : undefined }), revision);
  const amount = parsePortionAmount(grams);
  return <IngredientPicker title={label} selectedId={picked?.id} onClose={onClose}
    catalog={{ foods: (catalog.data ?? catalog.lastData)?.items, pending: catalog.pending, error: catalog.error, refresh: () => setRevision(value => value + 1) }}
    nutrientOrder={nutrientFields && { fields: nutrientFields, value: nutrient, onChange: setNutrient, direction, onDirectionChange: setDirection }}
    onPick={food => { setPicked(food); gramsInput.current?.focus(); }} actions={
      <form className="portion-ingredient-form" onSubmit={event => {
        event.preventDefault();
        if (picked && amount !== undefined && !busy) onAdd({ food_id: picked.id, grams: amount }, picked);
      }}>
        <ErrorBox error={error} />
        <strong>{picked ? foodName(picked) : t("chooseIngredient")}</strong>
        <label>{t("plannerIngredientGrams")}<input type="number" ref={gramsInput} min="0" step="any" required
          value={grams} onChange={event => setGrams(event.target.value)} /></label>
        <button type="submit" className="button primary" disabled={!picked || amount === undefined || busy}>{label}</button>
      </form>
    } />;
}
