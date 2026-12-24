import { ExternalLink, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api, json, useResource } from "./api";
import { DeleteFoodDialog } from "./DeleteFood";
import {
  fieldAmount, foodName, foodPath, groupTitles, matchTitles, nutrientDisplayValue, nutrientLabel, nutrientUnit,
  type Food, type FoodFields, type FoodInput, type FoodReference, type NutrientGroup,
} from "./foodCatalog";
import { useLanguage } from "./i18n";
import { countUnits, isCountUnit, unitLabel } from "./ingredientAmounts";
import type { Saved } from "./types";
import { ErrorBox, FieldError, PageHeading, useDirtyGuard } from "./ui";

type UnitWeightDraft = { unit: string; grams: number | null };
type FoodDraft = Omit<FoodInput, "grams_per_unit"> & { unitWeights: UnitWeightDraft[] };

function draftFrom(food?: Food): FoodDraft {
  return {
    name: food?.name ?? "", form: food?.form ?? null, food_group: food?.food_group ?? null,
    as_purchased: food?.as_purchased, grams_per_ml: food?.grams_per_ml ?? null,
    unitWeights: Object.entries(food?.grams_per_unit ?? {}).map(([unit, grams]) => ({ unit, grams })),
    notes: food?.notes ?? null, nutrients: food?.nutrients ?? {}, references: food?.references ?? [],
  };
}

export function NutritionEditorPage() {
  const { id } = useParams();
  const { t } = useLanguage();
  const location = useLocation();
  const search = location.state?.foodListSearch;
  const back = { to: typeof search === "string" && search ? "/nutrition?" + search : "/nutrition", label: t("backToFoods") };
  const entry = useResource<Saved<Food>>(id ? foodPath(id) : null);
  const fields = useResource<FoodFields>("/nutrition/fields");
  return fields.data && (!id || entry.data)
    ? <NutritionEditor key={id ?? "new"} back={back} fields={fields.data} initial={entry.data} />
    : <><PageHeading title={t("nutrition")} back={back} /><ErrorBox error={entry.error ?? fields.error} />
      {(entry.pending || fields.pending) && <p role="status">{t("loadingFoods")}</p>}</>;
}

function NutritionEditor({ back, fields, initial }: {
  back: { to: string; label: string }; fields: FoodFields; initial?: Saved<Food>;
}) {
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const [saved, setSaved] = useState(initial);
  const [draft, setDraft] = useState<FoodDraft>(() => draftFrom(initial?.record));
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [deleteTrigger, setDeleteTrigger] = useState<HTMLButtonElement>();
  const [error, setError] = useState<unknown>();
  const busy = status === "saving";
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftFrom(saved?.record));
  const skipGuard = useDirtyGuard(dirty);
  const edited = new Set(saved?.record.edited_nutrients);

  function change(patch: Partial<FoodDraft>) {
    setDraft(current => ({ ...current, ...patch }));
    setStatus("idle");
    setError(undefined);
  }

  function setAmount(group: NutrientGroup, name: string, value: number | null) {
    const nutrients = draft.nutrients;
    const existing = nutrients[group];
    change({ nutrients: group === "composition" ? { ...nutrients, [name]: value }
      : { ...nutrients, [group]: { ...(existing && typeof existing === "object" ? existing : {}), [name]: value } } });
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (busy || deleteTrigger) return;
    const { unitWeights: weights, ...fields } = draft;
    const unitWeights = weights.map(({ unit, grams }) => ({ unit: unit.trim().toLowerCase(), grams }));
    if (new Set(unitWeights.map(weight => weight.unit)).size !== unitWeights.length || unitWeights.some(({ unit, grams }) =>
      !/^[a-z0-9]+(?:[-_][a-z0-9]+)*$/.test(unit) || !isCountUnit(unit) || grams === null || !Number.isFinite(grams) || grams <= 0)) {
      setError(new Error(t("invalidUnitWeights")));
      return;
    }
    setStatus("saving");
    setError(undefined);
    try {
      const record = {
        ...fields, form: draft.form?.trim() || null, food_group: draft.food_group?.trim() || null,
        grams_per_unit: Object.fromEntries(unitWeights.map(({ unit, grams }) => [unit, grams])),
        notes: draft.notes?.trim() || null,
      };
      const result = await api<Saved<Food>>(saved ? foodPath(saved.record.id) : "/nutrition",
        saved ? json({ record, token: saved.token }, "PUT") : json(record));
      setSaved(result);
      setDraft(draftFrom(result.record));
      setStatus("saved");
      if (!saved) {
        skipGuard();
        navigate(foodPath(result.record.id), { replace: true, state: location.state });
      }
    } catch (problem) {
      setStatus("idle");
      setError(problem);
    }
  }

  function changeReference(index: number, patch: Partial<FoodReference>) {
    change({ references: draft.references.map((reference, position) => position === index ? { ...reference, ...patch } : reference) });
  }

  function changeUnitWeight(index: number, patch: Partial<UnitWeightDraft>) {
    change({ unitWeights: draft.unitWeights.map((entry, position) => position === index ? { ...entry, ...patch } : entry) });
  }

  return <>
    <PageHeading title={saved ? foodName(saved.record) : t("addIngredient")} back={back} />
    <form className="nutrition-editor" onSubmit={save}>
      <div className="editor-footer nutrition-editor-actions">
        <span className="muted" role="status">{dirty ? t("unsaved") : status === "saved" ? t("saved") : ""}</span>
        <div className="actions">
          {saved && <button type="button" className="button remove" disabled={busy}
            onClick={event => setDeleteTrigger(event.currentTarget)}>
            <Trash2 size={16} />{t("deleteFood")}
          </button>}
          <button type="submit" className="button primary" disabled={busy || (Boolean(saved) && !dirty)}>
            {t(status === "saving" ? "saving" : "save")}
          </button>
        </div>
        {Boolean(error) && <ErrorBox error={error} />}
      </div>
      <section className="editor-panel editor-body nutrition-profile">
        <div className="form-grid">
          <label>{t("ingredientName")}<input value={draft.name} required maxLength={250} disabled={busy}
            onChange={event => change({ name: event.target.value })} /></label>
          <label>{t("foodForm")}<input value={draft.form ?? ""} maxLength={250} disabled={busy}
            onChange={event => change({ form: event.target.value || null })} /></label>
          <label>{t("foodGroup")}<input value={draft.food_group ?? ""} maxLength={250} disabled={busy}
            onChange={event => change({ food_group: event.target.value || null })} /></label>
          <label>{t("gramsPerMl")}<span className="nutrition-field-control">
            <input aria-label={t("gramsPerMl")} type="number" step="any" min={0}
              value={draft.grams_per_ml ?? ""} disabled={busy}
              onChange={event => change({ grams_per_ml: event.target.value === "" ? null : event.target.valueAsNumber })} />
            <small className="muted">{t("gramsPerMlHelp")}</small>
            <FieldError error={error} path={["body", ...(saved ? ["record"] : []), "grams_per_ml"]} />
          </span></label>
          {saved && <div className="food-status"><span>{t("foodReferenceStatus")}</span>
            <span className="status">{t(matchTitles[saved.record.match])}</span></div>}
        </div>
        <div className="form-stack">
          <div className="section-heading"><h2>{t("unitWeights")}</h2>
            <button type="button" className="button small" disabled={busy}
              onClick={() => change({ unitWeights: [...draft.unitWeights, { unit: "", grams: null }] })}>
              <Plus size={15} />{t("addUnitWeight")}
            </button>
          </div>
          <p className="muted">{t(draft.as_purchased ? "unitWeightsPurchasedHelp" : "unitWeightsHelp")}</p>
          <datalist id="count-unit-options">{countUnits.filter(unit => !draft.unitWeights.some(weight => weight.unit === unit)).map(unit =>
            <option key={unit} value={unit}>{unitLabel(unit, language)}</option>)}</datalist>
          {draft.unitWeights.map(({ unit, grams }, index) => <div className="food-unit-weight" key={index}>
            <label>{t("countUnit")}<input required list="count-unit-options" value={unit} disabled={busy}
              onChange={event => changeUnitWeight(index, { unit: event.target.value })} /></label>
            <label>{t("gramsPerUnit")}<input required type="number" step="any" min="0" value={grams ?? ""} disabled={busy}
              onChange={event => changeUnitWeight(index, { grams: event.target.value === "" ? null : event.target.valueAsNumber })} /></label>
            <button type="button" className="icon-button remove" aria-label={t("removeUnitWeight")} disabled={busy}
              onClick={() => change({ unitWeights: draft.unitWeights.filter((_, position) => position !== index) })}>
              <Trash2 size={16} aria-hidden="true" />
            </button>
          </div>)}
        </div>
        <label>{t("notes")}<textarea rows={2} maxLength={4000} value={draft.notes ?? ""} disabled={busy}
          onChange={event => change({ notes: event.target.value || null })} /></label>
      </section>
      <section className="editor-panel editor-body nutrition-references">
        <div className="section-heading"><h2>{t("foodReferences")}</h2>
          <button type="button" className="button small" disabled={busy || draft.references.length >= 20}
            onClick={() => change({ references: [...draft.references, { name: "", url: null }] })}>
            <Plus size={15} />{t("addFoodReference")}
          </button>
        </div>
        {!draft.references.length && <p className="muted">{t("noFoodReferences")}</p>}
        {draft.references.map((reference, index) => <fieldset className="nutrition-reference" key={index}>
          <div className="section-heading">
            {reference.url && /^https?:\/\//i.test(reference.url)
              ? <a className="text-link" href={reference.url} target="_blank" rel="noreferrer">
                {reference.name || t("openFoodReference")}<ExternalLink size={14} />
              </a>
              : <span>{reference.name || t("foodReference")}</span>}
            <button type="button" className="icon-button remove" aria-label={t("removeFoodReference")}
              disabled={busy} onClick={() => change({ references: draft.references.filter((_, position) => position !== index) })}>
              <Trash2 size={16} />
            </button>
          </div>
          {(reference.fdc_id || reference.dataset || reference.csv_file) &&
            <p className="muted">{[reference.dataset, reference.release, reference.fdc_id ? "FDC " + reference.fdc_id : null,
              reference.csv_file ? t("foodCsvLine", { file: reference.csv_file, line: reference.csv_line ?? "—" }) : null,
            ].filter(Boolean).join(" / ")}</p>}
          {Boolean(reference.nutrients?.length) && <p className="muted">{t("referenceSupplies", {
            fields: reference.nutrients!.map(key => nutrientLabel(key.split(".").at(-1)!, language)).join(", "),
          })}</p>}
          {!reference.fdc_id && !reference.csv_file && <div className="form-grid">
            <label>{t("foodReferenceName")}<input required maxLength={250} disabled={busy} value={reference.name}
              onChange={event => changeReference(index, { name: event.target.value })} /></label>
            <label>{t("foodReferenceUrl")}<input type="url" disabled={busy} value={reference.url ?? ""}
              onChange={event => changeReference(index, { url: event.target.value || null })} /></label>
          </div>}
        </fieldset>)}
      </section>
      <p className="muted">{t(draft.as_purchased ? "foodBasisPurchasedHelp" : "foodBasisHelp", { mass: fields.basis.mass_g })}</p>
      {(Object.entries(fields.groups) as [NutrientGroup, string[]][]).map(([group, keys]) =>
        <section className="editor-panel editor-body nutrition-values" key={group}>
          <h2>{t(groupTitles[group])}</h2>
          <div className="nutrition-value-grid">{keys.map(key => {
            const path = group === "composition" ? [key] : [group, key];
            const label = nutrientLabel(key, language);
            const amount = fieldAmount(draft.nutrients, group, key);
            const unit = nutrientUnit(key);
            return <label className="nutrition-value" key={key}>
              <span>{label} <small className="muted">({unit})</small></span>
              <span className="nutrition-field-control">
                <input aria-label={label} type="number" step={unit === "kcal" ? 1 : "any"} min={0} disabled={busy}
                  value={amount === null ? "" : nutrientDisplayValue(amount, unit)}
                  onChange={event => {
                    const value = event.target.value === "" ? null : event.target.valueAsNumber;
                    setAmount(group, key, value === null ? null : nutrientDisplayValue(value, unit));
                  }} />
                {edited.has(path.join(".")) && <small className="muted">{t("foodEditedLocally")}</small>}
                <FieldError error={error} path={["body", ...(saved ? ["record"] : []), "nutrients", ...path]} />
              </span>
            </label>;
          })}</div>
        </section>)}
    </form>
    {deleteTrigger && saved && <DeleteFoodDialog foods={[saved.record]} token={saved.token} trigger={deleteTrigger}
      onClose={() => setDeleteTrigger(undefined)} onDeleted={() => {
        skipGuard();
        navigate(back.to, { replace: true });
      }} />}
  </>;
}
