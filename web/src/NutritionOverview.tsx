import { ArrowDown, ArrowUp, Bean, Check, CircleAlert, Droplet, Flame, Minus, Sprout, Wheat } from "lucide-react";
import { useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type SyntheticEvent } from "react";
import type { DietReport, Period, Reference, UpperLimit } from "./types";
import {
  groupTitles, nutrientKey, nutrientLabel, nutrientText, nutrientUnit, rangeText,
  type AmountRange, type FoodFields, type NutrientGroup, type RecipeNutrition,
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
const hiddenPlannerChartNutrients = new Set([
  "fatty_acids.oleic_acid_g", "fatty_acids.linoleic_acid_g", "fatty_acids.ala_g",
]);
const referenceKinds = { rda: "RDA", ai: "AI", amdr: "AMDR", ai_cdrr: "AI / CDRR", pri: "PRI" };
const upperLimitScopes = {
  preformed_vitamin_a: "plannerLimitPreformedA",
  supplemental_alpha_tocopherol: "plannerLimitSupplementalE",
  synthetic_niacin: "plannerLimitSyntheticNiacin",
  folic_acid: "plannerLimitFolicAcid",
  supplemental_magnesium: "plannerLimitSupplementalMagnesium",
} as const;
export const overviewMacros = [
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

function chartNutrients(fields: FoodFields, group: NutrientGroup, planner = false) {
  return plannerNutrients(fields, group).filter(key => key !== "water_g" &&
    (!planner || !hiddenPlannerChartNutrients.has(nutrientKey(group, key))));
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

type NutrientSegment = {
  id: string; name: string; color: string; amount: AmountRange; incomplete: boolean;
  start: number; solidEnd: number; end: number;
};

function nutrientSegments(report: DietReport, breakdown: BreakdownSelection, key: string): NutrientSegment[] {
  if (!report.totals[key].amount) return [];
  const contributions = breakdown.kind === "weekly"
    ? breakdown.days.map(({ date, label, color }) => ({
      id: date, name: label, color, total: report.daily_totals[date]?.[key],
    }))
    : report.entries.map(({ meal, name }) => ({
      id: meal.id, name: name ?? "—", color: breakdown.colors[meal.id] ?? "var(--chart-unknown)",
      total: report.contributions?.[meal.id]?.[key],
    }));
  let start = 0;
  return contributions.flatMap(({ id, name, color, total }) => {
    if (!total) return [];
    const { amount } = total;
    if (!amount || amount.max === 0) return [];
    const segment = {
      id, name, color, amount, incomplete: total.missing_entries > 0,
      start, solidEnd: start + amount.min, end: start + amount.max,
    };
    start = segment.end;
    return [segment];
  });
}

function ReferenceBar({ amount, reference, upperLimit, basisDays, state, incomplete, unit, segments }: {
  amount: AmountRange | null; reference?: Reference; upperLimit?: UpperLimit; basisDays: number; unit: string;
  state: ReturnType<typeof progressState>; incomplete: boolean; segments: NutrientSegment[];
}) {
  const locale = useLanguage();
  const { t, number } = locale;
  const tooltip = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState<{ key: string; anchor: HTMLButtonElement }>();
  const formatReference = referenceNumber(reference, locale);
  const low = (reference?.low ?? 0) * basisDays;
  const high = (reference?.high ?? reference?.low ?? 0) * basisDays;
  const limit = totalUpperLimit(upperLimit, basisDays);
  const currentMax = amount?.max ?? 0;
  // Scale the intake and reference markers together, including amounts beyond the target.
  const lastMark = Math.max(high, limit ?? 0);
  const minimumScale = lastMark > 0 ? lastMark * 1.25 : reference || limit !== undefined ? 1 : 0;
  const end = Math.max(minimumScale, currentMax) || 1;
  const percent = (value: number) => Math.min(100, (value / end) * 100);
  const marks: { value: number; label: string; tone: "minimum" | "maximum" | "benchmark"; isUpperLimit?: boolean }[] = [];
  if (reference) {
    if (reference.high === null || reference.low > 0) marks.push({ value: low,
      label: reference.high === null ? t("plannerReference") : reference.kind === "ai_cdrr" ? "AI" : t("plannerReferenceMinimum"),
      tone: reference.kind === "benchmark" ? "benchmark" : "minimum",
    });
    if (reference.high !== null) marks.push({ value: high,
      label: reference.kind === "ai_cdrr" ? "CDRR" : t(reference.kind === "avoid" ? "plannerReference" : "plannerReferenceMaximum"),
      tone: "maximum",
    });
  }
  if (limit !== undefined) marks.push({ value: limit, isUpperLimit: true, tone: "maximum",
    label: t(basisDays > 1 ? "plannerUpperLimitPeriod" : "plannerUpperLimit"),
  });
  const segmentWidth = (start: number, end: number) => Math.max(0, percent(end) - percent(start)) + "%";
  const intake = segments.map(segment => ({
    key: segment.id, label: segment.name, kind: "entry",
    text: nutrientText(segment.amount, unit, number) + " " + unit +
      (segment.incomplete ? " · " + t("recipeNutritionPartial") : ""),
    style: { insetInlineStart: percent(segment.start) + "%", width: segmentWidth(segment.start, segment.end) },
  }));
  const ticks = marks.map(({ value, label, isUpperLimit, tone }) => ({
    key: label, label, isUpperLimit, tone, kind: "reference",
    text: `${nutrientText(value, unit, formatReference)} ${unit}`, style: { insetInlineStart: percent(value) + "%" },
  }));
  const points = [...intake, ...ticks];
  const activePoint = points.find(({ key }) => key === active?.key);
  const activeText = activePoint?.kind === "entry" ? `${activePoint.label} · ${activePoint.text}` : activePoint?.text;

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
    <div className="diet-track" data-state={state} data-incomplete={incomplete || undefined} aria-hidden="true">
      {segments.map(segment => {
        const style = { "--entry-color": segment.color, insetInlineStart: percent(segment.start) + "%" };
        return <span key={segment.id} className="diet-track-segment" data-incomplete={segment.incomplete || undefined}
          style={{ ...style, width: segmentWidth(segment.start, segment.end) } as CSSProperties}>
          <span className="diet-amount-max" />
          <span className="diet-amount-min" style={{ width: (segment.amount.min / segment.amount.max) * 100 + "%" }} />
        </span>;
      })}
    </div>
    {ticks.map(({ key, style, tone, isUpperLimit }) =>
      <span key={key} className="diet-target-mark" data-tone={tone} data-upper-limit={isUpperLimit} style={style} aria-hidden="true" />)}
    {points.map(({ key, label, text, style, kind }) => {
      const show = (event: SyntheticEvent<HTMLButtonElement>) => setActive({ key, anchor: event.currentTarget });
      const hide = () => setActive(current => current?.key === key ? undefined : current);
      return <button key={key} type="button"
        className={`diet-track-hit diet-track-${kind}-hit`}
        style={style} aria-label={`${label} ${text}`}
        onPointerEnter={show} onPointerLeave={hide} onFocus={show} onBlur={hide} />;
    })}
    <div ref={tooltip} popover="manual" role="tooltip" className="diet-track-tooltip">{activeText}</div>
  </div>;
}

function referenceShare(amount: AmountRange | null, reference: Reference | undefined, days: number) {
  const dailyTarget = reference?.low || reference?.high;
  if (!amount || !dailyTarget) return null;
  return { min: amount.min / days / dailyTarget, max: amount.max / days / dailyTarget };
}

function WheelSegments({ segments, start = 0, end }: { segments: NutrientSegment[]; start?: number; end: number }) {
  if (end <= start) return null;
  const percent = (value: number) => `${Math.max(0, Math.min(1, (value - start) / (end - start))) * 100}%`;
  return segments.filter(segment => segment.end > start && segment.start < end).map(segment =>
    <span key={segment.id} className="diet-overview-wheel-segment" data-incomplete={segment.incomplete || undefined}
      style={{
        "--entry-color": segment.color, "--arc-start": percent(segment.start),
        "--arc-min": percent(segment.solidEnd), "--arc-end": percent(segment.end),
      } as CSSProperties} />);
}

function wheelValueColor(state: ReturnType<typeof progressState>, share: AmountRange | null) {
  if (state === "met") return "var(--increase)";
  if (state === "above" || state === "aboveLimit" || state === "crossesLimit") return "var(--danger)";
  if (state === "overlaps") return "var(--accent-ink)";
  if (state === "below") {
    const proximity = Math.max(0, Math.min(1, share?.max ?? 0));
    return `color-mix(in srgb, var(--accent-ink) ${(1 - proximity) * 100}%, var(--increase))`;
  }
  return "var(--ink)";
}

type NutritionVisualsProps = {
  group: NutrientGroup; keys: string[]; hasIntake: boolean; onSelectGroup: (group: NutrientGroup) => void;
} & (
  { report: DietReport; breakdown: BreakdownSelection }
  | { recipe: RecipeNutrition }
);

function NutritionVisuals(props: NutritionVisualsProps) {
  const { group, keys, hasIntake, onSelectGroup } = props;
  const planner = "report" in props ? props : undefined;
  const report = planner?.report;
  const totals = "recipe" in props ? props.recipe.totals : props.report.totals;
  const manualEnergy = "recipe" in props && props.recipe.manual_energy;
  const locale = useLanguage();
  const { t, number, smallNumber, language } = locale;
  const days = report?.days ?? 1;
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
    const { amount } = total;
    const state = progressState(amount, reference, days, upperLimit);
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
    const segments = planner ? nutrientSegments(planner.report, planner.breakdown, fullKey) : [];
    return { amount, reference, upperLimit, state, status, incomplete, segments };
  }

  const macros = overviewMacros.map(([key, Icon, label]) => ({
    ...metric("composition", key), key, Icon, name: label ? t(label) : nutrientLabel(key, language), unit: nutrientUnit(key),
  }));
  const nutrients = keys
    .filter(key => key !== "caffeine_mg" && key !== "alcohol_g")
    .filter(key => planner || !overviewMacros.some(([macro]) => key === macro))
    .map(key => ({ ...metric(group, key), key, name: nutrientLabel(key, language) }));
  const showNote = [...macros, ...nutrients].some(item => item.incomplete || (!planner && !item.amount));
  return <>
    {hasIntake && <div className="diet-overview-macros">
      {macros.map(({ key, name, unit, Icon, amount, reference, upperLimit, state, status, incomplete, segments }) => {
        const StatusIcon = progressIcons[state];
        return <article key={key} aria-label={name}
          className={"diet-overview-card" + (key === "energy_kcal" ? " diet-overview-energy" : "")}
          data-state={state} data-incomplete={incomplete || undefined}>
          <div className="diet-overview-card-title"><span><Icon size={18} aria-hidden="true" /></span><h3>{name}</h3></div>
          <p className="diet-overview-value">
            <span className="diet-overview-actual">{amount ? <>
              <strong>{nutrientText(amount, unit, formatNumber)}</strong> <span>{unit}</span>
            </> : <strong>—</strong>}</span>
          </p>
          {planner && (amount || reference) && <ReferenceBar amount={amount} reference={reference} upperLimit={upperLimit}
            basisDays={days} state={state} incomplete={incomplete} unit={unit} segments={segments} />}
          {(status || reference) && <div className="diet-overview-card-footer">
            {status && <span className="diet-overview-status">{planner && <StatusIcon size={15} aria-hidden="true" />}{status}</span>}
            {reference && <span className="diet-overview-reference muted">
              {t("plannerReference")} {dailyAmount(reference, unit, locale, days)}
            </span>}
          </div>}
        </article>;
      })}
    </div>}
    <div className="diet-overview-progress">
      {(planner || hasIntake) && <TabBar selected={group} tabs={groups}
        name={planner ? "plannerNutrientGroups" : "plannerOverviewNutrientGroups"} onSelect={onSelectGroup} />}
      {hasIntake ? <ul className="diet-overview-nutrients">
        {nutrients.map(({ key, name, state, status, incomplete, amount, reference, segments }) => {
          const unit = nutrientUnit(key);
          if (!planner) return <li key={key} className="diet-overview-nutrient">
            <strong>{name}</strong>
            <span>{amount ? `${nutrientText(amount, unit, formatNumber)} ${unit}` : "—"}</span>
            {status && <small>{status}</small>}
          </li>;
          const { report, breakdown } = planner;
          const share = referenceShare(amount, reference, days);
          const lower = share ? percentText(share.min) : "—";
          const upper = share ? percentText(share.max) : lower;
          const ranged = lower !== upper;
          const referenceBasis = (reference?.low || reference?.high || 0) * days;
          const basis = referenceBasis || amount?.max || 0;
          const currentMax = amount?.max ?? 0;
          const overflowEnd = Math.max(2 * basis, currentMax);
          const hasOverflow = referenceBasis > 0 && currentMax > basis;
          const amountText = amount ? `${nutrientText(amount, unit, smallNumber)} ${unit}` : "—";
          const value = share ? (ranged ? `${lower}–${upper}` : lower) : amountText;
          const caption = !referenceBasis && currentMax > 0 ? t("plannerShareOfTotal")
            : share && reference?.low === 0 ? t("plannerOverviewOfMaximum")
            : reference?.kind === "benchmark" || reference?.kind === "avoid" ? referenceLabel(reference, t) : null;
          const label = [name, share ? rangeText(share, percentText) : amount && amountText, caption === status ? null : caption, status]
            .filter(Boolean).join(" · ");
          const caution = state === "above" || state === "aboveLimit" || state === "crossesLimit";
          const StatusIcon = progressIcons[state];
          return <li key={key}>
            <NutrientBreakdown key={report.start + "/" + report.end} selection={breakdown} name={name} nutrient={nutrientKey(group, key)}
              unit={unit}
              formatPercentage={amount => {
                const periodShare = referenceShare(amount, reference, report.days);
                if (periodShare) return rangeText(periodShare, percentText);
                const periodTotal = totals[nutrientKey(group, key)].amount?.max;
                return periodTotal ? rangeText({ min: amount.min / periodTotal, max: amount.max / periodTotal }, percentText) : undefined;
              }} trigger={{
                className: "diet-overview-nutrient", "aria-label": label,
                "data-state": state, "data-incomplete": incomplete || undefined,
                children: <>
                  <span className="diet-overview-wheel" aria-hidden="true">
                    <WheelSegments segments={segments} end={basis} />
                    <span className="diet-overview-wheel-value" data-range={ranged || undefined}
                      data-amount={!share && !!amount || undefined} style={{ color: wheelValueColor(state, share) }}>{value}</span>
                    {hasOverflow && <span className="diet-overview-wheel-overflow">
                      <WheelSegments segments={segments} start={basis} end={overflowEnd} />
                    </span>}
                    {caution && <StatusIcon className="diet-overview-wheel-alert" size={14} />}
                  </span>
                  <strong>{name}</strong>
                  {caption && <small>{caption}</small>}
                </>,
              }} />
          </li>;
        })}
      </ul> : <p className="muted">{t(planner ? "plannerOverviewEmpty" : "recipeNutritionEmpty")}</p>}
    </div>
    {hasIntake && showNote && <p className="diet-overview-partial muted">{t(planner ? "plannerOverviewPartial" : "recipeNutritionMissing")}</p>}
  </>;
}

export function NutritionOverview({ fields, recipe }: { fields: FoodFields; recipe: RecipeNutrition }) {
  const { t } = useLanguage();
  const heading = useId();
  const [group, setGroup] = useState<NutrientGroup>("composition");
  const hasIntake = Object.values(recipe.totals).some(total => total.amount !== null);
  return <section className="diet-overview" data-recipe aria-labelledby={heading}>
    <header className="diet-overview-header">
      <h2 id={heading}>{t("plannerOverview")}</h2>
      {hasIntake && <span className="diet-overview-period muted">{t("recipeNutritionTotal")}</span>}
    </header>
    <NutritionVisuals recipe={recipe} group={group} keys={chartNutrients(fields, group)} hasIntake={hasIntake} onSelectGroup={setGroup} />
  </section>;
}

export function NutritionChart({ fields, report, revision, onProfile, colors, dayColors, period, onPeriod }: {
  fields: FoodFields | undefined; report: DietReport | undefined; revision: number; onProfile: () => void;
  colors: Record<string, string>; dayColors: Record<string, string>; period: Period; onPeriod: (period: Period) => void;
}) {
  const locale = useLanguage();
  const { t, language } = locale;
  const [group, setGroup] = useState<NutrientGroup>("composition");
  let breakdown: BreakdownSelection | undefined;
  if (report && report.days > 1) {
    const format = new Intl.DateTimeFormat(language, { month: "short", day: "numeric", timeZone: "UTC" });
    const days = Object.keys(report.daily_totals).sort().map(date => ({
      date, label: format.format(new Date(date + "T00:00:00Z")), color: dayColors[date] ?? "var(--chart-unknown)",
      entries: report.entries.filter(({ meal }) => meal.date === date),
    }));
    breakdown = { kind: "weekly", report, days };
  } else if (report) {
    const format = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" });
    breakdown = { kind: "daily", date: report.start, label: format.format(new Date(report.start + "T00:00:00Z")), revision, colors };
  }
  const hasReferences = !!report && Object.keys(report.daily_references).length > 0;
  const rows = fields && report ? chartNutrients(fields, group, true).map(key => {
    const fullKey = nutrientKey(group, key);
    const reference = report.daily_references[fullKey];
    const upperLimit = report.daily_upper_limits[fullKey];
    return { key, fullKey, reference, upperLimit, total: report.totals[fullKey] };
  }) : [];
  return <section className="diet-overview diet-chart" aria-labelledby="diet-chart-heading">
    <header className="diet-chart-header">
      <h2 id="diet-chart-heading">{t("plannerNutrition")}</h2>
      <div className="diet-chart-controls">
        <label>{t("plannerPeriod")}<select value={period} onChange={event => onPeriod(event.target.value as Period)}>
          <option value="daily">{t("plannerDaily")}</option><option value="weekly">{t("plannerWeekly")}</option>
        </select></label>
      </div>
    </header>
    {report && fields && breakdown && <>
      {!hasReferences && <div className="diet-profile-prompt">
        <p>{t("plannerProfilePrompt")}</p><button className="text-button" type="button" onClick={onProfile}>{t("plannerProfile")}</button>
      </div>}
      <NutritionVisuals report={report} breakdown={breakdown}
        group={group} keys={rows.map(row => row.key)} hasIntake={report.entries.length > 0} onSelectGroup={setGroup} />
      {hasReferences && <p className="muted diet-chart-note">{t("plannerMarkerNote")}
        {report.days > 1 && rows.some(({ upperLimit }) => upperLimit?.scope === "total") && <> {t("plannerUpperLimitPeriodNote")}</>}
      </p>}
      <div className="table-scroll">
        <table className="diet-nutrients" aria-label={t(groupTitles[group])}>
          <thead><tr>
            <th scope="col">{t("plannerNutrient")}</th>
            <th scope="col">{t("plannerPeriodTotal")}</th>
            <th scope="col">{t("plannerReference")}</th>
            <th scope="col">{t("plannerProgress")}</th>
          </tr></thead>
          <tbody>{rows.map(({ key, fullKey, reference, upperLimit, total }) => {
            const name = nutrientLabel(key, language);
            const unit = nutrientUnit(key);
            const { amount } = total;
            const incomplete = total.missing_entries > 0;
            const segments = nutrientSegments(report, breakdown, fullKey);
            const state = progressState(amount, reference, report.days, upperLimit);
            const status = progressLabels[state];
            const hasBar = !!amount || !!reference || upperLimit?.scope === "total";
            return <tr key={key}>
              <th scope="row">{name}</th>
              <td><NutrientBreakdown key={report.start + "/" + report.end} selection={breakdown}
                amount={amount} nutrient={fullKey} name={name} unit={unit} />
              {incomplete && <small className="muted">{t("plannerPartialCount", { count: total.missing_entries })}</small>}</td>
              <td>
                {reference && <>{dailyAmount(reference, unit, locale, report.days)} <small className="muted"><ReferenceCaption reference={reference} /></small></>}
                {upperLimit && <UpperLimitCaption limit={upperLimit} unit={unit} days={report.days} />}
                {!reference && !upperLimit && "—"}
              </td>
              <td className="diet-graph-cell">{hasBar && <ReferenceBar amount={amount} reference={reference} upperLimit={upperLimit}
                  basisDays={report.days} state={state} incomplete={incomplete} unit={unit} segments={segments} />}
                {status ? <small data-state={state}>{t(status)}</small> : !hasBar && "—"}
              </td>
            </tr>;
          })}</tbody>
        </table>
      </div>
    </>}
  </section>;
}

