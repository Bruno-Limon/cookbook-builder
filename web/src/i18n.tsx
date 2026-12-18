import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { messages, type MessageKey } from "./messages";

export const languages = { en: "English", it: "Italiano", es: "Español" } as const;
type Language = keyof typeof languages;
export const languageOrder = ["en", "it", "es"] as const satisfies readonly Language[];
const storageKey = "cookbook.language";

function resolveLanguage(value: string | null): Language {
  return languageOrder.find(language => language === value) ?? "en";
}

function preferredLanguage() {
  try {
    return resolveLanguage(localStorage.getItem(storageKey));
  } catch {
    return "en";
  }
}

export type Translate = (key: MessageKey, values?: Record<string, string | number>) => string;

function localizer(language: Language) {
  const index = languageOrder.indexOf(language);
  const numbers = new Intl.NumberFormat(language, { maximumFractionDigits: 2 });
  const quantities = new Intl.NumberFormat(language, { useGrouping: false, maximumFractionDigits: 20 });
  const regions = new Intl.DisplayNames(language, { type: "region", fallback: "none" });
  const t: Translate = (key, values = {}) =>
    messages[key][index].replace(/\{(\w+)\}/g, (placeholder, name: string) => {
      const value = values[name];
      return typeof value === "number" ? numbers.format(value) : value ?? placeholder;
    });
  return {
    language, t, number: numbers.format, quantity: quantities.format,
    smallNumber: (value: number) => value > 0 && value < .01 ? `<${numbers.format(.01)}` : numbers.format(value),
    country: (code: string, fallback = code) =>
      language === "en" || !/^[A-Z]{2}$/.test(code) ? fallback : regions.of(code) ?? fallback,
  };
}

export type Localizer = ReturnType<typeof localizer>;
const LanguageContext = createContext<(Localizer & { selectLanguage: (language: Language) => void }) | null>(null);

export function useLanguage() {
  const copy = useContext(LanguageContext);
  if (!copy) throw new Error("LanguageProvider is required");
  return copy;
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(preferredLanguage);
  useLayoutEffect(() => {
    document.documentElement.lang = language;
  }, [language]);
  const selectLanguage = useCallback((next: Language) => {
    setLanguage(next);
    try {
      localStorage.setItem(storageKey, next);
    } catch {
      // The preference still applies for this session when storage is unavailable.
    }
  }, []);
  const copy = useMemo(() => ({ ...localizer(language), selectLanguage }), [language, selectLanguage]);
  return <LanguageContext.Provider value={copy}>{children}</LanguageContext.Provider>;
}
