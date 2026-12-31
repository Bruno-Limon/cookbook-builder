import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { query, request } from "./api";
import { useLanguage } from "./i18n";
import type { PhotoCrop, PhotoSources } from "./types";

export type PhotoBox = { x: number; y: number; width: number; height: number };
export type LivePhoto = { key: string; file: Blob; crop: PhotoCrop };
type LoadedPhoto = Omit<LivePhoto, "crop"> & { width: number; height: number };
export const photoAspect = 20 / 33;

export function usePhotoSource(sources: PhotoSources | undefined) {
  const [result, setResult] = useState<{ key: string; photo?: LoadedPhoto; error?: unknown }>();
  const key = sources?.original &&
    "/assets/" + encodeURIComponent(sources.id) + "/image" + query({ variant: "original", v: sources.original });
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    async function load(path: string) {
      try {
        const file = await (await request(path, { signal: controller.signal })).blob();
        const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
        const photo = { key: path, file, width: bitmap.width, height: bitmap.height };
        bitmap.close();
        if (!controller.signal.aborted) setResult({ key: path, photo });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ key: path, error });
      }
    }
    void load(key);
    return () => controller.abort();
  }, [key]);
  return key && result?.key === key ? result : undefined;
}

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
const round = (value: number) => Math.round(value * 1_000_000) / 1_000_000;
const cropWidth = (crop: PhotoCrop) => crop.right - crop.left;
const cropHeight = (crop: PhotoCrop) => crop.bottom - crop.top;
const cropAt = (left: number, top: number, width: number, height: number): PhotoCrop => ({
  left: round(left), top: round(top), right: round(left + width), bottom: round(top + height),
});

export function centerCrop(photo: { width: number; height: number }): PhotoCrop {
  const source = photo.width / photo.height;
  const width = Math.min(1, photoAspect / source);
  const height = Math.min(1, source / photoAspect);
  return cropAt((1 - width) / 2, (1 - height) / 2, width, height);
}

export function squareCrop(crop: PhotoCrop): PhotoCrop {
  const trim = (1 - photoAspect) * cropHeight(crop) / 2;
  return { ...crop, top: crop.top + trim, bottom: crop.bottom - trim };
}

function moveCrop(crop: PhotoCrop, x: number, y: number): PhotoCrop {
  const width = cropWidth(crop);
  const height = cropHeight(crop);
  return cropAt(clamp(crop.left - x * width, 0, 1 - width), clamp(crop.top - y * height, 0, 1 - height), width, height);
}

function resizeCrop(crop: PhotoCrop, x: number, y: number, proportional: boolean, center: PhotoCrop): PhotoCrop {
  const width = cropWidth(crop);
  const height = cropHeight(crop);
  const minWidth = Math.max(0.00101, cropWidth(center) / 16);
  const minHeight = Math.max(0.00101, cropHeight(center) / 16);
  const scale = clamp(Math.exp(-(x + y)), Math.min(1, Math.max(minWidth / width, minHeight / height)),
    Math.min(1 / width, 1 / height));
  const nextWidth = proportional ? width * scale : clamp(width * Math.exp(-2 * x), Math.min(minWidth, width), 1);
  const nextHeight = proportional ? height * scale : clamp(height * Math.exp(-2 * y), Math.min(minHeight, height), 1);
  return cropAt(clamp(crop.left + (width - nextWidth) / 2, 0, 1 - nextWidth),
    clamp(crop.top + (height - nextHeight) / 2, 0, 1 - nextHeight), nextWidth, nextHeight);
}

const handles = [
  ["nw", -1, -1], ["n", 0, -1], ["ne", 1, -1], ["w", -1, 0],
  ["e", 1, 0], ["sw", -1, 1], ["s", 0, 1], ["se", 1, 1],
] as const;
type Handle = typeof handles[number];

export function PhotoHandles({ box, scale = 1, crop, center, onChange }: {
  box?: PhotoBox; scale?: number; crop: PhotoCrop; center: PhotoCrop; onChange: (crop: PhotoCrop) => void;
}) {
  const { t } = useLanguage();
  const overlay = useRef<HTMLDivElement>(null);
  const drag = useRef<{ id: number; x: number; y: number; width: number; height: number; crop: PhotoCrop; handle?: Handle }>(undefined);

  function start(event: PointerEvent<HTMLElement>, handle?: Handle) {
    if (event.button !== 0 || drag.current || !overlay.current) return;
    event.stopPropagation();
    const { width, height } = overlay.current.getBoundingClientRect();
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, width, height, crop, handle };
    overlay.current.setPointerCapture(event.pointerId);
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const initial = drag.current;
    if (!initial || initial.id !== event.pointerId) return;
    const x = (event.clientX - initial.x) / initial.width;
    const y = (event.clientY - initial.y) / initial.height;
    if (!initial.handle) {
      onChange(moveCrop(initial.crop, x, y));
    } else {
      const [, horizontal, vertical] = initial.handle;
      onChange(resizeCrop(initial.crop, horizontal * x, vertical * y, Boolean(horizontal && vertical), center));
    }
  }

  function keyMove(event: KeyboardEvent<HTMLElement>, handle?: Handle) {
    const step = event.shiftKey ? 0.1 : 0.025;
    const x = event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0;
    const y = event.key === "ArrowUp" ? -step : event.key === "ArrowDown" ? step : 0;
    if (!x && !y) return;
    event.preventDefault();
    event.stopPropagation();
    if (!handle) onChange(moveCrop(crop, x, y));
    else {
      const [, horizontal, vertical] = handle;
      onChange(resizeCrop(crop, x * horizontal, y * vertical, Boolean(horizontal && vertical), center));
    }
  }

  return <div ref={overlay} className="photo-handles" role="group" tabIndex={0} aria-label={t("moveCardPhoto")}
    style={box ? { left: box.x * scale, top: box.y * scale, width: box.width * scale, height: box.height * scale } : { inset: 0 }}
    onPointerDown={startEvent => start(startEvent)} onPointerMove={move}
    onLostPointerCapture={() => { drag.current = undefined; }} onKeyDown={keyMove}>
    {handles.map(handle => {
      const [edge, horizontal, vertical] = handle;
      const label = t(horizontal && vertical ? "zoomCardPhoto" : horizontal ? "stretchCardPhotoWidth" : "stretchCardPhotoHeight");
      return <button key={edge} type="button" className={`photo-handle photo-handle-${edge}`}
        style={{ left: `clamp(8px, ${(horizontal + 1) * 50}%, 100% - 8px)`,
          top: `clamp(8px, ${(vertical + 1) * 50}%, 100% - 8px)` }}
        aria-label={label} title={label} onPointerDown={event => start(event, handle)}
        onKeyDown={event => keyMove(event, handle)} />;
    })}
  </div>;
}

export function ImportPhotoFrame({ url, crop, onChange }: {
  url: string; crop?: PhotoCrop; onChange: (crop: PhotoCrop) => void;
}) {
  const { t } = useLanguage();
  const [center, setCenter] = useState<PhotoCrop>();
  const [failed, setFailed] = useState(false);
  const width = crop ? cropWidth(crop) : 1;
  const height = crop ? cropHeight(crop) : 1;
  if (failed) return <p role="alert">{t("invalidImage")}</p>;
  return <div>
    <p className="muted">{t("framePhotoHelp")}</p>
    <div className="import-photo-frame">
      <img src={url} alt={t("selectedImage")} draggable={false} onError={() => setFailed(true)}
        style={{ width: `${100 / width}%`, height: `${100 / height}%`, left: `${-100 * (crop?.left ?? 0) / width}%`,
          top: `${-100 * (crop?.top ?? 0) / height}%` }}
        onLoad={({ currentTarget: image }) => {
          const initial = centerCrop({ width: image.naturalWidth, height: image.naturalHeight });
          setCenter(initial);
          onChange(initial);
        }} />
      {crop && center && <PhotoHandles crop={crop} center={center} onChange={onChange} />}
    </div>
    {center && <button className="button small" type="button" onClick={() => onChange(center)}>{t("centerPhoto")}</button>}
  </div>;
}
