import { Pause, Play, RotateCcw, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLanguage, type Translate } from "./i18n";

type KitchenTimer = {
  id: number;
  name: string;
  step?: number;
  duration: number;
  remaining: number;
  deadline: number | null;
};

function remainingTime(timer: KitchenTimer, now: number) {
  return timer.deadline === null ? timer.remaining : Math.max(0, timer.deadline - now);
}

function countdown(milliseconds: number) {
  const seconds = Math.ceil(milliseconds / 1000);
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  const rest = seconds % 60;
  return [...(hours ? [String(hours)] : []), String(minutes).padStart(2, "0"), String(rest).padStart(2, "0")].join(":");
}

export function timerName(timer: KitchenTimer, t: Translate) {
  return timer.name || t("cookingTimerNumber", { index: timer.id });
}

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

export function useCookingTimers() {
  const [items, setItems] = useState<KitchenTimer[]>([]);
  const [now, setNow] = useState(Date.now);
  const nextId = useRef(1);
  const audio = useRef<AudioContext>(undefined);
  const notified = useRef(new Set<number>());
  const running = items.filter(timer => timer.deadline !== null && remainingTime(timer, now) > 0);
  const finished = items.filter(timer => remainingTime(timer, now) === 0);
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

  function add(duration: number, name: string, step?: number) {
    const time = Date.now();
    prepareAudio();
    setNow(time);
    const timer = { id: nextId.current++, name, step, duration, remaining: duration, deadline: time + duration };
    setItems(previous => [...previous, timer]);
  }

  function toggle(timer: KitchenTimer) {
    const time = Date.now();
    const remaining = remainingTime(timer, time);
    const pause = timer.deadline !== null && remainingTime(timer, now) > 0;
    const updated = pause ? { ...timer, remaining, deadline: null } : {
      ...timer, remaining: remaining || timer.duration, deadline: time + (remaining || timer.duration),
    };
    if (!pause) prepareAudio();
    setNow(time);
    setItems(previous => previous.map(item => item.id === timer.id ? updated : item));
  }

  function reset(id: number) {
    setItems(previous => previous.map(timer => timer.id === id
      ? { ...timer, remaining: timer.duration, deadline: null } : timer));
  }

  function remove(id: number) {
    setItems(previous => previous.filter(timer => timer.id !== id));
  }

  return {
    items, now, finished, add, toggle, reset, remove,
    hasRunningTimers: () => items.some(timer => timer.deadline !== null && remainingTime(timer, Date.now()) > 0),
    nextCountdown: ticking ? countdown(Math.min(...running.map(timer => remainingTime(timer, now)))) : null,
  };
}

export function CookingTimers({ timers, step }: { timers: ReturnType<typeof useCookingTimers>; step?: number }) {
  const { t } = useLanguage();
  const [name, setName] = useState("");
  const [minutes, setMinutes] = useState("5");
  const [seconds, setSeconds] = useState("0");
  const list = useRef<HTMLUListElement>(null);
  const previousCount = useRef(0);
  const mins = Number(minutes);
  const secs = Number(seconds);
  const duration = (mins * 60 + secs) * 1000;
  const valid = Number.isSafeInteger(mins) && mins >= 0 && Number.isInteger(secs) && secs >= 0 && secs < 60 &&
    duration > 0 && Number.isSafeInteger(Date.now() + duration);

  useEffect(() => {
    if (timers.items.length > previousCount.current) list.current?.lastElementChild?.scrollIntoView({ block: "nearest" });
    previousCount.current = timers.items.length;
  }, [timers.items.length]);

  return <section className="cooking-panel cooking-timers" aria-label={t("cookingTimers")}>
    <div className="cooking-panel-heading">
      <h2>{t("cookingTimers")}</h2>{step !== undefined && <span className="muted">{t("stepNumber", { index: step })}</span>}
    </div>
    {timers.items.length > 0 && <ul className="cooking-timer-list" ref={list}>
      {timers.items.map(timer => {
        const remaining = remainingTime(timer, timers.now);
        const running = timer.deadline !== null && remaining > 0;
        const finished = remaining === 0;
        const label = timerName(timer, t);
        const action = running ? "cookingPauseTimer" : finished ? "cookingRestartTimer" :
          remaining === timer.duration ? "cookingStartTimer" : "cookingResumeTimer";
        const status = finished ? "cookingTimerDone" : running ? "cookingTimerRunning" : "cookingTimerPaused";
        return <li className="cooking-timer-card" key={timer.id} data-finished={finished}>
          <div className="cooking-timer-info">
            <div>
              <h3>{label}</h3>
              {timer.step !== undefined && <small className="muted">{t("stepNumber", { index: timer.step })} · </small>}
              <small className="muted">{t(status)}</small>
            </div>
            <span className="cooking-countdown" role="timer">{countdown(remaining)}</span>
          </div>
          <div className="cooking-timer-actions">
            <button type="button" className="button" onClick={() => timers.toggle(timer)}>
              {running ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}{t(action)}
            </button>
            <button type="button" className="button" onClick={() => timers.reset(timer.id)}>
              <RotateCcw size={18} aria-hidden="true" />{t("cookingResetTimer")}
            </button>
            <button type="button" className="icon-button remove" aria-label={t("removeNamed", { name: label })}
              onClick={() => timers.remove(timer.id)}><X size={20} aria-hidden="true" /></button>
          </div>
        </li>;
      })}
    </ul>}
    <form className="cooking-timer-form" onSubmit={event => {
      event.preventDefault();
      if (!valid) return;
      timers.add(duration, name.trim(), step);
      setName("");
    }}>
      <label className="cooking-timer-name">{t("cookingTimerName")}
        <input value={name} onChange={event => setName(event.target.value)} placeholder={t("optional")} />
      </label>
      <label>{t("cookingMinutes")}
        <input type="number" min="0" step="1" value={minutes} onChange={event => setMinutes(event.target.value)} />
      </label>
      <label>{t("cookingSeconds")}
        <input type="number" min="0" max="59" step="1" value={seconds} onChange={event => setSeconds(event.target.value)} />
      </label>
      <button type="submit" className="button primary" disabled={!valid}>
        <Play size={19} aria-hidden="true" />{t("cookingStartTimer")}
      </button>
    </form>
  </section>;
}
