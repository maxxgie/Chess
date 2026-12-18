import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { AppTheme, ChessColors, Theme } from "@/types";

const THEME_STORAGE_KEY = "gmcs-theme";

const CHESS_THEMES: Record<Theme, { chess: ChessColors; grandmasterBg: string }> = {
  classic: {
    chess: {
      light: "#F0D9B5",
      dark: "#B58863",
      lightSel: "#829769",
      darkSel: "#6A5ACD",
      lastMove: "#F6F669",
      check: "#E74C3C",
      legal: "#6B8E23",
      capture: "#C0392B",
      bestMove: "#2ECC71",
    },
    grandmasterBg: "#0B0C10",
  },
  tournament: {
    chess: {
      light: "#EEEED2",
      dark: "#769656",
      lightSel: "#829769",
      darkSel: "#6A5ACD",
      lastMove: "#F6F669",
      check: "#E74C3C",
      legal: "#6B8E23",
      capture: "#C0392B",
      bestMove: "#2ECC71",
    },
    grandmasterBg: "#0B0C10",
  },
  midnight: {
    chess: {
      light: "#8CA2AD",
      dark: "#34495E",
      lightSel: "#829769",
      darkSel: "#6A5ACD",
      lastMove: "#F6F669",
      check: "#E74C3C",
      legal: "#6B8E23",
      capture: "#C0392B",
      bestMove: "#2ECC71",
    },
    grandmasterBg: "#0B0C10",
  },
  walnut: {
    chess: {
      light: "#E8C39E",
      dark: "#8B5A2B",
      lightSel: "#829769",
      darkSel: "#6A5ACD",
      lastMove: "#F6F669",
      check: "#E74C3C",
      legal: "#6B8E23",
      capture: "#C0392B",
      bestMove: "#2ECC71",
    },
    grandmasterBg: "#0B0C10",
  },
};

interface ThemeContextType {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  themeConfig: AppTheme;
}

const THEME_CONFIGS: Record<Theme, AppTheme> = {
  classic: {
    name: "classic",
    bg: "#0F1117",
    surface: "#171A21",
    card: "#1E2430",
    hover: "#252D3A",
    border: "#2A303C",
    activeBorder: "#D4AF37",
    text: "#F5F5F0",
    textSecondary: "#B8B8B8",
    textMuted: "#7A7F87",
    primary: "#D4AF37",
    primaryHover: "#E5C158",
    secondary: "#252B36",
    secondaryText: "#F5F5F0",
    chess: CHESS_THEMES.classic.chess,
    grandmasterBg: CHESS_THEMES.classic.grandmasterBg,
  },
  tournament: {
    name: "tournament",
    bg: "#0F1117",
    surface: "#171A21",
    card: "#1E2430",
    hover: "#252D3A",
    border: "#2A303C",
    activeBorder: "#D4AF37",
    text: "#F5F5F0",
    textSecondary: "#B8B8B8",
    textMuted: "#7A7F87",
    primary: "#D4AF37",
    primaryHover: "#E5C158",
    secondary: "#252B36",
    secondaryText: "#F5F5F0",
    chess: CHESS_THEMES.tournament.chess,
    grandmasterBg: CHESS_THEMES.tournament.grandmasterBg,
  },
  midnight: {
    name: "midnight",
    bg: "#0F1117",
    surface: "#171A21",
    card: "#1E2430",
    hover: "#252D3A",
    border: "#2A303C",
    activeBorder: "#D4AF37",
    text: "#F5F5F0",
    textSecondary: "#B8B8B8",
    textMuted: "#7A7F87",
    primary: "#D4AF37",
    primaryHover: "#E5C158",
    secondary: "#252B36",
    secondaryText: "#F5F5F0",
    chess: CHESS_THEMES.midnight.chess,
    grandmasterBg: CHESS_THEMES.midnight.grandmasterBg,
  },
  walnut: {
    name: "walnut",
    bg: "#0F1117",
    surface: "#171A21",
    card: "#1E2430",
    hover: "#252D3A",
    border: "#2A303C",
    activeBorder: "#D4AF37",
    text: "#F5F5F0",
    textSecondary: "#B8B8B8",
    textMuted: "#7A7F87",
    primary: "#D4AF37",
    primaryHover: "#E5C158",
    secondary: "#252B36",
    secondaryText: "#F5F5F0",
    chess: CHESS_THEMES.walnut.chess,
    grandmasterBg: CHESS_THEMES.walnut.grandmasterBg,
  },
};

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(() => {
    if (typeof window !== "undefined") {
      const stored = localStorage.getItem(THEME_STORAGE_KEY) as Theme | null;
      if (stored && stored in THEME_CONFIGS) return stored;
    }
    return "classic";
  });

  useEffect(() => {
    localStorage.setItem(THEME_STORAGE_KEY, theme);
    document.documentElement.setAttribute("data-theme", theme);
    const root = document.documentElement;
    const cfg = THEME_CONFIGS[theme];
    root.style.setProperty("--gm-bg", cfg.bg);
    root.style.setProperty("--gm-surface", cfg.surface);
    root.style.setProperty("--gm-card", cfg.card);
    root.style.setProperty("--gm-hover", cfg.hover);
    root.style.setProperty("--gm-border", cfg.border);
    root.style.setProperty("--gm-active-border", cfg.activeBorder);
    root.style.setProperty("--gm-text", cfg.text);
    root.style.setProperty("--gm-text-secondary", cfg.textSecondary);
    root.style.setProperty("--gm-text-muted", cfg.textMuted);
    root.style.setProperty("--gm-primary", cfg.primary);
    root.style.setProperty("--gm-primary-hover", cfg.primaryHover);
    root.style.setProperty("--gm-secondary", cfg.secondary);
    root.style.setProperty("--gm-secondary-text", cfg.secondaryText);
    root.style.setProperty("--gm-chess-light", cfg.chess.light);
    root.style.setProperty("--gm-chess-dark", cfg.chess.dark);
    root.style.setProperty("--gm-chess-light-sel", cfg.chess.lightSel);
    root.style.setProperty("--gm-chess-dark-sel", cfg.chess.darkSel);
    root.style.setProperty("--gm-chess-last-move", cfg.chess.lastMove);
    root.style.setProperty("--gm-chess-check", cfg.chess.check);
    root.style.setProperty("--gm-chess-legal", cfg.chess.legal);
    root.style.setProperty("--gm-chess-capture", cfg.chess.capture);
    root.style.setProperty("--gm-chess-best-move", cfg.chess.bestMove);
    root.style.setProperty("--gm-grandmaster-bg", cfg.grandmasterBg);
  }, [theme]);

  const setTheme = (next: Theme) => {
    setThemeState(next);
  };

  return (
    <ThemeContext.Provider value={{ theme, setTheme, themeConfig: THEME_CONFIGS[theme] }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within a ThemeProvider");
  return ctx;
}

export type { ThemeContextType };
