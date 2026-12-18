import { ArrowDown, ArrowUp, Bean, Check, CircleAlert, Droplet, Flame, GripVertical, Info, Minus, Plus, SlidersHorizontal, Sprout, Trash2, Wheat, X } from "lucide-react";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent, type SyntheticEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, json, query, useDebounced, useResource } from "./api";
import { RecipePicker } from "./Catalog";
import { foodName, foodPath, groupTitles, nutrientKey, type FoodChoice, type FoodFields, type NutrientGroup, type RankedFoodChoice } from "./foodCatalog";
import { useLanguage, type Localizer, type Translate } from "./i18n";
import { IngredientPicker } from "./IngredientPicker";
import { NutrientBreakdown, type BreakdownSelection } from "./NutrientBreakdown";
import { nutrientFormatter, nutrientLabel, nutrientUnit } from "./nutritionLabels";
import { calorieAmountText, type CalorieAmount, type NutrientTotals, type RecipeNutrition } from "./recipeCalories";
import type { RecipeRow } from "./types";
import { Dialog, ErrorBox, moved, PageHeading, TabBar } from "./ui";
import "./diet-planner.css";

type Period = "daily" | "weekly" | "monthly";
type Activity = "inactive" | "low_active" | "active" | "very_active";
type CustomReference = { low: number; high: number | null };
type ReferenceDraft = { low: string; high: string };
type Profile = {
  age: number; height_cm: number; weight_kg: number; sex: "female" | "male"; activity: Activity;
  smokes: boolean; vegetarian: boolean;
  custom_references: Record<string, CustomReference>;
};
type RecipePortion = { recipe_id: string; servings: number };
type IngredientPortion = { food_id: string; grams: number };
type Portion = RecipePortion | IngredientPortion;
type Meal = { id: string; date: string } & Portion;
type Plan = { profile: Profile | null; entries: Meal[]; hotbar: Portion[] };
type SavedPlan = { record: Plan; token: string | null; names: Record<string, string | null> };
type Reference = CustomReference & {
  kind: "rda" | "ai" | "macros" | "amdr" | "ai_cdrr" | "pri" | "limit" | "benchmark" | "avoid" | "approximate" | "custom";
  source: { name: string; url: string } | null;
};
type UpperLimit = {
  amount: number;
  source: NonNullable<Reference["source"]>;
  scope: "total" | "preformed_vitamin_a" | "supplemental_alpha_tocopherol" | "synthetic_niacin" | "folic_acid" | "supplemental_magnesium";
};
type PlannedItem = { meal: Meal; name: string | null; incomplete: boolean };
type Report = {
  start: string; end: string; days: number; planned_days: number; entries: PlannedItem[];
  totals: NutrientTotals; daily_references: Record<string, Reference>;
  daily_upper_limits: Record<string, UpperLimit>;
};
type PreviewDraft = { name: string; amount: string } & ({ recipe_id: string } | { food_id: string });
type PreviewNutrition = { current: NutrientTotals; added: NutrientTotals; projected: NutrientTotals };
type PreviewRequest = { date: string; period: Period; portions: Portion[]; token: string | null };
type PlannerModal = "profile" | "targets" | "picker" | "ingredient" | "hotbar-recipes" | "hotbar-ingredient";

const periods = [["daily", "plannerDaily"], ["weekly", "plannerWeekly"], ["monthly", "plannerMonthly"]] as const;
const activities = [
  ["inactive", "plannerInactive"], ["low_active", "plannerLowActive"],
  ["active", "plannerActive"], ["very_active", "plannerVeryActive"],
] as const;
const groups = Object.entries(groupTitles) as [NutrientGroup, (typeof groupTitles)[NutrientGroup]][];
const hiddenPlannerNutrients = new Set([
  "starch_g", "soluble_fiber_g", "insoluble_fiber_g", "fatty_acids.arachidonic_acid_g",
  "vitamins.vitamin_d2_mcg", "vitamins.vitamin_d3_mcg",
]);
const referenceKinds = { rda: "RDA", ai: "AI", amdr: "AMDR", ai_cdrr: "AI / CDRR", pri: "PRI" };
const upperLimitScopes = {
  preformed_vitamin_a: "plannerLimitPreformedA",
  supplemental_alpha_tocopherol: "plannerLimitSupplementalE",
  synthetic_niacin: "plannerLimitSyntheticNiacin",
  folic_acid: "plannerLimitFolicAcid",
  supplemental_magnesium: "plannerLimitSupplementalMagnesium",
} as const;
const overviewMacros = [
  ["energy_kcal", Flame, null], ["protein_g", Bean, "foodProtein"],
  ["total_carbohydrate_g", Wheat, "foodCarbs"], ["total_fat_g", Droplet, "foodFat"],
  ["dietary_fiber_g", Sprout, "foodFiber"],
] as const;
const progressLabels = {
  below: "plannerBelow", met: "plannerMet", above: "plannerAbove", overlaps: "plannerOverlaps",
  aboveLimit: "plannerAboveUpperLimit", crossesLimit: "plannerCrossesUpperLimit", neutral: null,
} as const;
const progressIcons = {
  below: ArrowDown, met: Check, above: ArrowUp, overlaps: CircleAlert,
  aboveLimit: ArrowUp, crossesLimit: CircleAlert, neutral: Minus,
};
const endpoints = "/diet-planner";
const msPerDay = 86_400_000;

function plannerNutrients(fields: FoodFields, group: NutrientGroup) {
  return fields.groups[group].filter(key => !hiddenPlannerNutrients.has(nutrientKey(group, key)));
}

function chartNutrients(fields: FoodFields, group: NutrientGroup) {
  return plannerNutrients(fields, group).filter(key => key !== "water_g");
}

function referenceLabel(reference: Reference, t: Translate) {
  switch (reference.kind) {
    case "custom": return t("plannerCustom");
    case "macros": return t("plannerFromMacros");
    case "limit": return t("plannerLimit");
    case "benchmark": return t("plannerBenchmark");
    case "avoid": return t("plannerAvoid");
    case "approximate": return t("plannerApproximate");
    default: return referenceKinds[reference.kind];
  }
}

function ReferenceCaption({ reference }: { reference: Reference }) {
  const { t } = useLanguage();
  return <>{referenceLabel(reference, t)}{reference.source && <> · <a href={reference.source.url}
    target="_blank" rel="noreferrer">{reference.source.name}</a></>}</>;
}

function referenceNumber(reference: Reference | undefined, { number, language }: Localizer) {
  return reference?.kind === "custom" ? new Intl.NumberFormat(language, { maximumSignificantDigits: 12 }).format : number;
}

function localDate(day: Date) {
  const pad = (value: number) => String(value).padStart(2, "0");
  return [String(day.getFullYear()).padStart(4, "0"), pad(day.getMonth() + 1), pad(day.getDate())].join("-");
}

function displayDate(value: string, language: Localizer["language"]) {
  return new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" })
    .format(new Date(value + "T00:00:00Z"));
}

function periodLabel(report: Report, language: Localizer["language"]) {
  const start = displayDate(report.start, language);
  return report.start === report.end ? start : start + " – " + displayDate(report.end, language);
}

function dailyAmount(reference: Reference, unit: string, locale: Localizer, days = 1) {
  const format = nutrientFormatter(unit, referenceNumber(reference, locale));
  if (reference.high === null) return format(reference.low * days) + " " + unit;
  if (reference.kind === "avoid") return format(reference.high * days) + " " + unit;
  if (reference.low === 0) return "≤ " + format(reference.high * days) + " " + unit;
  const divider = reference.kind === "ai_cdrr" ? " / " : "–";
  return format(reference.low * days) + divider + format(reference.high * days) + " " + unit;
}

function UpperLimitCaption({ limit, unit, days = 1 }: { limit: UpperLimit; unit: string; days?: number }) {
  const { number, t } = useLanguage();
  const periodDays = limit.scope === "total" ? days : 1;
  const amount = `${nutrientFormatter(unit, number)(limit.amount * periodDays)} ${unit}`;
  return <small className="muted diet-upper-limit">
    {periodDays > 1 ? `${t("plannerUpperLimitPeriod")} ${amount}` : `UL ${t("plannerAmountPerDay", { amount })}`}
    {limit.scope !== "total" && <> · {t(upperLimitScopes[limit.scope])}</>}
    {" · "}<a href={limit.source.url} target="_blank" rel="noreferrer">{limit.source.name}</a>
  </small>;
}

function CustomReferences({ fields, references, onChange }: {
  fields: FoodFields; references: Record<string, ReferenceDraft>; onChange: (references: Record<string, ReferenceDraft>) => void;
}) {
  const { t, language } = useLanguage();
  const editableReferences = Object.entries(references)
    .filter(([field]) => field !== "energy_kcal" && !hiddenPlannerNutrients.has(field));
  return <details className="diet-custom-references" onInvalid={event => { event.currentTarget.open = true; }}>
    <summary>{t("plannerCustomReferences")}</summary>
    <div className="form-stack">
      <p className="muted">{t("plannerCustomHelp")}</p>
      <label>{t("plannerAddReference")}<select value="" onChange={event => {
        onChange({ ...references, [event.target.value]: { low: "", high: "" } });
      }}>
        <option value="" disabled>{t("plannerChooseNutrient")}</option>
        {groups.map(([group, title]) => <optgroup key={group} label={t(title)}>
          {plannerNutrients(fields, group).filter(key => key !== "energy_kcal").map(key => {
            const field = nutrientKey(group, key);
            return <option key={field} value={field} disabled={field in references}>{nutrientLabel(key, language)}</option>;
          })}
        </optgroup>)}
      </select></label>
      {editableReferences.map(([field, reference]) => {
        const key = field.slice(field.lastIndexOf(".") + 1);
        const name = nutrientLabel(key, language);
        return <fieldset key={field} className="diet-reference-fields">
          <legend>{name} ({nutrientUnit(key)})</legend>
          <label>{t("plannerDailyMinimum")}<input type="number" min="0" step="any" value={reference.low}
            onChange={event => onChange({ ...references, [field]: { ...reference, low: event.target.value } })} /></label>
          <label>{t("plannerDailyMaximum")}<input type="number" min={reference.low || "0"} step="any" value={reference.high}
            onChange={event => onChange({ ...references, [field]: { ...reference, high: event.target.value } })} /></label>
          <button type="button" className="icon-button remove" aria-label={t("plannerRemoveReference", { name })} onClick={() => {
            const next = { ...references };
            delete next[field];
            onChange(next);
          }}><Trash2 size={17} aria-hidden="true" /></button>
        </fieldset>;
      })}
    </div>
  </details>;
}

function ProfileDialog({ profile, fields, onClose, onSave, saving, error }: {
  profile: Profile | null; fields?: FoodFields; onClose: () => void;
  onSave: (profile: Profile) => void; saving: boolean; error: unknown;
}) {
  const { t } = useLanguage();
  const formId = useId();
  const [references, setReferences] = useState<Record<string, ReferenceDraft>>(() =>
    Object.fromEntries(Object.entries(profile?.custom_references ?? {}).map(([key, { low, high }]) =>
      [key, { low: low === 0 && high !== null ? "" : String(low), high: high === null ? "" : String(high) }])));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const custom_references = Object.fromEntries(Object.entries(references)
      .filter(([, { low, high }]) => low !== "" || high !== "")
      .map(([key, { low, high }]) => [key, { low: Number(low), high: high === "" ? null : Number(high) }]));
    onSave({
      age: Number(form.get("age")), sex: form.get("sex") as Profile["sex"], height_cm: Number(form.get("height")),
      weight_kg: Number(form.get("weight")), activity: form.get("activity") as Activity,
      smokes: form.has("smokes"), vegetarian: form.has("vegetarian"),
      custom_references,
    });
  }
  return <Dialog title={t("plannerProfile")} onClose={onClose} className="diet-dialog" actions={
    <button className="button primary" form={formId} disabled={saving}>{t(saving ? "plannerSaving" : "plannerSaveProfile")}</button>
  }>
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

function TargetInfo({ report, fields, onClose }: { report?: Report; fields?: FoodFields; onClose: () => void }) {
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

function IngredientPlanDialog({ label, busy, error, onAdd, onClose, nutrientFields, onPreview, suspended }: {
  label: string; busy: boolean; error: unknown; onAdd: (portion: IngredientPortion) => void; onClose: () => void;
  nutrientFields?: FoodFields; onPreview?: (food: FoodChoice, amount: string) => void; suspended?: boolean;
}) {
  const { t } = useLanguage();
  const [picked, setPicked] = useState<FoodChoice>();
  const [grams, setGrams] = useState("");
  const [revision, setRevision] = useState(0);
  const [nutrient, setNutrient] = useState("");
  const gramsInput = useRef<HTMLInputElement>(null);
  const catalog = useResource<{ items: RankedFoodChoice[] }>("/nutrition" + query({ nutrient }), revision);
  const amount = Number(grams);
  const validAmount = Number.isFinite(amount) && amount > 0;
  return <IngredientPicker title={label} selectedId={picked?.id} onClose={onClose} suspended={suspended}
    catalog={{ foods: (catalog.data ?? catalog.lastData)?.items, pending: catalog.pending, error: catalog.error, refresh: () => setRevision(value => value + 1) }}
    nutrientOrder={nutrientFields && { fields: nutrientFields, value: nutrient, onChange: setNutrient }}
    onPick={food => { setPicked(food); gramsInput.current?.focus(); }} actions={
      <form className="diet-ingredient-form" onSubmit={event => {
        event.preventDefault();
        if (picked && validAmount) onAdd({ food_id: picked.id, grams: amount });
      }}>
        <ErrorBox error={error} />
        <strong>{picked ? foodName(picked) : t("chooseIngredient")}</strong>
        <label>{t("plannerIngredientGrams")}<input type="number" ref={gramsInput} min="0" step="any" required
          value={grams} onChange={event => setGrams(event.target.value)} /></label>
        {onPreview && <button type="button" className="button" disabled={!picked || busy}
          onClick={() => picked && onPreview(picked, grams || "100")}>{t("seePreview")}</button>}
        <button type="submit" className="button primary" disabled={!picked || !validAmount || busy}>{label}</button>
      </form>
    } />;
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
  const { t, quantity } = useLanguage();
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
        const amount = ingredient ? `${quantity(portion.grams)} g` :
          t(portion.servings === 1 ? "plannerHotbarServing" : "plannerHotbarServings", { count: quantity(portion.servings) });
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

function plannedAmount(meal: Meal) {
  return "grams" in meal ? meal.grams : meal.servings;
}

function parsePortionAmount(value: string) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount > 0 ? amount : undefined;
}

function previewPortions(drafts: PreviewDraft[] | undefined): Portion[] | undefined {
  if (!drafts?.length) return undefined;
  const portions: Portion[] = [];
  for (const draft of drafts) {
    const amount = parsePortionAmount(draft.amount);
    if (amount === undefined) return undefined;
    portions.push("food_id" in draft ? { food_id: draft.food_id, grams: amount } : { recipe_id: draft.recipe_id, servings: amount });
  }
  return portions;
}

function useNutritionPreview(request: PreviewRequest | undefined) {
  const body = request ? JSON.stringify(request) : null;
  const context = request ? JSON.stringify([request.date, request.period, request.token, request.portions.map(portionKey)]) : null;
  const settled = useDebounced(body, 180);
  const [response, setResponse] = useState<{ body: string; context: string; data?: PreviewNutrition; error?: unknown }>();
  useEffect(() => {
    if (body === null) {
      setResponse(undefined);
      return;
    }
    if (context === null || settled !== body) return;
    const controller = new AbortController();
    api<PreviewNutrition>(endpoints + "/preview", {
      method: "POST", headers: { "Content-Type": "application/json" }, body, signal: controller.signal,
    }).then(data => {
      if (!controller.signal.aborted) setResponse({ body, context, data });
    }, error => {
      if (!controller.signal.aborted) setResponse({ body, context, error });
    });
    return () => controller.abort();
  }, [body, context, settled]);
  const current = response?.body === body ? response : undefined;
  const pending = body !== null && !current;
  const displayed = current?.data ?? (pending && response?.context === context ? response.data : undefined);
  return { data: current?.data, displayed, error: current?.error, pending };
}

function AdditionPreview({ drafts, day, pending, valid, ready, busy, error, onChange, onAdd, onBack, onClose, onReload }: {
  drafts: PreviewDraft[]; day: string; pending: boolean; valid: boolean; ready: boolean; busy: boolean;
  error: unknown; onChange: (index: number, amount: string) => void; onAdd: () => void;
  onBack: () => void; onClose: () => void; onReload: () => void;
}) {
  const { t, language } = useLanguage();
  const panel = useRef<HTMLElement>(null);
  const firstInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    panel.current?.scrollIntoView({ block: "start" });
    firstInput.current?.focus({ preventScroll: true });
  }, []);
  const conflict = error instanceof ApiError && error.status === 409;
  return <section ref={panel} className="diet-add-preview" aria-label={t("plannerPreviewHeading")}>
    <header className="diet-preview-heading">
      <h2>{t("plannerPreviewHeading")}</h2><span className="muted">{displayDate(day, language)}</span>
    </header>
    <div className="diet-preview-choices">
      {drafts.map((draft, index) => {
        const ingredient = "food_id" in draft;
        return <div key={ingredient ? draft.food_id : draft.recipe_id} className="diet-preview-choice">
          <strong>{draft.name}</strong>
          <label>{t(ingredient ? "plannerIngredientGrams" : "plannerServings")}
            <input ref={index === 0 ? firstInput : undefined} type="number" min="0" step="any" required
              value={draft.amount} disabled={busy} aria-invalid={parsePortionAmount(draft.amount) === undefined || undefined}
              onChange={event => onChange(index, event.target.value)} />
          </label>
        </div>;
      })}
    </div>
    <div className="diet-plan-actions diet-preview-actions">
      <button type="button" className="button small" disabled={busy} onClick={onBack}>{t("plannerBackToChoices")}</button>
      <button type="button" className="button primary small" disabled={busy || !ready || conflict} onClick={onAdd}>
        <Plus size={15} aria-hidden="true" />{t("plannerAddPreview")}</button>
      <button type="button" className="icon-button" aria-label={t("plannerClosePreview")} disabled={busy} onClick={onClose}>
        <X size={18} aria-hidden="true" /></button>
    </div>
    {!valid && <p className="muted" role="status">{t("plannerPreviewAmountRequired")}</p>}
    {pending && <p className="muted" role="status">{t("updatingPreview")}</p>}
    <ErrorBox error={error} />
    {conflict && <button className="button small" type="button" onClick={onReload}>{t("plannerReload")}</button>}
  </section>;
}

function MealRow({ entry, quantity, busy, onEditDate, onEditAmount, onApplyAmounts, onRemove }: {
  entry: PlannedItem; quantity: string; busy: boolean; onEditDate: (day: string) => void;
  onEditAmount: (quantity: string) => void; onApplyAmounts: () => void; onRemove: () => void;
}) {
  const { t } = useLanguage();
  const { meal } = entry;
  const ingredient = "food_id" in meal;
  const [day, setDay] = useState(meal.date);
  const dateChanged = day !== meal.date;
  const invalidAmount = quantity !== "" && parsePortionAmount(quantity) === undefined;
  const name = entry.name ?? t(ingredient ? "foodEntryUnavailable" : "plannerDeletedRecipe");
  return <li><form className="diet-meal" onSubmit={event => {
    event.preventDefault();
    if (dateChanged && day) onEditDate(day);
  }}>
    <div className="diet-meal-name">
      {entry.name ? <Link to={ingredient ? foodPath(meal.food_id) : "/recipes/" + meal.recipe_id}>{name}</Link> : <strong>{name}</strong>}
      {entry.incomplete && <span className="muted">{t("plannerIncompleteRecipe")}</span>}
    </div>
    <label>{t("plannerMealDate")}<input type="date" value={day} onChange={event => setDay(event.target.value)} required /></label>
    <label>{t(ingredient ? "plannerIngredientGrams" : "plannerServings")}<input type="number" value={quantity}
      aria-invalid={invalidAmount || undefined}
      onChange={event => onEditAmount(event.target.value)} min="0" step="any" required onKeyDown={event => {
        if (event.key === "Enter") {
          event.preventDefault();
          onApplyAmounts();
        }
      }} /></label>
    {dateChanged && <button className="button" disabled={busy || !day}>{t("save")}</button>}
    <button className="icon-button remove" type="button" disabled={busy} onClick={onRemove}
      aria-label={t("plannerRemoveItem", { name })}><Trash2 size={17} aria-hidden="true" /></button>
  </form></li>;
}

function totalUpperLimit(limit: UpperLimit | undefined, days: number) {
  return limit?.scope === "total" ? limit.amount * days : undefined;
}

function progressState(amount: CalorieAmount | null, reference: Reference | undefined, basisDays: number,
  upperLimit?: UpperLimit): keyof typeof progressLabels {
  if (!amount) return "neutral";
  const { min, max } = amount;
  // Scaling and summing nutrient amounts can leave a small rounding difference at a bound.
  const isBelow = (value: number, bound: number) => bound - value > 4 * Number.EPSILON * Math.max(value, bound);
  const limit = totalUpperLimit(upperLimit, basisDays);
  if (limit !== undefined && isBelow(limit, max)) return isBelow(limit, min) ? "aboveLimit" : "crossesLimit";
  if (!reference || ["benchmark", "avoid"].includes(reference.kind)) return "neutral";
  const low = reference.low * basisDays;
  const high = reference.high === null ? null : reference.high * basisDays;
  if (high !== null && isBelow(high, min)) return "above";
  if (isBelow(max, low)) return "below";
  return !isBelow(min, low) && (high === null || !isBelow(high, max)) ? "met" : "overlaps";
}

type DisplayedAmount = { amount: CalorieAmount | null; incomplete: boolean };
type NutritionAddition = { added: DisplayedAmount; projected: DisplayedAmount };

function scaledTotal(total: NutrientTotals[string], divisor: number): DisplayedAmount {
  return {
    amount: total.amount && { min: total.amount.min / divisor, max: total.amount.max / divisor },
    incomplete: total.missing_entries > 0,
  };
}

function nutrientAddition(preview: PreviewNutrition | undefined, key: string, divisor: number): NutritionAddition | undefined {
  if (!preview) return undefined;
  return { added: scaledTotal(preview.added[key], divisor), projected: scaledTotal(preview.projected[key], divisor) };
}

function ReferenceBar({ amount, reference, upperLimit, basisDays, state, incomplete, unit, addition }: {
  amount: CalorieAmount | null; reference?: Reference; upperLimit?: UpperLimit; basisDays: number; unit: string;
  state: ReturnType<typeof progressState>; incomplete: boolean; addition?: NutritionAddition;
}) {
  const locale = useLanguage();
  const { t, number } = locale;
  const tooltip = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<{ key: string; anchor: HTMLButtonElement }>();
  const format = nutrientFormatter(unit, referenceNumber(reference, locale));
  const formatIntake = nutrientFormatter(unit, number);
  const low = (reference?.low ?? 0) * basisDays;
  const high = (reference?.high ?? reference?.low ?? 0) * basisDays;
  const limit = totalUpperLimit(upperLimit, basisDays);
  const currentMax = amount?.max ?? 0;
  const projected = addition?.projected.amount;
  const projectedMax = Math.max(currentMax, projected?.max ?? 0);
  const previewMin = Math.min(projectedMax, currentMax + (addition?.added.amount?.min ?? 0));
  // The intake and the preview use the same reference scale, including amounts beyond the target.
  const lastMark = Math.max(high, limit ?? 0);
  const end = Math.max(lastMark > 0 ? lastMark * 1.25 : 1, projectedMax);
  const percent = (value: number) => Math.min(100, (value / end) * 100);
  const marks: { value: number; label: string; isUpperLimit?: boolean }[] = [];
  if (reference) {
    if (reference.high === null || reference.low > 0) marks.push({ value: low,
      label: reference.high === null ? t("plannerReference") : reference.kind === "ai_cdrr" ? "AI" : t("plannerReferenceMinimum"),
    });
    if (reference.high !== null) marks.push({ value: high,
      label: reference.kind === "ai_cdrr" ? "CDRR" : t(reference.kind === "avoid" ? "plannerReference" : "plannerReferenceMaximum"),
    });
  }
  if (limit !== undefined) marks.push({ value: limit, isUpperLimit: true,
    label: t(basisDays > 1 ? "plannerUpperLimitPeriod" : "plannerUpperLimit"),
  });
  const fillWidth = percent(currentMax) + "%";
  const previewStart = percent(currentMax) + "%";
  const previewWidth = percent(projectedMax - currentMax) + "%";
  const intake = amount && currentMax > 0 ? [{
    key: "intake", label: t(incomplete ? "plannerKnownIntake" : "plannerIntake"),
    text: `${calorieAmountText(amount, formatIntake)} ${unit}`, style: { width: fillWidth },
  }] : [];
  const projection = projected && projectedMax > currentMax ? [{
    key: "preview", label: t("plannerProjectedTotal"),
    text: `${calorieAmountText(projected, formatIntake)} ${unit}`, style: { insetInlineStart: previewStart, width: previewWidth },
  }] : [];
  const ticks = marks.map(({ value, label, isUpperLimit }) => ({
    key: label, label, isUpperLimit, text: `${format(value)} ${unit}`, style: { insetInlineStart: percent(value) + "%" },
  }));
  const points = [...intake, ...projection, ...ticks];
  const activeText = points.find(({ key }) => key === active?.key)?.text;

  useLayoutEffect(() => {
    const tip = tooltip.current;
    if (!tip) return;
    if (!active || !activeText) {
      if (tip.matches(":popover-open")) tip.hidePopover();
      return;
    }
    const anchor = active.anchor.getBoundingClientRect();
    if (!tip.matches(":popover-open")) tip.showPopover();
    const { width, height } = tip.getBoundingClientRect();
    const left = Math.max(12, Math.min(anchor.left + (anchor.width - width) / 2, window.innerWidth - width - 12));
    tip.style.left = left + "px";
    tip.style.top = (anchor.top >= height + 12 ? anchor.top - height : anchor.bottom) + "px";
  }, [active, activeText, end]);

  return <div className="diet-track-control" role="group" aria-label={t("plannerProgress")} onKeyDown={event => {
    if (event.key === "Escape") setActive(undefined);
  }}>
    <div className="diet-track" data-state={state} data-incomplete={incomplete || undefined}
      data-preview-incomplete={addition?.added.incomplete || undefined} aria-hidden="true">
      <span className="diet-amount-max" style={{ width: fillWidth }} />
      <span className="diet-amount-min" style={{ width: percent(amount?.min ?? 0) + "%" }} />
      {projectedMax > currentMax && <>
        <span className="diet-preview-amount-max" style={{ insetInlineStart: previewStart, width: previewWidth }} />
        <span className="diet-preview-amount-min" style={{ insetInlineStart: previewStart,
          width: percent(previewMin - currentMax) + "%" }} />
      </>}
      {ticks.map(({ key, style, isUpperLimit }) => <span key={key} className="diet-target-mark" data-upper-limit={isUpperLimit} style={style} />)}
    </div>
    {points.map(({ key, label, text, style }) => {
      const show = (event: SyntheticEvent<HTMLButtonElement>) => setActive({ key, anchor: event.currentTarget });
      const hide = () => setActive(current => current?.key === key ? undefined : current);
      return <button key={key} type="button"
        className={`diet-track-hit diet-track-${key === "intake" || key === "preview" ? key : "reference"}-hit`}
        style={style} aria-label={`${label} ${text}`}
        onPointerEnter={show} onPointerLeave={hide} onFocus={show} onBlur={hide} />;
    })}
    <div ref={tooltip} popover="manual" role="tooltip" className="diet-track-tooltip"
      data-preview={active?.key === "preview" || undefined}>{activeText}</div>
  </div>;
}

function referenceShare(amount: CalorieAmount | null, reference: Reference | undefined, days: number) {
  const dailyTarget = reference?.low || reference?.high;
  if (!amount || !dailyTarget) return null;
  return { min: amount.min / days / dailyTarget, max: amount.max / days / dailyTarget };
}

function PreviewDelta({ added, unit }: { added: DisplayedAmount; unit: string }) {
  const { t, number } = useLanguage();
  const format = nutrientFormatter(unit, value => value > 0 && value < .01 ? `<${number(.01)}` : number(value));
  return <span className="diet-preview-extra" data-unknown={!added.amount || undefined}>
    + {added.amount ? `${calorieAmountText(added.amount, format)} ${unit}` : "—"}
    {added.amount && added.incomplete && ` · ${t("recipeNutritionPartial")}`}
  </span>;
}

type NutritionOverviewProps = { fields: FoodFields } & (
  { report: Report; perDay: boolean; breakdown: BreakdownSelection; preview?: PreviewNutrition; previewing?: boolean }
  | { recipe: RecipeNutrition }
);

export function NutritionOverview(props: NutritionOverviewProps) {
  const { fields } = props;
  const planner = "report" in props ? props : undefined;
  const report = planner?.report;
  const perDay = planner?.perDay ?? false;
  const totals = "recipe" in props ? props.recipe.totals : props.preview?.current ?? props.report.totals;
  const manualEnergy = "recipe" in props && props.recipe.manual_energy;
  const locale = useLanguage();
  const { t, number, language } = locale;
  const heading = useId();
  const [group, setGroup] = useState<NutrientGroup>("composition");
  const reportDays = report?.days ?? 1;
  const days = perDay ? 1 : reportDays;
  const divisor = perDay ? reportDays : 1;
  const smallAmountNumber = (value: number) => value > 0 && value < .01 ? `<${number(.01)}` : number(value);
  const formatNumber = planner ? number : smallAmountNumber;
  const percent = useMemo(() => new Intl.NumberFormat(language, {
    style: "percent", notation: "compact", maximumFractionDigits: 0,
  }).format, [language]);
  const percentText = (share: number) => share > 0 && share < .01 ? `<${percent(.01)}` : percent(share);

  function metric(group: NutrientGroup, key: string) {
    const fullKey = nutrientKey(group, key);
    const total = totals[fullKey];
    const reference = report?.daily_references[fullKey];
    const upperLimit = report?.daily_upper_limits[fullKey];
    const { amount } = scaledTotal(total, divisor);
    const state = progressState(total.amount, reference, reportDays, upperLimit);
    const incomplete = !!amount && total.missing_entries > 0;
    let status: string | undefined;
    if (planner) {
      const label = progressLabels[state];
      status = !amount ? t("plannerOverviewNoData") : label ? t(label)
        : reference ? referenceLabel(reference, t) : t("plannerOverviewNoReference");
    } else if (manualEnergy && key === "energy_kcal") {
      status = t("recipeNutritionManual");
    } else if (incomplete) {
      status = t("recipeNutritionPartial");
    }
    const addition = nutrientAddition(planner?.preview, fullKey, divisor);
    return { amount, reference, state, status, incomplete, addition };
  }

  const macros = overviewMacros.map(([key, Icon, label]) => ({
    ...metric("composition", key), key, Icon, name: label ? t(label) : nutrientLabel(key, language), unit: nutrientUnit(key),
  }));
  const nutrients = chartNutrients(fields, group)
    .filter(key => key !== "caffeine_mg" && key !== "alcohol_g")
    .filter(key => planner || !overviewMacros.some(([macro]) => key === macro))
    .map(key => ({ ...metric(group, key), key, name: nutrientLabel(key, language) }));
  const hasIntake = report ? report.entries.length > 0 || !!planner?.previewing
    : Object.values(totals).some(total => total.amount !== null);
  const showNote = [...macros, ...nutrients].some(item => item.incomplete || (!planner && !item.amount));
  const previewMissing = [...macros, ...nutrients].some(item => item.addition?.projected.incomplete);

  return <section className="diet-overview" data-recipe={!planner || undefined} data-preview={planner?.previewing || undefined} aria-labelledby={heading}>
    <header className="diet-overview-header">
      <h2 id={heading}>{t("plannerOverview")}</h2>
      {planner?.preview && <span className="diet-preview-legend">{t("plannerPreviewLegend")}</span>}
      {hasIntake && <span className="diet-overview-period muted">
        {t(report ? perDay ? "plannerDailyAverage" : "plannerPeriodTotal" : "recipeNutritionTotal")}
        {report && reportDays > 1 && report.planned_days < reportDays &&
          <> · {t("plannerDaysPlanned", { planned: report.planned_days, days: reportDays })}</>}
      </span>}
    </header>
    {hasIntake ? <>
      <div className="diet-overview-macros">
        {macros.map(({ key, name, unit, Icon, amount, reference, state, status, incomplete, addition }) => {
          const StatusIcon = progressIcons[state];
          const format = nutrientFormatter(unit, formatNumber);
          const previewFormat = nutrientFormatter(unit, smallAmountNumber);
          const projected = addition?.projected.amount;
          return <article key={key} aria-label={name}
            className={"diet-overview-card" + (key === "energy_kcal" ? " diet-overview-energy" : "")}
            data-state={state} data-incomplete={incomplete || undefined}>
            <div className="diet-overview-card-title"><span><Icon size={18} aria-hidden="true" /></span><h3>{name}</h3></div>
            <p className="diet-overview-value">
              <span className="diet-overview-actual">{amount ? <>
                <strong>{calorieAmountText(amount, format)}</strong> <span>{unit}</span>
              </> : <strong>—</strong>}</span>
              {projected && <span className="diet-overview-projected" aria-label={`${t("plannerProjectedTotal")} ${calorieAmountText(projected, previewFormat)} ${unit}`}>
                <strong>{calorieAmountText(projected, previewFormat)}</strong> <span>{unit}</span>
              </span>}
            </p>
            {addition && <PreviewDelta added={addition.added} unit={unit} />}
            {reference && (amount || projected) && <ReferenceBar amount={amount} reference={reference} basisDays={days}
              state={state} incomplete={incomplete} unit={unit} addition={addition} />}
            {(status || reference) && <div className="diet-overview-card-footer">
              {status && <span className="diet-overview-status">{planner && <StatusIcon size={15} aria-hidden="true" />}{status}</span>}
              {reference && <span className="diet-overview-reference muted">
                {t("plannerReference")} {dailyAmount(reference, unit, locale, days)}
              </span>}
            </div>}
          </article>;
        })}
      </div>
      <div className="diet-overview-progress">
        <TabBar selected={group} tabs={groups} name="plannerOverviewNutrientGroups" onSelect={setGroup} />
        <ul className="diet-overview-nutrients">
          {nutrients.map(({ key, name, state, status, incomplete, amount, reference, addition }) => {
            const unit = nutrientUnit(key);
            const format = nutrientFormatter(unit, formatNumber);
            if (!planner) return <li key={key} className="diet-overview-nutrient">
              <strong>{name}</strong>
              <span>{amount ? `${calorieAmountText(amount, format)} ${unit}` : "—"}</span>
              {status && <small>{status}</small>}
            </li>;
            const { report, breakdown } = planner;
            const share = referenceShare(amount, reference, days);
            const projected = addition?.projected.amount;
            const projectedShare = referenceShare(projected ?? null, reference, days);
            const addedShare = referenceShare(addition?.added.amount ?? null, reference, days);
            const shownShare = projectedShare ?? share;
            const lower = shownShare ? percentText(shownShare.min) : "—";
            const upper = shownShare ? percentText(shownShare.max) : lower;
            const ranged = lower !== upper;
            const value = ranged ? `${lower}–${upper}` : lower;
            const currentMax = share?.max ?? 0;
            const projectedMax = Math.max(currentMax, projectedShare?.max ?? 0);
            const previewMin = Math.min(projectedMax, currentMax + (addedShare?.min ?? 0));
            const overflowStart = Math.max(currentMax, 1);
            const ringPercent = (amount: number) => `${Math.max(0, Math.min(amount, 1)) * 100}%`;
            const arc = {
              "--wheel-min": ringPercent(share?.min ?? 0),
              "--wheel-max": ringPercent(currentMax),
              "--wheel-preview-min": ringPercent(previewMin),
              "--wheel-preview-max": ringPercent(projectedMax),
              "--wheel-overflow-min": ringPercent(previewMin - overflowStart),
              "--wheel-overflow-max": ringPercent(projectedMax - overflowStart),
            } as CSSProperties;
            const caption = shownShare && reference?.low === 0 ? t("plannerOverviewOfMaximum")
              : reference?.kind === "benchmark" || reference?.kind === "avoid" ? referenceLabel(reference, t) : null;
            const projectedText = projected ? `${calorieAmountText(projected, nutrientFormatter(unit, smallAmountNumber))} ${unit}` : undefined;
            const label = [name, share && calorieAmountText(share, percentText), caption === status ? null : caption, status,
              projectedText && `${t("plannerProjectedTotal")} ${projectedText}${projectedShare ? ` · ${value}` : ""}`]
              .filter(Boolean).join(" · ");
            const caution = state === "above" || state === "aboveLimit" || state === "crossesLimit";
            const StatusIcon = progressIcons[state];
            return <li key={key}>
              <NutrientBreakdown key={report.start + "/" + report.end} {...breakdown} name={name} nutrient={nutrientKey(group, key)}
                hover={!planner.previewing}
                formatPercentage={amount => {
                  const dailyShare = referenceShare(amount, reference, 1);
                  return dailyShare ? calorieAmountText(dailyShare, percentText) : "—";
                }} trigger={{
                  className: "diet-overview-nutrient", "aria-label": label,
                  "data-state": state, "data-incomplete": incomplete || undefined,
                  children: <>
                    <span className="diet-overview-wheel" style={arc} aria-hidden="true"
                      data-preview={projectedMax > currentMax || undefined}
                      data-preview-incomplete={addition?.added.incomplete || undefined}>
                      <span className="diet-overview-wheel-value" data-range={ranged || undefined}
                        data-projected={!!projectedShare || undefined}>{value}</span>
                      {projectedMax > overflowStart && <span className="diet-overview-wheel-overflow" />}
                      {caution && <StatusIcon className="diet-overview-wheel-alert" size={14} />}
                    </span>
                    <strong>{name}</strong>
                    {caption && <small>{caption}</small>}
                    {projectedText && !projectedShare && <span className="diet-projected-amount">{projectedText}</span>}
                    {addition && <PreviewDelta added={addition.added} unit={unit} />}
                  </>,
                }} />
            </li>;
          })}
        </ul>
      </div>
      {(showNote || previewMissing) && <p className="diet-overview-partial muted">
        {t(planner && !previewMissing ? "plannerOverviewPartial" : "recipeNutritionMissing")}
      </p>}
    </> : <p className="muted">{t(planner ? "plannerOverviewEmpty" : "recipeNutritionEmpty")}</p>}
  </section>;
}

function NutritionChart({ fields, report, day, revision, onProfile, preview, previewing }: {
  fields: FoodFields; report: Report; day: string; revision: number; onProfile: () => void;
  preview?: PreviewNutrition; previewing?: boolean;
}) {
  const locale = useLanguage();
  const { t, language } = locale;
  const [group, setGroup] = useState<NutrientGroup>("composition");
  const [perDay, setPerDay] = useState(false);
  const [targetsOnly, setTargetsOnly] = useState(false);
  const [breakdownDay, setBreakdownDay] = useState("");
  const breakdownDays = useMemo(() => {
    const format = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" });
    const start = Date.parse(report.start + "T00:00:00Z");
    return Array.from({ length: report.days }, (_, index) => {
      const date = new Date(start + index * msPerDay);
      return { date: date.toISOString().slice(0, 10), label: format.format(date) };
    });
  }, [language, report.start, report.days]);
  const detailDay = breakdownDays.some(option => option.date === breakdownDay) ? breakdownDay
    : breakdownDays.some(option => option.date === day) ? day : report.start;
  const breakdown: BreakdownSelection = { days: breakdownDays, day: detailDay, onDay: setBreakdownDay, revision };
  const hasReferences = Object.keys(report.daily_references).length > 0;
  const totals = preview?.current ?? report.totals;
  const rows = chartNutrients(fields, group).flatMap(key => {
    const fullKey = nutrientKey(group, key);
    const reference = report.daily_references[fullKey];
    const upperLimit = report.daily_upper_limits[fullKey];
    return targetsOnly && hasReferences && !reference && !upperLimit ? []
      : [{ key, fullKey, reference, upperLimit, total: totals[fullKey] }];
  });
  const days = perDay ? 1 : report.days;
  const divisor = perDay ? report.days : 1;
  return <div className="diet-nutrition-content">
    <NutritionOverview fields={fields} report={report} perDay={perDay} breakdown={breakdown}
      preview={preview} previewing={previewing} />
    <section className="diet-chart" aria-labelledby="diet-chart-heading">
      <header className="diet-chart-header">
        <h2 id="diet-chart-heading">{t("plannerNutrition")}</h2>
        <div className="diet-chart-controls">
          <label>{t("plannerAmountView")}<select value={perDay ? "average" : "total"}
            onChange={event => setPerDay(event.target.value === "average")}>
            <option value="total">{t("plannerPeriodTotal")}</option><option value="average">{t("plannerDailyAverage")}</option>
          </select></label>
          <label>{t("plannerShowNutrients")}<select value={targetsOnly && hasReferences ? "targets" : "all"}
            onChange={event => setTargetsOnly(event.target.value === "targets")}>
            <option value="all">{t("plannerAllNutrients")}</option>
            <option value="targets" disabled={!hasReferences}>{t("plannerOnlyTargets")}</option>
          </select></label>
        </div>
      </header>
      {!hasReferences && <div className="diet-profile-prompt">
        <p>{t("plannerProfilePrompt")}</p><button className="text-button" type="button" onClick={onProfile}>{t("plannerProfile")}</button>
      </div>}
      <TabBar selected={group} tabs={groups} name="plannerNutrientGroups" onSelect={setGroup} />
      {hasReferences && <p className="muted diet-chart-note">{t("plannerMarkerNote")}
        {report.days > 1 && rows.some(({ upperLimit }) => upperLimit?.scope === "total") && <> {t("plannerUpperLimitPeriodNote")}</>}
      </p>}
      <div className="table-scroll">
        <table className="diet-nutrients" aria-label={t(groupTitles[group])}>
          <thead><tr>
            <th scope="col">{t("plannerNutrient")}</th>
            <th scope="col">{t(perDay ? "plannerDailyAverage" : "plannerPeriodTotal")}</th>
            <th scope="col">{t("plannerReference")}</th>
            <th scope="col">{t("plannerProgress")}</th>
          </tr></thead>
          <tbody>{rows.map(({ key, fullKey, reference, upperLimit, total }) => {
            const name = nutrientLabel(key, language);
            const unit = nutrientUnit(key);
            const { amount, incomplete } = scaledTotal(total, divisor);
            const addition = nutrientAddition(preview, fullKey, divisor);
            const projected = addition?.projected.amount;
            const format = nutrientFormatter(unit, locale.number);
            const state = progressState(total.amount, reference, report.days, upperLimit);
            const status = progressLabels[state];
            const hasMark = reference || upperLimit?.scope === "total";
            return <tr key={key}>
              <th scope="row">{name}</th>
              <td><NutrientBreakdown key={report.start + "/" + report.end} {...breakdown}
                amount={amount} nutrient={fullKey} name={name} unit={unit} hover={!previewing} />
              {projected && <span className="diet-projected-amount" aria-label={`${t("plannerProjectedTotal")} ${calorieAmountText(projected, format)} ${unit}`}>
                {calorieAmountText(projected, format)} {unit}
              </span>}
              {total.missing_entries > 0 && <small className="muted">{t("plannerPartialCount", { count: total.missing_entries })}</small>}</td>
              <td>
                {reference && <>{dailyAmount(reference, unit, locale, days)} <small className="muted"><ReferenceCaption reference={reference} /></small></>}
                {upperLimit && <UpperLimitCaption limit={upperLimit} unit={unit} days={days} />}
                {!reference && !upperLimit && "—"}
              </td>
              <td className="diet-graph-cell">{hasMark && (amount || projected) && <ReferenceBar amount={amount} reference={reference} upperLimit={upperLimit}
                basisDays={days} state={state} incomplete={incomplete} unit={unit} addition={addition} />}
                {status ? <small data-state={state}>{t(status)}</small> : (!hasMark || (!amount && !projected)) && "—"}
              </td>
            </tr>;
          })}</tbody>
        </table>
      </div>
    </section>
  </div>;
}

export default function DietPlanner() {
  const { t, language } = useLanguage();
  const [period, setPeriod] = useState<Period>("daily");
  const [day, setDay] = useState(() => localDate(new Date()));
  const [revision, setRevision] = useState(0);
  const [reload, setReload] = useState(0);
  const [saved, setSaved] = useState<SavedPlan>();
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const [error, setError] = useState<unknown>();
  const [portionDrafts, setPortionDrafts] = useState<Record<string, string>>({});
  const settledPortions = useDebounced(portionDrafts, 300);
  const attemptedPortions = useRef<typeof portionDrafts>(undefined);
  const [modal, setActiveModal] = useState<PlannerModal>();
  const [previewDrafts, setPreviewDrafts] = useState<PreviewDraft[]>();
  const setModal = useCallback((next: PlannerModal | undefined) => {
    setPreviewDrafts(undefined);
    setActiveModal(next);
  }, []);
  const current = useResource<SavedPlan>(endpoints, reload);
  const fields = useResource<FoodFields>("/nutrition/fields");
  const report = useResource<Report>(endpoints + "/report" + query({ date: day, period }), revision);
  const plan = saved ?? current.data;
  const planEntries = plan?.record.entries;
  const savedMeals = useMemo(() => new Map(planEntries?.map(meal => [meal.id, meal])), [planEntries]);
  const displayedReport = report.lastDataForPath;
  const ingredientModal = modal === "ingredient" || modal === "hotbar-ingredient";
  const previewing = previewDrafts !== undefined;
  const portions = previewPortions(previewDrafts);
  const preview = useNutritionPreview(portions && plan ? { date: day, period, portions, token: plan.token } : undefined);
  const previewError = preview.error ?? (previewing ? error : undefined);

  const save = useCallback(async (next: Plan, closeModal = true) => {
    if (!plan || saving.current) return;
    saving.current = true;
    setBusy(true);
    setError(undefined);
    try {
      const updated = await api<SavedPlan>(endpoints, json({ record: next, token: plan.token }, "PUT"));
      setSaved(updated);
      setPortionDrafts(drafts => {
        const edits = Object.entries(drafts);
        if (!edits.length) return drafts;
        const amounts = new Map(updated.record.entries.map(meal => [meal.id, plannedAmount(meal)]));
        // A draft may have changed after this request started.
        const remaining = edits.filter(([id, value]) => amounts.has(id) && amounts.get(id) !== parsePortionAmount(value));
        return remaining.length === edits.length ? drafts : Object.fromEntries(remaining);
      });
      if (next.entries !== plan.record.entries || next.profile !== plan.record.profile) setRevision(value => value + 1);
      if (closeModal) setModal(undefined);
    } catch (reason) {
      setError(reason);
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }, [plan, setModal]);

  const savePortions = useCallback(() => {
    if (!plan || saving.current || !Object.keys(portionDrafts).length) return;
    const entries = plan.record.entries.map(meal => {
      const draft = portionDrafts[meal.id];
      const amount = draft === undefined ? undefined : parsePortionAmount(draft);
      if (amount === undefined || amount === plannedAmount(meal)) return meal;
      return "grams" in meal ? { ...meal, grams: amount } : { ...meal, servings: amount };
    });
    if (entries.every((meal, index) => meal === plan.record.entries[index])) return;
    attemptedPortions.current = portionDrafts;
    void save({ ...plan.record, entries }, false);
  }, [plan, portionDrafts, save]);

  useEffect(() => {
    if (!busy && settledPortions === portionDrafts && attemptedPortions.current !== portionDrafts) savePortions();
  }, [busy, portionDrafts, settledPortions, savePortions]);

  function addPortions(portions: Portion[], closeModal = true) {
    if (!plan || !portions.length) return;
    const entries = portions.map(portion => ({ ...portion, id: crypto.randomUUID(), date: day }));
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

  function stepPeriod(direction: -1 | 1) {
    const value = new Date(day + "T00:00:00Z");
    if (period === "monthly") {
      value.setUTCDate(1);
      value.setUTCMonth(value.getUTCMonth() + direction);
    } else {
      value.setTime(value.getTime() + direction * (period === "weekly" ? 7 : 1) * msPerDay);
    }
    if (value.getUTCFullYear() >= 1 && value.getUTCFullYear() <= 9999) setDay(value.toISOString().slice(0, 10));
  }

  function updateMealDate(id: string, date: string) {
    if (!plan) return;
    void save({ ...plan.record, entries: plan.record.entries.map(entry => entry.id === id ? { ...entry, date } : entry) }, false);
  }

  function reloadPlan() {
    setModal(undefined);
    setError(undefined);
    setSaved(undefined);
    setPortionDrafts({});
    setReload(value => value + 1);
    setRevision(value => value + 1);
  }

  function startPreview(drafts: PreviewDraft[]) {
    setError(undefined);
    setPreviewDrafts(drafts);
  }

  return <div className="diet-planner">
    <PageHeading title={t("dietPlanner")} actions={<>
      <button className="button" type="button" onClick={() => setModal("targets")}><Info size={17} />{t("plannerTargets")}</button>
      <button className="button" type="button" disabled={!plan || busy} onClick={() => {
        setError(undefined);
        setModal("profile");
      }}><SlidersHorizontal size={17} />{t("plannerProfile")}</button>
    </>} />
    <ErrorBox error={current.error ?? fields.error ?? report.error ?? (modal === "profile" || ingredientModal || previewing ? undefined : error)} />
    {!previewing && error instanceof ApiError && error.status === 409 &&
      <button className="button" type="button" onClick={reloadPlan}>{t("plannerReload")}</button>}
    <section className="diet-period" aria-label={t("plannerPeriod")}>
      <TabBar selected={period} tabs={periods} name="plannerPeriod" onSelect={setPeriod} />
      <div className="diet-date-navigation">
        <button className="button" type="button" aria-label={t("plannerPrevious")} onClick={() => stepPeriod(-1)}>‹</button>
        <input type="date" aria-label={t("plannerSelectDate")} min="0001-01-01" max="9999-12-31" value={day}
          onChange={event => { if (event.target.validity.valid && event.target.value) setDay(event.target.value); }} />
        <button className="button" type="button" aria-label={t("plannerNext")} onClick={() => stepPeriod(1)}>›</button>
        <button className="text-button" type="button" onClick={() => setDay(localDate(new Date()))}>{t("plannerToday")}</button>
      </div>
      <div className="diet-period-label" aria-live="polite">
        {report.data && <><strong>{periodLabel(report.data, language)}</strong>
          <span className="muted">{t("plannerDaysPlanned", { planned: report.data.planned_days, days: report.data.days })}</span></>}
      </div>
    </section>
    <Hotbar plan={plan} busy={busy} onPinRecipes={() => setModal("hotbar-recipes")}
      onPinIngredient={() => { setError(undefined); setModal("hotbar-ingredient"); }}
      onAdd={portion => addPortions([portion], false)} onRemove={removePin} onReorder={saveHotbar} />
    <section aria-labelledby="diet-plan-heading" className="diet-plan">
      <header><h2 id="diet-plan-heading">{t("plannerPlannedItems")}</h2>
        <div className="diet-plan-actions">
          <button type="button" className="button primary" disabled={!plan || busy} onClick={() => setModal("picker")}>
            <Plus size={17} />{t("plannerAddRecipes")}</button>
          <button type="button" className="button" disabled={!plan || busy} onClick={() => {
            setError(undefined);
            setModal("ingredient");
          }}><Plus size={17} />{t("plannerAddIngredient")}</button>
        </div>
      </header>
      {displayedReport?.entries.length === 0 && <p className="muted diet-empty">{t("plannerEmpty")}</p>}
      {!!displayedReport?.entries.length && <ul>{displayedReport.entries.map(entry => {
        const meal = savedMeals.get(entry.meal.id);
        if (!meal || meal.date < displayedReport.start || meal.date > displayedReport.end) return null;
        return <MealRow entry={{ ...entry, meal }} key={meal.id + "/" + meal.date} busy={busy}
          quantity={portionDrafts[meal.id] ?? String(plannedAmount(meal))}
          onEditAmount={value => setPortionDrafts(drafts => ({ ...drafts, [meal.id]: value }))}
          onApplyAmounts={savePortions} onEditDate={date => updateMealDate(meal.id, date)}
          onRemove={() => plan && void save({ ...plan.record, entries: plan.record.entries.filter(item => item.id !== meal.id) }, false)} />;
      })}</ul>}
    </section>
    {(report.pending || current.pending || fields.pending) && <p role="status" className="muted">{t("plannerLoading")}</p>}
    {previewDrafts && <AdditionPreview drafts={previewDrafts} day={day} pending={preview.pending} valid={!!portions}
      busy={busy} ready={!!preview.data && !!report.data && !!fields.data} error={previewError} onReload={reloadPlan}
      onChange={(index, amount) => setPreviewDrafts(drafts => drafts?.map((draft, position) =>
        position === index ? { ...draft, amount } : draft))}
      onAdd={() => { if (portions) addPortions(portions); }}
      onBack={() => { setError(undefined); setPreviewDrafts(undefined); }}
      onClose={() => { setError(undefined); setModal(undefined); }} />}
    {fields.data && report.lastData && <div hidden={!displayedReport}>
      <NutritionChart fields={fields.data} report={displayedReport ?? report.lastData} day={day} revision={revision}
        preview={report.data && preview.displayed} previewing={previewing} onProfile={() => {
        setError(undefined);
        setModal("profile");
      }} />
    </div>}
    {(modal === "picker" || modal === "hotbar-recipes") && <RecipePicker
      nutrientFields={modal === "picker" ? fields.data : undefined}
      suspended={previewing} onPreview={modal === "picker" ? rows => startPreview(rows.map(row => ({
        name: row.name, recipe_id: row.id, amount: "1",
      }))) : undefined}
      title={modal === "hotbar-recipes" ? t("plannerPinRecipes") : undefined} onClose={() => setModal(undefined)} onAdd={rows => {
        setModal(undefined);
        const portions = recipePortions(rows);
        if (modal === "hotbar-recipes") pinPortions(portions);
        else addPortions(portions);
      }} />}
    {ingredientModal && <IngredientPlanDialog label={t(modal === "hotbar-ingredient" ? "plannerPinIngredient" : "plannerAddIngredient")}
      nutrientFields={modal === "ingredient" ? fields.data : undefined}
      suspended={previewing} onPreview={modal === "ingredient" ? (food, amount) => startPreview([
        { name: foodName(food), food_id: food.id, amount },
      ]) : undefined}
      busy={busy} error={error} onClose={() => setModal(undefined)} onAdd={portion => {
        if (modal === "hotbar-ingredient") pinPortions([portion]);
        else addPortions([portion]);
      }} />}
    {modal === "profile" && plan && <ProfileDialog profile={plan.record.profile} fields={fields.data} saving={busy} error={error}
      onClose={() => setModal(undefined)} onSave={profile => void save({ ...plan.record, profile })} />}
    {modal === "targets" && <TargetInfo fields={fields.data} report={report.data} onClose={() => setModal(undefined)} />}
  </div>;
}
