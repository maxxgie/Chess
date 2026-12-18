import type {} from "@/types";

const API_BASE = (import.meta as any).env?.VITE_API_BASE ?? "http://127.0.0.1:8765";

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API error ${res.status}: ${text}`);
  }
  return res.json();
}

export const api = {
  health: () => request("/api/health"),
  getState: () => request("/api/state"),
  positionState: (fen: string) => request(`/api/position?fen=${encodeURIComponent(fen)}`),
  newGame: (payload?: Record<string, unknown>) =>
    request("/api/game/new", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  makeMove: (move: string) =>
    request("/api/game/move", {
      method: "POST",
      body: JSON.stringify({ move }),
    }),
  undo: (plies = 1) =>
    request("/api/game/undo", {
      method: "POST",
      body: JSON.stringify({ plies }),
    }),
  redo: (plies = 1) =>
    request("/api/game/redo", {
      method: "POST",
      body: JSON.stringify({ plies }),
    }),
  declineDraw: () => request("/api/game/decline-draw", { method: "POST" }),
  tickClock: () => request("/api/game/clock", { method: "POST" }),
  pauseClock: () => request("/api/game/pause-clock", { method: "POST" }),
  resumeClock: () => request("/api/game/resume-clock", { method: "POST" }),
  replayLine: (moves: string[], startFen?: string) =>
    request("/api/replay/line", { method: "POST", body: JSON.stringify({ moves, start_fen: startFen }) }),
  resign: (color: boolean) =>
    request("/api/game/resign", {
      method: "POST",
      body: JSON.stringify({ color }),
    }),
  offerDraw: (byColor = true) =>
    request("/api/game/offer-draw", {
      method: "POST",
      body: JSON.stringify({ by_color: byColor }),
    }),
  acceptDraw: () => request("/api/game/accept-draw", { method: "POST" }),
  claimDraw: () => request("/api/game/claim-draw", { method: "POST" }),
  analyse: (fen: string, opts?: { depth?: number; time_ms?: number; multipv?: number }) =>
    request("/api/engine/analyse", {
      method: "POST",
      body: JSON.stringify({ fen, ...opts }),
    }),
  bestMove: (fen: string, time_ms?: number, depth?: number) =>
    request(
      `/api/engine/best-move?fen=${encodeURIComponent(fen)}` +
        (time_ms !== undefined ? `&time_ms=${time_ms}` : "") +
        (depth !== undefined ? `&depth=${depth}` : "")
    ),
  engineInfo: () => request("/api/engine/info"),
  openingsList: () => request("/api/openings/list"),
  openingsLookup: (moves: string, name = "") =>
    request(`/api/openings/lookup?moves=${encodeURIComponent(moves)}${name ? `&name=${encodeURIComponent(name)}` : ""}`),
  openingsSuggest: (moves: string, top = 5) =>
    request(`/api/openings/suggest?moves=${encodeURIComponent(moves)}&top=${top}`),
  coachHint: (fen: string, level = 1, question = "") =>
    request(`/api/coach/hint?fen=${encodeURIComponent(fen)}&level=${level}${question ? `&question=${encodeURIComponent(question)}` : ""}`),
  coachAsk: (question: string, fen: string | null, depth = 8) =>
    request("/api/coach/ask", { method: "POST", body: JSON.stringify({ question, fen, depth }) }),
  reviewGame: (moves: string[], startFen?: string) =>
    request("/api/review", { method: "POST", body: JSON.stringify({ moves, start_fen: startFen }) }),
  databaseGames: (query = "", limit = 50, offset = 0) =>
    request(
      `/api/database/games?query=${encodeURIComponent(query)}&limit=${limit}&offset=${offset}`
    ),
  databaseGame: (gameId: number) => request(`/api/database/game/${gameId}`),
  saveGame: (payload: Record<string, unknown>) =>
    request("/api/database/games", { method: "POST", body: JSON.stringify(payload) }),
  deleteGame: (gameId: number) => request(`/api/database/game/${gameId}`, { method: "DELETE" }),
  trainingPuzzles: (limit = 10) => request(`/api/training/puzzles?limit=${limit}`),
  trainingResult: (payload: Record<string, unknown>) =>
    request("/api/training/result", { method: "POST", body: JSON.stringify(payload) }),
  repertoires: (side = "") => request(`/api/repertoire${side ? `?side=${encodeURIComponent(side)}` : ""}`),
  saveRepertoire: (payload: Record<string, unknown>) =>
    request("/api/repertoire", { method: "POST", body: JSON.stringify(payload) }),
  deleteRepertoire: (id: number) => request(`/api/repertoire/${id}`, { method: "DELETE" }),
  statistics: () => request("/api/statistics"),
  getSettings: () => request("/api/settings"),
  saveSettings: (payload: Record<string, unknown>) =>
    request("/api/settings", { method: "POST", body: JSON.stringify(payload) }),
};
