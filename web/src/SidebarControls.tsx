import { Check, CircleUserRound, Globe } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api, json, useResource } from "./api";
import { languages, languageOrder, useLanguage } from "./i18n";
import { themes, useTheme } from "./Theme";
import type { UserSpace, UserSpaces } from "./types";
import { ErrorBox } from "./ui";

function SidebarMenu({ label, indicator, children }: {
  label: string;
  indicator: ReactNode;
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

  return <div ref={menu} onBlur={event => {
    if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
  }} onKeyDown={event => {
    if (open && event.key === "Escape") {
      event.preventDefault();
      close();
    }
  }}>
    <button ref={trigger} className="sidebar-menu-button" type="button" aria-label={label}
      aria-controls={open ? panelId : undefined} aria-expanded={open} onClick={() => setOpen(current => !current)}>
      {indicator}
    </button>
    {open && <div id={panelId} className="popover sidebar-menu-panel" role="group" aria-label={label}>{children(close)}</div>}
  </div>;
}

function SidebarChoice({ name, selected, onSelect, lang }: {
  name: string; selected: boolean; onSelect: () => void; lang?: string;
}) {
  return <button type="button" className="sidebar-menu-choice" lang={lang} aria-pressed={selected} onClick={onSelect}>
    {name}
    {selected && <Check size={15} aria-hidden="true" />}
  </button>;
}

function ThemePicker() {
  const { theme, selectTheme } = useTheme();
  const { t } = useLanguage();
  return <SidebarMenu label={t("theme")} indicator={<span className="theme-swatch" aria-hidden="true" />}>
    {close => themes.map(option => <SidebarChoice key={option.id} name={option.name} selected={theme === option.id}
      onSelect={() => { selectTheme(option.id); close(); }} />)}
  </SidebarMenu>;
}

function LanguagePicker() {
  const { language, t, selectLanguage } = useLanguage();
  return <SidebarMenu label={t("appLanguage")} indicator={<><Globe size={16} aria-hidden="true" />{language}</>}>
    {close => languageOrder.map(option => <SidebarChoice key={option} name={languages[option]} lang={option}
      selected={language === option} onSelect={() => { selectLanguage(option); close(); }} />)}
  </SidebarMenu>;
}

function UserOptions({ close }: { close: () => void }) {
  const { t } = useLanguage();
  const spaces = useResource<UserSpaces>("/spaces");
  const [selected, setSelected] = useState<string>();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const current = spaces.data?.current;
  const destination = spaces.data?.items.find(space => space.id === selected);

  function open(space: UserSpace) {
    close();
    window.location.assign(space.path);
  }

  async function create() {
    setBusy(true);
    setError(undefined);
    try {
      open(await api<UserSpace>("/spaces", json({ name: name.trim() })));
    } catch (reason) {
      setError(reason);
    } finally {
      setBusy(false);
    }
  }

  return <div className="sidebar-user-options">
    <ErrorBox error={error ?? spaces.error} />
    {spaces.data && <>
      <label>{t("user")}
        <select aria-label={t("user")} value={selected ?? current} disabled={busy}
          onChange={event => setSelected(event.target.value)}>
          {spaces.data.items.map(space => <option key={space.id} value={space.id}>
            {space.id === current ? t("currentUserOption", { name: space.name }) : space.name}
          </option>)}
        </select>
      </label>
      <button type="button" className="button small" disabled={busy || !destination || selected === current}
        onClick={() => { if (destination) open(destination); }}>{t("changeUser")}</button>
    </>}
    <form className="sidebar-user-create" onSubmit={event => { event.preventDefault(); void create(); }}>
      <label>{t("name")}<input value={name} onChange={event => setName(event.target.value)}
        maxLength={80} required disabled={busy} /></label>
      <button type="submit" className="button small primary" disabled={busy || !name.trim()}>
        {t(busy ? "creating" : "createUser")}
      </button>
    </form>
  </div>;
}

function UserPicker() {
  const { t } = useLanguage();
  return <SidebarMenu label={t("userSpace")} indicator={<CircleUserRound size={17} aria-hidden="true" />}>
    {close => <UserOptions close={close} />}
  </SidebarMenu>;
}

export function SidebarControls() {
  return <div className="sidebar-controls"><ThemePicker /><LanguagePicker /><UserPicker /></div>;
}
