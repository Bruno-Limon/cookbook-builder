import { ChevronDown, ChevronRight } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { foodName, foodPath, foodSearchKey, foodSearchTerms, type FoodChoice, type RankedFoodChoice } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { NutrientOrder, type NutrientOrderProps } from "./NutrientOrder";
import { nutrientFormatter, nutrientLabel, nutrientUnit } from "./nutritionLabels";
import type { Ingredient } from "./types";
import { Dialog, ErrorBox } from "./ui";

export type PickerCatalog = { foods?: RankedFoodChoice[]; pending: boolean; error: unknown; refresh: () => void };
const ingredientGroupKey = (food: FoodChoice) => food.food_group === null ? "uncategorized" : `group:${food.food_group}`;

export function RecipeFoodField({ ingredient, catalog, onPick }: {
  ingredient: Ingredient; catalog: PickerCatalog; onPick: (food: FoodChoice) => void;
}) {
  const { t } = useLanguage();
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const labelId = useId();
  const selected = catalog.foods?.find(food => food.id === ingredient.food_id);
  const label = selected && foodName(selected);
  const unavailable = ingredient.food_id && catalog.foods && !selected;

  function closePicker() {
    setOpen(false);
    requestAnimationFrame(() => trigger.current?.focus({ preventScroll: true }));
  }

  return <div className="recipe-food-field" role="group" aria-labelledby={labelId}>
    <span id={labelId}>{t("ingredientName")}{selected && <>: <Link to={foodPath(selected.id)}
      target="_blank" rel="noopener">{label}</Link></>}</span>
    <button type="button" ref={trigger} className="button recipe-food-trigger" aria-haspopup="dialog" aria-expanded={open}
      aria-label={label ? t("changeRecipeIngredient", { name: label }) : undefined} onClick={() => setOpen(true)}>
      {label ?? t("chooseIngredient")}<ChevronDown size={16} aria-hidden="true" />
    </button>
    {!selected && (ingredient.name || ingredient.food_id) && <p className="muted">
      {ingredient.name ?? ingredient.food_id}{unavailable && <> · {t("foodEntryUnavailable")}</>}
    </p>}
    {open && <IngredientPicker catalog={catalog} selectedId={ingredient.food_id} onClose={closePicker}
      onPick={food => { onPick(food); closePicker(); }} />}
  </div>;
}

export function IngredientPicker({ catalog, selectedId, title, actions, onPick, onClose, nutrientOrder, suspended }: {
  catalog: PickerCatalog; selectedId?: string | null; onPick: (food: FoodChoice) => void; onClose: () => void;
  title?: string; actions?: ReactNode; nutrientOrder?: NutrientOrderProps; suspended?: boolean;
}) {
  const { t, language, number } = useLanguage();
  const [search, setSearch] = useState("");
  const [foodGroup, setFoodGroup] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const resultsId = useId();
  const groups = useMemo(() => {
    const byName = new Map<string, { key: string; label: string; foods: FoodChoice[] }>();
    for (const food of catalog.foods ?? []) {
      const key = ingredientGroupKey(food);
      const group = byName.get(key) ?? { key, label: food.food_group ?? t("uncategorizedFoodGroup"), foods: [] };
      group.foods.push(food);
      byName.set(key, group);
    }
    return [...byName.values()].sort((a, b) => {
      if (a.key === "uncategorized") return 1;
      if (b.key === "uncategorized") return -1;
      return a.label.localeCompare(b.label, language);
    });
  }, [catalog.foods, language, t]);
  const terms = foodSearchTerms(search);
  const nutrient = nutrientOrder?.value ?? "";
  const browseGroups = !nutrient && !foodGroup && terms.length === 0;
  const matchesSearch = (food: FoodChoice) => {
    const label = foodSearchKey(foodName(food));
    return terms.every(term => label.includes(term));
  };
  const matches = browseGroups || nutrient ? [] : groups.filter(group => !foodGroup || group.key === foodGroup).map(group => ({
    ...group,
    foods: group.foods.filter(matchesSearch),
  })).filter(group => group.foods.length > 0);
  const ranked = nutrient ? (catalog.foods ?? []).filter(food =>
    (!foodGroup || ingredientGroupKey(food) === foodGroup) && matchesSearch(food)) : [];

  function chooseGroup(group: string) {
    setFoodGroup(group);
    results.current?.scrollTo(0, 0);
  }

  function moveResult(event: KeyboardEvent<HTMLDivElement>) {
    if (!(event.target instanceof HTMLButtonElement) || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    const buttons = Array.from(event.currentTarget.querySelectorAll("button"));
    const index = buttons.indexOf(event.target);
    event.preventDefault();
    const next = event.key === "ArrowDown" ? buttons[index + 1] : buttons[index - 1] ?? searchInput.current;
    next?.focus();
  }

  if (suspended) return null;
  return <Dialog title={title ?? t("chooseIngredient")} onClose={onClose} className="ingredient-picker"
    initialFocus={searchInput} actions={actions}>
    <div className="ingredient-picker-controls form-grid">
      <label>{t("foodSearch")}<input type="search" ref={searchInput} value={search} aria-controls={resultsId}
        onChange={event => { setSearch(event.target.value); results.current?.scrollTo(0, 0); }}
        onKeyDown={event => {
          if (event.key !== "ArrowDown") return;
          const first = results.current?.querySelector("button");
          if (first) { event.preventDefault(); first.focus(); }
        }} /></label>
      <label>{t("foodGroup")}<select value={foodGroup} aria-controls={resultsId} onChange={event => chooseGroup(event.target.value)}>
        <option value="">{t("allFoodGroups")}</option>
        {groups.map(group => <option key={group.key} value={group.key}>{group.label}</option>)}
      </select></label>
      {nutrientOrder && <NutrientOrder {...nutrientOrder} onChange={value => {
        nutrientOrder.onChange(value);
        results.current?.scrollTo(0, 0);
      }} />}
    </div>
    <div id={resultsId} ref={results} className="ingredient-picker-results" onKeyDown={moveResult}>
      {catalog.pending && <p className="muted" role="status">{t("loadingFoods")}</p>}
      {catalog.error != null && <div className="form-stack">
        <ErrorBox error={catalog.error} />
        <button type="button" className="button" onClick={catalog.refresh}>{t("refreshFoods")}</button>
      </div>}
      {catalog.foods?.length === 0 && <div className="form-stack">
        <p className="muted" role="status">{t("noFoods")}</p>
        <div className="actions">
          <Link to="/nutrition" target="_blank" rel="noopener" className="button">{t("nutrition")}</Link>
          <button type="button" className="button" onClick={catalog.refresh}>{t("refreshFoods")}</button>
        </div>
      </div>}
      {browseGroups && groups.length > 0 && <ul className="ingredient-group-list">
        {groups.map(group => <li key={group.key}>
          <button type="button" className="ingredient-option" onClick={() => {
            chooseGroup(group.key);
            searchInput.current?.focus();
          }}>{group.label}<ChevronRight size={16} aria-hidden="true" /></button>
        </li>)}
      </ul>}
      {nutrientOrder && nutrient && !catalog.pending && catalog.error == null && ranked.length > 0 && <>
        <p className="muted ingredient-ranked-heading">{nutrientLabel(nutrient, language)} · {t("foodBasisPerMass", { mass: nutrientOrder.fields.basis.mass_g })}</p>
        <ul>{ranked.map(food => {
          const value = food.nutrient_amount;
          const unit = nutrientUnit(nutrient);
          const format = nutrientFormatter(unit, value => value > 0 && value < .01 ? `<${number(.01)}` : number(value));
          const amount = value == null ? "—" : `${format(value)} ${unit}`;
          return <li key={food.id}>
            <button type="button" className="ingredient-option ingredient-ranked-option" aria-pressed={food.id === selectedId}
              aria-label={foodName(food)} aria-description={`${nutrientLabel(nutrient, language)}: ${amount}`} onClick={() => onPick(food)}>
              <span>{foodName(food)}{!foodGroup && <small className="muted">{food.food_group ?? t("uncategorizedFoodGroup")}</small>}</span>
              <strong>{amount}</strong>
            </button>
          </li>;
        })}</ul>
      </>}
      {!browseGroups && !catalog.pending && catalog.error == null && groups.length > 0 &&
        (nutrient ? ranked.length === 0 : matches.length === 0) && <p role="status" className="muted">{t("noMatchingFoods")}</p>}
      {matches.map(group => <section key={group.key} className="ingredient-result-group">
        <h3>{group.label}</h3>
        <ul>
          {group.foods.map(food => <li key={food.id}>
            <button type="button" className="ingredient-option" aria-pressed={food.id === selectedId}
              onClick={() => onPick(food)}>{foodName(food)}</button>
          </li>)}
        </ul>
      </section>)}
    </div>
  </Dialog>;
}
