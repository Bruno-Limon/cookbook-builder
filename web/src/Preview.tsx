import { ChevronLeft, ChevronRight, Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, json, query } from "./api";
import type { Book, Preview, Recipe } from "./types";
import { ErrorBox } from "./ui";

const pxPerMm = 96 / 25.4;

export function Paper({ html, height, onFit }: {
  html: string; height: number; onFit?: (result: { height: number; areas?: string[]; error?: string }) => void;
}) {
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
      <iframe ref={frame} title={height === 297 ? "Cookbook sheet" : "Printable recipe card"} sandbox={onFit ? "allow-scripts" : ""}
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

export function CardPreview({ id, draft, revision, expanded, onExpand }: {
  id?: string; draft?: Recipe; revision?: number; expanded: boolean; onExpand: () => void;
}) {
  const path = draft && (id || draft.name.trim()) ? "/previews/card" : id ? "/recipes/" + id + "/preview" : null;
  const { proof, pending, error } = useProof(path, path === "/previews/card" ? draft : undefined, draft ? 280 : 0, revision);
  return <MeasuredCard proof={proof} pending={pending} error={error}
    expanded={expanded} onExpand={onExpand} empty={path === null} />;
}

function MeasuredCard({ proof, pending, error, expanded, onExpand, empty }: {
  proof?: Preview;
  pending: boolean;
  error: unknown;
  expanded: boolean;
  onExpand: () => void;
  empty: boolean;
}) {
  const [fit, setFit] = useState<{ html?: string; height: number; areas?: string[]; error?: string }>({ height: 99 });
  const currentFit = fit.html === proof?.html ? fit : { height: 99 };
  return <aside className="proof-pane" aria-label="Recipe preview">
    <div className="proof-heading">
      <div><h2>Card preview</h2>{proof && <span className="muted">210 × {currentFit.height} mm</span>}</div>
      <button className="button small" onClick={onExpand} type="button" aria-pressed={expanded}>
        {expanded ? <Minimize2 size={15} /> : <Maximize2 size={15} />}{expanded ? "Show editor" : "Expand"}
      </button>
    </div>
    <ErrorBox error={error} />
    {empty && <p className="empty small-empty">Enter a recipe name to see its card.</p>}
    {pending && <p className="preview-status muted" role="status">{proof ? "Updating preview…" : "Rendering card…"}</p>}
    {error != null && proof && <p className="muted">Showing the last valid preview.</p>}
    {proof && <>
      <Paper html={proof.html} height={currentFit.height} onFit={result => setFit({ ...result, html: proof.html })} />
      {currentFit.error && <p className="notice error" role="alert">{currentFit.error}</p>}
      {!!currentFit.areas?.length && <p className="notice error" role="alert">
        This double card exceeds the print area in {currentFit.areas.map(area => area.replace(/-/g, " ")).join(", ")}.
      </p>}
      {proof.warnings?.map(warning => <p key={warning} className="muted proof-note">{warning}</p>)}
    </>}
  </aside>;
}

export function SheetPreview({ book, sheet, onSheet }: { book: Book; sheet: number; onSheet: (sheet: number) => void }) {
  const ready = book.title.trim() && book.entries.length > 0;
  const { proof, pending, error } = useProof(ready ? "/previews/book" + query({ sheet }) : null, book, 420);
  return <aside className="proof-pane sheet-proof" aria-label="Cookbook preview">
    <div className="proof-heading">
      <div><h2>Sheet preview</h2><span className="muted">A4 · Sheet {sheet}</span></div>
      <div className="row-actions">
        <button className="icon-button" type="button" aria-label="Previous sheet" disabled={sheet <= 1 || pending}
          onClick={() => onSheet(sheet - 1)}><ChevronLeft size={18} /></button>
        <button className="icon-button" type="button" aria-label="Next sheet" disabled={!proof?.has_next || pending || !!error}
          onClick={() => onSheet(sheet + 1)}><ChevronRight size={18} /></button>
      </div>
    </div>
    {!ready && <p className="empty small-empty">Name the cookbook and add a recipe to preview the first sheet.</p>}
    {pending && <p className="muted" role="status">Laying out sheet {sheet}…</p>}
    <ErrorBox error={error} />
    {!pending && !error && proof && ready && <Paper html={proof.html} height={297} />}
  </aside>;
}
