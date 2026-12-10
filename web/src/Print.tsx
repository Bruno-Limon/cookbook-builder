import { Download, ExternalLink, Printer, X } from "lucide-react";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, json } from "./api";
import type { Export, PrintOptions } from "./types";
import { ErrorBox } from "./ui";

type ExportContextValue = {
  busy: boolean;
  start: (kind: "card" | "book", id: string, options: PrintOptions) => Promise<void>;
};
const ExportContext = createContext<ExportContextValue | null>(null);

export function PrintWorkspace({ children }: { children: ReactNode }) {
  const [job, setJob] = useState<Export>();
  const [error, setError] = useState<unknown>();
  const [starting, setStarting] = useState(false);
  const runningId = job?.status === "rendering" ? job.id : null;
  useEffect(() => {
    if (!runningId) return;
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const result = await api<Export>("/exports/" + runningId, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setJob(result);
        if (result.status === "rendering") timer = window.setTimeout(poll, 800);
      } catch (reason) {
        if (!controller.signal.aborted) {
          setJob(undefined);
          setError(reason);
        }
      }
    }
    timer = window.setTimeout(poll, 450);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [runningId]);

  async function start(kind: "card" | "book", id: string, options: PrintOptions) {
    setStarting(true);
    setError(undefined);
    try {
      setJob(await api<Export>("/exports/" + kind + "/" + id, json(options)));
    } finally {
      setStarting(false);
    }
  }
  return <ExportContext.Provider value={{ busy: starting || runningId !== null, start }}>
    <div className="export-notices">
      <ErrorBox error={error} />
      {job && <div className={"notice export-notice " + (job.status === "failed" ? "error" : "")} role="status">
        <div>
          <strong>{job.status === "ready" ? "PDF ready" : job.status === "failed" ? "Export failed" : "Generating PDF…"}</strong>
          {job.status !== "rendering" && <p>{job.message ?? job.filename}</p>}
        </div>
        {job.status === "ready" && <div className="actions">
          <a className="button small" target="_blank" rel="noreferrer" href={"/api/exports/" + job.id + "/file"}><ExternalLink size={15} />Open PDF</a>
          <a className="button small" href={"/api/exports/" + job.id + "/file?download=true"}><Download size={15} />Download</a>
        </div>}
        {job.status !== "rendering" && <button className="icon-button" type="button" aria-label="Dismiss export status"
          onClick={() => setJob(undefined)}><X size={17} /></button>}
      </div>}
    </div>
    {children}
  </ExportContext.Provider>;
}

export function PrintButton({ kind, ready, dirty, prepare }: {
  kind: "card" | "book"; ready: boolean; dirty: boolean; prepare: () => Promise<string | null>;
}) {
  const exports = useContext(ExportContext);
  const [resolution, setResolution] = useState("");
  const [ppi, setPpi] = useState("");
  const [quality, setQuality] = useState("");
  const [error, setError] = useState<unknown>();
  const [working, setWorking] = useState(false);
  const [open, setOpen] = useState(false);

  async function print() {
    if (!ready || !exports) return;
    setWorking(true);
    setError(undefined);
    try {
      const id = await prepare();
      if (!id) return;
      await exports.start(kind, id, {
        resolution: resolution && resolution !== "custom" ? resolution : undefined,
        ppi: resolution === "custom" ? Number(ppi) : undefined,
        jpeg_quality: quality ? Number(quality) : undefined,
      });
      setOpen(false);
    } catch (reason) {
      setError(reason);
    } finally {
      setWorking(false);
    }
  }
  return <div className="print-control">
    <button className="button" type="button" aria-expanded={open} onClick={() => setOpen(!open)}
      disabled={!ready || exports?.busy}><Printer size={16} /> Print PDF</button>
    {open && <div className="popover print-options">
      <h2>{kind === "card" ? "Print card" : "Print cookbook"}</h2>
      <ErrorBox error={error} />
      <label>Photo resolution
        <select value={resolution} onChange={event => setResolution(event.target.value)}>
          <option value="">Registered portrait</option><option value="high">High</option>
          <option value="medium">Medium</option><option value="low">Low</option><option value="custom">Custom PPI</option>
        </select>
      </label>
      {resolution === "custom" && <label>Photo PPI<input type="number" min="1" step="1" value={ppi}
        onChange={event => setPpi(event.target.value)} /></label>}
      <label>JPEG quality<input type="number" min="1" max="95" step="1" placeholder="Default" value={quality}
        onChange={event => setQuality(event.target.value)} /></label>
      <button className="button primary" type="button" disabled={working || exports?.busy || !ready || (resolution === "custom" && !ppi)}
        onClick={() => void print()}>{working ? "Preparing…" : dirty ? "Save & print" : "Generate PDF"}</button>
    </div>}
  </div>;
}
