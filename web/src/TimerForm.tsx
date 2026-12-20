import { useState } from "react";
import { useLanguage } from "./i18n";
import type { MessageKey } from "./messages";
import type { InstructionTimer } from "./types";

// Keep the positive whole-second range in the recipe contract.
const maxTimerSeconds = 2_147_483_647;

export function formatTimerDuration(seconds: number) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  const rest = seconds % 60;
  return [...(hours ? [String(hours)] : []), String(minutes).padStart(2, "0"), String(rest).padStart(2, "0")].join(":");
}

export function TimerForm({ initial, action, onSubmit, onCancel }: {
  initial?: InstructionTimer; action: MessageKey;
  onSubmit: (timer: InstructionTimer) => void; onCancel: () => void;
}) {
  const { t } = useLanguage();
  const [name, setName] = useState(initial?.name ?? "");
  const [minutes, setMinutes] = useState(String(Math.floor((initial?.duration_seconds ?? 0) / 60)));
  const [seconds, setSeconds] = useState(String((initial?.duration_seconds ?? 0) % 60));
  const mins = Number(minutes);
  const secs = Number(seconds);
  const duration = mins * 60 + secs;
  const valid = Number.isSafeInteger(mins) && mins >= 0 && Number.isInteger(secs) && secs >= 0 && secs < 60 &&
    duration > 0 && duration <= maxTimerSeconds;

  return <form className="timer-form" onSubmit={event => {
    event.preventDefault();
    if (valid) onSubmit({ name: name.trim() || undefined, duration_seconds: duration });
  }}>
    <label className="timer-form-name">{t("cookingTimerName")}
      <input value={name} onChange={event => setName(event.target.value)} placeholder={t("optional")} autoFocus />
    </label>
    <label>{t("cookingMinutes")}
      <input type="number" min="0" max={Math.floor(maxTimerSeconds / 60)} step="1" inputMode="numeric"
        value={minutes} onChange={event => setMinutes(event.target.value)} />
    </label>
    <label>{t("cookingSeconds")}
      <input type="number" min="0" max="59" step="1" inputMode="numeric" value={seconds}
        onChange={event => setSeconds(event.target.value)} />
    </label>
    <div className="timer-form-actions">
      <button type="button" className="button small" onClick={onCancel}>{t("cancel")}</button>
      <button type="submit" className="button primary small" disabled={!valid}>{t(action)}</button>
    </div>
  </form>;
}
