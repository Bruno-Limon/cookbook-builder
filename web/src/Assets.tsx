import { ImagePlus, LayoutGrid, List, Plus, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, assetImage, query, request, useDebounced, useResource } from "./api";
import { importAssetLabels } from "./display";
import { useLanguage } from "./i18n";
import type { MessageKey } from "./messages";
import type { Asset, AssetDetail, AssetKind, Options, Origin, Paged } from "./types";
import {
  defaultPageSize, Dialog, ErrorBox, PageHeading, PageSizeSelect, Pagination, readPageSize, SortableHeader, TabBar, Thumbnail,
} from "./ui";

const kinds = [["photo", "photos"], ["icon", "icons"], ["flag", "flags"]] as const;
const portrait = "portrait-v1";
const assetColumns = [["name", "asset"], ["width", "width"], ["height", "height"]] as const;
const searchAssetLabels = { photo: "searchPhotos", icon: "searchIcons", flag: "searchFlags" } as const;
const referenceLabels: Readonly<Record<string, MessageKey | undefined>> = {
  photo: "photoReference", "dietary icon": "badgeReference", "attached icon": "iconReference", "origin flag": "flagReference",
};
type AssetSortField = typeof assetColumns[number][0];
type AssetDisplay = { view: "grid" | "list"; size: number };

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

function ImageFilePicker({ file, onChange, required }: {
  file?: File; onChange: (file: File | undefined) => void; required?: boolean;
}) {
  const { t } = useLanguage();
  return <label className="image-file-picker">
    {t("imageFile")}
    <span className="file-selection">
      <span className="button small" aria-hidden="true">{t("chooseFile")}</span>
      <span className="muted">{file?.name ?? t("noFileChosen")}</span>
    </span>
    <input className="sr-only" type="file" aria-label={t("imageFile")} accept=".jpg,.jpeg,.png,image/jpeg,image/png"
      required={required} onChange={event => onChange(event.target.files?.[0])} />
  </label>;
}

export function AssetImport({ kind, initialOrigin, onImported, onClose }: {
  kind: AssetKind; initialOrigin?: Origin; onImported: (asset: Asset) => void; onClose: () => void;
}) {
  const { t, country: countryName } = useLanguage();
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
  return <Dialog title={t(importAssetLabels[kind])} onClose={onClose}>
    <form className="form-stack" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <ErrorBox error={error} />
      <fieldset disabled={busy} className="form-stack">
        <ImageFilePicker file={file} required onChange={selected => {
          setFile(selected);
          setCropped(undefined);
          setName(selected?.name.replace(/\.[^.]+$/, "") ?? "");
        }} />
        {kind === "flag" ? <div className="form-grid">
          <label>{t("country")}<select aria-label={t("country")} required value={country} onChange={event => setCountry(event.target.value)}>
            <option value="">{t("chooseCountry")}</option>
            {options?.countries.map(option => <option value={option.code} key={option.code}>{countryName(option.code, option.name)}</option>)}
          </select></label>
          <label>{t("optionalRegion")}<input value={region} maxLength={80}
            onChange={event => setRegion(event.target.value)} /></label>
        </div> : <label>{t("name")}<input value={name} onChange={event => setName(event.target.value)} maxLength={140} /></label>}
        {kind === "photo" && <>
          <label>{t("cropFocus")}<select value={focus} onChange={event => setFocus(event.target.value)}>
            {(["left", "center", "right"] as const).map(side => <option value={side} key={side}>{t(side)}</option>)}
          </select></label>
          <details className="more-fields">
            <summary>{t("cropCoordinates")}</summary>
            <p className="muted">{t("cropHelp")}</p>
            <div className="form-grid four">
              {(["left", "top", "right", "bottom"] as const).map(edge => <label key={edge}>{t(edge)}
                <input type="number" min={edge === "left" || edge === "top" ? 0 : 1} step="1" value={box[edge]}
                  onChange={event => setBox({ ...box, [edge]: event.target.value })} /></label>)}
            </div>
          </details>
          <ErrorBox error={cropError} />
        </>}
        {original && <div className="image-proof-grid">
          <figure><img src={original} alt={t("selectedImage")} /><figcaption>{t("original")}</figcaption></figure>
          {kind === "photo" && <figure className="crop-proof">
            {optimized ? <img src={optimized} alt={t("optimizedPortrait")} /> : <p className="muted">{t("preparingCrop")}</p>}
            <figcaption>{t("printPortraitRatio")}</figcaption>
          </figure>}
        </div>}
        <div className="form-grid">
          <label>{t("attribution")}<input value={attribution} maxLength={1000} onChange={event => setAttribution(event.target.value)} /></label>
          <label>{t("rights")}<input value={rights} maxLength={1000} onChange={event => setRights(event.target.value)} /></label>
        </div>
      </fieldset>
      <footer className="dialog-actions">
        <button className="button" type="button" onClick={onClose}>{t("cancel")}</button>
        <button className="button primary" type="submit"
          disabled={busy || !file || (kind === "photo" && !previewReady) || (kind === "flag" && !country)}>
          <Upload size={15} />{t(busy ? "importing" : importAssetLabels[kind])}
        </button>
      </footer>
    </form>
  </Dialog>;
}

function AssetBrowser({ kind, onSelect, display, onDisplayChange, needsPortrait = false, revision = 0 }: {
  kind: AssetKind; onSelect: (asset: Asset) => void; needsPortrait?: boolean; revision?: number;
  display: AssetDisplay; onDisplayChange: (display: AssetDisplay) => void;
}) {
  const { t } = useLanguage();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [sort, setSort] = useState<{ field: AssetSortField; direction: "asc" | "desc" }>({
    field: "name", direction: "asc",
  });
  const { size, view } = display;
  const q = useDebounced(search, 160);
  const results = useResource<Paged<Asset>>(
    "/assets" + query({ kind, q, sort: sort.field, direction: sort.direction, offset: page * size, limit: size }),
    revision + refresh,
  );
  const lastPage = results.data ? Math.max(0, Math.ceil(results.data.total / size) - 1) : page;
  useEffect(() => {
    if (page > lastPage) setPage(lastPage);
  }, [page, lastPage]);
  function sortBy(field: AssetSortField) {
    setSort(current => ({ field, direction: current.field === field && current.direction === "asc" ? "desc" : "asc" }));
    setPage(0);
  }
  const rows = results.data?.items ?? [];
  const missingPortrait = (asset: Asset) => needsPortrait && !asset.variants[portrait];
  return <>
    <div className="actions asset-search">
      <label className="search-field"><span className="sr-only">{t(searchAssetLabels[kind])}</span><Search size={17} />
        <input type="search" placeholder={t(searchAssetLabels[kind])} value={search}
          onChange={event => { setSearch(event.target.value); setPage(0); }} /></label>
      <button type="button" className="button small" onClick={() => {
        setPage(0);
        setRefresh(current => current + 1);
      }}><RefreshCw size={15} />{t("refreshAssets")}</button>
      <div className="asset-view-toggle" role="group" aria-label={t("assetView")}>
        <button type="button" className="button small" aria-pressed={view === "grid"}
          onClick={() => onDisplayChange({ size, view: "grid" })}><LayoutGrid size={15} />{t("grid")}</button>
        <button type="button" className="button small" aria-pressed={view === "list"}
          onClick={() => onDisplayChange({ size, view: "list" })}><List size={15} />{t("list")}</button>
      </div>
      <PageSizeSelect size={size} onChange={size => { onDisplayChange({ size, view }); setPage(0); }} />
    </div>
    <ErrorBox error={results.error} />
    {results.pending && <p className="muted" role="status">{t("findingAssets")}</p>}
    {results.data?.total === 0 && <p className="empty small-empty">{t("noAssets")}</p>}
    {view === "grid" && rows.length > 0 && <div className="asset-grid">
      {rows.map(asset => <button type="button" className={"asset-tile tile-" + kind}
        key={asset.id} onClick={() => onSelect(asset)} disabled={missingPortrait(asset)}>
        <Thumbnail id={asset.id} size={160} version={asset.kind === "icon" ? asset.sha256 : undefined} />
        <strong>{asset.label}</strong>
        {missingPortrait(asset) && <span className="muted">{t("needsPortrait")}</span>}
      </button>)}
    </div>}
    {view === "list" && (results.pending || !!results.data?.total) && <div className="table-scroll">
      <table className="asset-table" aria-label={t("assetList")}>
        <thead><tr>{assetColumns.map(([field, title]) => <SortableHeader key={field} title={t(title)}
          order={sort.field === field ? (sort.direction === "asc" ? "ascending" : "descending") : undefined}
          onSort={() => sortBy(field)} />)}</tr></thead>
        <tbody>{rows.map(asset => <tr key={asset.id}>
          <td><button className={"text-button asset-row-link tile-" + kind} type="button"
            disabled={missingPortrait(asset)} onClick={() => onSelect(asset)}>
            <Thumbnail id={asset.id} version={asset.kind === "icon" ? asset.sha256 : undefined} />
            <span>{asset.label}{missingPortrait(asset) && <small className="muted">{t("needsPortrait")}</small>}</span>
          </button></td>
          <td className="nowrap">{asset.width} px</td>
          <td className="nowrap">{asset.height} px</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {results.data && <Pagination page={page} size={size} total={results.data.total} onPage={setPage} />}
  </>;
}

export function AssetChooser({ kind, needsPortrait, onSelect, onClose }: {
  kind: "photo" | "icon"; needsPortrait?: boolean; onSelect: (asset: Asset) => void; onClose: () => void;
}) {
  const { t } = useLanguage();
  const [importing, setImporting] = useState(false);
  const [display, setDisplay] = useState<AssetDisplay>({ view: "grid", size: defaultPageSize });
  if (importing) return <AssetImport kind={kind} onImported={onSelect} onClose={() => setImporting(false)} />;
  return <Dialog title={t(kind === "photo" ? "choosePhoto" : "chooseIcon")} onClose={onClose}>
    <div className="actions picker-actions">
      <button className="button" type="button" onClick={() => setImporting(true)}><Plus size={16} />{t(importAssetLabels[kind])}</button>
    </div>
    <AssetBrowser kind={kind} onSelect={onSelect} needsPortrait={needsPortrait} display={display} onDisplayChange={setDisplay} />
  </Dialog>;
}

function AssetDetails({ id, onClose, onUpdated, onDeleted }: {
  id: string; onClose: () => void; onUpdated: () => void; onDeleted: () => void;
}) {
  const { t } = useLanguage();
  const [version, setVersion] = useState(0);
  const details = useResource<AssetDetail>("/assets/" + encodeURIComponent(id), version);
  const asset = details.data;
  const [view, setView] = useState("original");
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<"delete" | "replace">();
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
  if (asset && action === "delete") {
    return <DeleteAsset asset={asset} onCancel={() => setAction(undefined)} onDeleted={onDeleted} />;
  }
  if (asset && action === "replace") {
    return <ReplaceIcon asset={asset} onCancel={() => setAction(undefined)} onReplaced={() => {
      setVersion(current => current + 1);
      setAction(undefined);
      onUpdated();
    }} />;
  }
  return <Dialog title={asset?.label ?? t("assetDetails")} onClose={onClose}
    actions={asset && <>
      {asset.kind === "icon" && <button className="button" type="button" onClick={() => setAction("replace")}>
        <ImagePlus size={16} />{t("replaceIcon")}
      </button>}
      <button className="button remove" type="button" disabled={busy}
        onClick={() => setAction("delete")}><Trash2 size={16} />{t("deleteAsset")}</button>
    </>}>
    <ErrorBox error={details.error ?? error} />
    {details.pending && <p role="status" className="muted">{t("loadingAsset")}</p>}
    {asset && <div className="form-stack">
      {asset.variants[portrait] && <TabBar name="photoVersion" selected={view}
        tabs={[["original", "original"], ["portrait", "printPortrait"]]} onSelect={setView} />}
      <figure className="asset-detail-image">
        <img src={assetImage(asset.id, view, asset.kind === "icon" ? asset.sha256 : undefined)} alt={asset.label} />
      </figure>
      {asset.kind === "photo" && !asset.variants[portrait] && <button className="button" type="button"
        disabled={busy} onClick={() => void prepare()}><ImagePlus size={16} />{t("preparePortrait")}</button>}
      <dl className="asset-meta">
        <dt>{t("file")}</dt><dd>{asset.path}</dd>
        <dt>{t("dimensions")}</dt><dd>{asset.width} × {asset.height} px</dd>
        {asset.attribution && <><dt>{t("attribution")}</dt><dd>{asset.attribution}</dd></>}
        {asset.rights && <><dt>{t("rights")}</dt><dd>{asset.rights}</dd></>}
      </dl>
      <section>
        <h3>{t("recipeReferences")}</h3>
        {asset.uses.length ? <ul className="reference-list">{asset.uses.map(use => <li key={use.id}>
          <Link to={"/recipes/" + use.id} onClick={onClose}>{use.name}</Link>
          <span className="muted">{use.references.map(reference => {
            const label = Object.hasOwn(referenceLabels, reference) ? referenceLabels[reference] : undefined;
            return label ? t(label) : reference;
          }).join(", ")}</span></li>)}</ul> : <p className="muted">{t("noAssetReferences")}</p>}
      </section>
    </div>}
  </Dialog>;
}

function ReplaceIcon({ asset, onCancel, onReplaced }: { asset: AssetDetail; onCancel: () => void; onReplaced: () => void }) {
  const { t } = useLanguage();
  const [file, setFile] = useState<File>();
  const [rights, setRights] = useState(asset.rights ?? "");
  const [attribution, setAttribution] = useState(asset.attribution ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const preview = useObjectUrl(file);

  async function replace() {
    if (!file) return;
    setBusy(true);
    setError(undefined);
    try {
      const options = new URLSearchParams({ expected_sha256: asset.sha256, rights, attribution });
      await request("/assets/" + encodeURIComponent(asset.id) + "/image?" + options, { method: "PUT", body: file });
      onReplaced();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t("replaceNamed", { name: asset.label })} onClose={() => { if (!busy) onCancel(); }} actions={<>
    <button className="button" type="button" disabled={busy} onClick={onCancel}>{t("cancel")}</button>
    <button className="button primary" type="button" disabled={busy || !file} onClick={() => void replace()}>
      {t(busy ? "replacing" : "replaceIcon")}
    </button>
  </>}>
    <fieldset className="form-stack" disabled={busy}>
      <p>{t("replaceIconHelp")}</p>
      <ImageFilePicker file={file} onChange={selected => {
        setFile(selected);
        setError(undefined);
      }} />
      {preview && <figure className="asset-detail-image"><img src={preview} alt={t("replacementPreview")} /></figure>}
      <div className="form-grid">
        <label>{t("attribution")}<input value={attribution} maxLength={1000} onChange={event => setAttribution(event.target.value)} /></label>
        <label>{t("rights")}<input value={rights} maxLength={1000} onChange={event => setRights(event.target.value)} /></label>
      </div>
      <ErrorBox error={error} />
    </fieldset>
  </Dialog>;
}

function DeleteAsset({ asset, onCancel, onDeleted }: { asset: AssetDetail; onCancel: () => void; onDeleted: () => void }) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const uses = asset.uses.length;

  async function remove() {
    setBusy(true);
    setError(undefined);
    try {
      await request("/assets/" + encodeURIComponent(asset.id), { method: "DELETE" });
      onDeleted();
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <Dialog title={t("deleteAssetTitle")} onClose={() => { if (!busy) onCancel(); }} actions={<>
    <button className="button" type="button" disabled={busy} onClick={onCancel}>{t("cancel")}</button>
    <button className="button danger" type="button" disabled={busy} onClick={() => void remove()}>
      {t(busy ? "deleting" : "deleteAsset")}
    </button>
  </>}>
    <p>{t("deleteWorkspaceItem", { name: asset.label })}</p>
    <p className="muted delete-recipe-scope">{t("deleteAssetScope")}</p>
    {!!uses && <p className="muted delete-recipe-scope">
      {t(uses === 1 ? "deleteAssetOneUse" : "deleteAssetManyUses", { count: uses })}
    </p>}
    <ErrorBox error={error} />
  </Dialog>;
}

export function AssetsPage() {
  const { t } = useLanguage();
  const [params, setParams] = useSearchParams();
  const type = params.get("kind");
  const kind: AssetKind = type === "icon" || type === "flag" ? type : "photo";
  const selected = params.get("asset");
  const display: AssetDisplay = { view: params.get("view") === "list" ? "list" : "grid", size: readPageSize(params.get("size")) };
  const [importing, setImporting] = useState(false);
  const [revision, setRevision] = useState(0);

  function selectAsset(nextKind: AssetKind, id?: string) {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      next.set("kind", nextKind);
      if (id) next.set("asset", id);
      else next.delete("asset");
      return next;
    }, { replace: nextKind === kind });
  }

  function changeDisplay({ view, size }: AssetDisplay) {
    setParams(previous => {
      const next = new URLSearchParams(previous);
      if (view === "grid") next.delete("view");
      else next.set("view", view);
      if (size === defaultPageSize) next.delete("size");
      else next.set("size", String(size));
      return next;
    }, { replace: true });
  }
  return <>
    <PageHeading title={t("assets")} actions={<button type="button" className="button primary" onClick={() => setImporting(true)}>
      <Plus size={18} />{t(importAssetLabels[kind])}</button>} />
    <TabBar name="assetTypes" selected={kind} tabs={kinds} onSelect={next => selectAsset(next)} />
    <section className="asset-browser">
      <AssetBrowser key={kind} kind={kind} display={display} onDisplayChange={changeDisplay}
        onSelect={asset => selectAsset(kind, asset.id)} revision={revision} />
    </section>
    {importing && <AssetImport kind={kind} onClose={() => setImporting(false)} onImported={asset => {
      setRevision(current => current + 1);
      setImporting(false);
      selectAsset(kind, asset.id);
    }} />}
    {selected && <AssetDetails key={selected} id={selected} onClose={() => selectAsset(kind)}
      onUpdated={() => setRevision(current => current + 1)} onDeleted={() => {
        setRevision(current => current + 1);
        selectAsset(kind);
      }} />}
  </>;
}
