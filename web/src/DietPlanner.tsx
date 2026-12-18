import { GripVertical, Info, Plus, SlidersHorizontal, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, json, query, useDebounced, useResource } from "./api";
import { RecipePicker } from "./Catalog";
import {
  foodName, foodPath, nutrientKey, nutrientLabel, nutrientUnit, type FoodChoice, type FoodFields, type RankedFoodChoice,
} from "./foodCatalog";
import { useLanguage, type Localizer } from "./i18n";
import { IngredientPicker } from "./IngredientPicker";
import { NutritionChart, ReferenceCaption, UpperLimitCaption, dailyAmount, groups, hiddenPlannerNutrients, msPerDay, plannerNutrients } from "./NutritionOverview";
import type { Activity, DietReport, IngredientPortion, Meal, Period, Plan, PlannedItem, Portion, PreviewNutrition, Profile, RecipePortion, RecipeRow, SavedPlan } from "./types";
import { Dialog, ErrorBox, moved, PageHeading, TabBar } from "./ui";

type ReferenceDraft = { low: string; high: string };
type PreviewDraft = { name: string; amount: string } & ({ recipe_id: string } | { food_id: string });
type PreviewRequest = { date: string; period: Period; portions: Portion[]; token: string | null };
type PlannerModal = "profile" | "targets" | "picker" | "ingredient" | "hotbar-recipes" | "hotbar-ingredient";

const periods = [["daily", "plannerDaily"], ["weekly", "plannerWeekly"], ["monthly", "plannerMonthly"]] as const;
const activities = [
  ["inactive", "plannerInactive"], ["low_active", "plannerLowActive"],
  ["active", "plannerActive"], ["very_active", "plannerVeryActive"],
] as const;
const endpoints = "/diet-planner";

function localDate(day: Date) {
  const pad = (value: number) => String(value).padStart(2, "0");
  return [String(day.getFullYear()).padStart(4, "0"), pad(day.getMonth() + 1), pad(day.getDate())].join("-");
}

function displayDate(value: string, language: Localizer["language"]) {
  return new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" })
    .format(new Date(value + "T00:00:00Z"));
}

function periodLabel(report: DietReport, language: Localizer["language"]) {
  const start = displayDate(report.start, language);
  return report.start === report.end ? start : start + " – " + displayDate(report.end, language);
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
  const preview = useResource<PreviewNutrition>(body === null ? null : endpoints + "/preview", 0,
    { body: body ?? undefined, context, delay: 180 });
  const displayed = preview.data ?? (preview.pending ? preview.lastDataForContext : undefined);
  return { ...preview, displayed };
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
  const report = useResource<DietReport>(endpoints + "/report" + query({ date: day, period }), revision);
  const plan = saved ?? current.data;
  const planEntries = plan?.record.entries;
  const savedMeals = useMemo(() => new Map(planEntries?.map(meal => [meal.id, meal])), [planEntries]);
  const displayedReport = report.lastDataForContext;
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
