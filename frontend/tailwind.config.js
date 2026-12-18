/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        dark: {
          bg: "#0f172a",
          surface: "#1e293b",
          border: "#334155",
          text: "#f8fafc",
          muted: "#94a3b8",
        },
        light: {
          bg: "#f8fafc",
          surface: "#ffffff",
          border: "#cbd5e1",
          text: "#0f172a",
          muted: "#64748b",
        },
        chess: {
          light: "#f0d9b5",
          dark: "#b58863",
          lightSel: "#a9a9ff",
          darkSel: "#6a5acd",
          lastMove: "#d9d97f",
          check: "#ff4d4d",
        },
        accent: {
          primary: "#3b82f6",
          hover: "#2563eb",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
}
