import { Download, ExternalLink, Printer, X } from "lucide-react";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, apiUrl, json } from "./api";
import { useLanguage } from "./i18n";
import type { Export, PrintOptions } from "./types";
import { DiagnosticMessage, ErrorBox } from "./ui";

type ExportContextValue = {
  busy: boolean;
  start: (kind: "card" | "book", id: string, options: PrintOptions) => Promise<void>;
};
const ExportContext = createContext<ExportContextValue | null>(null);

export function PrintWorkspace({ children }: { children: ReactNode }) {
  const { t } = useLanguage();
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
          <strong>{t(job.status === "ready" ? "pdfReady" : job.status === "failed" ? "exportFailed" : "generatingPdf")}</strong>
          {job.status === "failed" && job.message && <div><DiagnosticMessage message={job.message} fallback="printProblem" /></div>}
          {job.status === "ready" && <p>{job.filename}</p>}
        </div>
        {job.status === "ready" && <div className="actions">
          <a className="button small" target="_blank" rel="noreferrer" href={apiUrl("/exports/" + job.id + "/file")}><ExternalLink size={15} />{t("openPdf")}</a>
          <a className="button small" href={apiUrl("/exports/" + job.id + "/file?download=true")}><Download size={15} />{t("download")}</a>
        </div>}
        {job.status !== "rendering" && <button className="icon-button" type="button" aria-label={t("dismissExport")}
          onClick={() => setJob(undefined)}><X size={17} /></button>}
      </div>}
    </div>
    {children}
  </ExportContext.Provider>;
}

export function PrintButton({ kind, ready, dirty, prepare, onStarted }: {
  kind: "card" | "book"; ready: boolean; dirty: boolean; prepare: () => Promise<string | null>; onStarted?: () => void;
}) {
  const { t } = useLanguage();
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
      onStarted?.();
    } catch (reason) {
      setError(reason);
    } finally {
      setWorking(false);
    }
  }
  return <div className="print-control">
    <button className="button" type="button" aria-expanded={open} onClick={() => setOpen(!open)}
      disabled={!ready || exports?.busy}><Printer size={16} />{t("printPdf")}</button>
    {open && <div className="popover print-options">
      <h2>{t(kind === "card" ? "printCard" : "printCookbook")}</h2>
      <ErrorBox error={error} />
      <label>{t("photoResolution")}
        <select value={resolution} onChange={event => setResolution(event.target.value)}>
          <option value="">{t("registeredPortrait")}</option>
          {(["high", "medium", "low"] as const).map(setting => <option value={setting} key={setting}>{t(setting)}</option>)}
          <option value="custom">{t("customPpi")}</option>
        </select>
      </label>
      {resolution === "custom" && <label>{t("photoPpi")}<input type="number" min="1" step="1" value={ppi}
        onChange={event => setPpi(event.target.value)} /></label>}
      <label>{t("jpegQuality")}<input type="number" min="1" max="95" step="1" placeholder={t("default")} value={quality}
        onChange={event => setQuality(event.target.value)} /></label>
      <button className="button primary" type="button" disabled={working || exports?.busy || !ready || (resolution === "custom" && !ppi)}
        onClick={() => void print()}>{t(working ? "preparing" : dirty ? "saveAndPrint" : "generatePdf")}</button>
    </div>}
  </div>;
}
