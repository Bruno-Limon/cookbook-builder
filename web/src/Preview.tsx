import { Crop, Maximize2, Minimize2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { Link } from "react-router-dom";
import { api, json, query, useDebounced, useResource } from "./api";
import { useLanguage } from "./i18n";
import type { MessageKey } from "./messages";
import { centerCrop, PhotoHandles, squareCrop, usePhotoSource, type LivePhoto, type PhotoBox } from "./PhotoEditor";
import type { Book, BookPreview, CardDesign, PhotoCrop, PhotoSources, Preview, Recipe } from "./types";
import { DiagnosticMessage, ErrorBox, PageControl } from "./ui";

const pxPerMm = 96 / 25.4;
const fitAreas: Readonly<Record<string, MessageKey | undefined>> = {
  title: "title", metadata: "metadata", origins: "origins", origin: "origin", "cooking-time": "time",
  calories: "calories", rating: "difficulty", symbols: "icons", description: "description",
  "group-title": "groupTitle", ingredients: "ingredients", steps: "steps",
};

type CardFit = { height: number; areas?: string[]; error?: string; photoBox?: PhotoBox | null };

export function Paper({ html, height, visibleHeight = height, onFit, photoReady, livePhoto, liveCalories, overlay, interactive = true }: {
  html: string; height: number; onFit?: (result: CardFit) => void; photoReady?: boolean; livePhoto?: LivePhoto;
  visibleHeight?: number;
  liveCalories?: string;
  overlay?: (scale: number) => ReactNode;
  interactive?: boolean;
}) {
  const { t } = useLanguage();
  const viewport = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const width = 210 * pxPerMm;
  const sendCalories = useCallback(() => {
    if (liveCalories !== undefined) {
      frame.current?.contentWindow?.postMessage({ type: "cookbook-card-calories", text: liveCalories }, "*");
    }
  }, [liveCalories]);
  useEffect(sendCalories, [sendCalories]);
  const [available, setAvailable] = useState(0);
  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const size = () => setAvailable(element.clientWidth);
    size();
    const observer = new ResizeObserver(size);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    function measure(event: MessageEvent) {
      if (event.source === frame.current?.contentWindow && event.data?.type === "cookbook-card-fit") {
        onFit?.(event.data);
      }
    }
    window.addEventListener("message", measure);
    return () => window.removeEventListener("message", measure);
  }, [onFit]);
  useEffect(() => {
    if (photoReady) {
      frame.current?.contentWindow?.postMessage({ type: "cookbook-card-photo", ...livePhoto }, "*");
    }
  }, [html, photoReady, livePhoto]);
  const scale = Math.min(1, available / width);
  return <div className="paper-viewport" ref={viewport}>
    <div className="paper-window" style={{ width: width * scale, height: visibleHeight * pxPerMm * scale }}>
      <iframe ref={frame} title={t(height === 297 ? "cookbookSheet" : "printableRecipe")} sandbox={onFit ? "allow-scripts" : ""}
        tabIndex={interactive ? undefined : -1}
        srcDoc={html} onLoad={sendCalories}
        style={{ width: Math.ceil(width), height: Math.ceil(height * pxPerMm), transform: "scale(" + scale + ")",
          pointerEvents: interactive ? undefined : "none" }} />
      {overlay?.(scale)}
    </div>
  </div>;
}

function useProof<T = Preview>(path: string | null, body?: Book | Recipe, debounce = 0, revision = 0, paused = false) {
  const [loaded, setLoaded] = useState<{ path: string; body?: Book | Recipe; proof: T }>();
  const [error, setError] = useState<unknown>();
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (paused) return;
    if (!path) {
      setLoaded(undefined);
      setPending(false);
      setError(undefined);
      return;
    }
    setPending(true);
    setError(undefined);
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api<T>(path, body ? json(body, "POST", controller.signal) : { signal: controller.signal }).then(result => {
        if (controller.signal.aborted) return;
        setLoaded({ path, body, proof: result });
        setPending(false);
      }, reason => {
        if (controller.signal.aborted) return;
        setError(reason);
        setPending(false);
      });
    }, debounce);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [path, body, debounce, revision, paused]);
  return { loaded, proof: loaded?.proof, pending, error };
}

type PhotoEditing = {
  photoId?: string; crop?: PhotoCrop; disabled: boolean; onChange: (crop: PhotoCrop | undefined) => void;
};

export function SavedCardPaper({ id, revision, listQuery, returnQuery }: {
  id: string; revision: number; listQuery: string; returnQuery?: string;
}) {
  const { t } = useLanguage();
  const { data: proof, pending, error } = useResource<Preview>(`/recipes/${id}/preview`, revision);
  const [fit, setFit] = useState<CardFit & { html: string }>();
  if (!proof) return <div className="recipe-carousel-placeholder">
    {pending && <p className="muted">{t("renderingCard")}</p>}
    <ErrorBox error={error} />
  </div>;
  const currentFit = fit?.html === proof.html ? fit : { height: proof.height_mm ?? 99 };
  return <>
    <Paper html={proof.html} height={currentFit.height} visibleHeight={99} interactive={false}
      onFit={result => setFit({ ...result, html: proof.html })} />
    {returnQuery && <div className="recipe-carousel-notices">
      <CardFitNotice fit={currentFit} />
      {currentFit.height > 99 && <Link className="button small" to={"/recipes/" + id}
        state={{ recipeListQuery: listQuery, recipeListReturnQuery: returnQuery, expandCard: true }}>
        {t("doubleCardPreviewLink")}
      </Link>}
    </div>}
  </>;
}

function CardFitNotice({ fit }: { fit: CardFit }) {
  const { t } = useLanguage();
  return <>
    {fit.error && <p className="notice error" role="alert">{t("measureCardFailed")}</p>}
    {!!fit.areas?.length && <p className="notice error" role="alert">
      {t(fit.height === 99 ? "singleCardOverflow" : "doubleCardOverflow", {
        areas: fit.areas.map(area => {
          const name = area.split(" ")[0];
          const message = Object.hasOwn(fitAreas, name) ? fitAreas[name] : undefined;
          return message ? t(message).toLowerCase() : area.replace(/-/g, " ");
        }).join(", "),
      })}
    </p>}
  </>;
}

export function CardPreview({ id, draft, design, revision, expanded, onExpand, controls, photoEditor, liveCalories, hidden = false }: {
  id?: string; draft?: Recipe; design?: CardDesign; revision?: number; expanded: boolean; onExpand: () => void;
  controls?: ReactNode; photoEditor: PhotoEditing; liveCalories?: string; hidden?: boolean;
}) {
  const previewDraft = draft && (id || draft.name.trim());
  const path = previewDraft ? "/previews/card" : id ? "/recipes/" + id + "/preview" : null;
  const titleAccent = design?.title_accent;
  const url = path && design ? path + query({ image_side: design.image_side, layout: design.layout,
    accent_color: design.accent_color, show_ingredient_forms: design.show_ingredient_forms,
    title_accent: typeof titleAccent === "object" ? JSON.stringify(titleAccent) : titleAccent }) : path;
  const { proof, pending, error } = useProof(url, previewDraft ? draft : undefined, draft || design ? 200 : 0, revision, hidden);
  const sources = proof?.photo_sources?.reference === photoEditor.photoId ? proof?.photo_sources : undefined;
  return <MeasuredCard proof={proof} pending={pending} error={error}
    expanded={expanded} onExpand={onExpand} empty={path === null} controls={controls} photoEditor={photoEditor}
    sources={sources} liveCalories={liveCalories} hidden={hidden} />;
}

function MeasuredCard({ proof, pending, error, expanded, onExpand, empty, controls, photoEditor, sources, liveCalories, hidden }: {
  proof?: Preview;
  pending: boolean;
  error: unknown;
  expanded: boolean;
  onExpand: () => void;
  empty: boolean;
  controls?: ReactNode;
  photoEditor: PhotoEditing;
  sources?: PhotoSources;
  liveCalories?: string;
  hidden: boolean;
}) {
  const { t } = useLanguage();
  const [fit, setFit] = useState<CardFit & { html?: string }>({ height: 99 });
  const currentFit = fit.html === proof?.html ? fit : { height: proof?.height_mm ?? 99 };
  return <aside className="proof-pane" aria-label={t("recipePreview")} hidden={hidden}>
    <div className="proof-heading">
      <div>
        <h2>{t("cardPreview")}</h2>
        {proof && <span className="muted">210 × {currentFit.height} mm</span>}
        {proof && <span className="muted proof-updating" role="status">{pending ? t("updatingPreview") : ""}</span>}
      </div>
      <button className="button small" onClick={onExpand} type="button" aria-pressed={expanded}>
        {expanded ? <Minimize2 size={15} /> : <Maximize2 size={15} />}{t(expanded ? "showEditor" : "expand")}
      </button>
    </div>
    {controls}
    <ErrorBox error={error} />
    {empty && <p className="empty small-empty">{t("previewNeedsName")}</p>}
    {pending && !proof && <p className="preview-status muted" role="status">{t("renderingCard")}</p>}
    {error != null && proof && <p className="muted">{t("lastValidPreview")}</p>}
    {proof && <>
      <EditablePaper key={photoEditor.photoId} html={proof.html} fit={currentFit} sources={sources}
        onFit={result => setFit({ ...result, html: proof.html })} crop={photoEditor.crop}
        onChange={photoEditor.onChange} disabled={photoEditor.disabled} liveCalories={liveCalories} />
      <CardFitNotice fit={currentFit} />
      {proof.warnings?.map(warning => <div key={warning} className="muted proof-note">
        <DiagnosticMessage message={warning} fallback="artworkProblem" />
      </div>)}
    </>}
  </aside>;
}

function EditablePaper({ html, fit, onFit, sources, crop, disabled, onChange, liveCalories }: {
  html: string; fit: CardFit; onFit: (fit: CardFit) => void; sources?: PhotoSources;
  crop?: PhotoCrop; disabled: boolean; onChange: (crop: PhotoCrop | undefined) => void;
  liveCalories?: string;
}) {
  const { t } = useLanguage();
  const [session, setSession] = useState<{ before?: PhotoCrop }>();
  const box = fit.photoBox;
  const editable = Boolean(sources?.original && box && !disabled);
  const editing = Boolean(editable && session);
  const result = usePhotoSource(editing || crop ? sources : undefined);
  const loaded = result?.photo;
  const center = loaded ? centerCrop(loaded) : undefined;
  const livePhoto = box && loaded && crop ? { key: loaded.key, file: loaded.file,
    crop: fit.height === 198 ? squareCrop(crop) : crop } : undefined;

  useEffect(() => { if (disabled) setSession(undefined); }, [disabled]);

  useEffect(() => {
    if (editing && center && !crop) onChange(center);
  }, [editing, center, crop, onChange]);

  return <>
    {sources?.original && <div className="photo-tools">
      {editing ? <>
        <div className="actions">
          <button className="button small" type="button" disabled={!center}
            onClick={() => onChange(center)}>{t("centerPhoto")}</button>
          <button className="button small" type="button" disabled={!crop}
            onClick={() => setSession(undefined)}>{t("done")}</button>
          <button className="button small" type="button" onClick={() => {
            onChange(session?.before);
            setSession(undefined);
          }}>{t("cancel")}</button>
        </div>
        <p className="muted">{t("framePhotoHelp")}</p>
        {!result && <p className="muted" role="status">{t("loadingPhoto")}</p>}
        <ErrorBox error={result?.error} />
      </> : <div className="actions">
        <button className="button small" type="button" disabled={!editable} onClick={() => {
          setSession({ before: crop });
          onChange(undefined);
        }}>
          <Crop size={15} />{t("adjustPhoto")}
        </button>
      </div>}
    </div>}
    <Paper html={html} height={fit.height} onFit={onFit} photoReady={Boolean(box)} livePhoto={livePhoto} liveCalories={liveCalories}
      overlay={editing && box && crop && center ? scale => <PhotoHandles box={box} scale={scale}
        crop={crop} center={center} onChange={onChange} /> : undefined} />
  </>;
}

export function useBookPreview(book: Book, sheet: number) {
  const ready = Boolean(book.title.trim() && book.entries.length);
  const settled = useDebounced(book, 420);
  const path = ready && settled === book ? "/previews/book" + query({ sheet, clamp: true }) : null;
  const { loaded, pending, error } = useProof<BookPreview>(path, book);
  const layout = loaded?.body === book ? loaded.proof : undefined;
  const proof = loaded?.path === path && !pending && !error ? layout : undefined;
  return { ready, layout, proof, error: path ? error : undefined, pending: ready && (!path || pending || (!proof && !error)) };
}

export function SheetPreview({ preview, sheet, onSheet, paneRef }: {
  preview: ReturnType<typeof useBookPreview>; sheet: number; onSheet: (sheet: number) => void; paneRef: Ref<HTMLElement>;
}) {
  const { t } = useLanguage();
  const { ready, layout, proof, pending, error } = preview;
  const current = proof?.sheet ?? Math.min(sheet, layout?.sheet_count ?? sheet);
  return <aside ref={paneRef} className="proof-pane" aria-label={t("cookbookPreview")}>
    <div className="proof-heading">
      <div>
        <h2>{t("sheetPreview")}</h2><span className="muted">A4</span>
        {layout && <span className="muted proof-updating" role="status">{pending ? t("layingOutSheet", { sheet: current }) : ""}</span>}
      </div>
      {layout && <PageControl page={current} pages={layout.sheet_count} onPage={onSheet} kind="sheets" />}
    </div>
    {!ready && <p className="empty small-empty">{t("sheetNotReady")}</p>}
    {pending && !layout && <p className="muted" role="status">{t("layingOutBook")}</p>}
    <ErrorBox error={error} />
    {!error && layout && <Paper html={layout.html} height={297} />}
  </aside>;
}
