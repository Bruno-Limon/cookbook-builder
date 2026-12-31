import { ArrowDown, ArrowDownUp, ArrowLeft, ArrowUp, ChevronLeft, ChevronRight, ImageOff, X } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useBeforeUnload, useBlocker } from "react-router-dom";
import { assetImage, ApiError } from "./api";
import { translateDiagnostic } from "./diagnostics";
import { useLanguage } from "./i18n";
import type { MessageKey } from "./messages";

export const optional = (value: string) => value === "" ? null : value;
export const numeric = (value: string) => value === "" ? null : Number(value);
export const truth = (value: string) => value === "" ? null : value === "true";

export function PageHeading({ title, back, context, navigation, actions }: {
  title: string; back?: { to: string; label: string }; context?: string; navigation?: ReactNode; actions?: ReactNode;
}) {
  const backLink = back && <Link className="back" to={back.to}><ArrowLeft size={15} />{back.label}</Link>;
  return <header className="page-heading">
    {navigation && <div className="page-heading-navigation">{backLink}{navigation}</div>}
    <div className="page-heading-title">
      {!navigation && backLink}
      {context && <p className="muted context">{context}</p>}
      <h1>{title}</h1>
    </div>
    {actions && <div className="actions">{actions}</div>}
  </header>;
}

export function DisclosureMenu({ label, indicator, className, triggerClassName, panelClassName, children }: {
  label: string; indicator: ReactNode; className?: string; triggerClassName: string; panelClassName: string;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  useEffect(() => {
    if (!open) return;
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !menu.current?.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [open]);

  return <div ref={menu} className={className} onBlur={event => {
    if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
  }} onKeyDown={event => {
    if (open && event.key === "Escape") {
      event.preventDefault();
      close();
    }
  }}>
    <button ref={trigger} className={triggerClassName} type="button" aria-label={label}
      aria-controls={open ? panelId : undefined} aria-expanded={open} onClick={() => setOpen(current => !current)}>
      {indicator}
    </button>
    {open && <div id={panelId} className={"popover " + panelClassName} role="group" aria-label={label}>{children(close)}</div>}
  </div>;
}

export function ErrorBox({ error }: { error: unknown }) {
  const { t, language } = useLanguage();
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  const issues = error instanceof ApiError ? error.issues : [];
  const status = error instanceof ApiError ? error.status : undefined;
  const summary = issues.length ? "checkFields" : status === 404 ? "resourceNotFound"
    : status === 409 ? "staleOrConflict" : status ? "requestFailed" : "unexpectedProblem";
  const localized = (text: string, fallback: MessageKey) =>
    language === "en" ? text : translateDiagnostic(t, text) ?? t(fallback, status ? { status: String(status) } : undefined);
  return <div className="notice error" role="alert">
    {localized(message, summary)}
    {issues.length > 1 && <ul>{issues.map((issue, index) =>
      <li key={index}>{issue.path.join(".")} · {localized(issue.message, "invalidValue")}</li>,
    )}</ul>}
    {language !== "en" && <TechnicalDetails messages={[...new Set([
      message, ...issues.map(issue => issue.path.length ? issue.path.join(".") + " · " + issue.message : issue.message),
    ])]} />}
  </div>;
}

export function FieldError({ error, path }: { error: unknown; path: (string | number)[] }) {
  const { t, language } = useLanguage();
  const issue = error instanceof ApiError && error.issues.find(item =>
    path.every((part, index) => item.path[index] === part) && item.path.length >= path.length,
  );
  if (!issue) return null;
  return <span className="field-error">
    {language === "en" ? issue.message : translateDiagnostic(t, issue.message) ?? t("invalidValue")}
  </span>;
}

function TechnicalDetails({ messages }: { messages: string[] }) {
  const { t } = useLanguage();
  return <details className="diagnostic-details">
    <summary>{t("technicalDetails")}</summary>
    {messages.map(message => <p lang="en" key={message}>{message}</p>)}
  </details>;
}

export function DiagnosticMessage({ message, fallback }: { message: string; fallback: MessageKey }) {
  const { t, language } = useLanguage();
  const translated = language === "en" ? message : translateDiagnostic(t, message);
  return translated ?? <>{t(fallback)}<TechnicalDetails messages={[message]} /></>;
}

export function TabBar<T extends string>({ selected, tabs, onSelect, name, children }: {
  selected: T; tabs: readonly (readonly [T, MessageKey])[]; onSelect: (tab: T) => void; name: MessageKey;
  children?: ReactNode;
}) {
  const { t } = useLanguage();
  return <div className="tabs" role="group" aria-label={t(name)}>
    {tabs.map(([tab, label]) => <button key={tab} type="button" aria-pressed={tab === selected}
      onClick={() => onSelect(tab)}>{t(label)}</button>)}
    {children}
  </div>;
}

export function Pagination({ page, total, size, onPage }: {
  page: number; total?: number; size: number; onPage: (page: number) => void;
}) {
  const { t } = useLanguage();
  if (!total) return null;
  const pages = Math.ceil(total / size);
  const current = Math.min(page + 1, pages);
  return <div className="pagination">
    <span className="muted">{t("pagination", { first: (current - 1) * size + 1, last: Math.min(current * size, total), total })}</span>
    <PageControl page={current} pages={pages} onPage={next => onPage(next - 1)} />
  </div>;
}

const pageControlLabels = {
  results: ["resultPagination", "previousResults", "pageNumberInput", "nextResults"],
  sheets: ["sheetPagination", "previousSheet", "sheetNumberInput", "nextSheet"],
  recipes: ["recipeNavigation", "previousRecipe", "recipeNumberInput", "nextRecipe"],
} as const;

export function PageControl({ page, pages, onPage, kind = "results" }: {
  page: number; pages: number; onPage: (page: number) => void; kind?: keyof typeof pageControlLabels;
}) {
  const { t, number } = useLanguage();
  const [groupLabel, previousLabel, inputLabel, nextLabel] = pageControlLabels[kind];
  const totalId = useId();
  const [draft, setDraft] = useState<string>();
  useEffect(() => { setDraft(undefined); }, [page]);

  function commit() {
    setDraft(undefined);
    const value = draft?.trim() ?? "";
    if (!/^\d+$/.test(value)) return;
    const next = Math.max(1, Math.min(Number(value), pages));
    if (next !== page) onPage(next);
  }

  return <div className="page-control" role="group" aria-label={t(groupLabel)}>
    <button className="icon-button" type="button" aria-label={t(previousLabel)}
      disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={18} /></button>
    <input type="text" inputMode="numeric" enterKeyHint="go" autoComplete="off"
      aria-label={t(inputLabel)} aria-describedby={totalId}
      value={draft ?? String(page)} readOnly={pages === 1}
      style={{ width: `calc(${String(pages).length}ch + 1.25rem)` }}
      onFocus={event => event.currentTarget.select()} onChange={event => setDraft(event.currentTarget.value)}
      onBlur={commit} onKeyDown={event => {
        if (event.key === "Enter") {
          event.preventDefault();
          commit();
        } else if (event.key === "Escape" && draft !== undefined) {
          event.stopPropagation();
          event.preventDefault();
          setDraft(undefined);
        }
      }} />
    <span id={totalId} className="muted">/ {number(pages)}</span>
    <button className="icon-button" type="button" aria-label={t(nextLabel)}
      disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight size={18} /></button>
  </div>;
}

const pageSizes = [24, 50, 100];
export const defaultPageSize = 50;

export function readPageSize(value: string | null): number {
  return pageSizes.find(size => String(size) === value) ?? defaultPageSize;
}

export function PageSizeSelect({ size, onChange }: { size: number; onChange: (size: number) => void }) {
  const { t } = useLanguage();
  return <label className="page-size">{t("perPage")}
    <select aria-label={t("itemsPerPage")} value={size} onChange={event => onChange(readPageSize(event.target.value))}>
      {pageSizes.map(option => <option key={option} value={option}>{option}</option>)}
    </select>
  </label>;
}

export function SortableHeader({ title, order, onSort }: {
  title: string; order?: "ascending" | "descending"; onSort?: () => void;
}) {
  const Icon = order === "ascending" ? ArrowUp : order === "descending" ? ArrowDown : ArrowDownUp;
  return <th scope="col" aria-sort={order} className={onSort ? "sort-header" : undefined}>
    {onSort ? <button className="sort-button" type="button" onClick={onSort}>
      {title}<Icon size={13} aria-hidden="true" />
    </button> : title}
  </th>;
}

export function SelectRecipePage({ total, selected, onChange }: {
  total: number; selected: number; onChange: (selected: boolean) => void;
}) {
  const { t } = useLanguage();
  const checkbox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (checkbox.current) checkbox.current.indeterminate = selected > 0 && selected < total;
  }, [selected, total]);
  return <input ref={checkbox} type="checkbox" aria-label={t("selectPage")}
    title={t("selectPage")} disabled={!total} checked={total > 0 && selected === total}
    onChange={event => onChange(event.target.checked)} />;
}

export function Thumbnail({ id, className = "", version, size = 96 }: {
  id?: string | null; className?: string; version?: string; size?: number;
}) {
  const [failed, setFailed] = useState<string>();
  const src = id ? assetImage(id, "thumbnail", version, size) : undefined;
  return <span className={"thumbnail " + className}>
    {src && src !== failed
      ? <img src={src} alt="" loading="lazy" decoding="async" onError={() => setFailed(src)} />
      : <ImageOff size={17} aria-hidden="true" />}
  </span>;
}

export function MoveButtons({ index, total, name, onMove, onRemove }: {
  index: number; total: number; name: string; onMove: (from: number, to: number) => void; onRemove?: () => void;
}) {
  const { t } = useLanguage();
  return <div className="row-actions">
    <button type="button" className="icon-button" aria-label={t("moveUp", { name })} disabled={!index}
      onClick={() => onMove(index, index - 1)}><ArrowUp size={16} /></button>
    <button type="button" className="icon-button" aria-label={t("moveDown", { name })} disabled={index + 1 >= total}
      onClick={() => onMove(index, index + 1)}><ArrowDown size={16} /></button>
    {onRemove && <button type="button" className="icon-button remove" aria-label={t("removeNamed", { name })}
      onClick={onRemove}><X size={16} /></button>}
  </div>;
}

export function moved<T>(rows: T[], from: number, to: number): T[] {
  if (from === to || from < 0 || from >= rows.length || to < 0 || to >= rows.length) return rows;
  const next = [...rows];
  const [row] = next.splice(from, 1);
  next.splice(to, 0, row);
  return next;
}

export function Dialog({ title, onClose, children, actions, className = "", initialFocus }: {
  title: string; onClose: () => void; children: ReactNode; actions?: ReactNode;
  className?: string; initialFocus?: RefObject<HTMLElement | null>;
}) {
  const { t } = useLanguage();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    initialFocus?.current?.focus();
    return () => element?.close();
  }, [initialFocus]);
  return <dialog ref={dialog} className={actions ? `dialog-with-actions ${className}` : className}
    aria-label={title} onCancel={event => { event.preventDefault(); onClose(); }}>
    <header className="dialog-heading"><h2>{title}</h2><button className="icon-button" type="button" aria-label={t("closeDialog")}
      onClick={onClose}><X size={19} /></button></header>
    <div className="dialog-body">{children}</div>
    {actions && <footer className="dialog-actions">{actions}</footer>}
  </dialog>;
}

export function useDirtyGuard(dirty: boolean) {
  const { t } = useLanguage();
  const skip = useRef(false);
  const blocker = useBlocker(() => dirty && !skip.current);
  useEffect(() => { if (!dirty) skip.current = false; }, [dirty]);
  useEffect(() => {
    if (blocker.state === "blocked") {
      if (window.confirm(t("discardChanges"))) blocker.proceed();
      else blocker.reset();
    }
  }, [blocker, t]);
  useBeforeUnload(useCallback(event => { if (dirty && !skip.current) event.preventDefault(); }, [dirty]));
  return () => { skip.current = true; };
}
