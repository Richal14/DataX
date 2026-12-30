import { createContext, useContext, useMemo, useState } from "react";

const ThemeContext = createContext(null);
export const useTheme = () => useContext(ThemeContext);

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const [motion, setMotion] = useState(document.documentElement.dataset.motion === "on");
  const value = useMemo(() => ({
    theme,
    setTheme(next) {
      document.documentElement.dataset.theme = next;
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", next === "dark" ? "#0b1220" : "#f1f5f9");
      localStorage.setItem("datax.appearance", next);
      setTheme(next);
    },
    motion,
    setMotion(next) {
      document.documentElement.dataset.motion = next ? "on" : "off";
      if (next) localStorage.removeItem("datax.still"); else localStorage.setItem("datax.still", "1");
      setMotion(next);
    },
  }), [theme, motion]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
