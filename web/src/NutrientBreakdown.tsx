import { X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentPropsWithoutRef } from "react";
import { query, useResource } from "./api";
import { useLanguage } from "./i18n";
import { nutrientFormatter } from "./nutritionLabels";
import { calorieAmountText, type CalorieAmount } from "./recipeCalories";
import { ErrorBox } from "./ui";

type Contribution = { amount: CalorieAmount | null };
type IngredientContribution = Contribution & { name: string; grams: CalorieAmount | null };
type Breakdown = {
  total: { amount: CalorieAmount | null; missing_entries: number };
  recipes: (Contribution & { meal_id: string; name: string | null } & (
    { servings: number; manual_energy: boolean; ingredients: IngredientContribution[] }
    | { grams: number }
  ))[];
};
export type BreakdownSelection = {
  days: { date: string; label: string }[]; day: string; onDay: (day: string) => void; revision: number;
};
type BreakdownDisplay = { amount: CalorieAmount | null; unit: string } | {
  trigger: Pick<ComponentPropsWithoutRef<"button">, "className" | "aria-label" | "children"> & {
    "data-state"?: string; "data-incomplete"?: boolean;
  };
  formatPercentage: (amount: CalorieAmount) => string;
};

function maxContribution({ amount }: Contribution) {
  return amount?.max ?? 0;
}

function largestContributionFirst(left: Contribution, right: Contribution) {
  return maxContribution(right) - maxContribution(left);
}

function positionBreakdown(panel: HTMLDivElement, anchor: HTMLButtonElement) {
  const box = anchor.getBoundingClientRect();
  const margin = 12;
  const width = Math.min(440, window.innerWidth - 2 * margin);
  const above = box.top - margin;
  const below = window.innerHeight - box.bottom - margin;
  const opensBelow = below >= 300 || below >= above;
  panel.style.width = width + "px";
  panel.style.left = Math.max(margin, Math.min(box.left, window.innerWidth - width - margin)) + "px";
  panel.style.top = opensBelow ? box.bottom + 3 + "px" : "auto";
  panel.style.bottom = opensBelow ? "auto" : window.innerHeight - box.top + 3 + "px";
  panel.style.maxHeight = Math.min(480, opensBelow ? below : above) + "px";
  return box;
}

export function NutrientBreakdown({ nutrient, name, days, day, onDay, revision, hover = true, ...display }:
  BreakdownSelection & BreakdownDisplay & { nutrient: string; name: string; hover?: boolean }) {
  const { t, number, quantity } = useLanguage();
  const id = useId();
  const anchor = useRef<HTMLButtonElement>(null);
  const openedAt = useRef<DOMRect>(undefined);
  const panel = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const timer = useRef<number>(undefined);
  const pinned = useRef(false);
  const [open, setOpen] = useState(false);
  const details = useResource<Breakdown>(open ? "/diet-planner/breakdown" + query({ date: day, nutrient }) : null, revision);
  const detailNumber = (value: number) => value > 0 && value < .01 ? `<${number(.01)}` : number(value);
  function formatNutrient(value: CalorieAmount | null, formatNumber = number) {
    if (!value) return "—";
    if ("formatPercentage" in display) return display.formatPercentage(value);
    return `${calorieAmountText(value, nutrientFormatter(display.unit, formatNumber))} ${display.unit}`;
  }
  const trigger = "trigger" in display ? display.trigger : {
    className: "text-button diet-total-trigger", children: formatNutrient(display.amount),
  };

  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    if (hover) return;
    window.clearTimeout(timer.current);
    if (panel.current?.matches(":popover-open")) panel.current.hidePopover();
  }, [hover]);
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
      openedAt.current = positionBreakdown(panel.current, anchor.current);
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
        if (!hover || event.pointerType !== "mouse") return;
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(show, 140);
      }} onPointerLeave={leave} />
    <div ref={panel} id={id} popover="auto" className="diet-breakdown" role="dialog"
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
      {open && <>
        {days.length > 1 ? <label>{t("plannerBreakdownDay")}<select value={day} onChange={event => onDay(event.target.value)}>
          {days.map(item => <option key={item.date} value={item.date}>{item.label}</option>)}
        </select></label> : <time className="muted" dateTime={day}>{days[0].label}</time>}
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
              <header><h3>{entry.name ?? t(ingredient ? "foodEntryUnavailable" : "plannerDeletedRecipe")}</h3>
                <strong>{contributes ? formatNutrient(entry.amount, detailNumber) : "—"}</strong></header>
              {ingredient ? <p className="muted">{quantity(entry.grams)} g</p> : <>
                <p className="muted">{t("plannerServings")} · {number(entry.servings)}</p>
                {contributes && entry.manual_energy && <p className="muted">{t("plannerBreakdownOverride")}</p>}
                {!!ingredients.length && <dl>{ingredients.map((row, index) => <div key={index}>
                  <dt>{row.name}{row.grams && <> <span className="muted">{calorieAmountText(row.grams, detailNumber)} g</span></>}</dt>
                  <dd>{formatNutrient(row.amount, detailNumber)}</dd>
                </div>)}</dl>}
              </>}
            </section>;
          })}
        </>}
      </>}
    </div>
  </>;
}
