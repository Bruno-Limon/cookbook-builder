import { ImagePlus, Plus, RefreshCw, Search, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, assetImage, query, request, useDebounced, useResource } from "./api";
import type { Asset, AssetDetail, AssetKind, Options, Origin, Paged } from "./types";
import { Dialog, ErrorBox, PageHeading, Pagination, TabBar, Thumbnail } from "./ui";

const kinds = [["photo", "Photos"], ["icon", "Icons"], ["flag", "Flags"]] as const;
const pageSize = 24;
const portrait = "portrait-v1";

function useObjectUrl(blob: Blob | undefined) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    if (!blob) {
      setUrl(undefined);
      return;
    }
    const next = URL.createObjectURL(blob);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [blob]);
  return url;
}

export function AssetImport({ kind, initialOrigin, onImported, onClose }: {
  kind: AssetKind; initialOrigin?: Origin; onImported: (asset: Asset) => void; onClose: () => void;
}) {
  const [file, setFile] = useState<File>();
  const [name, setName] = useState("");
  const [focus, setFocus] = useState("center");
  const [box, setBox] = useState({ left: "", top: "", right: "", bottom: "" });
  const [country, setCountry] = useState(initialOrigin?.country ?? "");
  const [region, setRegion] = useState(initialOrigin?.region ?? "");
  const [rights, setRights] = useState("");
  const [attribution, setAttribution] = useState("");
  const [cropped, setCropped] = useState<Blob>();
  const [previewReady, setPreviewReady] = useState(false);
  const [error, setError] = useState<unknown>();
  const [cropError, setCropError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const { data: options } = useResource<Options>(kind === "flag" ? "/options" : null);
  const original = useObjectUrl(file);
  const optimized = useObjectUrl(cropped);
  const cropQuery = query({ focus, ...box });
  useEffect(() => {
    if (!file || kind !== "photo") return;
    const controller = new AbortController();
    setPreviewReady(false);
    setCropError(undefined);
    const timer = window.setTimeout(async () => {
      try {
        const response = await request("/assets/preview" + cropQuery, { method: "POST", body: file, signal: controller.signal });
        const image = await response.blob();
        if (!controller.signal.aborted) {
          setCropped(image);
          setPreviewReady(true);
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setCropError(reason);
          setCropped(undefined);
        }
      }
    }, 220);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [file, cropQuery, kind]);

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError(undefined);
    try {
      const asset = await api<Asset>("/assets/import" + query({
        kind, label: name, focus, ...box, country, region, rights, attribution,
      }), { method: "POST", body: file });
      onImported(asset);
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }
  return <Dialog title={"Import " + kind} onClose={onClose}>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <ErrorBox error={error} />
      <fieldset disabled={busy} className="form-stack">
        <label>JPEG or PNG file
          <input type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" required onChange={event => {
            const selected = event.target.files?.[0];
            setFile(selected);
            setCropped(undefined);
            setName(selected?.name.replace(/\.[^.]+$/, "") ?? "");
          }} />
        </label>
        {kind === "flag" ? <div className="form-grid">
          <label>Country<select aria-label="Country" required value={country} onChange={event => setCountry(event.target.value)}>
            <option value="">Choose a country</option>
            {options?.countries.map(option => <option value={option.code} key={option.code}>{option.name}</option>)}
          </select></label>
          <label>Region <span className="muted">(optional)</span><input value={region} maxLength={80}
            onChange={event => setRegion(event.target.value)} /></label>
        </div> : <label>Name<input value={name} onChange={event => setName(event.target.value)} maxLength={140} /></label>}
        {kind === "photo" && <>
          <label>Horizontal crop focus<select value={focus} onChange={event => setFocus(event.target.value)}>
            <option value="left">Left</option><option value="center">Center</option><option value="right">Right</option>
          </select></label>
          <details className="more-fields">
            <summary>Set crop coordinates</summary>
            <p className="muted">Use pixels measured on the oriented original. Supply all four edges.</p>
            <div className="form-grid four">
              {(["left", "top", "right", "bottom"] as const).map(edge => <label key={edge}>{edge[0].toUpperCase() + edge.slice(1)}
                <input type="number" min={edge === "left" || edge === "top" ? 0 : 1} step="1" value={box[edge]}
                  onChange={event => setBox({ ...box, [edge]: event.target.value })} /></label>)}
            </div>
          </details>
          <ErrorBox error={cropError} />
        </>}
        {original && <div className="image-proof-grid">
          <figure><img src={original} alt="Selected image" /><figcaption>Original</figcaption></figure>
          {kind === "photo" && <figure className="crop-proof">
            {optimized ? <img src={optimized} alt="Optimized portrait" /> : <p className="muted">Preparing crop…</p>}
            <figcaption>2:3 print portrait</figcaption>
          </figure>}
        </div>}
        <div className="form-grid">
          <label>Attribution<input value={attribution} maxLength={1000} onChange={event => setAttribution(event.target.value)} /></label>
          <label>Rights<input value={rights} maxLength={1000} onChange={event => setRights(event.target.value)} /></label>
        </div>
      </fieldset>
      <footer className="dialog-actions">
        <button className="button" type="button" onClick={onClose}>Cancel</button>
        <button className="button primary" type="submit"
          disabled={busy || !file || (kind === "photo" && !previewReady) || (kind === "flag" && !country)}>
          <Upload size={15} />{busy ? "Importing…" : "Import " + kind}
        </button>
      </footer>
    </form>
  </Dialog>;
}

function AssetBrowser({ kind, onSelect, needsPortrait = false, revision = 0 }: {
  kind: AssetKind; onSelect: (asset: Asset) => void; needsPortrait?: boolean; revision?: number;
}) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const q = useDebounced(search, 160);
  const results = useResource<Paged<Asset>>(
    "/assets" + query({ kind, q, offset: page * pageSize, limit: pageSize }), revision + refresh,
  );
  return <>
    <div className="actions asset-search">
      <label className="search-field"><span className="sr-only">Search {kind} assets</span><Search size={17} />
        <input type="search" placeholder={"Search " + (kind === "photo" ? "photos" : kind + "s")} value={search}
          onChange={event => { setSearch(event.target.value); setPage(0); }} /></label>
      <button type="button" className="button small" onClick={() => {
        setPage(0);
        setRefresh(current => current + 1);
      }}><RefreshCw size={15} />Refresh assets</button>
    </div>
    <ErrorBox error={results.error} />
    {results.pending && <p className="muted" role="status">Finding assets…</p>}
    {results.data?.total === 0 && <p className="empty small-empty">No assets match this search.</p>}
    {!!results.data?.items.length && <div className="asset-grid">
      {results.data.items.map(asset => <button type="button" className={"asset-tile tile-" + kind}
        key={asset.id} onClick={() => onSelect(asset)} disabled={needsPortrait && !asset.variants[portrait]}>
        <Thumbnail id={asset.id} />
        <strong>{asset.label}</strong>
        <span className="muted">{needsPortrait && !asset.variants[portrait] ? "Needs a print portrait" : asset.width + " × " + asset.height}</span>
      </button>)}
    </div>}
    {results.data && <Pagination page={page} size={pageSize} total={results.data.total} onPage={setPage} />}
  </>;
}

export function AssetChooser({ kind, needsPortrait, onSelect, onClose }: {
  kind: "photo" | "icon"; needsPortrait?: boolean; onSelect: (asset: Asset) => void; onClose: () => void;
}) {
  const [importing, setImporting] = useState(false);
  if (importing) return <AssetImport kind={kind} onImported={onSelect} onClose={() => setImporting(false)} />;
  return <Dialog title={"Choose " + kind} onClose={onClose}>
    <div className="actions picker-actions">
      <button className="button" type="button" onClick={() => setImporting(true)}><Plus size={16} />Import {kind}</button>
    </div>
    <AssetBrowser kind={kind} onSelect={onSelect} needsPortrait={needsPortrait} />
  </Dialog>;
}

function AssetDetails({ id, onClose, onUpdated }: { id: string; onClose: () => void; onUpdated: () => void }) {
  const [version, setVersion] = useState(0);
  const details = useResource<AssetDetail>("/assets/" + encodeURIComponent(id), version);
  const asset = details.data;
  const [view, setView] = useState("original");
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  async function prepare() {
    setBusy(true);
    setError(undefined);
    try {
      await api<Asset>("/assets/" + encodeURIComponent(id) + "/portrait", { method: "POST" });
      setVersion(current => current + 1);
      setView("portrait");
      onUpdated();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }
  return <Dialog title={asset?.label ?? "Asset details"} onClose={onClose}>
    <ErrorBox error={details.error ?? error} />
    {details.pending && <p role="status" className="muted">Loading asset…</p>}
    {asset && <div className="form-stack">
      {asset.variants[portrait] && <TabBar name="Photo version" selected={view}
        tabs={[["original", "Original"], ["portrait", "Print portrait"]]} onSelect={setView} />}
      <figure className="asset-detail-image"><img src={assetImage(asset.id, view)} alt={asset.label} /></figure>
      {asset.kind === "photo" && !asset.variants[portrait] && <button className="button" type="button"
        disabled={busy} onClick={() => void prepare()}><ImagePlus size={16} />Prepare centered print portrait</button>}
      <dl className="asset-meta">
        <dt>File</dt><dd>{asset.path}</dd>
        <dt>Dimensions</dt><dd>{asset.width} × {asset.height} px</dd>
        {asset.attribution && <><dt>Attribution</dt><dd>{asset.attribution}</dd></>}
        {asset.rights && <><dt>Rights</dt><dd>{asset.rights}</dd></>}
      </dl>
      <section>
        <h3>Recipe references</h3>
        {asset.uses.length ? <ul className="reference-list">{asset.uses.map(use => <li key={use.id}>
          <Link to={"/recipes/" + use.id} onClick={onClose}>{use.name}</Link>
          <span className="muted">{use.references.join(", ")}</span></li>)}</ul> : <p className="muted">No recipes reference this asset.</p>}
      </section>
    </div>}
  </Dialog>;
}

export function AssetsPage() {
  const [params, setParams] = useSearchParams();
  const type = params.get("kind");
  const kind: AssetKind = type === "icon" || type === "flag" ? type : "photo";
  const selected = params.get("asset");
  const [importing, setImporting] = useState(false);
  const [revision, setRevision] = useState(0);
  const open = (asset: string) => setParams({ kind, asset }, { replace: true });
  return <>
    <PageHeading title="Assets" actions={<button type="button" className="button primary" onClick={() => setImporting(true)}>
      <Plus size={18} />Import {kind}</button>} />
    <TabBar name="Asset types" selected={kind} tabs={kinds} onSelect={next => setParams({ kind: next })} />
    <section className="asset-browser">
      <AssetBrowser key={kind} kind={kind} onSelect={asset => open(asset.id)} revision={revision} />
    </section>
    {importing && <AssetImport kind={kind} onClose={() => setImporting(false)} onImported={asset => {
      setRevision(current => current + 1);
      setImporting(false);
      open(asset.id);
    }} />}
    {selected && <AssetDetails key={selected} id={selected} onClose={() => setParams({ kind }, { replace: true })}
      onUpdated={() => setRevision(current => current + 1)} />}
  </>;
}
