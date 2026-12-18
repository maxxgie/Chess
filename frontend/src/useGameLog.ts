/** Structured diagnostic logging for gameplay pipeline. */
export type LogLevel = "debug" | "info" | "warn" | "error";

interface LogEntry {
  timestamp: string;
  level: LogLevel;
  component: string;
  action: string;
  data?: Record<string, unknown>;
}

const LOG_LEVELS: Record<LogLevel, number> = { debug: 0, info: 1, warn: 2, error: 3 };
const CURRENT_LEVEL: LogLevel = (import.meta as any).env?.VITE_LOG_LEVEL ?? "info";

function shouldLog(level: LogLevel): boolean {
  return LOG_LEVELS[level] >= LOG_LEVELS[CURRENT_LEVEL];
}

function formatEntry(entry: LogEntry): string {
  return JSON.stringify(entry);
}

export function log(
  level: LogLevel,
  component: string,
  action: string,
  data?: Record<string, unknown>
): void {
  if (!shouldLog(level)) return;
  const entry: LogEntry = {
    timestamp: new Date().toISOString(),
    level,
    component,
    action,
    data,
  };
  // Use console.debug for debug level, console.log for info, console.warn for warn, console.error for error
  switch (level) {
    case "debug":
      console.debug(formatEntry(entry));
      break;
    case "info":
      console.log(formatEntry(entry));
      break;
    case "warn":
      console.warn(formatEntry(entry));
      break;
    case "error":
      console.error(formatEntry(entry));
      break;
  }
}

export const gameLog = {
  debug: (component: string, action: string, data?: Record<string, unknown>) =>
    log("debug", component, action, data),
  info: (component: string, action: string, data?: Record<string, unknown>) =>
    log("info", component, action, data),
  warn: (component: string, action: string, data?: Record<string, unknown>) =>
    log("warn", component, action, data),
  error: (component: string, action: string, data?: Record<string, unknown>) =>
    log("error", component, action, data),
};

// Pre-defined log helpers for common gameplay events
export const moveLog = {
  submitted: (move: string, source: "human" | "engine" | "puzzle", ply: number) =>
    gameLog.info("MovePipeline", "move_submitted", { move, source, ply }),
  validated: (move: string, legal: boolean, reason?: string) =>
    gameLog.info("MovePipeline", "move_validated", { move, legal, reason }),
  applied: (move: string, fen: string, ply: number) =>
    gameLog.info("MovePipeline", "move_applied", { move, fen, ply }),
  rejected: (move: string, reason: string) =>
    gameLog.warn("MovePipeline", "move_rejected", { move, reason }),
  duplicate_suppressed: (move: string) =>
    gameLog.debug("MovePipeline", "duplicate_suppressed", { move }),
};

export const stateLog = {
  received: (source: "websocket" | "polling" | "rest", fen: string, ply: number, deduplicated: boolean) =>
    gameLog.info("StateSync", "state_received", { source, fen, ply, deduplicated }),
  applied: (fen: string, ply: number) =>
    gameLog.info("StateSync", "state_applied", { fen, ply }),
  deduplicated: (key: string) =>
    gameLog.debug("StateSync", "state_deduplicated", { key }),
};

export const engineLog = {
  search_started: (fen: string, depth?: number, timeMs?: number, multipv?: number) =>
    gameLog.info("Engine", "search_started", { fen, depth, timeMs, multipv }),
  search_completed: (fen: string, depth: number, score: number, nodes: number, timeMs: number) =>
    gameLog.info("Engine", "search_completed", { fen, depth, score, nodes, timeMs }),
  search_failed: (fen: string, error: string) =>
    gameLog.error("Engine", "search_failed", { fen, error }),
  search_cancelled: (fen: string, reason: string) =>
    gameLog.warn("Engine", "search_cancelled", { fen, reason }),
  best_move: (move: string, fen: string) =>
    gameLog.info("Engine", "best_move", { move, fen }),
  health_check: (health: Record<string, unknown>) =>
    gameLog.info("Engine", "health_check", health),
};

export const wsLog = {
  connected: () => gameLog.info("WebSocket", "connected"),
  disconnected: (reason?: string) => gameLog.warn("WebSocket", "disconnected", { reason }),
  message_sent: (type: string, data?: Record<string, unknown>) =>
    gameLog.debug("WebSocket", "message_sent", { type, data }),
  message_received: (type: string, data?: Record<string, unknown>) =>
    gameLog.debug("WebSocket", "message_received", { type, data }),
  send_failed: (type: string, error: string) =>
    gameLog.error("WebSocket", "send_failed", { type, error }),
};

export const uiLog = {
  square_click: (square: string, selected: boolean) =>
    gameLog.debug("UI", "square_click", { square, selected }),
  square_drop: (from: string, to: string, piece: string) =>
    gameLog.debug("UI", "square_drop", { from, to, piece }),
  drag_start: (square: string, piece: string) =>
    gameLog.debug("UI", "drag_start", { square, piece }),
  drag_end: (square: string, piece: string) =>
    gameLog.debug("UI", "drag_end", { square, piece }),
  promotion_opened: (from: string, to: string, color: string) =>
    gameLog.debug("UI", "promotion_opened", { from, to, color }),
  promotion_picked: (piece: string) =>
    gameLog.debug("UI", "promotion_picked", { piece }),
};