import { ArrowDown, ArrowLeft, ArrowUp, ChevronLeft, ChevronRight, ImageOff, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useBeforeUnload, useBlocker } from "react-router-dom";
import { assetImage, ApiError } from "./api";

export const statuses = ["draft", "reviewed", "published", "archived"] as const;
export const dietaryLabels = { vegetarian: "Vegetarian", vegan: "Vegan", gluten_free: "Gluten-free", dairy_free: "Dairy-free" };
export function label(value: string) {
  const spaced = value.replace(/[-_]/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}
export const optional = (value: string) => value === "" ? null : value;
export const numeric = (value: string) => value === "" ? null : Number(value);
export const truth = (value: string) => value === "" ? null : value === "true";

export function PageHeading({ title, back, context, actions }: {
  title: string; back?: { to: string; label: string }; context?: string; actions?: ReactNode;
}) {
  return <header className="page-heading">
    <div className="page-heading-title">
      {back && <Link className="back" to={back.to}><ArrowLeft size={15} />{back.label}</Link>}
      {context && <p className="muted context">{context}</p>}
      <h1>{title}</h1>
    </div>
    {actions && <div className="actions">{actions}</div>}
  </header>;
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  const issues = error instanceof ApiError ? error.issues : [];
  return <div className="notice error" role="alert">
    {message}
    {issues.length > 1 && <ul>{issues.map((issue, index) =>
      <li key={index}>{issue.path.join(".")} · {issue.message}</li>,
    )}</ul>}
  </div>;
}

export function FieldError({ error, path }: { error: unknown; path: (string | number)[] }) {
  const issue = error instanceof ApiError && error.issues.find(item =>
    path.every((part, index) => item.path[index] === part) && item.path.length >= path.length,
  );
  return issue ? <span className="field-error">{issue.message}</span> : null;
}

export function TabBar<T extends string>({ selected, tabs, onSelect, name }: {
  selected: T; tabs: readonly (readonly [T, string])[]; onSelect: (tab: T) => void; name: string;
}) {
  return <div className="tabs" role="group" aria-label={name}>
    {tabs.map(([tab, text]) => <button key={tab} type="button" aria-pressed={tab === selected}
      onClick={() => onSelect(tab)}>{text}</button>)}
  </div>;
}

export function Pagination({ page, total, size, onPage }: {
  page: number; total: number; size: number; onPage: (page: number) => void;
}) {
  if (total <= size && page === 0) return null;
  return <div className="pagination">
    <span className="muted">{page * size + 1}–{Math.min((page + 1) * size, total)} of {total}</span>
    <button className="icon-button" type="button" aria-label="Previous results" disabled={page === 0} onClick={() => onPage(page - 1)}><ChevronLeft size={18} /></button>
    <button className="icon-button" type="button" aria-label="Next results" disabled={(page + 1) * size >= total} onClick={() => onPage(page + 1)}><ChevronRight size={18} /></button>
  </div>;
}

export function SelectRecipePage({ total, selected, onChange }: {
  total: number; selected: number; onChange: (selected: boolean) => void;
}) {
  const checkbox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (checkbox.current) checkbox.current.indeterminate = selected > 0 && selected < total;
  }, [selected, total]);
  return <input ref={checkbox} type="checkbox" aria-label="Select all recipes on this page"
    title="Select all recipes on this page" disabled={!total} checked={total > 0 && selected === total}
    onChange={event => onChange(event.target.checked)} />;
}

export function Thumbnail({ id, className = "" }: { id?: string | null; className?: string }) {
  const [failed, setFailed] = useState<string>();
  return <span className={"thumbnail " + className}>
    {id && id !== failed
      ? <img src={assetImage(id)} alt="" loading="lazy" decoding="async" onError={() => setFailed(id)} />
      : <ImageOff size={17} aria-hidden="true" />}
  </span>;
}

export function MoveButtons({ index, total, name, onMove, onRemove }: {
  index: number; total: number; name: string; onMove: (from: number, to: number) => void; onRemove?: () => void;
}) {
  return <div className="row-actions">
    <button type="button" className="icon-button" aria-label={"Move " + name + " up"} disabled={!index}
      onClick={() => onMove(index, index - 1)}><ArrowUp size={16} /></button>
    <button type="button" className="icon-button" aria-label={"Move " + name + " down"} disabled={index + 1 >= total}
      onClick={() => onMove(index, index + 1)}><ArrowDown size={16} /></button>
    {onRemove && <button type="button" className="icon-button remove" aria-label={"Remove " + name}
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

export function Dialog({ title, onClose, children, actions }: {
  title: string; onClose: () => void; children: ReactNode; actions?: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return <dialog ref={dialog} className={actions ? "dialog-with-actions" : undefined}
    aria-label={title} onCancel={event => { event.preventDefault(); onClose(); }}>
    <header className="dialog-heading"><h2>{title}</h2><button className="icon-button" type="button" aria-label="Close dialog"
      onClick={onClose}><X size={19} /></button></header>
    <div className="dialog-body">{children}</div>
    {actions && <footer className="dialog-actions">{actions}</footer>}
  </dialog>;
}

export function useDirtyGuard(dirty: boolean) {
  const skip = useRef(false);
  const blocker = useBlocker(() => dirty && !skip.current);
  useEffect(() => { if (!dirty) skip.current = false; }, [dirty]);
  useEffect(() => {
    if (blocker.state === "blocked") {
      if (window.confirm("Discard your unsaved changes?")) blocker.proceed();
      else blocker.reset();
    }
  }, [blocker]);
  useBeforeUnload(useCallback(event => { if (dirty && !skip.current) event.preventDefault(); }, [dirty]));
  return () => { skip.current = true; };
}
