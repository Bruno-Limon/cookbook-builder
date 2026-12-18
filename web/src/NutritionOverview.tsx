import { ArrowDown, ArrowUp, Bean, Check, CircleAlert, Droplet, Flame, Minus, Sprout, Wheat } from "lucide-react";
import { useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type SyntheticEvent } from "react";
import type { DietReport, PreviewNutrition, Reference, UpperLimit } from "./types";
import {
  groupTitles, nutrientKey, nutrientLabel, nutrientText, nutrientUnit, rangeText,
  type AmountRange, type FoodFields, type NutrientGroup, type NutrientTotals, type RecipeNutrition,
} from "./foodCatalog";
import { useLanguage, type Localizer, type Translate } from "./i18n";
import { NutrientBreakdown, type BreakdownSelection } from "./NutrientBreakdown";
import { TabBar } from "./ui";
import "./diet-planner.css";

export const groups = Object.entries(groupTitles) as [NutrientGroup, (typeof groupTitles)[NutrientGroup]][];
export const hiddenPlannerNutrients = new Set([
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
export const msPerDay = 86_400_000;

export function plannerNutrients(fields: FoodFields, group: NutrientGroup) {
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

export function ReferenceCaption({ reference }: { reference: Reference }) {
  const { t } = useLanguage();
  return <>{referenceLabel(reference, t)}{reference.source && <> · <a href={reference.source.url}
    target="_blank" rel="noreferrer">{reference.source.name}</a></>}</>;
}

function referenceNumber(reference: Reference | undefined, { number, language }: Localizer) {
  return reference?.kind === "custom" ? new Intl.NumberFormat(language, { maximumSignificantDigits: 12 }).format : number;
}

export function dailyAmount(reference: Reference, unit: string, locale: Localizer, days = 1) {
  const number = referenceNumber(reference, locale);
  const format = (value: number) => nutrientText(value, unit, number);
  if (reference.high === null) return format(reference.low * days) + " " + unit;
  if (reference.kind === "avoid") return format(reference.high * days) + " " + unit;
  if (reference.low === 0) return "≤ " + format(reference.high * days) + " " + unit;
  const divider = reference.kind === "ai_cdrr" ? " / " : "–";
  return format(reference.low * days) + divider + format(reference.high * days) + " " + unit;
}

export function UpperLimitCaption({ limit, unit, days = 1 }: { limit: UpperLimit; unit: string; days?: number }) {
  const { number, t } = useLanguage();
  const periodDays = limit.scope === "total" ? days : 1;
  const amount = `${nutrientText(limit.amount * periodDays, unit, number)} ${unit}`;
  return <small className="muted diet-upper-limit">
    {periodDays > 1 ? `${t("plannerUpperLimitPeriod")} ${amount}` : `UL ${t("plannerAmountPerDay", { amount })}`}
    {limit.scope !== "total" && <> · {t(upperLimitScopes[limit.scope])}</>}
    {" · "}<a href={limit.source.url} target="_blank" rel="noreferrer">{limit.source.name}</a>
  </small>;
}

function totalUpperLimit(limit: UpperLimit | undefined, days: number) {
  return limit?.scope === "total" ? limit.amount * days : undefined;
}

function progressState(amount: AmountRange | null, reference: Reference | undefined, basisDays: number,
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

type DisplayedAmount = { amount: AmountRange | null; incomplete: boolean };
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

function projectionBounds(current: AmountRange | null, added: AmountRange | null, projected: AmountRange | null) {
  const currentMax = current?.max ?? 0;
  const projectedMax = Math.max(currentMax, projected?.max ?? 0);
  return { currentMax, projectedMax, previewMin: Math.min(projectedMax, currentMax + (added?.min ?? 0)) };
}

function ReferenceBar({ amount, reference, upperLimit, basisDays, state, incomplete, unit, addition }: {
  amount: AmountRange | null; reference?: Reference; upperLimit?: UpperLimit; basisDays: number; unit: string;
  state: ReturnType<typeof progressState>; incomplete: boolean; addition?: NutritionAddition;
}) {
  const locale = useLanguage();
  const { t, number } = locale;
  const tooltip = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<{ key: string; anchor: HTMLButtonElement }>();
  const formatReference = referenceNumber(reference, locale);
  const low = (reference?.low ?? 0) * basisDays;
  const high = (reference?.high ?? reference?.low ?? 0) * basisDays;
  const limit = totalUpperLimit(upperLimit, basisDays);
  const projected = addition?.projected.amount ?? null;
  const { currentMax, projectedMax, previewMin } = projectionBounds(amount, addition?.added.amount ?? null, projected);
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
    text: `${nutrientText(amount, unit, number)} ${unit}`, style: { width: fillWidth },
  }] : [];
  const projection = projected && projectedMax > currentMax ? [{
    key: "preview", label: t("plannerProjectedTotal"),
    text: `${nutrientText(projected, unit, number)} ${unit}`, style: { insetInlineStart: previewStart, width: previewWidth },
  }] : [];
  const ticks = marks.map(({ value, label, isUpperLimit }) => ({
    key: label, label, isUpperLimit, text: `${nutrientText(value, unit, formatReference)} ${unit}`, style: { insetInlineStart: percent(value) + "%" },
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

function referenceShare(amount: AmountRange | null, reference: Reference | undefined, days: number) {
  const dailyTarget = reference?.low || reference?.high;
  if (!amount || !dailyTarget) return null;
  return { min: amount.min / days / dailyTarget, max: amount.max / days / dailyTarget };
}

function PreviewDelta({ added, unit }: { added: DisplayedAmount; unit: string }) {
  const { t, smallNumber } = useLanguage();
  return <span className="diet-preview-extra" data-unknown={!added.amount || undefined}>
    + {added.amount ? `${nutrientText(added.amount, unit, smallNumber)} ${unit}` : "—"}
    {added.amount && added.incomplete && ` · ${t("recipeNutritionPartial")}`}
  </span>;
}

type NutritionOverviewProps = { fields: FoodFields } & (
  { report: DietReport; perDay: boolean; breakdown: BreakdownSelection; preview?: PreviewNutrition; previewing?: boolean }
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
  const { t, number, smallNumber, language } = locale;
  const heading = useId();
  const [group, setGroup] = useState<NutrientGroup>("composition");
  const reportDays = report?.days ?? 1;
  const days = perDay ? 1 : reportDays;
  const divisor = perDay ? reportDays : 1;
  const formatNumber = planner ? number : smallNumber;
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
          const projected = addition?.projected.amount;
          const projectedValue = projected && nutrientText(projected, unit, smallNumber);
          return <article key={key} aria-label={name}
            className={"diet-overview-card" + (key === "energy_kcal" ? " diet-overview-energy" : "")}
            data-state={state} data-incomplete={incomplete || undefined}>
            <div className="diet-overview-card-title"><span><Icon size={18} aria-hidden="true" /></span><h3>{name}</h3></div>
            <p className="diet-overview-value">
              <span className="diet-overview-actual">{amount ? <>
                <strong>{nutrientText(amount, unit, formatNumber)}</strong> <span>{unit}</span>
              </> : <strong>—</strong>}</span>
              {projectedValue && <span className="diet-overview-projected" aria-label={`${t("plannerProjectedTotal")} ${projectedValue} ${unit}`}>
                <strong>{projectedValue}</strong> <span>{unit}</span>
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
            if (!planner) return <li key={key} className="diet-overview-nutrient">
              <strong>{name}</strong>
              <span>{amount ? `${nutrientText(amount, unit, formatNumber)} ${unit}` : "—"}</span>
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
            const { currentMax, projectedMax, previewMin } = projectionBounds(share, addedShare, projectedShare);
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
            const projectedText = projected ? `${nutrientText(projected, unit, smallNumber)} ${unit}` : undefined;
            const label = [name, share && rangeText(share, percentText), caption === status ? null : caption, status,
              projectedText && `${t("plannerProjectedTotal")} ${projectedText}${projectedShare ? ` · ${value}` : ""}`]
              .filter(Boolean).join(" · ");
            const caution = state === "above" || state === "aboveLimit" || state === "crossesLimit";
            const StatusIcon = progressIcons[state];
            return <li key={key}>
              <NutrientBreakdown key={report.start + "/" + report.end} {...breakdown} name={name} nutrient={nutrientKey(group, key)}
                hover={!planner.previewing}
                formatPercentage={amount => {
                  const dailyShare = referenceShare(amount, reference, 1);
                  return dailyShare ? rangeText(dailyShare, percentText) : "—";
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

export function NutritionChart({ fields, report, day, revision, onProfile, preview, previewing }: {
  fields: FoodFields; report: DietReport; day: string; revision: number; onProfile: () => void;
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
            const projectedText = projected && `${nutrientText(projected, unit, locale.number)} ${unit}`;
            const state = progressState(total.amount, reference, report.days, upperLimit);
            const status = progressLabels[state];
            const hasMark = reference || upperLimit?.scope === "total";
            return <tr key={key}>
              <th scope="row">{name}</th>
              <td><NutrientBreakdown key={report.start + "/" + report.end} {...breakdown}
                amount={amount} nutrient={fullKey} name={name} unit={unit} hover={!previewing} />
              {projectedText && <span className="diet-projected-amount" aria-label={`${t("plannerProjectedTotal")} ${projectedText}`}>
                {projectedText}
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

