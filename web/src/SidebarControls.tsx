import { Check, ChevronUp, CircleUserRound, Globe } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { languages, languageOrder, useLanguage } from "./i18n";
import { themes, useTheme } from "./Theme";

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
  return <SidebarMenu label={t("theme")} indicator={<>
    <span className="theme-swatch" aria-hidden="true" />
    <ChevronUp className="theme-chevron" size={13} aria-hidden="true" />
  </>}>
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

const placeholderUsers = ["1", "2"] as const;
type PlaceholderUser = typeof placeholderUsers[number];

function UserOptions({ current, onChange }: { current: PlaceholderUser; onChange: (user: PlaceholderUser) => void }) {
  const { t } = useLanguage();
  const [selected, setSelected] = useState(current);
  return <div className="sidebar-user-options">
    <p className="muted">{t("previewUsers")}</p>
    <label>{t("user")}
      <select aria-label={t("user")} value={selected} onChange={event => {
        const user = placeholderUsers.find(option => option === event.target.value);
        if (user) setSelected(user);
      }}>
        {placeholderUsers.map(user => {
          const name = t("placeholderUser", { number: user });
          return <option key={user} value={user}>{user === current ? t("currentUserOption", { name }) : name}</option>;
        })}
      </select>
    </label>
    <button type="button" className="button small primary" disabled={selected === current}
      onClick={() => onChange(selected)}>{t("changeUser")}</button>
  </div>;
}

function UserPicker() {
  const { t } = useLanguage();
  const [user, setUser] = useState<PlaceholderUser>(placeholderUsers[0]);
  return <SidebarMenu label={t("userSpace")} indicator={<CircleUserRound size={17} aria-hidden="true" />}>
    {close => <UserOptions current={user} onChange={next => { setUser(next); close(); }} />}
  </SidebarMenu>;
}

export function SidebarControls() {
  return <div className="sidebar-controls"><ThemePicker /><LanguagePicker /><UserPicker /></div>;
}
