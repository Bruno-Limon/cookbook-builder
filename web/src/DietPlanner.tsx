import { GripVertical, Info, Plus, ShoppingCart, SlidersHorizontal, Target, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError, json, query, useDebounced, useResource } from "./api";
import { RecipePicker } from "./Catalog";
import {
  foodPath, macroAmountText, nutrientKey, nutrientLabel, nutrientText, nutrientUnit,
  type FoodFields, type NutrientTotals,
} from "./foodCatalog";
import { useLanguage, type Localizer } from "./i18n";
import { unitAmount } from "./ingredientAmounts";
import { IngredientPortionDialog, PortionWeight, editPortionAmount, parsePortionAmount, portionAmount, portionAmountLabel } from "./PortionPicker";
import { NutritionChart, ReferenceCaption, UpperLimitCaption, dailyAmount, groups, hiddenPlannerNutrients, msPerDay, overviewMacros, plannerNutrients } from "./NutritionOverview";
import type { Activity, DietReport, Ingredient, Meal, Period, Plan, PlannedItem, Portion, Profile, RecipePortion, RecipeRow, Saved, SavedPlan, ShoppingList } from "./types";
import { Dialog, ErrorBox, moved, PageHeading } from "./ui";

type ReferenceDraft = { low: string; high: string };
type PlannerModal = "profile" | "macro-profile" | "macros" | "targets" | "add-kind" | "picker" | "ingredient" | "hotbar-recipes" | "hotbar-ingredient" | "clear-day" | "shopping";

// Tailwind palette swatches ordered to alternate hue families and lightness.
const planColors = [
  "light-dark(#0284c7, #38bdf8)", "light-dark(#be185d, #f472b6)",
  "light-dark(#eab308, #fde047)", "light-dark(#1d4ed8, #2563eb)",
  "light-dark(#475569, #cbd5e1)", "light-dark(#6b21a8, #a855f7)",
  "light-dark(#0891b2, #67e8f9)", "#71717a",
  "light-dark(#a21caf, #d946ef)", "light-dark(#155e75, #0e7490)",
  "light-dark(#9ca3af, #f8fafc)", "light-dark(#4338ca, #818cf8)",
] as const;

// Sunday through Saturday. Keep a weekday's color when the calendar slides.
const weekdayColors = [planColors[7], planColors[0], planColors[1], planColors[2], planColors[3], planColors[4], planColors[5]];

function entryColor(slot: number) {
  const color = planColors[slot % planColors.length];
  const cycle = Math.floor(slot / planColors.length);
  if (!cycle) return color;
  // Longer plans can contain more than twelve entries. Alternate lighter and darker shades.
  const blend = 20 + 55 * (1 - 1 / Math.ceil(cycle / 2));
  return `color-mix(in srgb, ${color} ${100 - blend}%, var(--${cycle % 2 ? "ink" : "field"}))`;
}

function firstFreeSlot(used: Set<number>) {
  let slot = 0;
  while (used.has(slot)) slot++;
  return slot;
}

function usePlanColors(entries: PlannedItem[] | undefined) {
  const [previous, setPrevious] = useState<Record<string, number>>({});
  const slots = useMemo(() => {
    if (!entries) return previous;
    const assigned: Record<string, number> = {};
    for (const { meal } of entries) {
      if (meal.id in previous) assigned[meal.id] = previous[meal.id];
    }
    const used = new Set(Object.values(assigned));
    for (const { meal } of entries) {
      if (meal.id in assigned) continue;
      const slot = firstFreeSlot(used);
      assigned[meal.id] = slot;
      used.add(slot);
    }
    const unchanged = Object.keys(previous).length === entries.length &&
      entries.every(({ meal }) => previous[meal.id] === assigned[meal.id]);
    return unchanged ? previous : assigned;
  }, [entries, previous]);
  useEffect(() => { if (slots !== previous) setPrevious(slots); }, [slots, previous]);
  const colors = Object.fromEntries(Object.entries(slots).map(([id, slot]) => [id, entryColor(slot)]));
  return { colors, nextColor: entryColor(firstFreeSlot(new Set(Object.values(slots)))) };
}

const activities = [
  ["inactive", "plannerInactive"], ["low_active", "plannerLowActive"],
  ["active", "plannerActive"], ["very_active", "plannerVeryActive"],
] as const;
const endpoints = "/diet-planner";
const macroFields = new Set<string>(overviewMacros.map(([field]) => field));

function localDate(day: Date) {
  const pad = (value: number) => String(value).padStart(2, "0");
  return [String(day.getFullYear()).padStart(4, "0"), pad(day.getMonth() + 1), pad(day.getDate())].join("-");
}

function displayDate(value: string, language: Localizer["language"]) {
  return new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" })
    .format(new Date(value + "T00:00:00Z"));
}

function dateTime(day: string) {
  return Date.parse(day + "T00:00:00Z");
}

function calendarDate(timestamp: number) {
  return new Date(timestamp).toISOString().slice(0, 10);
}

const firstDate = dateTime("0001-01-01");
const lastDate = dateTime("9999-12-31");
const lastWeekStart = lastDate - 6 * msPerDay;

function clampWeekStart(timestamp: number) {
  return Math.max(firstDate, Math.min(lastWeekStart, timestamp));
}

function centeredWeekStart(day: string) {
  return clampWeekStart(dateTime(day) - 3 * msPerDay);
}

function referenceDrafts(profile: Profile | null): Record<string, ReferenceDraft> {
  return Object.fromEntries(Object.entries(profile?.custom_references ?? {}).map(([key, { low, high }]) =>
    [key, { low: low === 0 && high !== null ? "" : String(low), high: high === null ? "" : String(high) }]));
}

function referenceValues(references: Record<string, ReferenceDraft>): Profile["custom_references"] {
  return Object.fromEntries(Object.entries(references)
    .filter(([, { low, high }]) => low !== "" || high !== "")
    .map(([key, { low, high }]) => [key, { low: Number(low), high: high === "" ? null : Number(high) }]));
}

function ReferenceFields({ field, name, reference, onChange, onRemove, disabled = false, canRemove = true, compact = false }: {
  field: string; name: string; reference: ReferenceDraft; onChange: (reference: ReferenceDraft) => void; onRemove: () => void;
  disabled?: boolean; canRemove?: boolean; compact?: boolean;
}) {
  const { t } = useLanguage();
  const title = `${name} (${nutrientUnit(field)})`;
  return <fieldset className="diet-reference-fields" disabled={disabled} aria-label={compact ? title : undefined}>
    {compact ? <strong className="diet-macro-name">{title}</strong> : <legend>{title}</legend>}
    <label><span className={compact ? "sr-only" : undefined}>{t("plannerDailyMinimum")}</span><input type="number" min="0" step="any" value={reference.low}
      onChange={event => onChange({ ...reference, low: event.target.value })} /></label>
    <label><span className={compact ? "sr-only" : undefined}>{t("plannerDailyMaximum")}</span><input type="number" min={reference.low || "0"} step="any" value={reference.high}
      onChange={event => onChange({ ...reference, high: event.target.value })} /></label>
    <button type="button" className="icon-button remove" disabled={!canRemove} aria-label={t("plannerRemoveReference", { name })}
      onClick={onRemove}><Trash2 size={17} aria-hidden="true" /></button>
  </fieldset>;
}

function CustomReferences({ fields, references, onChange }: {
  fields: FoodFields; references: Record<string, ReferenceDraft>; onChange: (references: Record<string, ReferenceDraft>) => void;
}) {
  const { t, language } = useLanguage();
  const editableReferences = Object.entries(references)
    .filter(([field]) => !macroFields.has(field) && !hiddenPlannerNutrients.has(field));
  return <details className="diet-custom-references" onInvalid={event => { event.currentTarget.open = true; }}>
    <summary>{t("plannerCustomReferences")}</summary>
    <div className="form-stack">
      <p className="muted">{t("plannerCustomHelp")}</p>
      <label>{t("plannerAddReference")}<select value="" onChange={event => {
        onChange({ ...references, [event.target.value]: { low: "", high: "" } });
      }}>
        <option value="" disabled>{t("plannerChooseNutrient")}</option>
        {groups.map(([group, title]) => <optgroup key={group} label={t(title)}>
          {plannerNutrients(fields, group).filter(key => !macroFields.has(nutrientKey(group, key))).map(key => {
            const field = nutrientKey(group, key);
            return <option key={field} value={field} disabled={field in references}>{nutrientLabel(key, language)}</option>;
          })}
        </optgroup>)}
      </select></label>
      {editableReferences.map(([field, reference]) => {
        return <ReferenceFields key={field} field={field} name={nutrientLabel(field, language)} reference={reference}
          onChange={next => onChange({ ...references, [field]: next })} onRemove={() => {
            const next = { ...references };
            delete next[field];
            onChange(next);
          }} />;
      })}
    </div>
  </details>;
}

function ProfileDialog({ profile, fields, onClose, onSave, saving, error, settingMacros = false }: {
  profile: Profile | null; fields?: FoodFields; onClose: () => void;
  onSave: (profile: Profile) => void; saving: boolean; error: unknown; settingMacros?: boolean;
}) {
  const { t } = useLanguage();
  const formId = useId();
  const [references, setReferences] = useState(() => referenceDrafts(profile));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    onSave({
      age: Number(form.get("age")), sex: form.get("sex") as Profile["sex"], height_cm: Number(form.get("height")),
      weight_kg: Number(form.get("weight")), activity: form.get("activity") as Activity,
      smokes: form.has("smokes"), vegetarian: form.has("vegetarian"),
      custom_references: referenceValues(references),
    });
  }
  return <Dialog title={t("plannerProfile")} onClose={onClose} className="diet-dialog" actions={
    <button className="button primary" form={formId} disabled={saving}>{t(saving ? "plannerSaving" : "plannerSaveProfile")}</button>
  }>
    {settingMacros && <p className="notice">{t("plannerSetMacrosProfile")}</p>}
    <p className="muted">{t("plannerAdults")}</p>
    <ErrorBox error={error} />
    <form id={formId} onSubmit={submit} className="diet-profile-form">
      <label>{t("plannerAge")}<input name="age" type="number" min="19" max="130" step="1" defaultValue={profile?.age} required /></label>
      <label>{t("plannerSex")}<select name="sex" defaultValue={profile?.sex ?? ""} required>
        <option value="" disabled>{t("plannerChoose")}</option>
        <option value="female">{t("plannerFemale")}</option>
        <option value="male">{t("plannerMale")}</option>
      </select></label>
      <label>{t("plannerHeight")}<input name="height" type="number" min=".01" step="any" defaultValue={profile?.height_cm} required /></label>
      <label>{t("plannerWeight")}<input name="weight" type="number" min=".01" step="any" defaultValue={profile?.weight_kg} required /></label>
      <label className="diet-profile-activity">{t("plannerActivity")}<select name="activity" defaultValue={profile?.activity ?? ""} required>
        <option value="" disabled>{t("plannerChoose")}</option>
        {activities.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
      </select></label>
      <label className="check"><input name="smokes" type="checkbox" defaultChecked={profile?.smokes} />{t("plannerSmokes")}</label>
      <label className="check"><input name="vegetarian" type="checkbox" defaultChecked={profile?.vegetarian} />{t("plannerVegetarian")}</label>
      {fields && <CustomReferences fields={fields} references={references} onChange={setReferences} />}
      <p className="muted diet-profile-activity">{t("plannerLocalProfile")}</p>
    </form>
  </Dialog>;
}

function MacroDialog({ profile, saving, error, onClose, onSave }: {
  profile: Profile; saving: boolean; error: unknown; onClose: () => void; onSave: (profile: Profile) => void;
}) {
  const { t } = useLanguage();
  const formId = useId();
  const [references, setReferences] = useState(() => referenceDrafts(profile));
  return <Dialog title={t("plannerSetMacros")} className="diet-dialog" onClose={onClose} actions={<>
    <button type="button" className="button" disabled={saving} onClick={onClose}>{t("cancel")}</button>
    <button className="button primary" form={formId} disabled={saving}>{t(saving ? "plannerSaving" : "plannerSaveMacros")}</button>
  </>}>
    <form className="form-stack" id={formId} onSubmit={event => {
      event.preventDefault();
      onSave({ ...profile, custom_references: referenceValues(references) });
    }}>
      <p className="muted">{t("plannerCustomHelp")} {t("plannerMacroEnergyHelp")}</p>
      <div className="diet-macro-fields">
        <div className="diet-macro-columns" aria-hidden="true">
          <span /><span>{t("plannerDailyMinimum")}</span><span>{t("plannerDailyMaximum")}</span><span />
        </div>
        {overviewMacros.map(([field, , label]) => {
          const reference = references[field] ?? { low: "", high: "" };
          return <ReferenceFields key={field} field={field} name={t(label ?? "calories")} reference={reference} compact
            disabled={saving} canRemove={reference.low !== "" || reference.high !== ""}
            onChange={next => setReferences(current => ({ ...current, [field]: next }))} onRemove={() => setReferences(current => {
              const next = { ...current };
              delete next[field];
              return next;
            })} />;
        })}
      </div>
      <ErrorBox error={error} />
    </form>
  </Dialog>;
}

function TargetInfo({ report, fields, onClose }: { report?: DietReport; fields?: FoodFields; onClose: () => void }) {
  const locale = useLanguage();
  const { t, language } = locale;
  const sourceKeys = ["usda", "energy", "tables", "folate", "niacin"] as const;
  const sourceLabels = {
    usda: "plannerUsda", energy: "plannerEnergySource", tables: "plannerTables",
    folate: "plannerFolateSource", niacin: "plannerNiacinSource",
  } as const;
  const sources = useResource<Record<typeof sourceKeys[number], string>>(endpoints + "/sources");
  const links = sources.data;
  return <Dialog title={t("plannerTargets")} onClose={onClose} className="diet-dialog diet-info">
    <p>{t("plannerInfoIntro")}</p>
    <dl className="diet-reference-legend">
      <dt>RDA / AI</dt><dd>{t("plannerInfoIntake")}</dd>
      <dt>{t("plannerFromMacros")}</dt><dd>{t("plannerInfoEnergy")}</dd>
      <dt>AMDR</dt><dd>{t("plannerInfoRange")}</dd>
      <dt>CDRR</dt><dd>{t("plannerInfoSodium")}</dd>
      <dt>PRI</dt><dd>{t("plannerInfoPri")}</dd>
      <dt>{t("plannerLimit")}</dt><dd>{t("plannerInfoLimit")}</dd>
      <dt>UL</dt><dd>{t("plannerInfoUpperLimit")}</dd>
      <dt>{t("plannerBenchmark")}</dt><dd>{t("plannerInfoBenchmark")}</dd>
      <dt>{t("plannerAvoid")}</dt><dd>{t("plannerInfoAvoid")}</dd>
      <dt>{t("plannerApproximate")}</dt><dd>{t("plannerInfoApproximate")}</dd>
      <dt>{t("plannerCustom")}</dt><dd>{t("plannerInfoCustom")}</dd>
    </dl>
    <p>{t("plannerInfoCoverage")}</p>
    <p>{t("plannerInfoSupplemental")}</p>
    <ErrorBox error={sources.error} />
    {links && <ul className="diet-source-list">{sourceKeys.map(key =>
      <li key={key}><a href={links[key]} target="_blank" rel="noreferrer">{t(sourceLabels[key])}</a></li>)}</ul>}
    {fields && report && Object.keys(report.daily_references).length > 0 && <details>
      <summary>{t("plannerDailyTargets")}</summary>
      <dl className="diet-daily-targets">{groups.flatMap(([group]) => plannerNutrients(fields, group).map(key => {
        const fullKey = nutrientKey(group, key);
        const reference = report.daily_references[fullKey];
        const upperLimit = report.daily_upper_limits[fullKey];
        const unit = nutrientUnit(key);
        return (reference || upperLimit) && <div key={fullKey}><dt>{nutrientLabel(key, language)}</dt>
          <dd>
            {reference && <>{dailyAmount(reference, unit, locale)} <span className="muted"><ReferenceCaption reference={reference} /></span></>}
            {upperLimit && <UpperLimitCaption limit={upperLimit} unit={unit} />}
          </dd></div>;
      }))}</dl>
    </details>}
  </Dialog>;
}

function portionKey(portion: Portion) {
  return "food_id" in portion ? `food:${portion.food_id}` : `recipe:${portion.recipe_id}`;
}

function recipePortions(rows: RecipeRow[]): RecipePortion[] {
  return rows.map(({ id }) => ({ recipe_id: id, servings: 1 }));
}

const hotbarDragType = "text/x-cookbook-hotbar";

function Hotbar({ plan, busy, onPinRecipes, onPinIngredient, onAdd, onRemove, onReorder }: {
  plan?: SavedPlan; busy: boolean; onPinRecipes: () => void; onPinIngredient: () => void;
  onAdd: (portion: Portion) => void; onRemove: (portion: Portion) => void; onReorder: (portions: Portion[]) => void;
}) {
  const { t, language, quantity, smallNumber } = useLanguage();
  const [drag, setDrag] = useState<{ source: string; target?: string }>();
  const portions = plan?.record.hotbar ?? [];
  const canReorder = portions.length > 1;
  const sourceIndex = drag ? portions.findIndex(portion => portionKey(portion) === drag.source) : -1;

  function reorder(from: number, to: number) {
    if (busy) return;
    const next = moved(portions, from, to);
    if (next !== portions) onReorder(next);
  }

  return <section className="diet-hotbar" aria-labelledby="diet-hotbar-heading">
    <header>
      <h2 id="diet-hotbar-heading">{t("plannerHotbar")}</h2>
      <div className="diet-plan-actions">
        <button type="button" className="button small" disabled={!plan || busy} onClick={onPinRecipes}>
          <Plus size={15} aria-hidden="true" />{t("plannerPinRecipes")}</button>
        <button type="button" className="button small" disabled={!plan || busy} onClick={onPinIngredient}>
          <Plus size={15} aria-hidden="true" />{t("plannerPinIngredient")}</button>
      </div>
    </header>
    {plan && (portions.length === 0 ? <p className="muted">{t("plannerHotbarEmpty")}</p> : <ul>
      {portions.map((portion, index) => {
        const key = portionKey(portion);
        const savedName = plan.names[key];
        const ingredient = "food_id" in portion;
        const name = savedName ?? t(ingredient ? "foodEntryUnavailable" : "plannerDeletedRecipe");
        let amount: string;
        if (!ingredient) {
          amount = t(portion.servings === 1 ? "plannerHotbarServing" : "plannerHotbarServings", { count: quantity(portion.servings) });
        } else if (portion.measurement) {
          const { quantity: count, unit } = portion.measurement;
          amount = `${unitAmount({ min: count, max: count }, unit, language, quantity)} (≈ ${smallNumber(portion.grams)} g)`;
        } else amount = `${quantity(portion.grams)} g`;
        const add = t("plannerHotbarAdd", { name });
        const remove = t("plannerHotbarRemove", { name });
        const dropEdge = drag?.target === key && sourceIndex >= 0 && sourceIndex !== index
          ? sourceIndex < index ? "after" : "before" : undefined;
        return <li key={key} className="diet-hotbar-item" draggable={canReorder && !busy}
          data-dragging={drag?.source === key || undefined} data-drop-edge={dropEdge}
          onDragStart={event => {
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData(hotbarDragType, key);
            setDrag({ source: key });
          }}
          onDragEnd={() => setDrag(undefined)}
          onDragOver={event => {
            if (!drag || busy) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = "move";
            if (drag.target !== key) setDrag({ ...drag, target: key });
          }}
          onDragLeave={event => {
            if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
            setDrag(current => current?.target === key ? { source: current.source } : current);
          }}
          onDrop={event => {
            if (!drag) return;
            event.preventDefault();
            if (event.dataTransfer.getData(hotbarDragType) === drag.source) reorder(sourceIndex, index);
            setDrag(undefined);
          }}>
          {canReorder && <span className="diet-hotbar-grip" role="group" tabIndex={0}
            aria-label={t("plannerHotbarReorder", { name })} aria-description={t("plannerHotbarReorderKeys")}
            aria-keyshortcuts="ArrowLeft ArrowRight" title={t("plannerHotbarReorder", { name })}
            onKeyDown={event => {
              if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
              event.preventDefault();
              reorder(index, index + (event.key === "ArrowLeft" ? -1 : 1));
            }}><GripVertical size={15} aria-hidden="true" /></span>}
          <button type="button" className="button small" disabled={busy || !savedName}
            aria-label={add} aria-description={amount} title={add} onClick={() => onAdd(portion)}>
            <Plus size={15} aria-hidden="true" /><span>{name}</span><small>{amount}</small>
          </button>
          <button type="button" className="icon-button" disabled={busy} aria-label={remove} title={remove}
            onClick={() => onRemove(portion)}><X size={15} aria-hidden="true" /></button>
        </li>;
      })}
    </ul>)}
  </section>;
}

const rowMacros = ["protein_g", "total_carbohydrate_g", "total_fat_g"] as const;

function MealRow({ entry, color, nutrition, quantity, selected, busy, onSelect, onEditAmount, onApplyAmounts, onRemove }: {
  entry: PlannedItem; color: string; nutrition: NutrientTotals | undefined; quantity: string; selected: boolean; busy: boolean;
  onSelect: () => void; onEditAmount: (quantity: string) => void; onApplyAmounts: () => void; onRemove: () => void;
}) {
  const locale = useLanguage();
  const { t, number } = locale;
  const { meal } = entry;
  const ingredient = "food_id" in meal;
  const edited = editPortionAmount(meal, quantity);
  const name = entry.name ?? t(ingredient ? "foodEntryUnavailable" : "plannerDeletedRecipe");
  const energy = nutrition?.energy_kcal?.amount;
  const summary = [
    t("caloriesValue", { value: energy ? nutrientText(energy, "kcal", number) : "—" }),
    ...rowMacros.map(field => macroAmountText(field, nutrition?.[field]?.amount, locale)),
  ].join(" · ");
  return <li className="diet-plan-row" data-meal-id={meal.id} data-selected={selected || undefined}
    style={{ "--entry-color": color } as CSSProperties}><div className="diet-meal">
    <input type="checkbox" checked={selected} onChange={onSelect} aria-label={t("selectNamed", { name })} />
    <div className="diet-meal-name">
      {entry.name ? <Link to={ingredient ? foodPath(meal.food_id) : "/recipes/" + meal.recipe_id}>{name}</Link> : <strong>{name}</strong>}
      {ingredient && entry.name && <small className="muted">{entry.food_group ?? t("uncategorizedFoodGroup")}</small>}
      {entry.incomplete && <small className="muted">{t("plannerIncompleteRecipe")}</small>}
    </div>
    <span className="muted diet-meal-nutrition">{summary}</span>
    <div className="diet-meal-amount">
      <label>{portionAmountLabel(meal, locale)}<input type="number" value={quantity}
        aria-invalid={!edited || undefined}
        onChange={event => onEditAmount(event.target.value)} min="0" step="any" required onKeyDown={event => {
          if (event.key === "Enter") {
            event.preventDefault();
            onApplyAmounts();
          }
        }} /></label>
      {ingredient && meal.measurement && <PortionWeight portion={edited} />}
    </div>
    <button className="icon-button" type="button" disabled={busy} onClick={onRemove}
      aria-label={t("plannerRemoveItem", { name })}><X size={17} aria-hidden="true" /></button>
  </div></li>;
}

export default function DietPlanner() {
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const [period, setPeriod] = useState<Period>("daily");
  const [day, setDay] = useState(() => localDate(new Date()));
  const [weekStart, setWeekStart] = useState(() => centeredWeekStart(day));
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [revision, setRevision] = useState(0);
  const [reload, setReload] = useState(0);
  const [saved, setSaved] = useState<SavedPlan>();
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const [error, setError] = useState<unknown>();
  const [portionDrafts, setPortionDrafts] = useState<Record<string, string>>({});
  const settledPortions = useDebounced(portionDrafts, 300);
  const attemptedPortions = useRef<typeof portionDrafts>(undefined);
  const [modal, setModal] = useState<PlannerModal>();
  const rows = useRef<HTMLUListElement>(null);
  const focusEntry = useRef<string | undefined>(undefined);
  const current = useResource<SavedPlan>(endpoints, reload);
  const fields = useResource<FoodFields>("/nutrition/fields");
  const weekDays = Array.from({ length: 7 }, (_, index) => calendarDate(weekStart + index * msPerDay));
  const dayColors = Object.fromEntries(weekDays.map(date => [date, weekdayColors[new Date(dateTime(date)).getUTCDay()]]));
  const reportStart = period === "weekly" ? weekDays[0] : day;
  const reportEnd = period === "weekly" ? weekDays[6] : day;
  const report = useResource<DietReport>(endpoints + "/report" + query({
    date: reportStart, period, week_start: period === "weekly" ? reportStart : undefined,
  }), revision);
  const plan = saved ?? current.data;
  const planEntries = plan?.record.entries;
  const plannedDates = new Set(planEntries?.map(meal => meal.date));
  const plannedDays = weekDays.filter(date => plannedDates.has(date)).length;
  const canClearDay = plannedDates.has(day);
  const savedMeals = useMemo(() => new Map(planEntries?.map(meal => [meal.id, meal])), [planEntries]);
  const lastReport = report.lastData;
  const rowReport = lastReport && lastReport.start <= day && day <= lastReport.end ? lastReport : undefined;
  const currentReport = report.lastDataForContext;
  const chartReport = currentReport?.start === reportStart && currentReport.end === reportEnd &&
    (period === "daily" || currentReport.daily_totals) ? currentReport : undefined;
  const ingredientModal = modal === "ingredient" || modal === "hotbar-ingredient";
  const recipeModal = modal === "picker" || modal === "hotbar-recipes";
  const dayEntries = useMemo(() => rowReport?.entries.filter(({ meal }) => meal.date === day), [rowReport?.entries, day]);
  const { colors, nextColor } = usePlanColors(dayEntries);
  const entries = dayEntries?.flatMap(entry => {
    const meal = savedMeals.get(entry.meal.id);
    return meal?.date === day ? [{ ...entry, meal }] : [];
  }) ?? [];
  const allSelected = entries.length > 0 && entries.every(({ meal }) => selected.has(meal.id));
  const ingredients: Ingredient[] = entries.flatMap(({ meal, name, food_name }) => {
    if (!selected.has(meal.id) || !("food_id" in meal)) return [];
    return [{
      name: food_name ?? name, food_id: meal.food_id, quantity: meal.grams,
      original_text: name ? `${meal.grams} g ${name}` : "", group: null, optional: null,
    }];
  });
  const canBuild = !!report.data && ingredients.length > 0 &&
    Object.entries(portionDrafts).every(([id, value]) => {
      const meal = savedMeals.get(id);
      if (!meal) return true;
      const edited = editPortionAmount(meal, value);
      if (!edited) return !selected.has(id) || !("food_id" in meal);
      return edited === meal;
    });
  const shoppingWeekEntries = planEntries?.filter(meal => meal.date >= weekDays[0] && meal.date <= weekDays[6]) ?? [];
  const shoppingDayEntries = shoppingWeekEntries.filter(meal => meal.date === day);
  const pendingPortions = Object.entries(portionDrafts).some(([id, value]) => {
    const meal = savedMeals.get(id);
    const edited = meal && editPortionAmount(meal, value);
    return !!edited && edited !== meal;
  });
  function shoppingAmountsReady(scope: Meal[]) {
    return !pendingPortions && scope.every(meal =>
      portionDrafts[meal.id] === undefined || editPortionAmount(meal, portionDrafts[meal.id]) === meal);
  }
  const canShopDay = !!plan && !busy && !!shoppingDayEntries.length && shoppingAmountsReady(shoppingDayEntries);
  const canShopWeek = !!plan && !busy && !!shoppingWeekEntries.length && shoppingAmountsReady(shoppingWeekEntries);
  const today = localDate(new Date());
  const weekDayLabel = new Intl.DateTimeFormat(language, { weekday: "short", timeZone: "UTC" });
  const weekDateLabel = new Intl.DateTimeFormat(language, { month: "short", day: "numeric", timeZone: "UTC" });
  const fullDateLabel = new Intl.DateTimeFormat(language, { dateStyle: "full", timeZone: "UTC" });

  useEffect(() => {
    const id = focusEntry.current;
    if (!id || !report.data) return;
    const row = rows.current?.querySelector<HTMLElement>(`[data-meal-id="${id}"]`);
    focusEntry.current = undefined;
    row?.scrollIntoView({ block: "nearest" });
    row?.querySelector<HTMLInputElement>('input[type="number"]')?.focus({ preventScroll: true });
  }, [report.data]);

  const save = useCallback(async (next: Plan, closeModal = true) => {
    if (!plan || saving.current) return false;
    saving.current = true;
    setBusy(true);
    setError(undefined);
    try {
      const updated = await api<SavedPlan>(endpoints, json({ record: next, token: plan.token }, "PUT"));
      setSaved(updated);
      const amounts = new Map(updated.record.entries.map(meal => [meal.id, portionAmount(meal)]));
      setSelected(ids => {
        const remaining = new Set([...ids].filter(id => amounts.has(id)));
        return remaining.size === ids.size ? ids : remaining;
      });
      setPortionDrafts(drafts => {
        const edits = Object.entries(drafts);
        if (!edits.length) return drafts;
        // A draft may have changed after this request started.
        const remaining = edits.filter(([id, value]) => amounts.has(id) && amounts.get(id) !== parsePortionAmount(value));
        return remaining.length === edits.length ? drafts : Object.fromEntries(remaining);
      });
      if (next.entries !== plan.record.entries || next.profile !== plan.record.profile) setRevision(value => value + 1);
      if (closeModal) setModal(undefined);
      return true;
    } catch (reason) {
      setError(reason);
      return false;
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }, [plan, setModal]);

  const savePortions = useCallback(() => {
    if (!plan || saving.current || !Object.keys(portionDrafts).length) return;
    const entries = plan.record.entries.map(meal => {
      const draft = portionDrafts[meal.id];
      return draft === undefined ? meal : editPortionAmount(meal, draft) ?? meal;
    });
    if (entries.every((meal, index) => meal === plan.record.entries[index])) return;
    attemptedPortions.current = portionDrafts;
    void save({ ...plan.record, entries }, false);
  }, [plan, portionDrafts, save]);

  useEffect(() => {
    if (!busy && settledPortions === portionDrafts && attemptedPortions.current !== portionDrafts) savePortions();
  }, [busy, portionDrafts, settledPortions, savePortions]);

  function addPortions(portions: Portion[], closeModal = true) {
    if (!plan || !portions.length || saving.current) return;
    const entries = portions.map(portion => ({ ...portion, id: crypto.randomUUID(), date: day }));
    focusEntry.current = entries.at(-1)?.id;
    void save({ ...plan.record, entries: [...plan.record.entries, ...entries] }, closeModal);
  }

  function saveHotbar(hotbar: Portion[], closeModal = false) {
    if (plan) void save({ ...plan.record, hotbar }, closeModal);
  }

  function pinPortions(portions: Portion[]) {
    if (!plan || !portions.length) return;
    const hotbar = new Map(plan.record.hotbar.map(portion => [portionKey(portion), portion]));
    for (const portion of portions) hotbar.set(portionKey(portion), portion);
    saveHotbar([...hotbar.values()], true);
  }

  function removePin(portion: Portion) {
    if (!plan) return;
    const key = portionKey(portion);
    saveHotbar(plan.record.hotbar.filter(item => portionKey(item) !== key));
  }

  async function generateShoppingList(scope: Period) {
    if (!plan || saving.current || !(scope === "daily" ? canShopDay : canShopWeek)) return;
    saving.current = true;
    setBusy(true);
    setError(undefined);
    try {
      const name = scope === "daily" ? t("shoppingDayName", { date: displayDate(day, language) })
        : t("shoppingWeekName", { start: displayDate(weekDays[0], language), end: displayDate(weekDays[6], language) });
      const created = await api<Saved<ShoppingList>>("/shopping-lists/from-plan", json({
        name, date: day, period: scope, week_start: scope === "weekly" ? weekDays[0] : undefined, token: plan.token,
      }));
      setModal(undefined);
      void navigate("/shopping-lists/" + created.record.id);
    } catch (reason) {
      setError(reason);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  function chooseDay(next: string) {
    if (next === day) return;
    savePortions();
    setDay(next);
    setSelected(new Set());
    focusEntry.current = undefined;
  }

  function stepCalendar(direction: -1 | 1) {
    const start = clampWeekStart(weekStart + direction * msPerDay);
    setWeekStart(start);
    chooseDay(calendarDate(start + dateTime(day) - weekStart));
  }

  function chooseCalendarDate(date: string) {
    setWeekStart(centeredWeekStart(date));
    chooseDay(date);
  }

  function toggleSelection(id: string) {
    setSelected(ids => {
      const next = new Set(ids);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function reloadPlan() {
    setModal(undefined);
    setError(undefined);
    setSaved(undefined);
    setPortionDrafts({});
    setSelected(new Set());
    setReload(value => value + 1);
    setRevision(value => value + 1);
  }

  return <div className="diet-planner">
    <PageHeading title={t("dietPlanner")} actions={<>
      <button className="button" type="button" onClick={() => setModal("targets")}><Info size={17} />{t("plannerTargets")}</button>
      <button className="button" type="button" disabled={!plan || busy} onClick={() => {
        setError(undefined);
        setModal("profile");
      }}><SlidersHorizontal size={17} />{t("plannerProfile")}</button>
      <button className="button" type="button" disabled={!plan || busy} aria-haspopup="dialog" onClick={() => {
        setError(undefined);
        setModal(plan?.record.profile ? "macros" : "macro-profile");
      }}><Target size={17} aria-hidden="true" />{t("plannerSetMacros")}</button>
    </>} />
    <ErrorBox error={current.error ?? fields.error ?? report.error ?? (modal === "profile" || modal === "macro-profile" || modal === "macros" || modal === "clear-day" || modal === "shopping" || ingredientModal || recipeModal ? undefined : error)} />
    {error instanceof ApiError && error.status === 409 &&
      <button className="button" type="button" onClick={reloadPlan}>{t("plannerReload")}</button>}
    <Hotbar plan={plan} busy={busy} onPinRecipes={() => { setError(undefined); setModal("hotbar-recipes"); }}
      onPinIngredient={() => { setError(undefined); setModal("hotbar-ingredient"); }}
      onAdd={portion => addPortions([portion], false)} onRemove={removePin} onReorder={saveHotbar} />
    <section aria-labelledby="diet-plan-heading" className="diet-plan">
      <header>
        <div>
          <h2 id="diet-plan-heading">{t("plannerPlannedItems")}</h2>
          <div className="diet-period-label muted" aria-live="polite">
            <span>{displayDate(day, language)}</span>
            {plan && <span>{t("plannerDaysPlanned", { planned: plannedDays, days: weekDays.length })}</span>}
          </div>
          <button type="button" className="button small diet-generate-shopping" disabled={!plan || !shoppingWeekEntries.length}
            onClick={() => { setError(undefined); setModal("shopping"); savePortions(); }} aria-haspopup="dialog">
            <ShoppingCart size={16} aria-hidden="true" />{t("shoppingGenerate")}
          </button>
        </div>
        <div className="diet-period">
          <div className="diet-date-navigation">
            <button className="button small" type="button" aria-label={t("plannerPrevious")}
              disabled={weekStart === firstDate} onClick={() => stepCalendar(-1)}>‹</button>
            <div className="diet-week-days" role="group" aria-label={t("plannerWeekDays")}>
              {weekDays.map(date => {
                const value = new Date(dateTime(date));
                return <button key={date} type="button" className="diet-calendar-day" data-date={date}
                  data-week-color={period === "weekly" || undefined}
                  style={period === "weekly" ? { "--day-color": dayColors[date] } as CSSProperties : undefined}
                  aria-label={fullDateLabel.format(value)} aria-current={date === today ? "date" : undefined}
                  aria-pressed={date === day} onClick={() => chooseDay(date)}>
                  <span>{weekDayLabel.format(value)}</span><strong>{weekDateLabel.format(value)}</strong>
                </button>;
              })}
            </div>
            <button className="button small" type="button" aria-label={t("plannerNext")}
              disabled={weekStart === lastWeekStart} onClick={() => stepCalendar(1)}>›</button>
            <input type="date" aria-label={t("plannerSelectDate")} title={t("plannerSelectDate")}
              min="0001-01-01" max="9999-12-31" value={day}
              onChange={event => {
                if (event.target.validity.valid && event.target.value) chooseCalendarDate(event.target.value);
              }} />
          </div>
        </div>
        <div className="diet-plan-actions">
          <button type="button" className="button small" disabled={!entries.length}
            onClick={() => setSelected(new Set(allSelected ? [] : entries.map(({ meal }) => meal.id)))}>
            {t(allSelected ? "clearSelection" : "plannerSelectAll")}
          </button>
          <button type="button" className="button small" disabled={busy || !canBuild} onClick={() =>
            void navigate("/recipes/new", { state: { ingredients } })}>{t("plannerBuildRecipe")}</button>
          <button type="button" className="button small remove" disabled={busy || !canClearDay} onClick={() => {
            setError(undefined);
            setModal("clear-day");
          }}><Trash2 size={15} aria-hidden="true" />{t("plannerClearDay")}</button>
        </div>
      </header>
      {!!entries.length && <ul ref={rows}>{entries.map(entry => {
        const { meal } = entry;
        return <MealRow entry={entry} key={meal.id} busy={busy} color={colors[meal.id]}
          nutrition={rowReport?.contributions?.[meal.id]} selected={selected.has(meal.id)} onSelect={() => toggleSelection(meal.id)}
          quantity={portionDrafts[meal.id] ?? String(portionAmount(meal))}
          onEditAmount={value => setPortionDrafts(drafts => ({ ...drafts, [meal.id]: value }))}
          onApplyAmounts={savePortions}
          onRemove={() => plan && void save({ ...plan.record, entries: plan.record.entries.filter(item => item.id !== meal.id) }, false)} />;
      })}</ul>}
      <div className="diet-plan-add">
        <button type="button" className="diet-plan-new" style={{ "--entry-color": nextColor } as CSSProperties}
          disabled={!plan || busy || report.pending} onClick={() => {
            setError(undefined);
            setModal("add-kind");
            savePortions();
          }} aria-haspopup="dialog">
          <Plus size={29} aria-hidden="true" />{t("plannerAddChoice")}
        </button>
      </div>
      {report.data && (!report.data.contributions || !chartReport) && <p className="notice error" role="alert">{t("plannerServerUpdate")}</p>}
    </section>
    {(report.pending || current.pending || fields.pending) && <p role="status" className="muted">{t("plannerLoading")}</p>}
    <NutritionChart fields={fields.data} report={chartReport} revision={revision}
      period={period} onPeriod={setPeriod} colors={colors} dayColors={dayColors} onProfile={() => {
        setError(undefined);
        setModal("profile");
      }} />
    {modal === "add-kind" && <Dialog title={t("plannerAddChoice")} onClose={() => setModal(undefined)}>
      <div className="diet-plan-kind">
        <button type="button" className="button" onClick={() => setModal("picker")}>{t("recipe")}</button>
        <button type="button" className="button" onClick={() => setModal("ingredient")}>{t("ingredient")}</button>
      </div>
    </Dialog>}
    {modal === "shopping" && <Dialog title={t("shoppingGenerate")} onClose={() => { if (!busy) setModal(undefined); }}>
      <div className="form-stack">
        <p>{t("shoppingChoosePeriod")}</p>
        <div className="diet-plan-kind diet-shopping-options">
          <button type="button" className="button" disabled={!canShopDay} onClick={() => void generateShoppingList("daily")}
            aria-label={t("shoppingDay")}>
            <strong>{t("shoppingDay")}</strong><span>{displayDate(day, language)}</span>
            <small>{t("shoppingPlanCount", { count: shoppingDayEntries.length })}</small>
          </button>
          <button type="button" className="button" disabled={!canShopWeek} onClick={() => void generateShoppingList("weekly")}
            aria-label={t("shoppingWeek")}>
            <strong>{t("shoppingWeek")}</strong><span>{displayDate(weekDays[0], language)} – {displayDate(weekDays[6], language)}</span>
            <small>{t("shoppingPlanCount", { count: shoppingWeekEntries.length })}</small>
          </button>
        </div>
        {busy && <p className="muted" role="status">{t("plannerSaving")}</p>}
        {!busy && !shoppingAmountsReady(shoppingWeekEntries) && <p className="muted">{t("shoppingFinishAmounts")}</p>}
        <ErrorBox error={error} />
      </div>
    </Dialog>}
    {modal === "clear-day" && plan && <Dialog title={t("plannerClearDay")} onClose={() => { if (!busy) setModal(undefined); }}
      actions={<>
        <button type="button" className="button" disabled={busy} onClick={() => setModal(undefined)}>{t("cancel")}</button>
        <button type="button" className="button danger" disabled={busy || !canClearDay} onClick={() =>
          void save({ ...plan.record, entries: plan.record.entries.filter(meal => meal.date !== day) })}>{t("plannerClearDay")}</button>
      </>}>
      <p>{t("plannerClearDayPrompt", { date: displayDate(day, language) })}</p>
      <ErrorBox error={error} />
    </Dialog>}
    {recipeModal && <RecipePicker
      nutrientFields={modal === "picker" ? fields.data : undefined} busy={busy} saveError={error}
      title={modal === "hotbar-recipes" ? t("plannerPinRecipes") : undefined}
      onClose={() => setModal(undefined)} onAdd={rows => {
        const portions = recipePortions(rows);
        if (modal === "hotbar-recipes") pinPortions(portions);
        else addPortions(portions);
      }} />}
    {ingredientModal && <IngredientPortionDialog
      label={t(modal === "hotbar-ingredient" ? "plannerPinIngredient" : "plannerAddIngredient")}
      initialGrams={modal === "ingredient" ? "100" : ""}
      nutrientFields={modal === "ingredient" ? fields.data : undefined}
      busy={busy} error={error} onClose={() => setModal(undefined)} onAdd={portion => {
        if (modal === "hotbar-ingredient") pinPortions([portion]);
        else addPortions([portion]);
      }} />}
    {(modal === "profile" || modal === "macro-profile") && plan && <ProfileDialog profile={plan.record.profile} fields={fields.data}
      saving={busy} error={error} settingMacros={modal === "macro-profile"}
      onClose={() => { if (!busy) setModal(undefined); }} onSave={profile => {
        const continueToMacros = modal === "macro-profile";
        void save({ ...plan.record, profile }, !continueToMacros).then(success => {
          if (success && continueToMacros) setModal("macros");
        });
      }} />}
    {modal === "macros" && plan?.record.profile && <MacroDialog profile={plan.record.profile} saving={busy} error={error}
      onClose={() => { if (!busy) setModal(undefined); }} onSave={profile => void save({ ...plan.record, profile })} />}
    {modal === "targets" && <TargetInfo fields={fields.data} report={report.data} onClose={() => setModal(undefined)} />}
  </div>;
}
