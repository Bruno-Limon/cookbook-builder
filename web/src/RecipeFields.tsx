import { ChevronRight, Pencil, Plus, Timer, X } from "lucide-react";
import { Fragment, useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useResource } from "./api";
import { AssetChooser, AssetImport } from "./Assets";
import { classificationLabel, dietaryFields, sourceTypes, statuses } from "./display";
import { macroAmountText, nutrientDisplayValue, nutrientText, rangeText, type FoodRow } from "./foodCatalog";
import { useLanguage } from "./i18n";
import { generatedIngredientLine, generatedWeightLine, isCountUnit, measurementUnit, recipeUnits, unitLabel, updatedCountLine } from "./ingredientAmounts";
import { RecipeFoodField } from "./IngredientPicker";
import type { MessageKey } from "./messages";
import type { CalorieState } from "./recipeCalories";
import { formatTimerDuration, TimerForm } from "./TimerForm";
import type { ArtworkOptions, Asset, Dietary, Ingredient, Instruction, InstructionTimer, Options, Origin, Recipe, Source,
  TitleAccent, TitleAccentSelection } from "./types";
import { FieldError, MoveButtons, moved, numeric, optional, Thumbnail, truth } from "./ui";

type RecipeFieldsProps = { recipe: Recipe; update: (next: Recipe) => void; error: unknown };
type ArtworkFieldsProps = RecipeFieldsProps & { artwork?: ArtworkOptions };
type TitleAccentField = { value: TitleAccent; onChange: (value: TitleAccent) => void; disabled: boolean };

function withDietary(recipe: Recipe, field: keyof Dietary, value: Dietary[keyof Dietary], icon?: string): Recipe {
  return {
    ...recipe,
    dietary: { ...recipe.dietary, [field]: value },
    icons: icon && value !== true ? recipe.icons?.filter(id => id !== icon) : recipe.icons,
  };
}

function ListText({ title, values, onChange, multiline = false }: {
  title: string; values: string[]; onChange: (values: string[]) => void; multiline?: boolean;
}) {
  const [text, setText] = useState(values.join(multiline ? "\n" : ", "));
  function edit(value: string) {
    setText(value);
    onChange(value.split(multiline ? "\n" : ",").map(part => part.trim()).filter(Boolean));
  }
  return <label>{title}{multiline ? <textarea rows={3} value={text} onChange={event => edit(event.target.value)} />
    : <input value={text} onChange={event => edit(event.target.value)} />}</label>;
}

function RecipeNameField({ name, onChange, error, accent }: {
  name: string; onChange: (value: string) => void; error: unknown; accent: TitleAccentField;
}) {
  const { t } = useLanguage();
  const hintId = useId();
  const [selection, setSelection] = useState<TitleAccentSelection>();

  function readSelection(input: HTMLInputElement) {
    const start = input.selectionStart ?? 0;
    const text = input.value.slice(start, input.selectionEnd ?? start);
    // The browser reports UTF-16 offsets. The renderer indexes Unicode code points.
    setSelection(text.trim() ? { start: Array.from(input.value.slice(0, start)).length, text } : undefined);
  }

  return <div className="recipe-name-field">
    <label>{t("recipeName")}<input value={name} aria-describedby={hintId}
      onSelect={event => readSelection(event.currentTarget)} onChange={event => {
        setSelection(undefined);
        onChange(event.target.value);
      }} />
      <FieldError error={error} path={["name"]} /></label>
    <div className="recipe-title-accent" role="group" aria-label={t("titleAccent")}>
      <button type="button" className="button small" disabled={accent.disabled || !selection}
        onClick={() => selection && accent.onChange(selection)}>{t("accentSelection")}</button>
      <button type="button" className="button small" disabled={accent.disabled}
        aria-pressed={accent.value === "auto"} onClick={() => accent.onChange("auto")}>{t("automatic")}</button>
      <button type="button" className="button small" disabled={accent.disabled}
        aria-pressed={accent.value === "none"} onClick={() => accent.onChange("none")}>{t("noTitleAccent")}</button>
    </div>
    <small className="muted" id={hintId} aria-live="polite">{typeof accent.value === "object"
      ? t("titleAccentSelected", { text: accent.value.text }) : t("titleAccentHelp")}</small>
  </div>;
}

export function RecipeDetails({ recipe, update, error, artwork, calories, titleAccent }: ArtworkFieldsProps & {
  calories: CalorieState; titleAccent: TitleAccentField;
}) {
  const { t, country, quantity } = useLanguage();
  const { data: options } = useResource<Options>("/options");
  const [enteringCategory, setEnteringCategory] = useState(false);
  const regionListId = useId();
  const category = recipe.classification.category;
  const customCategoryOption = ":custom";
  const customCategory = enteringCategory || Boolean(category && !options?.categories.includes(category));
  const [course = "", ...otherCourses] = recipe.classification.course;
  const [origin = { country: null, region: null }, ...otherOrigins] = recipe.origins;
  const automaticCalories = calories.data?.total;
  const source = (edit: Partial<Source>) => update({ ...recipe, source: { ...recipe.source, ...edit } });
  const setCategory = (value: string) =>
    update({ ...recipe, classification: { ...recipe.classification, category: optional(value) } });
  function changeOrigin(edit: Partial<Origin>) {
    const next = { ...origin, ...edit };
    update({ ...recipe, origins: next.country || next.region || otherOrigins.length ? [next, ...otherOrigins] : [] });
  }
  return <div className="form-stack">
    <RecipeNameField name={recipe.name} onChange={name => update({ ...recipe, name })} error={error} accent={titleAccent} />
    <label>{t("description")}<textarea aria-label={t("description")} rows={3} value={recipe.description ?? ""}
      onChange={event => update({ ...recipe, description: optional(event.target.value) })} /></label>
    <div className="form-grid">
      <label>{t("category")}<select aria-label={t("category")} value={customCategory ? customCategoryOption : (category ?? "")}
        onChange={event => {
          const value = event.target.value;
          const custom = value === customCategoryOption;
          setEnteringCategory(custom);
          setCategory(custom ? "" : value);
        }}>
        <option value="">{t("unspecified")}</option>
        {options?.categories.map(value => <option value={value} key={value}>{classificationLabel(t, value)}</option>)}
        <option value={customCategoryOption}>{t("otherCategory")}</option>
      </select>
        <FieldError error={error} path={["classification", "category"]} />
      </label>
      <label>{t("course")}<select aria-label={t("course")} value={course} onChange={event => {
        const selected = event.target.value;
        const next = selected ? [selected, ...otherCourses.filter(value => value !== selected)] : otherCourses;
        update({ ...recipe, classification: { ...recipe.classification, course: next } });
      }}>
        <option value="">{t("unspecified")}</option>
        {course && !options?.courses.includes(course) && <option value={course} disabled>
          {t("savedOption", { name: classificationLabel(t, course) })}
        </option>}
        {options?.courses.map(value => <option value={value} key={value}>{classificationLabel(t, value)}</option>)}
      </select></label>
      {customCategory && <label>{t("customCategory")}<input value={category ?? ""} placeholder={t("customCategoryExample")}
        onChange={event => setCategory(event.target.value)} /></label>}
      <ListText title={t("tagsComma")} values={recipe.classification.tags}
        onChange={tags => update({ ...recipe, classification: { ...recipe.classification, tags } })} />
      <label>{t("editorialStatus")}<select value={recipe.status} onChange={event =>
        update({ ...recipe, status: event.target.value as Recipe["status"] })}>
        {statuses.map(status => <option value={status} key={status}>{t(status)}</option>)}
      </select></label>
    </div>
    <div className="form-grid">
      <label>{t("totalTimeMinutes")}<input type="number" min="0" step="1" value={recipe.time ?? ""}
        onChange={event => update({ ...recipe, time: numeric(event.target.value) })} />
        <FieldError error={error} path={["time"]} /></label>
      <div className="recipe-calorie-field">
        <label>{t("caloriesKcal")}<input type="number" min="0" step="1" placeholder={t("automatic")}
          value={recipe.calories == null ? "" : nutrientDisplayValue(recipe.calories, "kcal")} onChange={event => {
            const value = numeric(event.target.value);
            update({ ...recipe, calories: value === null ? null : nutrientDisplayValue(value, "kcal") });
          }} /></label>
        <output className="muted" aria-label={t("calculatedCalories")}>{automaticCalories
          ? t("calculatedCaloriesValue", { value: nutrientText(automaticCalories, "kcal", quantity) })
          : t(calories.pending ? "calculatingCalories" : calories.failed ? "calorieCalculationUnavailable" : "caloriesPending")}</output>
        <small className="muted">{t(recipe.calories == null ? "calorieOverrideHelp" : "calorieOverrideActive")}</small>
        <FieldError error={error} path={["calories"]} />
      </div>
      <label>{t("servings")}<input type="number" min="0.01" step="any" value={recipe.servings ?? ""}
        onChange={event => update({ ...recipe, servings: numeric(event.target.value) })} /></label>
      <label>{t("difficulty")}<select value={recipe.difficulty ?? ""} onChange={event => update({ ...recipe, difficulty: numeric(event.target.value) })}>
        <option value="">{t("unknown")}</option>
        {[1, 2, 3, 4, 5].map(level => <option value={level} key={level}>{t("ratingOption", { value: level })}</option>)}
      </select></label>
    </div>
    <section className="field-section">
      <h3>{t("origin")}</h3>
      <div className="form-grid">
        <label>{t("country")}<select aria-label={t("country")} value={origin.country ?? ""}
          onChange={event => changeOrigin({ country: optional(event.target.value) })}>
          <option value="">{t("unknown")}</option>
          {origin.country && !options?.countries.some(option => option.code === origin.country) &&
            <option value={origin.country}>{country(origin.country)}</option>}
          {options?.countries.map(option => <option value={option.code} key={option.code}>{country(option.code, option.name)}</option>)}
        </select></label>
        <label>{t("region")}<input list={regionListId} value={origin.region ?? ""} placeholder={t("chooseRegion")}
          onChange={event => changeOrigin({ region: optional(event.target.value) })} /></label>
        <datalist id={regionListId}>
          {origin.country && artwork?.regions[origin.country]?.map(region => <option value={region} key={region} />)}
        </datalist>
      </div>
      {otherOrigins.length > 0 && <p className="muted">{t("alsoRecorded", { origins: otherOrigins.map(item =>
        [item.region, item.country && country(item.country, options?.countries.find(option => option.code === item.country)?.name)]
          .filter(Boolean).join(", ") || t("unknown")).join(" · ") })}</p>}
      <FieldError error={error} path={["origins"]} />
    </section>
    <section className="field-section">
      <h3>{t("dietaryDeclarations")}</h3>
      <div className="form-grid">
        {dietaryFields.map(field => <label key={field}>{t(field)}
          <select aria-label={t(field)} value={recipe.dietary[field] === null ? "" : String(recipe.dietary[field])}
            onChange={event => update(withDietary(recipe, field, truth(event.target.value), artwork?.dietary_icons[field]))}>
            <option value="">{t("unknown")}</option><option value="true">{t("yes")}</option><option value="false">{t("no")}</option>
          </select>
        </label>)}
      </div>
    </section>
    <details className="more-fields">
      <summary>{t("additionalDetails")}</summary>
      <div className="form-stack">
        <div className="form-grid">
          <label>{t("recipeLanguage")}<input value={recipe.language ?? ""} placeholder="en"
            onChange={event => update({ ...recipe, language: optional(event.target.value) })} /></label>
          <label>{t("filenameSlug")}<input value={recipe.slug ?? ""} placeholder={t("generatedSlug")}
            onChange={event => update({ ...recipe, slug: optional(event.target.value) })} /></label>
          <label>{t("yield")}<input value={recipe.yield ?? ""} onChange={event => update({ ...recipe, yield: optional(event.target.value) })} /></label>
          <label>{t("sourceType")}<select value={recipe.source.type} onChange={event => source({ type: event.target.value as Source["type"] })}>
            {sourceTypes.map(type => <option value={type} key={type}>{t(type)}</option>)}
          </select></label>
          <label>{t("sourceAuthor")}<input value={recipe.source.author ?? ""} onChange={event => source({ author: optional(event.target.value) })} /></label>
          <label>{t("sourceUrl")}<input type="url" value={recipe.source.url ?? ""} onChange={event => source({ url: optional(event.target.value) })} /></label>
          <label>{t("sourceFilename")}<input value={recipe.source.file ?? ""} onChange={event => source({ file: optional(event.target.value) })} /></label>
          <label>{t("sourceRights")}<input value={recipe.source.rights ?? ""} onChange={event => source({ rights: optional(event.target.value) })} /></label>
          <label>{t("slide")}<input type="number" min="1" step="1" value={recipe.source.slide ?? ""}
            onChange={event => source({ slide: numeric(event.target.value) })} /></label>
          <label>{t("page")}<input type="number" min="1" step="1" value={recipe.source.page ?? ""}
            onChange={event => source({ page: numeric(event.target.value) ?? undefined })} /></label>
          <label>{t("cardOnPage")}<input type="number" min="1" max="3" step="1" value={recipe.source.card ?? ""}
            onChange={event => source({ card: numeric(event.target.value) ?? undefined })} /></label>
        </div>
        <ListText title={t("alternativeNamesLines")} multiline values={recipe.alternative_names}
          onChange={alternative_names => update({ ...recipe, alternative_names })} />
        <ListText title={t("notesLines")} multiline values={recipe.notes} onChange={notes => update({ ...recipe, notes })} />
        <label>{t("originalSourceText")}<textarea rows={3} value={recipe.source.raw_text ?? ""}
          onChange={event => source({ raw_text: optional(event.target.value) })} /></label>
      </div>
    </details>
  </div>;
}

const blankIngredient: Ingredient = { name: null, quantity: null, original_text: "", print_mode: "measured", group: null, optional: null };
const blankInstruction: Instruction = { text: "", group: null };

function RecipeRows<Row>({ title, addLabel, rowLabel, field, rows, blank, printedText, collapsedValue, onChange, error, children }: {
  title: MessageKey; addLabel: MessageKey; rowLabel: MessageKey; field: "ingredients" | "instructions"; rows: Row[]; blank: Row;
  printedText: (row: Row) => string; onChange: (rows: Row[]) => void; error: unknown;
  collapsedValue?: (index: number) => string;
  children: (row: Row, change: (patch: Partial<Row>) => void, autoFocus: boolean, index: number) => ReactNode;
}) {
  const { t, language } = useLanguage();
  const [editors, setEditors] = useState(() => rows.map(() => ({
    key: crypto.randomUUID(), open: false, autoFocus: false,
  })));

  function addRow(index = rows.length) {
    const key = crypto.randomUUID();
    setEditors(current => [...current.slice(0, index), { key, open: true, autoFocus: true }, ...current.slice(index)]);
    onChange([...rows.slice(0, index), blank, ...rows.slice(index)]);
  }

  function toggleRow(index: number) {
    setEditors(current => current.map((editor, position) =>
      position === index ? { ...editor, open: !editor.open, autoFocus: false } : editor,
    ));
  }

  function moveRow(from: number, to: number) {
    setEditors(current => moved(current, from, to));
    onChange(moved(rows, from, to));
  }

  function removeRow(index: number) {
    setEditors(current => current.filter((_, position) => position !== index));
    onChange(rows.filter((_, position) => position !== index));
  }

  return <div className="recipe-row-list" data-field={field}>
    <div className="section-heading recipe-row-toolbar">
      <h3>{t(title)}</h3>
      <button type="button" className="button small" onClick={() => addRow()}><Plus size={15} />{t(addLabel)}</button>
    </div>
    {rows.map((row, index) => {
      const { key, open, autoFocus } = editors[index];
      const name = t(rowLabel, { index: index + 1 });
      const panel = "recipe-row-" + key;
      const summaryValue = !open ? collapsedValue?.(index) : undefined;
      const change = (patch: Partial<Row>) => onChange(rows.map((item, position) => position === index ? { ...item, ...patch } : item));
      return <Fragment key={key}>
        {field === "instructions" && <div className="recipe-step-insert">
          <button type="button" className="recipe-step-insert-button" aria-label={t("insertStep", { index: index + 1 })}
            title={t("insertStep", { index: index + 1 })} onClick={() => addRow(index)}>
            <Plus size={16} aria-hidden="true" />
          </button>
        </div>}
        <div className="recipe-edit-row">
          <div className="recipe-row-header">
            <button type="button" className="recipe-row-summary" aria-expanded={open} aria-controls={panel}
              aria-labelledby={panel + "-label"}
              aria-describedby={summaryValue ? panel + "-value" : undefined}
              onClick={() => toggleRow(index)}>
              <ChevronRight size={16} aria-hidden="true" />
              <span><span id={panel + "-label"} className="recipe-row-text">{printedText(row) || name}</span>
                {summaryValue && <> <span id={panel + "-value"}
                  className={field === "instructions" ? "recipe-row-timer-summary" : "recipe-row-nutrition"}>
                  {field === "instructions" && <Timer size={14} aria-hidden="true" />}{summaryValue}
                </span></>}
              </span>
            </button>
            <MoveButtons index={index} total={rows.length} name={name.toLocaleLowerCase(language)}
              onMove={moveRow} onRemove={() => removeRow(index)} />
          </div>
          <div id={panel} className="recipe-row-fields" hidden={!open}>
            {open && children(row, change, autoFocus, index)}
          </div>
          <FieldError error={error} path={[field, index]} />
        </div>
      </Fragment>;
    })}
  </div>;
}

const calorieIssues = {
  unlinked: "calorieLinkFood", missing_food: null, missing_energy: "calorieMissingEnergy",
  quantity: "calorieNeedsAmount", unit: "calorieNeedsMass", density: "calorieNeedsDensity",
} as const;

const ingredientMacros = ["protein_g", "total_fat_g", "total_carbohydrate_g"] as const;

export function RecipeIngredients({ recipe, update, error, calories }: RecipeFieldsProps & { calories: CalorieState }) {
  const { t, language, quantity, number, smallNumber } = useLanguage();
  const printId = useId();
  const [catalogRevision, setCatalogRevision] = useState(0);
  const catalog = useResource<{ items: FoodRow[] }>("/nutrition", catalogRevision);
  const refreshCatalog = useCallback(() => setCatalogRevision(revision => revision + 1), []);
  useEffect(() => {
    window.addEventListener("focus", refreshCatalog);
    return () => window.removeEventListener("focus", refreshCatalog);
  }, [refreshCatalog]);

  function rowCalories(index: number) {
    const amount = calories.data?.ingredients[index]?.amount;
    return amount ? t("caloriesValue", { value: nutrientText(amount, "kcal", quantity) })
      : t(calories.pending ? "calculatingCalories" : calories.failed ? "calorieCalculationUnavailable" : "caloriesPending");
  }
  function rowNutrition(index: number) {
    const energy = rowCalories(index);
    const amounts = calories.data?.nutrition.ingredient_amounts[index];
    if (!amounts) return energy;
    const macros = ingredientMacros.map(field => macroAmountText(field, amounts[field], { t, number }));
    return [energy, ...macros].join(" · ");
  }
  return <RecipeRows title="ingredients" addLabel="addIngredient" rowLabel="ingredientNumber" field="ingredients" rows={recipe.ingredients} blank={blankIngredient}
      printedText={row => row.original_text} collapsedValue={rowNutrition}
      onChange={ingredients => update({ ...recipe, ingredients })} error={error}>
      {(row, change, autoFocus, index) => {
        const kcal = calories.data?.ingredients[index];
        const grams = kcal?.grams;
        const recordedUnit = measurementUnit(row.unit);
        const legacyWeight = (recordedUnit === "mg" || recordedUnit === "kg") && grams && !row.grams_override;
        const unit = legacyWeight ? "g" : recordedUnit;
        const measured = legacyWeight ? (typeof row.quantity === "number" ? grams.min : grams) : row.quantity;
        const range = typeof measured === "object" ? measured : null;
        const foods = (catalog.data ?? catalog.lastData)?.items;
        const selectedFood = foods?.find(food => food.id === row.food_id);
        const units = [...new Set(["g", ...Object.keys(selectedFood?.grams_per_unit ?? {}), ...recipeUnits, unit])];
        const explanation = kcal?.issue ? calorieIssues[kcal.issue] : undefined;
        const generated = generatedIngredientLine(row, recipe.language);
        const weightLine = generatedWeightLine(row, grams, recipe.language);
        const printMode = row.print_mode === undefined && (!row.original_text.trim() || row.original_text === generated)
          ? "measured" : row.print_mode;
        const printFieldId = `${printId}-${index}`;

        function measure(patch: Partial<Ingredient>, autoText = printMode === "measured") {
          const next = { ...row, ...patch };
          if (printMode === "weight") change({ ...patch, original_text: "" });
          else if (autoText) change({ ...patch, original_text: generatedIngredientLine(next, recipe.language) });
          else if (patch.quantity !== undefined && isCountUnit(measurementUnit(next.unit))) {
            change({ ...patch, original_text: updatedCountLine(next, recipe.language) });
          } else change(patch);
        }

        function setAmount(value: Ingredient["quantity"]) {
          measure({ quantity: value, unit: unit === "g" ? undefined : unit,
            ...(unit === "g" ? { grams_override: undefined } : {}) });
        }

        function setUnit(next: string) {
          const nextAmount = next === "g" && grams ? (grams.min === grams.max ? grams.min : grams) : null;
          measure({ quantity: nextAmount, unit: next === "g" ? undefined : next, grams_override: undefined });
        }

        const override = row.grams_override;
        const overrideRange = typeof override === "object" && override !== null ? override : null;
        const minimumOverride = overrideRange?.min ?? (typeof override === "number" ? override : null);
        const maximumOverride = overrideRange?.max ?? (typeof override === "number" ? override : null);
        const showWeight = unit !== "g" || override != null;
        function setOverrideRange(min: number | null, max: number | null) {
          measure({ grams_override: min === null && max === null ? null : { min, max } });
        }

        return <>
          <RecipeFoodField ingredient={row} catalog={{
            foods, pending: catalog.pending,
            error: catalog.error, refresh: refreshCatalog,
          }} onPick={food => measure({ name: food.name, food_id: food.id },
            row.print_mode === "measured" || (row.print_mode === undefined && !row.original_text.trim()))} />
          <div className="ingredient-print">
            <div className="ingredient-print-heading">
              <label htmlFor={printFieldId}>{t("ingredientPrint")}</label>
              <div className="ingredient-line-actions">
                <button type="button" className="button small" aria-pressed={printMode === "measured"} disabled={!generated}
                  onClick={() => change({ print_mode: "measured", original_text: generated })}>{t("generateIngredientLine")}</button>
                <button type="button" className="button small" aria-pressed={printMode === "weight"} disabled={!weightLine}
                  title={!weightLine && !calories.pending ? t("weightPrintUnavailable") : undefined}
                  onClick={() => change({ print_mode: "weight", original_text: weightLine })}>{t("generateWeightLine")}</button>
              </div>
            </div>
            <textarea id={printFieldId} rows={2} autoFocus={autoFocus} value={row.original_text}
              placeholder={printMode === "weight" && !weightLine && !calories.pending ? t("weightPrintUnavailable") : undefined}
              onChange={event => change({ original_text: event.target.value, print_mode: null })} />
          </div>
          <div className="ingredient-fields-grid">
            <label>{t("measurementUnit")}<select aria-label={t("measurementUnit")} value={unit} onChange={event => setUnit(event.target.value)}>
              {units.map(value => <option value={value} key={value}>{unitLabel(value, language)}</option>)}
            </select></label>
            {!range && <label>{t(unit === "g" ? "amountGrams" : "amount")}<input type="number" min="0" step="any" value={typeof measured === "number" ? measured : ""}
              onChange={event => setAmount(numeric(event.target.value))} /></label>}
            <label>{t("quantityFormat")}<select aria-label={t("quantityFormat")} value={range ? "range" : "amount"} onChange={event =>
              setAmount(event.target.value === "range" ? { min: null, max: null } : null)}>
              <option value="amount">{t("singleAmount")}</option><option value="range">{t("range")}</option>
            </select></label>
            {range && <>
              <label>{t(unit === "g" ? "minimumGrams" : "minimumAmount")}<input type="number" step="any" min="0" value={range.min ?? ""}
                onChange={event => setAmount({ min: numeric(event.target.value), max: range.max })} /></label>
              <label>{t(unit === "g" ? "maximumGrams" : "maximumAmount")}<input type="number" step="any" min="0" value={range.max ?? ""}
                onChange={event => setAmount({ min: range.min, max: numeric(event.target.value) })} /></label>
            </>}
          </div>
          <div className="ingredient-fields-grid">
            <label>{t("group")}<input value={row.group ?? ""} onChange={event => change({ group: optional(event.target.value) })} /></label>
            <label>{t("optional")}<select aria-label={t("optional")} value={row.optional === null ? "" : String(row.optional)}
              onChange={event => change({ optional: truth(event.target.value) })}>
              <option value="">{t("unknown")}</option><option value="true">{t("yes")}</option><option value="false">{t("no")}</option>
            </select></label>
            {showWeight && (range || overrideRange ? <>
              <label>{t("minimumWeightOverride")}<input type="number" min="0" step="any" value={minimumOverride ?? ""}
                onChange={event => setOverrideRange(numeric(event.target.value), maximumOverride)} /></label>
              <label>{t("maximumWeightOverride")}<input type="number" min="0" step="any" value={maximumOverride ?? ""}
                onChange={event => setOverrideRange(minimumOverride, numeric(event.target.value))} /></label>
            </> : <label>{t("weightOverride")}<input type="number" min="0" step="any" value={typeof override === "number" ? override : ""}
              placeholder={t("automatic")} onChange={event => measure({ grams_override: numeric(event.target.value) })} /></label>)}
          </div>
          {showWeight && <small className="muted">{t("weightOverrideHelp")}</small>}
          <div className="recipe-row-calories">
            {showWeight && <div className="ingredient-readout">
              <span>{t("ingredientWeight")}</span>
              <output aria-label={t("ingredientWeight")}>{grams ? `${rangeText(grams, smallNumber)} g` : "—"}</output>
              <span>{t(override == null ? "automaticWeight" : "manualWeight")}</span>
            </div>}
            <div className="ingredient-readout">
              <span>{t("ingredientCalories")}</span>
              <output aria-label={t("ingredientCalories")}>{rowCalories(index)}</output>
            </div>
            {explanation && <small className="muted">{t(explanation)}</small>}
          </div>
        </>;
      }}
    </RecipeRows>;
}

function RecipeStepTimers({ timers, onChange }: { timers: InstructionTimer[]; onChange: (timers: InstructionTimer[]) => void }) {
  const { t } = useLanguage();
  const [editing, setEditing] = useState<number | "new">();
  const addButton = useRef<HTMLButtonElement>(null);

  function closeForm() {
    setEditing(undefined);
    requestAnimationFrame(() => addButton.current?.focus());
  }

  const form = editing !== undefined && <TimerForm key={editing}
    initial={editing === "new" ? undefined : timers[editing]}
    action={editing === "new" ? "cookingAddTimer" : "cookingApplyTimer"}
    onSubmit={timer => {
      onChange(editing === "new" ? [...timers, timer] : timers.map((item, index) => index === editing ? timer : item));
      closeForm();
    }} onCancel={closeForm} />;

  return <section className="recipe-step-timers" aria-label={t("cookingTimers")}>
    <div className="section-heading">
      <h4>{t("cookingTimers")}</h4>
      <button type="button" className="button small" ref={addButton} disabled={editing !== undefined}
        onClick={() => setEditing("new")}><Plus size={15} aria-hidden="true" />{t("cookingAddTimer")}</button>
    </div>
    {timers.map((timer, index) => {
      const name = timer.name || t("cookingTimerNumber", { index: index + 1 });
      return <Fragment key={index}>
        <div className="recipe-step-timer-row">
          <span><Timer size={16} aria-hidden="true" />{name}</span>
          <strong>{formatTimerDuration(timer.duration_seconds)}</strong>
          <div className="row-actions">
            <button type="button" className="icon-button" disabled={editing !== undefined}
              aria-label={t("cookingEditTimer", { name })} title={t("cookingEditTimer", { name })}
              onClick={() => setEditing(index)}><Pencil size={15} aria-hidden="true" /></button>
            <button type="button" className="icon-button remove" disabled={editing !== undefined}
              aria-label={t("removeNamed", { name })} title={t("removeNamed", { name })}
              onClick={() => onChange(timers.filter((_, position) => position !== index))}><X size={16} aria-hidden="true" /></button>
          </div>
        </div>
        {editing === index && form}
      </Fragment>;
    })}
    {editing === "new" && form}
  </section>;
}

export function RecipeMethod({ recipe, update, error }: RecipeFieldsProps) {
  const { t } = useLanguage();
  return <RecipeRows title="method" addLabel="addStep" rowLabel="stepNumber" field="instructions" rows={recipe.instructions} blank={blankInstruction}
    printedText={row => row.text} collapsedValue={index => {
      const timers = recipe.instructions[index].timers ?? [];
      return timers.length === 1 ? formatTimerDuration(timers[0].duration_seconds) :
        timers.length > 1 ? t("cookingTimerCount", { count: timers.length }) : "";
    }} onChange={instructions => update({ ...recipe, instructions })} error={error}>
    {(row, change, autoFocus) => <>
      <label>{t("instruction")}<textarea aria-label={t("instruction")} rows={3} autoFocus={autoFocus} value={row.text}
        onChange={event => change({ text: event.target.value })} /></label>
      <RecipeStepTimers timers={row.timers ?? []} onChange={timers => change({ timers: timers.length ? timers : undefined })} />
      <label>{t("group")}<input value={row.group ?? ""} onChange={event => change({ group: optional(event.target.value) })} /></label>
    </>}
  </RecipeRows>;
}

export function RecipeArtwork({ recipe, update, artwork, onAssetsChanged }: ArtworkFieldsProps & { onAssetsChanged: () => void }) {
  const { t, language } = useLanguage();
  const [chooser, setChooser] = useState<"photo" | "icon">();
  const [addingFlag, setAddingFlag] = useState(false);
  const photo = recipe.images[0];
  const icons = recipe.icons ?? [];
  const badges = dietaryFields.flatMap(field => {
    const id = artwork?.dietary_icons[field];
    return id && recipe.dietary[field] === true && !icons.includes(id) ? [id] : [];
  });
  const displayOrder = [...icons, ...badges];

  function select(asset: Asset) {
    if (chooser === "icon") {
      if (asset.dietary_field) {
        update(withDietary(recipe, asset.dietary_field, true, asset.id));
        if (artwork?.dietary_icons[asset.dietary_field] !== asset.id) onAssetsChanged();
      } else if (!icons.includes(asset.id)) {
        update({ ...recipe, icons: [...icons, asset.id] });
      }
    } else {
      const alias = asset.variants["portrait-v1"]?.path.split("/").at(-1)?.replace(/\.[^.]+$/, "");
      if (!photo || (photo.asset_id !== asset.id && photo.asset_id !== alias)) {
        update({ ...recipe, images: [{ asset_id: asset.id, alt_text: null }] });
      } else {
        onAssetsChanged();
      }
    }
    setChooser(undefined);
  }
  return <div className="form-stack repeat-list">
    <div className="section-heading"><h3>{t("photo")}</h3>
      <button type="button" className="button small" onClick={() => setChooser("photo")}>
        {photo ? t("changePhoto") : <><Plus size={15} />{t("addPhoto")}</>}
      </button>
    </div>
    {photo && <div className="repeat-row">
      <div className="section-heading"><Thumbnail id={photo.asset_id} />
        <button type="button" className="icon-button remove" aria-label={t("removePhoto")}
          onClick={() => update({ ...recipe, images: [] })}><X size={16} /></button></div>
      <label>{t("altText")}<input value={photo.alt_text ?? ""} onChange={event => update({ ...recipe,
        images: [{ ...photo, alt_text: optional(event.target.value) }],
      })} /></label>
    </div>}
    <div className="section-heading"><h3>{t("attachedIcons")}</h3><button className="button small" type="button"
      onClick={() => setChooser("icon")}><Plus size={15} />{t("addIcon")}</button></div>
    <p className="muted">{t("dietaryBadgeHelp")}</p>
    {displayOrder.map((icon, index) => {
      const field = dietaryFields.find(key => artwork?.dietary_icons[key] === icon);
      const name = field ? t(field) : t("iconNumber", { index: index + 1 });
      function remove() {
        if (field && recipe.dietary[field] === true) update(withDietary(recipe, field, null, icon));
        else update({ ...recipe, icons: icons.filter(id => id !== icon) });
      }
      return <div className="artwork-line" key={icon}>
        <Thumbnail id={icon} />
        <Link to={"/assets?kind=icon&asset=" + encodeURIComponent(icon)}>{name}</Link>
        {field && recipe.dietary[field] === false && <span className="muted">{t("hiddenOnCard")}</span>}
        <MoveButtons index={index} total={displayOrder.length} name={field ? name : name.toLocaleLowerCase(language)}
          onMove={(from, to) => update({ ...recipe, icons: moved(displayOrder, from, to) })} onRemove={remove} />
      </div>;
    })}
    <section className="field-section flag-assets">
      <h3>{t("flagAssets")}</h3>
      <p className="muted">{t("flagAssetsHelp")}</p>
      <button className="button small" type="button" onClick={() => setAddingFlag(true)}><Plus size={15} />{t("addFlagToAssets")}</button>
    </section>
    {chooser && <AssetChooser kind={chooser} onSelect={select} onClose={() => setChooser(undefined)} />}
    {addingFlag && <AssetImport kind="flag" initialOrigin={recipe.origins[0]} onClose={() => setAddingFlag(false)}
      onImported={() => { setAddingFlag(false); onAssetsChanged(); }} />}
  </div>;
}
