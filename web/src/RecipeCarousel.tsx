import { memo, useCallback, useEffect, useEffectEvent, useLayoutEffect, useRef, useState,
  type CSSProperties, type MouseEvent, type PointerEvent } from "react";
import { Link } from "react-router-dom";
import { useLanguage } from "./i18n";
import { SavedCardPaper } from "./Preview";
import type { RecipeRow } from "./types";
import { PageControl, Thumbnail } from "./ui";

type PointerSample = { coordinate: number; time: number };

type Drag = {
  pointer: number;
  coordinate: number;
  crossCoordinate: number;
  origin: number;
  stride: number;
  moving: boolean;
  samples: PointerSample[];
};

const previewRadius = 3;
const fadePerCard = .37;
const flickWindow = 90;
const CardPaper = memo(SavedCardPaper);

function useCarouselMotion(count: number, initial: number, vertical = false) {
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag>(null);
  const suppressClick = useRef(false);
  const frame = useRef(0);
  const wheel = useRef({ distance: 0, time: 0 });
  const clamp = useCallback((index: number) => Math.max(0, Math.min(index, count - 1)), [count]);
  const [active, setActive] = useState(() => clamp(initial));
  const [position, setPosition] = useState(active);
  const currentPosition = useRef(position);
  const destination = useRef(active);

  useLayoutEffect(() => () => cancelAnimationFrame(frame.current), []);

  const move = useCallback((next: number) => {
    currentPosition.current = clamp(next);
    setPosition(currentPosition.current);
  }, [clamp]);

  const show = useCallback((index: number) => {
    cancelAnimationFrame(frame.current);
    drag.current = null;
    wheel.current.distance = 0;
    delete track.current?.dataset.dragging;
    const target = clamp(index);
    const origin = currentPosition.current;
    const distance = Math.abs(target - origin);
    destination.current = target;
    setActive(target);
    if (distance < .001 || distance > previewRadius || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      move(target);
      return;
    }
    const duration = Math.min(370, 160 + distance * 95);
    const start = performance.now();
    function settle(time: number) {
      const progress = Math.min(1, Math.max(0, (time - start) / duration));
      const eased = 1 - (1 - progress) ** 3;
      move(origin + (target - origin) * eased);
      if (progress < 1) frame.current = requestAnimationFrame(settle);
    }
    frame.current = requestAnimationFrame(settle);
  }, [clamp, move]);

  const scrollCarousel = useEffectEvent((event: WheelEvent) => {
    if (event.ctrlKey || !event.cancelable || drag.current) return;
    const horizontal = Math.abs(event.deltaX) > Math.abs(event.deltaY);
    const delta = horizontal ? (vertical ? 0 : event.deltaX) : event.deltaY;
    if (!delta) return;
    const index = destination.current;
    const direction = Math.sign(delta);
    if (index + direction < 0 || index + direction >= count) return;
    event.preventDefault();

    const input = wheel.current;
    if (event.timeStamp - input.time > 160 || Math.sign(input.distance) !== direction) input.distance = 0;
    input.time = event.timeStamp;
    // Wheel events can report pixels, lines or pages, depending on the device.
    const unit = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 32 : event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? 80 : 1;
    const pixelsPerRecipe = 80;
    input.distance += delta * unit;
    const steps = Math.trunc(input.distance / pixelsPerRecipe);
    if (!steps) return;
    const remainder = input.distance - steps * pixelsPerRecipe;
    show(index + steps);
    input.distance = remainder;
  });

  useEffect(() => {
    const stage = track.current;
    if (!stage) return;
    const onWheel = (event: WheelEvent) => scrollCarousel(event);
    stage.addEventListener("wheel", onWheel, { passive: false });
    return () => stage.removeEventListener("wheel", onWheel);
  }, [track]);

  const coordinate = (event: PointerEvent) => vertical ? event.clientY : event.clientX;
  const crossCoordinate = (event: PointerEvent) => vertical ? event.clientX : event.clientY;

  function startDrag(event: PointerEvent<HTMLDivElement>) {
    if (!event.isPrimary || event.button !== 0) return;
    suppressClick.current = false;
    if (count < 2 || (event.target instanceof Element && event.target.closest("a"))) return;
    const { pointerId, timeStamp, currentTarget } = event;
    const length = vertical ? currentTarget.clientHeight : currentTarget.clientWidth;
    cancelAnimationFrame(frame.current);
    drag.current = {
      pointer: pointerId, coordinate: coordinate(event), crossCoordinate: crossCoordinate(event),
      origin: currentPosition.current, stride: Math.min(vertical ? 144 : 440, length * .55), moving: false,
      samples: [{ coordinate: coordinate(event), time: timeStamp }],
    };
  }

  function moveDrag(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (current?.pointer !== event.pointerId) return;
    const { timeStamp, currentTarget } = event;
    const point = coordinate(event);
    const distance = current.coordinate - point;
    if (!current.moving) {
      if (Math.abs(distance) < 6 || (event.pointerType !== "mouse" &&
        Math.abs(distance) <= Math.abs(current.crossCoordinate - crossCoordinate(event)))) return;
      current.moving = true;
      suppressClick.current = true;
      // Capture on the stage once dragging, so a tap can still activate a preview button.
      currentTarget.setPointerCapture(event.pointerId);
      currentTarget.dataset.dragging = "true";
    }
    current.samples = current.samples.filter(sample => timeStamp - sample.time <= flickWindow);
    current.samples.push({ coordinate: point, time: timeStamp });
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => move(current.origin + distance / current.stride));
  }

  function endDrag(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (current?.pointer !== event.pointerId) return;
    const anchor = Math.round(current.origin);
    const point = coordinate(event);
    const distance = current.coordinate - point;
    const threshold = Math.max(12, Math.min(24, current.stride * .06));
    if (event.type !== "pointerup" || !current.moving || Math.abs(distance) < threshold) {
      show(anchor);
      return;
    }

    const direction = Math.sign(distance);
    const recent = current.samples.find(sample => event.timeStamp - sample.time <= flickWindow);
    const speed = recent ? direction * (recent.coordinate - point) / Math.max(16, event.timeStamp - recent.time) : 0;
    // Only carry momentum in the direction of the drag, using a recent sample window.
    const coast = speed >= .45 ? Math.min(speed * 130, current.stride * 2) : 0;
    const steps = Math.max(1, Math.round((Math.abs(distance) + coast) / current.stride));
    show(anchor + direction * steps);
  }

  function stopDragClick(event: MouseEvent) {
    if (!suppressClick.current || event.detail === 0) return;
    event.preventDefault();
    event.stopPropagation();
  }

  return { track, active, position, destination, show, handlers: {
    onPointerDown: startDrag, onPointerMove: moveDrag, onPointerUp: endDrag,
    onPointerCancel: endDrag, onClickCapture: stopDragClick,
    onPointerLeave: (event: PointerEvent<HTMLDivElement>) => { if (!drag.current?.moving) endDrag(event); },
    onLostPointerCapture: (event: PointerEvent<HTMLDivElement>) => { if (event.target === event.currentTarget) endDrag(event); },
  }};
}

function slideStyle(depth: number): CSSProperties {
  const distance = Math.abs(depth);
  // Blend the overlapping part of the next slide as it takes the foreground.
  const blending = depth > 0 && depth < 1;
  return {
    "--recipe-depth": depth,
    "--recipe-scale": 1 - Math.min(previewRadius, distance) * .105,
    "--recipe-blend": blending ? Math.min(1, (1 - depth) * 1.5) : undefined,
    opacity: Math.max(0, 1 - distance * fadePerCard),
    zIndex: blending ? 401 : Math.round((previewRadius + 1 - distance) * 100),
  } as CSSProperties;
}

const RecipePhotoCarousel = memo(function RecipePhotoCarousel({ rows, mainIndex, onSelect }: {
  rows: RecipeRow[]; mainIndex: number; onSelect: (index: number) => void;
}) {
  const { t } = useLanguage();
  const { track, active, position, destination, show, handlers } = useCarouselMotion(rows.length, mainIndex, true);
  const visible = Math.round(position);
  const first = Math.max(0, visible - previewRadius);

  useLayoutEffect(() => {
    if (mainIndex !== destination.current) show(mainIndex);
  }, [mainIndex, destination, show]);

  function choose(index: number) {
    show(index);
    onSelect(index);
  }

  return <div className="recipe-photo-carousel">
    <div ref={track} className="recipe-photo-track" tabIndex={0} role="group" aria-label={t("recipePhotos")}
      {...handlers} onKeyDown={event => {
        if (event.key === "Enter" || event.key === " ") {
          if (event.target !== event.currentTarget) return;
          event.preventDefault();
          choose(active);
          return;
        }
        const next = { ArrowUp: active - 1, ArrowDown: active + 1, Home: 0, End: rows.length - 1 }[event.key];
        if (typeof next !== "number") return;
        event.preventDefault();
        event.currentTarget.focus({ preventScroll: true });
        show(next);
      }}>
      {rows.slice(first, visible + previewRadius + 1).map((row, offset) => {
        const index = first + offset;
        const depth = index - position;
        return <button key={row.id} type="button" className="recipe-photo-tile" tabIndex={-1}
          aria-label={t("previewNamedRecipe", { name: row.name })} aria-current={index === active || undefined}
          data-blending={depth > 0 && depth < 1 || undefined} hidden={Math.abs(depth) * fadePerCard >= 1}
          style={slideStyle(depth)} onClick={() => choose(index)}>
          <Thumbnail id={row.photo} size={240} />
        </button>;
      })}
    </div>
    <p className="recipe-photo-name" aria-live="polite">{rows[active].name}</p>
  </div>;
});

export function RecipeCarousel({ rows, initialOffset, listQuery, searchParams, revision }: {
  rows: RecipeRow[]; initialOffset: number; listQuery: string;
  searchParams: URLSearchParams; revision: number;
}) {
  const { t } = useLanguage();
  const restored = rows.findIndex(row => row.id === searchParams.get("card"));
  const { track, active, position, show, handlers } = useCarouselMotion(rows.length, restored >= 0 ? restored : initialOffset);
  const visible = Math.round(position);
  const first = Math.max(0, visible - previewRadius);
  const end = visible + previewRadius + 1;
  const recipe = rows[active];
  const returnParams = new URLSearchParams(searchParams);
  returnParams.set("card", recipe.id);
  const returnQuery = "?" + returnParams.toString();

  return <section className="recipe-carousel" aria-label={t("carouselView")}>
    <div className="recipe-carousel-heading">
      <h2><Link to={"/recipes/" + recipe.id} state={{ recipeListQuery: listQuery,
        recipeListReturnQuery: returnQuery }}>{recipe.name}</Link></h2>
      <PageControl kind="recipes" page={active + 1} pages={rows.length} onPage={number => show(number - 1)} />
    </div>
    <div className="recipe-carousel-body">
      <div ref={track} className="recipe-carousel-track" tabIndex={0} role="group" aria-label={t("recipeCards")}
        {...handlers} onKeyDown={event => {
          const next = { ArrowLeft: active - 1, ArrowRight: active + 1, Home: 0, End: rows.length - 1 }[event.key];
          if (typeof next !== "number") return;
          event.preventDefault();
          show(next);
        }}>
        {rows.slice(first, end).map((row, offset) => {
          const index = first + offset;
          const depth = index - position;
          const current = index === active;
          return <div className="recipe-carousel-slide" key={row.id} aria-hidden={current ? false : undefined}
            data-blending={depth > 0 && depth < 1 || undefined} style={slideStyle(depth)}>
            <div className="recipe-carousel-paper" aria-hidden={!current}>
              <CardPaper id={row.id} revision={revision} listQuery={listQuery} returnQuery={current ? returnQuery : undefined} />
            </div>
            {!current && Math.abs(depth) * fadePerCard < 1 && <button type="button" className="recipe-carousel-jump"
              tabIndex={Math.abs(index - active) === 1 ? undefined : -1}
              aria-label={t("previewNamedRecipe", { name: row.name })} onClick={() => {
                track.current?.focus({ preventScroll: true });
                show(index);
              }} />}
          </div>;
        })}
      </div>
      <RecipePhotoCarousel rows={rows} mainIndex={active} onSelect={show} />
    </div>
  </section>;
}
