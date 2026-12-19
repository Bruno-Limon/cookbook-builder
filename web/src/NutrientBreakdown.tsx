import { X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentPropsWithoutRef, type CSSProperties } from "react";
import { query, useResource } from "./api";
import { useLanguage } from "./i18n";
import { nutrientText, rangeText, type AmountRange, type NutrientTotal } from "./foodCatalog";
import type { DietReport, PlannedItem } from "./types";
import { ErrorBox } from "./ui";

type Contribution = { amount: AmountRange | null };
type IngredientContribution = Contribution & { name: string; grams: AmountRange | null };
type Breakdown = {
  total: NutrientTotal;
  recipes: (Contribution & { meal_id: string; name: string | null } & (
    { servings: number; manual_energy: boolean; ingredients: IngredientContribution[] }
    | { grams: number }
  ))[];
};
type WeeklySelection = {
  kind: "weekly";
  report: DietReport;
  days: { date: string; label: string; color: string; entries: PlannedItem[] }[];
};
export type BreakdownSelection =
  | { kind: "daily"; date: string; label: string; revision: number; colors: Record<string, string> }
  | WeeklySelection;
type BreakdownDisplay = { amount: AmountRange | null; unit: string } | {
  trigger: Pick<ComponentPropsWithoutRef<"button">, "className" | "aria-label" | "children"> & {
    "data-state"?: string; "data-incomplete"?: boolean;
  };
  unit: string;
  formatPercentage: (amount: AmountRange) => string | undefined;
};

function maxContribution({ amount }: Contribution) {
  return amount?.max ?? 0;
}

function largestContributionFirst(left: Contribution, right: Contribution) {
  return maxContribution(right) - maxContribution(left);
}

function WeeklyNutrientBreakdown({ selection, nutrient, formatNutrient }: {
  selection: WeeklySelection; nutrient: string;
  formatNutrient: (amount: AmountRange | null, formatNumber?: (value: number) => string) => string;
}) {
  const { t, smallNumber } = useLanguage();
  const { report, days } = selection;
  const total = report.totals[nutrient];
  return <>
    <div className="diet-breakdown-total"><span>{t("plannerPeriodTotal")}</span>
      <strong>{formatNutrient(total.amount)}</strong></div>
    {total.missing_entries > 0 && <p className="muted">{t("plannerPartialCount", { count: total.missing_entries })}</p>}
    {days.map(({ date, label, color, entries }) => {
      const subtotal = report.daily_totals[date][nutrient];
      const items = entries.map(({ meal, name }) => {
        const contribution = report.contributions?.[meal.id]?.[nutrient];
        return { meal, name, amount: contribution?.amount ?? null, partial: !!contribution?.missing_entries };
      }).sort(largestContributionFirst);
      return <section key={date} data-date={date} className="diet-breakdown-entry diet-breakdown-day">
        <header><h3>
          <span className="diet-breakdown-swatch" aria-hidden="true" style={{ "--entry-color": color } as CSSProperties} />
          <time dateTime={date}>{label}</time>
        </h3><strong>{formatNutrient(subtotal.amount)}
          {subtotal.missing_entries > 0 && <small className="muted"> · {t("recipeNutritionPartial")}</small>}
        </strong></header>
        {!!items.length && <dl>{items.map(({ meal, name, amount, partial }) => <div key={meal.id}>
          <dt>{name ?? t("food_id" in meal ? "foodEntryUnavailable" : "plannerDeletedRecipe")}</dt>
          <dd>{formatNutrient(amount, smallNumber)}
            {partial && amount && <small className="muted"> · {t("recipeNutritionPartial")}</small>}
          </dd>
        </div>)}</dl>}
      </section>;
    })}
  </>;
}

function positionBreakdown(panel: HTMLDivElement, anchor: HTMLButtonElement, weekly: boolean) {
  const box = anchor.getBoundingClientRect();
  const margin = 12;
  const width = Math.min(440, window.innerWidth - 2 * margin);
  const above = box.top - margin;
  const below = window.innerHeight - box.bottom - margin;
  const maximumHeight = weekly ? 640 : 480;
  const opensBelow = below >= (weekly ? maximumHeight : 300) || below >= above;
  panel.style.width = width + "px";
  panel.style.left = Math.max(margin, Math.min(box.left, window.innerWidth - width - margin)) + "px";
  panel.style.top = opensBelow ? box.bottom + 3 + "px" : "auto";
  panel.style.bottom = opensBelow ? "auto" : window.innerHeight - box.top + 3 + "px";
  panel.style.maxHeight = Math.min(maximumHeight, opensBelow ? below : above) + "px";
  return box;
}

export function NutrientBreakdown({ nutrient, name, selection, ...display }:
  BreakdownDisplay & { nutrient: string; name: string; selection: BreakdownSelection }) {
  const { t, number, smallNumber: detailNumber, quantity } = useLanguage();
  const id = useId();
  const anchor = useRef<HTMLButtonElement>(null);
  const openedAt = useRef<DOMRect>(undefined);
  const panel = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const timer = useRef<number>(undefined);
  const pinned = useRef(false);
  const [open, setOpen] = useState(false);
  const daily = selection.kind === "daily" ? selection : undefined;
  const details = useResource<Breakdown>(open && daily ? "/diet-planner/breakdown" + query({ date: daily.date, nutrient }) : null,
    daily?.revision ?? 0);
  const percentagesOnly = "formatPercentage" in display;
  function formatNutrient(value: AmountRange | null, formatNumber = number) {
    if (!value) return "—";
    if ("formatPercentage" in display) return display.formatPercentage(value) ?? "—";
    return `${nutrientText(value, display.unit, formatNumber)} ${display.unit}`;
  }
  const trigger = "trigger" in display ? display.trigger : {
    className: "text-button diet-total-trigger", children: formatNutrient(display.amount),
  };

  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (!open) return;
    function dismiss(event: Event) {
      if (event.target instanceof Node && panel.current?.contains(event.target)) return;
      if (event.type === "scroll") {
        // The scroll that brought the trigger into view can be delivered after opening.
        const origin = openedAt.current;
        const bounds = anchor.current?.getBoundingClientRect();
        if (origin && bounds && bounds.left === origin.left && bounds.top === origin.top) return;
      }
      panel.current?.hidePopover();
    }
    window.addEventListener("scroll", dismiss, true);
    window.addEventListener("resize", dismiss);
    return () => {
      window.removeEventListener("scroll", dismiss, true);
      window.removeEventListener("resize", dismiss);
    };
  }, [open]);

  function show(pin = false) {
    window.clearTimeout(timer.current);
    if (!panel.current || !anchor.current) return;
    if (!panel.current.matches(":popover-open")) {
      openedAt.current = positionBreakdown(panel.current, anchor.current, selection.kind === "weekly");
      panel.current.showPopover();
      setOpen(true);
    }
    if (pin) {
      pinned.current = true;
      closeButton.current?.focus({ preventScroll: true });
    }
  }

  function leave() {
    window.clearTimeout(timer.current);
    if (!pinned.current) timer.current = window.setTimeout(() => panel.current?.hidePopover(), 200);
  }

  return <>
    <button {...trigger} ref={anchor} type="button" aria-haspopup="dialog"
      aria-controls={id} aria-expanded={open} onClick={() => show(true)}
      onPointerEnter={event => {
        if (event.pointerType !== "mouse") return;
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(show, 140);
      }} onPointerLeave={leave} />
    <div ref={panel} id={id} popover="auto" className="diet-breakdown" role="dialog"
      data-weekly={selection.kind === "weekly" || undefined}
      aria-label={t("plannerBreakdownFor", { name })}
      onPointerEnter={() => window.clearTimeout(timer.current)} onPointerLeave={leave}
      onFocus={() => { pinned.current = true; window.clearTimeout(timer.current); }}
      onToggle={event => {
        if (event.currentTarget.matches(":popover-open")) return;
        window.clearTimeout(timer.current);
        pinned.current = false;
        setOpen(false);
      }}>
      <header className="diet-breakdown-header">
        <h2>{name}</h2>
        <button ref={closeButton} className="icon-button" type="button" aria-label={t("closeDialog")} onClick={() => {
          panel.current?.hidePopover();
          anchor.current?.focus({ preventScroll: true });
        }}><X size={17} aria-hidden="true" /></button>
      </header>
      {open && (selection.kind === "weekly" ? <WeeklyNutrientBreakdown selection={selection} nutrient={nutrient}
        formatNutrient={formatNutrient} /> : <>
        <time className="muted" dateTime={selection.date}>{selection.label}</time>
        {details.pending && <p className="muted" role="status">{t("plannerLoadingBreakdown")}</p>}
        <ErrorBox error={details.error} />
        {details.data && <>
          <div className="diet-breakdown-total"><span>{t("plannerDayTotal")}</span><strong>{formatNutrient(details.data.total.amount)}</strong></div>
          {details.data.total.missing_entries > 0 && <p className="muted">{t("plannerPartialCount", {
            count: details.data.total.missing_entries,
          })}</p>}
          {details.data.recipes.length === 0 && <p className="muted">{t("plannerNoItemsOnDay")}</p>}
          {[...details.data.recipes].sort(largestContributionFirst).map(entry => {
            const ingredient = "grams" in entry;
            const contributes = maxContribution(entry) > 0;
            const ingredients = !ingredient && contributes
              ? entry.ingredients.filter(row => maxContribution(row) > 0).sort(largestContributionFirst)
              : [];
            return <section key={entry.meal_id} className="diet-breakdown-entry">
              <header><h3>
                {selection.colors[entry.meal_id] && <span className="diet-breakdown-swatch" aria-hidden="true"
                  style={{ "--entry-color": selection.colors[entry.meal_id] } as CSSProperties} />}
                {entry.name ?? t(ingredient ? "foodEntryUnavailable" : "plannerDeletedRecipe")}
              </h3>
                <strong>{contributes ? formatNutrient(entry.amount, detailNumber) : "—"}</strong></header>
              {ingredient ? !percentagesOnly && <p className="muted">{quantity(entry.grams)} g</p> : <>
                {!percentagesOnly && <p className="muted">{t("plannerServings")} · {number(entry.servings)}</p>}
                {contributes && entry.manual_energy && <p className="muted">{t("plannerBreakdownOverride")}</p>}
                {!!ingredients.length && <dl>{ingredients.map((row, index) => <div key={index}>
                  <dt>{row.name}{!percentagesOnly && row.grams && <> <span className="muted">{rangeText(row.grams, detailNumber)} g</span></>}</dt>
                  <dd>{formatNutrient(row.amount, detailNumber)}</dd>
                </div>)}</dl>}
              </>}
            </section>;
          })}
        </>}
      </>)}
    </div>
  </>;
}
