import { CheckCircle2, ChevronLeft, ChevronRight, Clock3, Minus, Plus, Sun, Timer } from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { CookingStepTimers, CookingTimers, timerName, useCookingTimers } from "./CookingTimers";
import type { AmountRange } from "./foodCatalog";
import { cookingIngredientLine, measurementUnit, scaledQuantity, unitAmount } from "./ingredientAmounts";
import { useLanguage } from "./i18n";
import { parsePortionAmount } from "./PortionPicker";
import type { Recipe } from "./types";
import { Dialog } from "./ui";
import "./cooking-mode.css";

const panes = [["ingredients", "ingredients"], ["method", "method"], ["timers", "cookingTimers"]] as const;
type Pane = typeof panes[number][0];

function useScreenWakeLock(enabled: boolean) {
  const [status, setStatus] = useState<"waiting" | "active" | "unavailable">("waiting");
  const supported = !!navigator.wakeLock;

  useEffect(() => {
    if (!supported || !enabled) return;
    let active = true;
    let pending = false;
    let retryWhenReady = false;
    let sentinel: WakeLockSentinel | undefined;

    function release() {
      const current = sentinel;
      sentinel = undefined;
      if (current && !current.released) void current.release().catch(() => undefined);
    }

    async function acquire() {
      if (!active || pending || (sentinel && !sentinel.released) || document.visibilityState !== "visible") return;
      pending = true;
      setStatus("waiting");
      try {
        const lock = await navigator.wakeLock.request("screen");
        if (!active || document.visibilityState !== "visible") {
          if (!lock.released) void lock.release().catch(() => undefined);
          return;
        }
        sentinel = lock;
        setStatus(lock.released ? "unavailable" : "active");
        lock.addEventListener("release", () => {
          if (!active || sentinel !== lock) return;
          sentinel = undefined;
          setStatus(document.visibilityState === "visible" ? "unavailable" : "waiting");
        }, { once: true });
      } catch {
        if (active) setStatus("unavailable");
      } finally {
        pending = false;
        if (retryWhenReady) {
          retryWhenReady = false;
          void acquire();
        }
      }
    }

    function visibilityChanged() {
      if (document.visibilityState === "visible") {
        if (pending) retryWhenReady = true;
        else void acquire();
      } else {
        release();
        setStatus("waiting");
      }
    }

    document.addEventListener("visibilitychange", visibilityChanged);
    void acquire();
    return () => {
      active = false;
      document.removeEventListener("visibilitychange", visibilityChanged);
      release();
    };
  }, [enabled, supported]);

  return !supported ? "unavailable" : !enabled ? "off" : status;
}

export function CookingMode({ recipe, weights, onClose }: {
  recipe: Recipe; weights?: (AmountRange | null)[]; onClose: () => void;
}) {
  const { t, language, smallNumber } = useLanguage();
  const recordedServings = parsePortionAmount(String(recipe.servings));
  const baseServings = recordedServings ?? 1;
  const [servings, setServings] = useState(baseServings);
  const [servingInput, setServingInput] = useState(String(baseServings));
  const [checked, setChecked] = useState<Set<number>>(() => new Set());
  const [pane, setPane] = useState<Pane>("ingredients");
  const [step, setStep] = useState(0);
  const [keepAwake, setKeepAwake] = useState(true);
  const wakeStatus = useScreenWakeLock(keepAwake);
  const timers = useCookingTimers(recipe.instructions);
  const tabs = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const factor = servings / baseServings;
  const ingredientCount = recipe.ingredients.length;
  const stepCount = recipe.instructions.length;
  const instruction = recipe.instructions[step];
  const complete = stepCount > 0 && step === stepCount;
  const ingredientProgress = t("shoppingProgress", { checked: checked.size, total: ingredientCount });
  const stepProgress = t("cookingStepProgress", { index: Math.min(step + 1, stepCount), total: stepCount });
  const wakeMessage = ({
    waiting: "cookingWakeWaiting", active: "cookingWakeActive", unavailable: "cookingWakeUnavailable", off: "cookingWakeOff",
  } as const)[wakeStatus];

  function validServings(value: string) {
    const amount = parsePortionAmount(value);
    if (amount === undefined) return undefined;
    const multiplier = amount / baseServings;
    return multiplier > 0 && Number.isFinite(multiplier) ? amount : undefined;
  }

  function changeServings(value: string) {
    setServingInput(value);
    const amount = validServings(value);
    if (amount !== undefined) setServings(amount);
  }

  function adjustServings(amount: number) {
    changeServings(String(Number((servings + amount).toPrecision(15))));
  }

  function toggleIngredient(index: number) {
    setChecked(previous => {
      const next = new Set(previous);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }

  function selectPane(next: Pane) {
    setPane(next);
    scroll.current?.scrollTo({ top: 0 });
    tabs.current?.querySelector<HTMLButtonElement>(`[data-pane="${next}"]`)?.focus({ preventScroll: true });
  }

  function selectStep(next: number) {
    setStep(next);
    scroll.current?.scrollTo({ top: 0 });
  }

  function close() {
    if (timers.hasRunningTimers() && !window.confirm(t("cookingExitTimer"))) return;
    onClose();
  }

  return <Dialog title={t("cookingMode")} className="cooking-mode" onClose={close}>
    <div className="cooking-layout">
      <header className="cooking-intro">
        <div>
          <h1>{recipe.name || t("recipe")}</h1>
          <div className="cooking-summary">
            {recipe.time != null && <p className="muted"><Clock3 size={17} aria-hidden="true" />
              {t("minutesValue", { value: recipe.time })}</p>}
            {timers.nextCountdown && <p className="cooking-desktop-countdown"><Timer size={17} aria-hidden="true" />
              {t("cookingNextTimer")} · {timers.nextCountdown}</p>}
          </div>
        </div>
        <div className="cooking-wake-control">
          <button type="button" className="button" aria-pressed={keepAwake && !!navigator.wakeLock}
            disabled={!navigator.wakeLock} onClick={() => setKeepAwake(value => !value)}>
            <Sun size={20} aria-hidden="true" />{t("cookingKeepAwake")}
          </button>
          <span className="muted" role="status" data-active={wakeStatus === "active"}>{t(wakeMessage)}</span>
        </div>
      </header>
      <div className="tabs cooking-tabs" role="group" aria-label={t("cookingMode")} ref={tabs}>
        {panes.map(([value, label]) => <button key={value} type="button" aria-label={t(label)}
          data-pane={value} aria-pressed={pane === value} onClick={() => selectPane(value)}>
          {t(label)}{value === "timers" && timers.nextCountdown && <span aria-hidden="true">{timers.nextCountdown}</span>}
        </button>)}
      </div>
      <div className="cooking-timer-alert" role="status">
        {timers.finished.length > 0 && <><Timer size={20} aria-hidden="true" />
          {t("cookingTimerFinished", { names: timers.finished.map(timer => timerName(timer, t)).join(", ") })}</>}
      </div>
      <div className="cooking-columns" data-pane={pane} ref={scroll}>
        <section className="cooking-panel cooking-ingredients" aria-label={t("ingredients")}>
          <div className="cooking-panel-heading">
            <h2>{t("ingredients")}</h2><span className="muted" role="status">{ingredientProgress}</span>
          </div>
          {ingredientCount > 0 && <progress className="cooking-progress" value={checked.size} max={ingredientCount}
            aria-label={ingredientProgress} />}
          <div className="cooking-serving-control"><span>{t("servings")}</span>
            <span className="cooking-serving-input">
              <button type="button" className="icon-button" aria-label={t("cookingFewerServings")} disabled={servings <= 1}
                onClick={() => adjustServings(-1)}><Minus size={22} aria-hidden="true" /></button>
              <input type="number" aria-label={t("servings")} min="0" step="any" value={servingInput}
                aria-invalid={validServings(servingInput) === undefined || undefined}
                onChange={event => changeServings(event.target.value)} onBlur={() => setServingInput(String(servings))} />
              <button type="button" className="icon-button" aria-label={t("cookingMoreServings")}
                onClick={() => adjustServings(1)}><Plus size={22} aria-hidden="true" /></button>
            </span>
          </div>
          {recordedServings === undefined ? <p className="muted">{t("cookingAssumedServings")}</p> :
            factor !== 1 && <p className="muted">{t("cookingScaledFrom", { count: baseServings })}</p>}
          {ingredientCount === 0 ? <p className="muted">{t("cookingNoIngredients")}</p> :
            <ul className="cooking-checklist">
              {recipe.ingredients.map((ingredient, index) => {
                const grams = scaledQuantity(weights?.[index] ?? ingredient.grams_override, factor);
                const measured = scaledQuantity(ingredient.quantity, factor);
                const amount = grams ? unitAmount(grams, "g", language, smallNumber) : measured ?
                  unitAmount(measured, measurementUnit(ingredient.unit), language, smallNumber) : undefined;
                const line = cookingIngredientLine(ingredient, factor, recipe.language, smallNumber);
                const text = line.text || t("ingredientNumber", { index: index + 1 });
                const description = factor !== 1 && !!amount && !line.scaled ? t("cookingOriginalLine", { text }) : text;
                const showName = factor !== 1 && !!ingredient.name && description !== ingredient.name;
                return <Fragment key={index}>
                  {ingredient.group && ingredient.group !== recipe.ingredients[index - 1]?.group &&
                    <li className="cooking-ingredient-group"><h3>{ingredient.group}</h3></li>}
                  <li>
                    <label className="cooking-ingredient" data-checked={checked.has(index)}>
                      <input type="checkbox" checked={checked.has(index)} onChange={() => toggleIngredient(index)} />
                      <span className="cooking-ingredient-copy">
                        {showName ? <>
                          <span>{ingredient.name}</span>
                          <small>{description}</small>
                        </> : <span>{description}</span>}
                        {line.detail && <small>{t("cookingOriginalLine", { text: line.detail })}</small>}
                        {ingredient.preparation && <small>{ingredient.preparation}</small>}
                        {ingredient.optional && <small>{t("optional")}</small>}
                        {!amount && factor !== 1 && !line.scaled && <small>{t("cookingUnscaledLine")}</small>}
                      </span>
                      {amount && <strong className="cooking-amount">{amount}</strong>}
                    </label>
                  </li>
                </Fragment>;
              })}
            </ul>}
          <button type="button" className="button primary cooking-to-method" onClick={() => selectPane("method")}>
            {t("cookingViewMethod")}<ChevronRight size={20} aria-hidden="true" />
          </button>
        </section>
        <div className="cooking-right">
          <section className="cooking-panel cooking-method" aria-label={t("method")}>
            <div className="cooking-panel-heading">
              <h2>{t("method")}</h2>{stepCount > 0 && <span className="muted" aria-live="polite">{stepProgress}</span>}
            </div>
            {stepCount > 0 && <progress className="cooking-progress" value={Math.min(step + 1, stepCount)} max={stepCount}
              aria-label={stepProgress} />}
            <div className="cooking-instruction" aria-live="polite">
              {instruction ? <>
                {instruction.group && <h3>{instruction.group}</h3>}
                <p>{instruction.text || t("cookingNoSteps")}</p>
              </> : complete ? <div className="cooking-complete">
                <CheckCircle2 size={54} strokeWidth={1.6} aria-hidden="true" /><p>{t("cookingComplete")}</p>
              </div> : <p>{t("cookingNoSteps")}</p>}
            </div>
            {instruction && <CookingStepTimers timers={timers} step={step + 1} />}
            {stepCount > 0 && <div className="cooking-step-actions">
              <button type="button" className="button" disabled={step === 0} onClick={() => selectStep(step - 1)}>
                <ChevronLeft size={22} aria-hidden="true" />{t("cookingPreviousStep")}
              </button>
              <button type="button" className="button primary" onClick={complete ? close : () => selectStep(step + 1)}>
                {t(complete ? "done" : step + 1 === stepCount ? "cookingFinish" : "cookingNextStep")}
                {step + 1 >= stepCount ? <CheckCircle2 size={20} aria-hidden="true" /> : <ChevronRight size={22} aria-hidden="true" />}
              </button>
            </div>}
            <button type="button" className="button cooking-to-timers" onClick={() => selectPane("timers")}>
              <Timer size={20} aria-hidden="true" />{t(timers.items.length ? "cookingViewTimers" : "cookingSetTimer")}
            </button>
          </section>
          <CookingTimers timers={timers} step={instruction ? step + 1 : undefined} />
        </div>
      </div>
    </div>
  </Dialog>;
}
