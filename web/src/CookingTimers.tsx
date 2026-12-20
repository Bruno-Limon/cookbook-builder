import { ChevronRight, Pause, Play, Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLanguage, type Translate } from "./i18n";
import { formatTimerDuration, TimerForm } from "./TimerForm";
import type { Instruction, InstructionTimer } from "./types";

type KitchenTimer = {
  id: number;
  name: string;
  step?: number;
  preset: boolean;
  started: boolean;
  duration: number;
  remaining: number;
  deadline: number | null;
};

function remainingTime(timer: KitchenTimer, now: number) {
  return timer.deadline === null ? timer.remaining : Math.max(0, timer.deadline - now);
}

function countdown(milliseconds: number) {
  return formatTimerDuration(Math.ceil(milliseconds / 1000));
}

export function timerName(timer: KitchenTimer, t: Translate) {
  return timer.name || t("cookingTimerNumber", { index: timer.id });
}

function timerStatus(timer: KitchenTimer, now: number) {
  if (remainingTime(timer, now) === 0) return "finished";
  if (timer.deadline !== null) return "running";
  return timer.started ? "paused" : "ready";
}

const timerActions = {
  running: "cookingPauseTimer", paused: "cookingResumeTimer", ready: "cookingStartTimer", finished: "cookingRestartTimer",
} as const;
const timerStatuses = {
  running: "cookingTimerRunning", paused: "cookingTimerPaused", ready: "cookingTimerReady", finished: "cookingTimerDone",
} as const;

function playChime(context: AudioContext | undefined) {
  if (context?.state !== "running") return;
  const now = context.currentTime;
  for (const offset of [0, .28, .56]) {
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const start = now + offset;
    oscillator.frequency.value = 880;
    gain.gain.setValueAtTime(.001, start);
    gain.gain.exponentialRampToValueAtTime(.14, start + .025);
    gain.gain.exponentialRampToValueAtTime(.001, start + .18);
    oscillator.connect(gain).connect(context.destination);
    oscillator.start(start);
    oscillator.stop(start + .2);
  }
}

export function useCookingTimers(instructions: Instruction[]) {
  const [items, setItems] = useState<KitchenTimer[]>(() => {
    let id = 1;
    return instructions.flatMap((instruction, index) => (instruction.timers ?? []).map(timer => {
      const duration = timer.duration_seconds * 1000;
      return {
        id: id++, name: timer.name ?? "", step: index + 1, preset: true, started: false,
        duration, remaining: duration, deadline: null,
      };
    }));
  });
  const [now, setNow] = useState(Date.now);
  const nextId = useRef(items.length + 1);
  const audio = useRef<AudioContext>(undefined);
  const notified = useRef(new Set<number>());
  const running = items.filter(timer => timerStatus(timer, now) === "running");
  const finished = items.filter(timer => timerStatus(timer, now) === "finished");
  const ticking = running.length > 0;

  useEffect(() => {
    if (!ticking) return;
    const tick = () => setNow(Date.now());
    const interval = window.setInterval(tick, 250);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [ticking]);

  useEffect(() => {
    const completed = new Set(items.filter(timer => remainingTime(timer, now) === 0).map(timer => timer.id));
    if ([...completed].some(id => !notified.current.has(id))) {
      try { playChime(audio.current); } catch { /* The visual timer alert is still available. */ }
    }
    notified.current = completed;
  }, [items, now]);

  useEffect(() => () => {
    if (audio.current && audio.current.state !== "closed") void audio.current.close().catch(() => undefined);
  }, []);

  // Unlock audio from the user's start/resume gesture for the later completion sound.
  function prepareAudio() {
    try {
      if (!window.AudioContext) return;
      audio.current ??= new AudioContext();
      if (audio.current.state !== "running") void audio.current.resume().catch(() => undefined);
    } catch { /* Audio availability must not prevent a timer from starting. */ }
  }

  function add(definition: InstructionTimer, step?: number) {
    const duration = definition.duration_seconds * 1000;
    const timer = {
      id: nextId.current++, name: definition.name ?? "", step, preset: false, started: false,
      duration, remaining: duration, deadline: null,
    };
    setItems(previous => [...previous, timer]);
  }

  function toggle(timer: KitchenTimer) {
    const time = Date.now();
    const remaining = remainingTime(timer, time);
    const pause = timerStatus(timer, now) === "running";
    const updated = pause ? { ...timer, remaining, deadline: null } : {
      ...timer, started: true, remaining: remaining || timer.duration, deadline: time + (remaining || timer.duration),
    };
    if (!pause) prepareAudio();
    setNow(time);
    setItems(previous => previous.map(item => item.id === timer.id ? updated : item));
  }

  function reset(id: number) {
    setItems(previous => previous.map(timer => timer.id === id
      ? { ...timer, started: false, remaining: timer.duration, deadline: null } : timer));
  }

  function extend(timer: KitchenTimer) {
    const time = Date.now();
    const remaining = remainingTime(timer, time);
    const running = timer.deadline !== null || remaining === 0;
    const extended = remaining + 60_000;
    if (running) prepareAudio();
    setNow(time);
    setItems(previous => previous.map(item => item.id === timer.id ? {
      ...item, started: item.started || running, remaining: extended, deadline: running ? time + extended : null,
    } : item));
  }

  function remove(id: number) {
    setItems(previous => previous.filter(timer => timer.id !== id));
  }

  return {
    items, now, finished, add, toggle, reset, extend, remove,
    hasRunningTimers: () => items.some(timer => timer.deadline !== null && remainingTime(timer, Date.now()) > 0),
    nextCountdown: ticking ? countdown(Math.min(...running.map(timer => remainingTime(timer, now)))) : null,
  };
}

type TimerSession = ReturnType<typeof useCookingTimers>;

function TimerRow({ timer, timers, step }: { timer: KitchenTimer; timers: TimerSession; step?: number }) {
  const { t } = useLanguage();
  const status = timerStatus(timer, timers.now);
  const label = timerName(timer, t);
  const action = t(timerActions[status]);
  return <li className="cooking-timer-row" data-current={step !== undefined && timer.step === step} data-status={status}>
    <h3 className="cooking-timer-name">{label}</h3>
    <div className="cooking-timer-meta">
      {timer.step !== undefined && <small className="muted">{t("stepNumber", { index: timer.step })} · </small>}
      <small className="muted">{t(timerStatuses[status])}</small>
    </div>
    <span className="cooking-countdown" role="timer">{countdown(remainingTime(timer, timers.now))}</span>
    <div className="cooking-timer-actions">
      <button type="button" className="icon-button" aria-label={action} title={action} onClick={() => timers.toggle(timer)}>
        {status === "running" ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
      </button>
      <button type="button" className="button" aria-label={t("cookingExtendTimer")} title={t("cookingExtendTimer")}
        onClick={() => timers.extend(timer)}>{t("cookingExtendMinuteShort")}</button>
      <button type="button" className="icon-button" aria-label={t("cookingResetTimer")} title={t("cookingResetTimer")}
        onClick={() => timers.reset(timer.id)}><RotateCcw size={17} aria-hidden="true" /></button>
      <button type="button" className="icon-button remove" aria-label={t("removeNamed", { name: label })}
        title={t("removeNamed", { name: label })} onClick={() => timers.remove(timer.id)}><X size={18} aria-hidden="true" /></button>
    </div>
  </li>;
}

function TimerGroup({ title, open, onToggle, children }: {
  title: string; open: boolean; onToggle: () => void; children: ReactNode;
}) {
  const id = useId();
  return <div className="cooking-timer-group">
    <button type="button" className="cooking-timer-group-toggle" aria-expanded={open} aria-controls={id} onClick={onToggle}>
      <ChevronRight size={17} aria-hidden="true" />{title}
    </button>
    <div id={id} hidden={!open}>{children}</div>
  </div>;
}

export function CookingStepTimers({ timers, step }: { timers: TimerSession; step: number }) {
  const { t } = useLanguage();
  const current = timers.items.filter(timer => timer.preset && timer.step === step);
  if (!current.length) return null;
  return <div className="cooking-step-timer-shortcuts" role="group" aria-label={t("cookingTimers")}>
    {current.map(timer => {
      const status = timerStatus(timer, timers.now);
      const name = timerName(timer, t);
      const action = t(timerActions[status]);
      return <div key={timer.id} className="cooking-step-timer-shortcut">
        <button type="button" className="button" data-status={status}
          aria-label={t("cookingTimerNamedAction", { action, name })} onClick={() => timers.toggle(timer)}>
          {status === "running" ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
          <span>{name}</span><strong>{countdown(remainingTime(timer, timers.now))}</strong>
        </button>
        {status !== "ready" && <button type="button" className="button"
          aria-label={t("cookingTimerNamedAction", { action: t("cookingExtendTimer"), name })}
          onClick={() => timers.extend(timer)}>{t("cookingExtendMinuteShort")}</button>}
      </div>;
    })}
  </div>;
}

export function CookingTimers({ timers, step }: { timers: TimerSession; step?: number }) {
  const { t } = useLanguage();
  const [adding, setAdding] = useState(false);
  const [lastDuration, setLastDuration] = useState(300);
  const [upcomingOpen, setUpcomingOpen] = useState(false);
  const [completedOpen, setCompletedOpen] = useState(false);
  const previouslyFinished = useRef(new Set<number>());
  const addButton = useRef<HTMLButtonElement>(null);
  const active: KitchenTimer[] = [];
  const ready: KitchenTimer[] = [];
  const upcoming: KitchenTimer[] = [];
  for (const timer of timers.items) {
    const status = timerStatus(timer, timers.now);
    if (status === "running" || status === "paused") active.push(timer);
    else if (status === "ready") {
      if (!timer.preset || timer.step === step) ready.push(timer);
      else upcoming.push(timer);
    }
  }

  useEffect(() => {
    const finished = new Set(timers.finished.map(timer => timer.id));
    if ([...finished].some(id => !previouslyFinished.current.has(id))) setCompletedOpen(true);
    previouslyFinished.current = finished;
  }, [timers.finished]);

  function closeForm() {
    setAdding(false);
    addButton.current?.focus();
  }

  const rows = (items: KitchenTimer[]) => <ul className="cooking-timer-list">
    {items.map(timer => <TimerRow key={timer.id} timer={timer} timers={timers} step={step} />)}
  </ul>;
  const upcomingLabel = step !== undefined && upcoming.every(timer => (timer.step ?? 0) > step)
    ? "cookingUpcomingTimers" : "cookingOtherStepTimers";

  return <section className="cooking-panel cooking-timers" aria-label={t("cookingTimers")}>
    <div className="cooking-panel-heading">
      <h2>{t("cookingTimers")}</h2>
      <div className="cooking-timer-heading-actions">
        {step !== undefined && <span className="muted">{t("stepNumber", { index: step })}</span>}
        <button type="button" className="button small" aria-expanded={adding} ref={addButton}
          onClick={() => setAdding(open => !open)}><Plus size={16} aria-hidden="true" />{t("cookingAddTimer")}</button>
      </div>
    </div>
    {adding && <TimerForm initial={{ duration_seconds: lastDuration }} action="add"
      onSubmit={definition => {
        timers.add(definition, step);
        setLastDuration(definition.duration_seconds);
        closeForm();
      }} onCancel={closeForm} />}
    {active.length + ready.length > 0 && rows([...active, ...ready])}
    {upcoming.length > 0 && <TimerGroup title={t(upcomingLabel, { count: upcoming.length })}
      open={upcomingOpen} onToggle={() => setUpcomingOpen(open => !open)}>{rows(upcoming)}</TimerGroup>}
    {timers.finished.length > 0 && <TimerGroup title={t("cookingCompletedTimers", { count: timers.finished.length })}
      open={completedOpen} onToggle={() => setCompletedOpen(open => !open)}>{rows(timers.finished)}</TimerGroup>}
  </section>;
}
