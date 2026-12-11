import { ChevronLeft, ChevronRight, Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, json, query } from "./api";
import { useLanguage } from "./i18n";
import type { MessageKey } from "./messages";
import type { Book, CardDesign, Preview, Recipe } from "./types";
import { DiagnosticMessage, ErrorBox } from "./ui";

const pxPerMm = 96 / 25.4;
const fitAreas: Readonly<Record<string, MessageKey | undefined>> = {
  title: "title", metadata: "metadata", origins: "origins", origin: "origin", "cooking-time": "time",
  calories: "calories", rating: "difficulty", symbols: "icons", description: "description",
  "group-title": "groupTitle", ingredients: "ingredients", steps: "steps",
};

export function Paper({ html, height, onFit }: {
  html: string; height: number; onFit?: (result: { height: number; areas?: string[]; error?: string }) => void;
}) {
  const { t } = useLanguage();
  const viewport = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const width = 210 * pxPerMm;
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
  const scale = Math.min(1, available / width);
  return <div className="paper-viewport" ref={viewport}>
    <div className="paper-window" style={{ width: width * scale, height: height * pxPerMm * scale }}>
      <iframe ref={frame} title={t(height === 297 ? "cookbookSheet" : "printableRecipe")} sandbox={onFit ? "allow-scripts" : ""}
        srcDoc={html} style={{ width: Math.ceil(width), height: Math.ceil(height * pxPerMm), transform: "scale(" + scale + ")" }} />
    </div>
  </div>;
}

function useProof(path: string | null, body?: Book | Recipe, debounce = 0, revision = 0) {
  const [proof, setProof] = useState<Preview>();
  const [error, setError] = useState<unknown>();
  const [pending, setPending] = useState(false);
  useEffect(() => {
    if (!path) {
      setProof(undefined);
      setPending(false);
      setError(undefined);
      return;
    }
    setPending(true);
    setError(undefined);
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      api<Preview>(path, body ? json(body, "POST", controller.signal) : { signal: controller.signal }).then(result => {
        if (controller.signal.aborted) return;
        setProof(result);
        setPending(false);
      }, reason => {
        if (controller.signal.aborted) return;
        setError(reason);
        setPending(false);
      });
    }, debounce);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [path, body, debounce, revision]);
  return { proof, pending, error };
}

export function CardPreview({ id, draft, design, revision, expanded, onExpand, controls }: {
  id?: string; draft?: Recipe; design?: CardDesign; revision?: number; expanded: boolean; onExpand: () => void;
  controls?: ReactNode;
}) {
  const previewDraft = draft && (id || draft.name.trim());
  const path = previewDraft ? "/previews/card" : id ? "/recipes/" + id + "/preview" : null;
  const url = path && design ? path + query(design) : path;
  const { proof, pending, error } = useProof(url, previewDraft ? draft : undefined, draft || design ? 200 : 0, revision);
  return <MeasuredCard proof={proof} pending={pending} error={error}
    expanded={expanded} onExpand={onExpand} empty={path === null} controls={controls} />;
}

function MeasuredCard({ proof, pending, error, expanded, onExpand, empty, controls }: {
  proof?: Preview;
  pending: boolean;
  error: unknown;
  expanded: boolean;
  onExpand: () => void;
  empty: boolean;
  controls?: ReactNode;
}) {
  const { t } = useLanguage();
  const [fit, setFit] = useState<{ html?: string; height: number; areas?: string[]; error?: string }>({ height: 99 });
  const currentFit = fit.html === proof?.html ? fit : { height: proof?.height_mm ?? 99 };
  return <aside className="proof-pane" aria-label={t("recipePreview")}>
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
      <Paper html={proof.html} height={currentFit.height} onFit={result => setFit({ ...result, html: proof.html })} />
      {currentFit.error && <p className="notice error" role="alert">{t("measureCardFailed")}</p>}
      {!!currentFit.areas?.length && <p className="notice error" role="alert">
        {t(currentFit.height === 99 ? "singleCardOverflow" : "doubleCardOverflow", {
          areas: currentFit.areas.map(area => {
            const name = area.split(" ")[0];
            const message = Object.hasOwn(fitAreas, name) ? fitAreas[name] : undefined;
            return message ? t(message).toLowerCase() : area.replace(/-/g, " ");
          }).join(", "),
        })}
      </p>}
      {proof.warnings?.map(warning => <div key={warning} className="muted proof-note">
        <DiagnosticMessage message={warning} fallback="artworkProblem" />
      </div>)}
    </>}
  </aside>;
}

export function SheetPreview({ book, sheet, onSheet }: { book: Book; sheet: number; onSheet: (sheet: number) => void }) {
  const { t } = useLanguage();
  const ready = book.title.trim() && book.entries.length > 0;
  const { proof, pending, error } = useProof(ready ? "/previews/book" + query({ sheet }) : null, book, 420);
  return <aside className="proof-pane" aria-label={t("cookbookPreview")}>
    <div className="proof-heading">
      <div><h2>{t("sheetPreview")}</h2><span className="muted">{t("sheetNumber", { sheet })}</span></div>
      <div className="row-actions">
        <button className="icon-button" type="button" aria-label={t("previousSheet")} disabled={sheet <= 1 || pending}
          onClick={() => onSheet(sheet - 1)}><ChevronLeft size={18} /></button>
        <button className="icon-button" type="button" aria-label={t("nextSheet")} disabled={!proof?.has_next || pending || !!error}
          onClick={() => onSheet(sheet + 1)}><ChevronRight size={18} /></button>
      </div>
    </div>
    {!ready && <p className="empty small-empty">{t("sheetNotReady")}</p>}
    {pending && <p className="muted" role="status">{t("layingOutSheet", { sheet })}</p>}
    <ErrorBox error={error} />
    {!pending && !error && proof && ready && <Paper html={proof.html} height={297} />}
  </aside>;
}
