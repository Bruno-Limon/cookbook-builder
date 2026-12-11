import { useId, useState, type CSSProperties, type PointerEvent } from "react";
import { useLanguage } from "./i18n";

type Hsv = { hue: number; saturation: number; brightness: number };

export function hexColor(value: string) {
  const match = /^#?([0-9a-f]{6})$/i.exec(value.trim());
  return match ? "#" + match[1].toUpperCase() : undefined;
}

function toHsv(hex: string): Hsv {
  const [red, green, blue] = [1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16) / 255);
  const brightness = Math.max(red, green, blue);
  const range = brightness - Math.min(red, green, blue);
  if (!range) return { hue: 0, saturation: 0, brightness };
  const sector = brightness === red ? (green - blue) / range
    : brightness === green ? 2 + (blue - red) / range : 4 + (red - green) / range;
  return { hue: (sector * 60 + 360) % 360, saturation: range / brightness, brightness };
}

function fromHsv({ hue, saturation, brightness }: Hsv): string {
  const component = (offset: number) => {
    const sector = (offset + hue / 60) % 6;
    const channel = brightness * (1 - saturation * Math.max(0, Math.min(sector, 4 - sector, 1)));
    return Math.round(channel * 255).toString(16).padStart(2, "0").toUpperCase();
  };
  return "#" + component(5) + component(3) + component(1);
}

export function ColorPicker({ value, fallback, disabled, onChange }: {
  value: string; fallback: string; disabled: boolean; onChange: (value: string) => void;
}) {
  const { t } = useLanguage();
  const hexId = useId();
  const [picked, setPicked] = useState<{ color: string; hsv: Hsv }>();
  const valid = hexColor(value);
  const color = valid ?? picked?.color ?? fallback;
  const hsv = picked?.color === color ? picked.hsv : toHsv(color);
  const angle = hsv.hue * Math.PI / 180;
  const wheel = {
    "--wheel-shade": 1 - hsv.brightness,
    "--wheel-x": (50 + 50 * Math.cos(angle) * hsv.saturation) + "%",
    "--wheel-y": (50 + 50 * Math.sin(angle) * hsv.saturation) + "%",
    "--picked-color": color,
  } as CSSProperties;

  function choose(next: Hsv) {
    const hex = fromHsv(next);
    setPicked({ color: hex, hsv: next });
    onChange(hex);
  }

  function pickPoint(event: PointerEvent<HTMLDivElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / bounds.width * 2 - 1;
    const y = (event.clientY - bounds.top) / bounds.height * 2 - 1;
    const hue = (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
    choose({ ...hsv, hue, saturation: Math.min(1, Math.hypot(x, y)) });
  }

  return <div className="card-color-picker">
    <div className="card-color-wheel" style={wheel} aria-hidden="true"
      onPointerDown={event => {
        if (disabled || event.button !== 0) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        pickPoint(event);
      }}
      onPointerMove={event => {
        if (!disabled && event.currentTarget.hasPointerCapture(event.pointerId)) pickPoint(event);
      }}>
      <span className="card-color-point" />
    </div>
    <div className="card-color-inputs">
      <label htmlFor={hexId}>{t("hexColor")}</label>
      <div className="hex-color-field">
        <span className="card-color-sample" style={{ backgroundColor: color }} aria-hidden="true" />
        <input id={hexId} value={value} spellCheck={false} autoComplete="off" maxLength={8}
          aria-invalid={!valid} aria-describedby={valid ? undefined : hexId + "-error"}
          onChange={event => onChange(event.target.value)} />
      </div>
      {!valid && <span className="field-error" id={hexId + "-error"}>{t("hexColorHelp")}</span>}
      <label>{t("hue")}<input type="range" min="0" max="359" value={Math.floor(hsv.hue)}
        onChange={event => choose({ ...hsv, hue: event.currentTarget.valueAsNumber })} /></label>
      <label>{t("saturation")}<input type="range" min="0" max="100" value={Math.round(hsv.saturation * 100)}
        onChange={event => choose({ ...hsv, saturation: event.currentTarget.valueAsNumber / 100 })} /></label>
      <label>{t("brightness")}<input type="range" min="0" max="100" value={Math.round(hsv.brightness * 100)}
        onChange={event => choose({ ...hsv, brightness: event.currentTarget.valueAsNumber / 100 })} /></label>
    </div>
  </div>;
}
