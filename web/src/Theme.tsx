import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";

export const themes = [
  { id: "blueberries-and-cream", name: "Blueberries and Cream" },
  { id: "burnt-honey", name: "Burnt Honey" },
  { id: "passionfruit-tart", name: "Dark Passionfruit" },
  { id: "light-passionfruit", name: "Light Passionfruit" },
] as const;
type Theme = typeof themes[number]["id"];

function resolveTheme(value: string | undefined): Theme {
  return themes.find(theme => theme.id === value)?.id ?? themes[0].id;
}

const ThemeContext = createContext<{ theme: Theme; selectTheme: (theme: Theme) => void } | null>(null);

export function useTheme() {
  const context = useContext(ThemeContext);
  if (!context) throw new Error("ThemeProvider is required");
  return context;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const root = document.documentElement;
  const [theme, setTheme] = useState(() => resolveTheme(root.dataset.theme));

  useLayoutEffect(() => {
    root.dataset.theme = theme;
    const background = getComputedStyle(root).getPropertyValue("--background").trim();
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", background);
  }, [root, theme]);

  function selectTheme(next: Theme) {
    setTheme(next);
    try {
      localStorage.setItem("cookbook.theme", next);
    } catch {
      // The selected theme still applies for this page session when storage is unavailable.
    }
  }

  return <ThemeContext.Provider value={{ theme, selectTheme }}>{children}</ThemeContext.Provider>;
}
