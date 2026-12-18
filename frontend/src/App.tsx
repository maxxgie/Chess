import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";

import { api } from "@/api";
import { Board } from "@/components/Board";
import { CoachPanel } from "@/components/CoachPanel";
import { ChessClock } from "@/components/ChessClock";
import { DatabasePanel } from "@/components/DatabasePanel";
import type { DatabaseGame } from "@/components/DatabasePanel";
import { EnginePanel } from "@/components/EnginePanel";
import { EvaluationGraph } from "@/components/EvaluationGraph";
import type { EvaluationPoint } from "@/components/EvaluationGraph";
import { GameControls } from "@/components/GameControls";
import { getCapturedPieces } from "@/components/CapturedPieces";
import { MoveList } from "@/components/MoveList";
import { NewGameModal } from "@/components/NewGameModal";
import type { NewGameOptions } from "@/components/NewGameModal";
import { OpeningExplorer } from "@/components/OpeningExplorer";
import { PlayerInfo } from "@/components/PlayerInfo";
import { ReplayControls } from "@/components/ReplayControls";
import { ReviewPanel, reviewMovesToAnalysis } from "@/components/ReviewPanel";
import { Settings } from "@/components/Settings";
import type { BoardThemeOption } from "@/components/Settings";
import { TrainingPanel } from "@/components/TrainingPanel";
import type { Puzzle } from "@/components/TrainingPanel";
import { WorkspaceDock } from "@/components/WorkspaceDock";
import type { DockTab } from "@/components/WorkspaceDock";
import { ThemeProvider, useTheme } from "@/context/ThemeContext";
import { useWebSocket } from "@/useWebSocket";
import { playTone } from "@/useSound";
import { useMeasure } from "@/useMeasure";
import { moveLog, stateLog, engineLog, wsLog, uiLog } from "@/useGameLog";
import type {
  AnalysisResult,
  AppSettings,
  ClockDTO,
  GameReviewDTO,
  GameStateDTO,
  MoveAnalysis,
  MoveRecord,
  OpeningSummary,
  Theme,
} from "@/types";

const BRAND = "Grandmaster Chess Studio";
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const STORAGE_SETTINGS = "gmcs-settings-v1";
const STORAGE_WORKSPACE = "gmcs-workspace";
const STORAGE_BOARD = "gmcs-board-finish";

type WorkspaceMode = "play" | "grandmaster" | "analysis" | "training" | "replay" | "opening";

const WORKSPACES: { id: WorkspaceMode; label: string }[] = [
  { id: "play", label: "Play" },
  { id: "grandmaster", label: "Grandmaster" },
  { id: "analysis", label: "Analysis" },
  { id: "training", label: "Training" },
  { id: "replay", label: "Replay" },
  { id: "opening", label: "Openings" },
];

const BOARD_THEMES: BoardThemeOption[] = [
  { id: "classic", label: "Walnut Classic", light: "#F0D9B5", dark: "#B58863" },
  { id: "tournament", label: "Tournament Green", light: "#EEEED2", dark: "#769656" },
  { id: "midnight", label: "Midnight Blue", light: "#8CA2AD", dark: "#34495E" },
  { id: "walnut", label: "Luxury Walnut", light: "#E8C39E", dark: "#8B5A2B" },
];

const DEFAULT_SETTINGS: AppSettings = {
  moveHints: true,
  candidateMoves: true,
  engineSuggestions: true,
  coaching: true,
  evaluationBar: true,
  legalMoveIndicators: true,
  movementArrows: true,
  coordinates: true,
  animations: true,
  sounds: true,
  pieceSet: "default",
  clockStyle: "classic",
  workspaceLayout: "play",
  boardFinish: "classic",
  appTheme: "classic",
};

interface ReviewState {
  review: GameReviewDTO | null;
  key: string;
}

function readStoredSettings(): Partial<AppSettings> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_SETTINGS);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function readWorkspace(): WorkspaceMode {
  if (typeof window === "undefined") return "play";
  const stored = window.localStorage.getItem(STORAGE_WORKSPACE);
  return WORKSPACES.some((item) => item.id === stored) ? (stored as WorkspaceMode) : "play";
}

function parseFen(fen: string): Record<string, string> {
  const map: Record<string, string> = {};
  const placement = fen.split(" ")[0] ?? "";
  const files = "abcdefgh";
  let file = 0;
  let rank = 7;
  for (const ch of placement) {
    if (ch === "/") { file = 0; rank -= 1; }
    else if (ch >= "1" && ch <= "8") file += Number(ch);
    else if (files[file] && rank >= 0) { map[`${files[file]}${rank + 1}`] = ch; file += 1; }
  }
  return map;
}

function localPositionState(fen: string): GameStateDTO {
  const map = parseFen(fen);
  const parts = fen.split(" ");
  const values: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9 };
  let balance = 0;
  for (const symbol of Object.values(map)) {
    const value = values[symbol.toLowerCase()] ?? 0;
    balance += symbol === symbol.toUpperCase() ? value : -value;
  }
  return {
    fen,
    turn: parts[1] === "b" ? "black" : "white",
    fullmove_number: Number(parts[5]) || 1,
    halfmove_clock: Number(parts[4]) || 0,
    ply: 0,
    is_check: false,
    is_checkmate: false,
    is_stalemate: false,
    is_game_over: false,
    result: "*",
    legal_uci: [],
    material_balance: balance * 100,
    piece_map: map,
  };
}

function positionFromMoves(startFen: string, records: MoveRecord[], ply: number): { fen: string; state: GameStateDTO } {
  if (ply <= 0) return { fen: startFen, state: localPositionState(startFen) };
  const record = records[Math.min(ply, records.length) - 1];
  return { fen: record.fen, state: localPositionState(record.fen) };
}

function formatEval(cp: number): string {
  return `${cp >= 0 ? "+" : ""}${(cp / 100).toFixed(2)}`;
}

function resultHeadline(state: GameStateDTO | null): string {
  const result = state?.result ?? "*";
  if (result === "1-0") return "White wins";
  if (result === "0-1") return "Black wins";
  if (result === "1/2-1/2") return "Draw";
  if (state?.is_checkmate) return state.turn === "white" ? "Black wins" : "White wins";
  if (state?.is_stalemate) return "Stalemate";
  if (state?.is_game_over) return "Draw";
  return "Game over";
}

function resultDetail(state: GameStateDTO | null): string {
  if (!state) return "Game over";
  if (state.stopped_reason) return state.stopped_reason;
  if (state.is_checkmate) return "Checkmate";
  if (state.is_stalemate) return "Stalemate";
  if (state.is_game_over) return "Draw";
  return "Game over";
}

function sideName(side: string): string {
  return side === "white" ? "White" : side === "black" ? "Black" : side;
}

function AppInner() {
  const { theme, setTheme, themeConfig } = useTheme();

  // --------------------------------------------------------------- core state
  const [state, setState] = useState<GameStateDTO | null>(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<WorkspaceMode>(readWorkspace);
  const [activeTab, setActiveTab] = useState<string | null>(null);
  const [newGameOpen, setNewGameOpen] = useState(false);
  const [orientation, setOrientation] = useState<"white" | "black">("white");
  const [selectedSquare, setSelectedSquare] = useState<string | null>(null);
  const [promotion, setPromotion] = useState<{ from: string; to: string; color: "white" | "black" } | null>(null);

  // ------------------------------------------------------------------ settings
  const [settings, setSettings] = useState<AppSettings>(() => {
    const stored = readStoredSettings();
    const storedBoard = typeof window !== "undefined" ? window.localStorage.getItem(STORAGE_BOARD) : null;
    return {
      ...DEFAULT_SETTINGS,
      ...stored,
      boardFinish: storedBoard && BOARD_THEMES.some((item) => item.id === storedBoard) ? storedBoard : stored.boardFinish ?? DEFAULT_SETTINGS.boardFinish,
    };
  });

  // --------------------------------------------------------------------- replay
  const [viewPly, setViewPly] = useState<number | null>(null);
  const [replayLine, setReplayLine] = useState<{ moves: MoveRecord[]; startFen: string; title?: string } | null>(null);
  const [autoplay, setAutoplay] = useState(false);
  const [speed, setSpeed] = useState(900);

  // ------------------------------------------------------------------- analysis
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(null);
  const [reviewState, setReviewState] = useState<ReviewState>({ review: null, key: "" });

  // ------------------------------------------------------------------- training
  const [puzzle, setPuzzle] = useState<Puzzle | null>(null);
  const [puzzleFeedback, setPuzzleFeedback] = useState<string | null>(null);
  const [puzzleSolved, setPuzzleSolved] = useState(false);
  const [puzzleStartFen, setPuzzleStartFen] = useState<string>(START_FEN);
  const puzzleMovesRef = useRef<string[]>([]);
  const puzzleAttemptRef = useRef<number>(Date.now());

  // ------------------------------------------------------------ opening training
  const [practiceOpening, setPracticeOpening] = useState<string | null>(null);
  const [practiceLine, setPracticeLine] = useState<string[]>([]);
  const [practiceSide, setPracticeSide] = useState<"white" | "black">("white");

  // -------------------------------------------------------------------- database
  const [libraryRefresh, setLibraryRefresh] = useState(0);

  // -------------------------------------------------------------- board sizing
  const { ref: stageRef, size: stageSize } = useMeasure<HTMLDivElement>();
  const [boardSize, setBoardSize] = useState(560);

  const setStageNode = useCallback((node: HTMLDivElement | null) => {
    stageRef.current = node;
  }, [stageRef]);

  useEffect(() => {
    const width = stageSize.width > 0 ? stageSize.width : 900;
    const height = stageSize.height > 0 ? stageSize.height : 640;
    const next = Math.floor(Math.min(Math.max(260, width - 36), Math.max(260, height - 176)));
    setBoardSize(next);
  }, [stageSize.width, stageSize.height]);

  // ----------------------------------------------------------------- clock tick
  const [clockOffset, setClockOffset] = useState(0);
  const clockAnchor = useRef<{ at: number; white: number; black: number } | null>(null);
  const stateRef = useRef<GameStateDTO | null>(null);
  stateRef.current = state;
  const lastAppliedStateKey = useRef<string>("");

  const applyState = useCallback((next: GameStateDTO) => {
    // State deduplication: ignore duplicate state updates from WebSocket and polling
    const clock = next.clock;
    const key = `${next.fen}|${next.ply}|${next.result}|${next.draw_offer ?? ""}|${next.engine_thinking ? 1 : 0}|${clock?.white_ms ?? 0}|${clock?.black_ms ?? 0}`;
    if (key === lastAppliedStateKey.current) {
      stateLog.deduplicated(key);
      return;
    }
    lastAppliedStateKey.current = key;

    stateLog.applied(next.fen, next.ply);
    setState(next);
    if (clock?.enabled && clock.running && clock.active_color) {
      clockAnchor.current = {
        at: performance.now(),
        white: clock.white_ms,
        black: clock.black_ms,
      };
      setClockOffset(0);
    } else {
      clockAnchor.current = null;
      setClockOffset(0);
    }
  }, []);

  // ----------------------------------------------------------- websocket bridge
  const onWsMessage = useCallback((message: Record<string, unknown>) => {
    wsLog.message_received(message.type as string, message);
    if (message.type === "state" && message.payload) {
      const payload = message.payload as GameStateDTO;
      stateLog.received("websocket", payload.fen, payload.ply, false);
      applyState(payload);
    } else if (message.type === "analysis" && message.payload) {
      const payload = message.payload as AnalysisResult;
      engineLog.search_completed(payload.fen, payload.depth, payload.lines[0]?.score_cp ?? 0, payload.nodes, payload.elapsed_ms);
      setAnalysis(payload);
    } else if (message.type === "error" && typeof message.error === "string") {
      wsLog.send_failed("error", message.error);
      setError(message.error);
    }
  }, [applyState]);

  const ws = useWebSocket(onWsMessage);
  const [serverReachable, setServerReachable] = useState(false);

  useEffect(() => {
    setConnected(ws.connected || serverReachable);
  }, [ws.connected, serverReachable]);

  // Polling fallback: when the WebSocket is unavailable (blocked, dropped,
  // reconnecting) the UI still stays in sync with the server — most
  // importantly to pick up the engine's reply after a human move.
  useEffect(() => {
    if (ws.connected) return;
    let cancelled = false;
    let lastKey = "";
    const poll = async () => {
      try {
        const next = await api.getState() as GameStateDTO;
        if (cancelled) return;
        setServerReachable(true);
        const key = `${next.fen}|${next.ply}|${next.result}|${next.draw_offer ?? ""}|${next.engine_thinking ? 1 : 0}|${next.clock?.white_ms ?? 0}|${next.clock?.black_ms ?? 0}`;
        if (key !== lastKey) {
          lastKey = key;
          stateLog.received("polling", next.fen, next.ply, false);
          applyState(next);
        }
      } catch {
        if (!cancelled) setServerReachable(false);
      }
    };
    void poll();
    const timer = window.setInterval(poll, 900);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [ws.connected, applyState]);

  // Initial state load + settings merge from the server.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [initial, remoteSettings] = await Promise.all([
          api.getState() as Promise<GameStateDTO>,
          api.getSettings().catch(() => null),
        ]);
        if (cancelled) return;
        applyState(initial);
        const remoteUi = (remoteSettings as { ui?: Partial<AppSettings> } | null)?.ui;
        if (remoteUi && Object.keys(remoteUi).length > 0) {
          setSettings((prev) => ({ ...remoteUi, ...readStoredSettings(), ...prev }));
        }
      } catch {
        if (!cancelled) {
          setError("The local chess service is offline. Start it and reload to play.");
        }
      }
    })();
    return () => { cancelled = true; };
  }, [applyState]);

  // Persist settings locally + to the server (debounced) whenever they change.
  const settingsReady = useRef(false);
  useEffect(() => {
    if (!settingsReady.current) {
      settingsReady.current = true;
      return;
    }
    window.localStorage.setItem(STORAGE_SETTINGS, JSON.stringify(settings));
    window.localStorage.setItem(STORAGE_BOARD, settings.boardFinish);
    const timer = window.setTimeout(() => {
      api.saveSettings(settings as unknown as Record<string, unknown>).catch(() => { /* offline is fine */ });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [settings]);

  // Keep the board finish + app theme in sync with settings.
  useEffect(() => {
    if (settings.appTheme && settings.appTheme !== theme) {
      setTheme(settings.appTheme as Theme);
    }
  }, [settings.appTheme, theme, setTheme]);

  // Workspace persistence.
  useEffect(() => {
    window.localStorage.setItem(STORAGE_WORKSPACE, workspace);
    setSelectedSquare(null);
    setPromotion(null);
  }, [workspace]);

  // ------------------------------------------------------------------- history
  const moves: MoveRecord[] = state?.moves ?? [];
  const livePly = moves.length;

  const replayRecords = replayLine?.moves ?? [];
  const replayTotal = replayRecords.length;

  const inReplay = replayLine !== null;
  const isReviewing = viewPly !== null && !inReplay;
  const activePly = inReplay
    ? (viewPly ?? replayTotal)
    : isReviewing
      ? Math.max(0, Math.min(viewPly ?? livePly, livePly))
      : livePly;

  const displayPosition = useMemo(() => {
    if (inReplay) {
      const startFen = replayLine?.startFen ?? START_FEN;
      return positionFromMoves(startFen, replayRecords, activePly);
    }
    const startFen = puzzle ? puzzleStartFen : START_FEN;
    if (!state || activePly >= livePly) {
      return { fen: state?.fen ?? startFen, state: state ?? localPositionState(startFen) };
    }
    return positionFromMoves(startFen, moves, activePly);
  }, [inReplay, replayLine, replayRecords, activePly, state, moves, livePly, puzzle, puzzleStartFen]);

  const displayFen = displayPosition.fen;
  const displayState = displayPosition.state;

  const legalUci = useMemo(() => {
    if (!state) return [];
    if (inReplay || isReviewing) return [];
    if (puzzle && puzzleSolved) return [];
    return state.legal_uci ?? [];
  }, [state, inReplay, isReviewing, puzzle, puzzleSolved]);

  const lastMove = useMemo(() => {
    if (activePly <= 0) return null;
    if (inReplay) {
      const record = replayRecords[activePly - 1];
      return record ? [record.uci.slice(0, 2), record.uci.slice(2, 4)] : null;
    }
    if (isReviewing) {
      const record = moves[activePly - 1];
      return record ? [record.uci.slice(0, 2), record.uci.slice(2, 4)] : null;
    }
    const record = moves[moves.length - 1];
    return record ? [record.uci.slice(0, 2), record.uci.slice(2, 4)] : null;
  }, [activePly, inReplay, isReviewing, replayRecords, moves]);

  const lastMoveUci = useMemo(() => {
    if (inReplay) return replayRecords[activePly - 1]?.uci ?? null;
    if (isReviewing) return moves[activePly - 1]?.uci ?? null;
    return state?.moves?.length ? state.moves[state.moves.length - 1].uci : null;
  }, [inReplay, isReviewing, replayRecords, activePly, moves, state]);

  const analyzedMoves: MoveAnalysis[] = useMemo(() => {
    const review = reviewState.review;
    const reviewMoves = review ? reviewMovesToAnalysis(review) : [];
    return moves.map((move, index) => {
      const reviewed = reviewMoves[index];
      const side = move.ply % 2 === 1 ? "white" : "black";
      return {
        ply: move.ply,
        move_uci: move.uci,
        move_san: move.san,
        side,
        classification: reviewed?.classification ?? "",
        cp_loss: reviewed?.cp_loss ?? 0,
        eval_before_cp: reviewed?.eval_before_cp ?? null,
        eval_after_cp: reviewed?.eval_after_cp ?? null,
        best_move_uci: reviewed?.best_move_uci ?? "",
        best_move_san: reviewed?.best_move_san ?? "",
        comment: reviewed?.comment ?? "",
        motifs: reviewed?.motifs ?? [],
        phase: reviewed?.phase ?? "",
        accuracy: reviewed?.accuracy ?? 0,
        captured: move.captured,
        fen: move.fen,
      };
    });
  }, [moves, reviewState.review]);

  const evaluationPoints: EvaluationPoint[] = useMemo(() => {
    const graph = reviewState.review?.eval_graph ?? [];
    const points: EvaluationPoint[] = [{ ply: 0, cp: 0, mate: null }];
    graph.forEach((cp, index) => {
      points.push({ ply: index + 1, cp, mate: null });
    });
    return points;
  }, [reviewState.review]);

  // Sync the board orientation with the side the player controls.
  useEffect(() => {
    if (practiceOpening) { setOrientation(practiceSide); return; }
    if (!state?.engine_side) return;
    const human = state.engine_side === "white" ? "black" : "white";
    setOrientation(human);
  }, [state?.engine_side, practiceOpening, practiceSide]);

  // ------------------------------------------------------------------- clocks
  useEffect(() => {
    const clock = state?.clock;
    if (!clock?.enabled || !clock.running || !clock.active_color || state?.is_game_over) return;
    const timer = window.setInterval(() => setClockOffset((value) => value + 100), 100);
    return () => window.clearInterval(timer);
  }, [state?.clock, state?.is_game_over]);

  // Detect time forfeit server-side once the displayed clock runs out.
  useEffect(() => {
    const clock = state?.clock;
    if (!clock?.enabled || !clock.running || state?.is_game_over) return;
    const offset = clockOffset;
    const activeColor = clock.active_color;
    if (!activeColor) return;
    const remaining = activeColor === "white" ? clock.white_ms - offset : clock.black_ms - offset;
    if (remaining > 0) return;
    const timer = window.setTimeout(() => {
      api.tickClock().then((next) => applyState(next as GameStateDTO)).catch(() => {});
    }, 120);
    return () => window.clearTimeout(timer);
  }, [clockOffset, state?.clock, state?.is_game_over, applyState]);

  const liveClock: ClockDTO | null = state?.clock ?? null;
  const clockOffsetFor = (side: "white" | "black"): number => {
    if (!liveClock?.enabled || !liveClock.active_color) return 0;
    return liveClock.active_color === side ? clockOffset : 0;
  };
  const clockEnabled = Boolean(liveClock?.enabled);
  const clockRunning = Boolean(liveClock?.running && !state?.is_game_over);

  // ---------------------------------------------------------- sound + animation
  const previousPly = useRef(0);
  const previousOver = useRef(false);
  useEffect(() => {
    const ply = livePly;
    const over = Boolean(state?.is_game_over);
    if (ply > previousPly.current && ply === previousPly.current + 1) {
      const record = moves[ply - 1];
      if (record) {
        const uci = record.uci;
        const isCastle = /^e1g1|^e1c1|^e8g8|^e8c8/.test(uci);
        const isPromo = uci.length === 5;
        if (state?.is_check) playTone("check", settings.sounds);
        else if (isPromo) playTone("promote", settings.sounds);
        else if (isCastle) playTone("castle", settings.sounds);
        else if (record.captured) playTone("capture", settings.sounds);
        else playTone("move", settings.sounds);
      }
    }
    if (over && !previousOver.current) playTone("result", settings.sounds);
    previousPly.current = ply;
    previousOver.current = over;
  }, [livePly, state?.is_game_over, state?.is_check, moves, settings.sounds]);

  // ------------------------------------------------------------------ mutations
  const refreshState = useCallback(async () => {
    try {
      const next = await api.getState() as GameStateDTO;
      applyState(next);
    } catch {
      setError("Could not refresh the game state.");
    }
  }, [applyState]);

  const applyGameState = useCallback((next: GameStateDTO) => {
    applyState(next);
    if (next.is_game_over) setLibraryRefresh((value) => value + 1);
  }, [applyState]);

  const lastSubmittedMove = useRef<string>("");

  const submitMove = useCallback(async (move: string) => {
    // Move submission guard: prevent duplicate submissions of the same move
    if (move === lastSubmittedMove.current) {
      moveLog.duplicate_suppressed(move);
      return;
    }
    lastSubmittedMove.current = move;
    moveLog.submitted(move, "human", state?.moves?.length ?? 0);

    try {
      const next = await api.makeMove(move) as GameStateDTO;
      moveLog.applied(move, next.fen, next.ply);
      applyGameState(next);
      setSelectedSquare(null);
      setPromotion(null);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Illegal move";
      moveLog.rejected(move, message);
      setError(message.includes("409") || message.includes("400") ? "That move is not legal in this position." : message);
      await refreshState();
    }
  }, [applyGameState, refreshState, state?.moves?.length]);

  // Puzzle mode self-heals: if the live game was replaced out-of-band (e.g. a
  // new game started from another client, or a replay/study line loaded), the
  // puzzle no longer applies and its move interception must stop.
  useEffect(() => {
    if (!puzzle || !state) return;
    const inPuzzlePosition = state.fen === puzzle.fen || (state.moves?.length ?? 0) > 0;
    if (!inPuzzlePosition) {
      setPuzzle(null);
      setPuzzleFeedback(null);
      setPuzzleSolved(false);
      puzzleMovesRef.current = [];
    }
  }, [puzzle, state]);

  // Puzzle solving evaluation: the player is always the side to move at the puzzle FEN.
  const evaluatePuzzleMove = useCallback((uci: string) => {
    if (!puzzle) return false;
    const mr = puzzleMovesRef.current;
    const expected = puzzle.solution[mr.length];
    if (!expected) return false;
    if (uci !== expected) {
      puzzleMovesRef.current = [];
      setPuzzleFeedback("Not the move — try again from the starting position.");
      setError(null);
      // Restore the puzzle start position.
      api.newGame({ start_fen: puzzle.fen, engine_side: null, enable_clock: false, white: "You", black: "Training" })
        .then((next) => applyState(next as GameStateDTO))
        .catch(() => {});
      return false;
    }
    mr.push(uci);
    if (mr.length >= puzzle.solution.length) {
      setPuzzleSolved(true);
      setPuzzleFeedback("Correct! Puzzle solved.");
      const elapsed = Date.now() - puzzleAttemptRef.current;
      api.trainingResult({
        mode: "puzzle",
        puzzle_id: puzzle.id,
        correct: true,
        time_ms: elapsed,
        rating: puzzle.rating,
      }).catch(() => {});
      return true;
    }
    setPuzzleFeedback(`Good — keep going (${mr.length}/${puzzle.solution.length}).`);
    // Play the opponent's reply in the solution line.
    const reply = puzzle.solution[mr.length];
    if (reply) {
      window.setTimeout(async () => {
        try {
          const next = await api.makeMove(reply) as GameStateDTO;
          applyGameState(next);
          mr.push(reply);
        } catch { /* ignore */ }
      }, 320);
    }
    return true;
  }, [puzzle, applyGameState, applyState]);

  const onSquareDrop = useCallback(async (from: string, to: string) => {
    uiLog.square_drop(from, to, parseFen(displayFen)[from] ?? "");
    if (!state || state.is_game_over) return;
    if (inReplay || isReviewing) return;
    const candidates = (state.legal_uci ?? []).filter((uci) => uci.startsWith(from));
    const matching = candidates.filter((uci) => uci.slice(2, 4) === to);
    if (matching.length === 0) {
      moveLog.rejected(`${from}${to}`, "No legal move from square");
      setSelectedSquare(null);
      return;
    }
    const [file, rank] = [from[0], from[1]];
    const piece = parseFen(displayFen)[from];
    const isPromotion = matching.some((uci) => uci.length === 5);
    if (isPromotion && piece && piece.toLowerCase() === "p" && rank === (piece === "P" ? "7" : "2") && (to[1] === "8" || to[1] === "1")) {
      uiLog.promotion_opened(from, to, piece === "P" ? "white" : "black");
      setPromotion({ from, to, color: piece === "P" ? "white" : "black" });
      setSelectedSquare(from);
      void [file];
      return;
    }
    if (puzzle) {
      const ok = puzzleMovesRef.current.length >= 0 && evaluatePuzzleMove(matching[0]);
      if (ok) await submitMove(matching[0]);
      return;
    }
    await submitMove(matching[0]);
  }, [state, inReplay, isReviewing, displayFen, puzzle, submitMove, evaluatePuzzleMove]);

  const onPromotionPick = useCallback(async (pieceSymbol: string) => {
    if (!promotion) return;
    uiLog.promotion_picked(pieceSymbol);
    const choice = pieceSymbol.toLowerCase();
    const uci = `${promotion.from}${promotion.to}${choice}`;
    const legal = (state?.legal_uci ?? []).includes(uci);
    setPromotion(null);
    if (!legal) {
      setSelectedSquare(null);
      return;
    }
    await submitMove(uci);
  }, [promotion, state, submitMove]);

  const onSquareSelect = useCallback((square: string) => {
    if (!state || state.is_game_over) { setSelectedSquare(null); return; }
    if (inReplay || isReviewing) return;
    const pieces = parseFen(displayFen);
    const selected = selectedSquare;
    if (selected) {
      if (selected === square) { setSelectedSquare(null); return; }
      const candidate = (state.legal_uci ?? []).find((uci) => uci.startsWith(selected) && uci.slice(2, 4) === square);
      if (candidate) {
        void onSquareDrop(selected, square);
        return;
      }
    }
    const piece = pieces[square];
    const turn = state.turn;
    const ownsPiece = piece && ((piece === piece.toUpperCase() && turn === "white") || (piece === piece.toLowerCase() && turn === "black"));
    setSelectedSquare(ownsPiece ? square : null);
  }, [state, inReplay, isReviewing, displayFen, selectedSquare, onSquareDrop]);

  // -------------------------------------------------------------- game actions
  const startNewGame = useCallback(async (options: NewGameOptions) => {
    setNewGameOpen(false);
    setError(null);
    setReplayLine(null);
    setViewPly(null);
    setPuzzle(null);
    setPuzzleFeedback(null);
    setPuzzleSolved(false);
    setPracticeOpening(null);
    setSelectedSquare(null);
    setPromotion(null);
    lastSubmittedMove.current = "";
    try {
      const isEngine = options.mode === "engine";
      const next = await api.newGame({
        white: options.playAs === "white" ? "You" : (isEngine ? "Grandmaster Engine" : "White"),
        black: options.playAs === "black" ? "You" : (isEngine ? "Grandmaster Engine" : "Black"),
        clock_minutes: options.clock_minutes,
        increment_seconds: options.increment_seconds,
        delay_seconds: options.delay_seconds,
        enable_clock: options.enable_clock,
        engine_side: isEngine ? (options.playAs === "white" ? "black" : "white") : null,
        engine_elo: options.engine_elo,
        engine_depth: options.engine_depth,
        engine_time_ms: 800,
        human_player: isEngine ? "You" : "White",
      }) as GameStateDTO;
      applyState(next);
      setOrientation(options.playAs);
      setLibraryRefresh((value) => value + 1);
    } catch {
      setError("Could not start a new game — check the local service.");
    }
  }, [applyState]);

  const onUndo = useCallback(async () => {
    try {
      const next = await api.undo(1) as GameStateDTO;
      applyState(next);
      setViewPly(null);
    } catch {
      setError("Nothing to undo.");
    }
  }, [applyState]);

  const onRedo = useCallback(async () => {
    try {
      const next = await api.redo(1) as GameStateDTO;
      applyState(next);
    } catch {
      setError("Nothing to redo.");
    }
  }, [applyState]);

  const onResign = useCallback(async () => {
    if (!state) return;
    const color = state.engine_side ? state.engine_side === "white" : state.turn === "white";
    try {
      const next = await api.resign(color) as GameStateDTO;
      applyGameState(next);
    } catch {
      setError("Could not resign.");
    }
  }, [state, applyGameState]);

  const onOfferDraw = useCallback(async () => {
    if (!state) return;
    const byWhite = state.engine_side ? state.engine_side === "white" : state.turn === "white";
    try {
      await api.offerDraw(byWhite);
      await refreshState();
    } catch {
      setError("Could not offer a draw.");
    }
  }, [state, refreshState]);

  const onAcceptDraw = useCallback(async () => {
    try {
      const next = await api.acceptDraw() as GameStateDTO;
      applyGameState(next);
    } catch { setError("Could not accept the draw."); }
  }, [applyGameState]);

  const onDeclineDraw = useCallback(async () => {
    try {
      await api.declineDraw();
      await refreshState();
    } catch { /* ignore */ }
  }, [refreshState]);

  const onPauseClock = useCallback(async () => {
    try { applyState(await api.pauseClock() as GameStateDTO); } catch { /* ignore */ }
  }, [applyState]);

  const onResumeClock = useCallback(async () => {
    try { applyState(await api.resumeClock() as GameStateDTO); } catch { /* ignore */ }
  }, [applyState]);

  const onReturnLive = useCallback(() => {
    setReplayLine(null);
    setViewPly(null);
    setAutoplay(false);
  }, []);

  // ------------------------------------------------------------- replay & view
  const quitReplay = useCallback(() => {
    setReplayLine(null);
    setAutoplay(false);
    setViewPly(null);
  }, []);

  const loadLineOnBoard = useCallback(async (line: string[], startFen?: string, title?: string) => {
    try {
      const result = await api.replayLine(line, startFen) as { start_fen: string; moves: MoveRecord[] };
      setReplayLine({ moves: result.moves ?? [], startFen: result.start_fen ?? START_FEN, title });
      setViewPly((result.moves ?? []).length);
      setAutoplay(false);
      setSelectedSquare(null);
    } catch {
      setError("Could not load the line for replay.");
    }
  }, []);

  const onReplayExample = useCallback((opening: OpeningSummary) => {
    const line = opening.move_uci ?? [];
    if (!line.length) return;
    // Replay the opening line as a study line. Master game snippets (if present)
    // are shown in the info card; the opening line is always available.
    void loadLineOnBoard(line, START_FEN, opening.name);
    setActiveTab("timeline");
  }, [loadLineOnBoard]);

  const onStartOpeningTraining = useCallback(async (opening: OpeningSummary, side: "white" | "black") => {
    const line = opening.move_uci ?? [];
    if (!line.length) { setError("This opening has no playable line."); return; }
    setPracticeOpening(opening.name);
    setPracticeSide(side);
    setPracticeLine(line);
    setReplayLine(null);
    setViewPly(null);
    setOrientation(side);
    try {
      const next = await api.newGame({
        white: "You",
        black: opening.name,
        start_fen: START_FEN,
        enable_clock: false,
        engine_side: null,
        engine_elo: 1200,
        engine_depth: 2,
        human_player: "You",
      }) as GameStateDTO;
      // Opening drills are driven by the book line effect below, not the engine.
      applyState(next);
      setError(null);
    } catch {
      setError("Could not start opening training.");
    }
  }, [applyState]);

  const onStopOpeningTraining = useCallback(async () => {
    setPracticeOpening(null);
    setPracticeLine([]);
    try {
      const next = await api.newGame({ clock_minutes: 10, increment_seconds: 5, enable_clock: true, engine_side: "black" }) as GameStateDTO;
      applyState(next);
    } catch { /* ignore */ }
  }, [applyState]);

  // Opening drill: while it is the training opponent's turn, play the next book move.
  useEffect(() => {
    if (!practiceOpening) return;
    const current = state;
    if (!current) return;
    const expectedIndex = current.moves?.length ?? 0;
    if (expectedIndex >= practiceLine.length) {
      setPracticeOpening(null);
      return;
    }
    const nextExpectedSide: "white" | "black" = expectedIndex % 2 === 0 ? "white" : "black";
    if (nextExpectedSide !== practiceSide && current.turn === nextExpectedSide && !current.is_game_over) {
      const bookMove = practiceLine[expectedIndex];
      if (!bookMove) return;
      const timer = window.setTimeout(() => {
        api.makeMove(bookMove).then((next) => applyState(next as GameStateDTO)).catch(() => {});
      }, 350);
      return () => window.clearTimeout(timer);
    }
  }, [practiceOpening, practiceLine, practiceSide, state, applyState]);

  // -------------------------------------------------------------- puzzle handlers
  const onStartPuzzle = useCallback(async (nextPuzzle: Puzzle) => {
    setPuzzle(nextPuzzle);
    setPuzzleFeedback(null);
    setPuzzleSolved(false);
    setPuzzleStartFen(nextPuzzle.fen);
    puzzleMovesRef.current = [];
    puzzleAttemptRef.current = Date.now();
    setReplayLine(null);
    setViewPly(null);
    setSelectedSquare(null);
    const turn = nextPuzzle.fen.split(" ")[1] === "b" ? "black" : "white";
    setOrientation(turn);
    try {
      const next = await api.newGame({
        white: "You",
        black: "Training",
        start_fen: nextPuzzle.fen,
        enable_clock: false,
        engine_side: null,
        engine_elo: 1200,
        engine_depth: 2,
        human_player: "You",
      }) as GameStateDTO;
      applyState(next);
    } catch {
      setError("Could not load the puzzle position.");
    }
  }, [applyState]);

  const onStopPuzzle = useCallback(async () => {
    setPuzzle(null);
    setPuzzleFeedback(null);
    setPuzzleSolved(false);
    puzzleMovesRef.current = [];
    try {
      const next = await api.newGame({ clock_minutes: 10, increment_seconds: 5, enable_clock: true, engine_side: "black" }) as GameStateDTO;
      applyState(next);
    } catch { /* ignore */ }
  }, [applyState]);

  const onPuzzleSolved = useCallback((solved: Puzzle) => {
    void solved;
  }, []);

  // --------------------------------------------------------------- database load
  const onLoadGame = useCallback(async (game: DatabaseGame) => {
    const line = (game.moves ?? "").split(/\s+/).filter(Boolean);
    if (!line.length) { setError("This game has no moves to replay."); return; }
    setPuzzle(null);
    const title = `${game.white || "Unknown"} — ${game.black || "Unknown"}`;
    await loadLineOnBoard(line, START_FEN, title);
  }, [loadLineOnBoard]);

  const onReviewDatabaseGame = useCallback(async (game: DatabaseGame) => {
    const line = (game.moves ?? "").split(/\s+/).filter(Boolean);
    if (!line.length) return;
    const title = `${game.white || "Unknown"} — ${game.black || "Unknown"}`;
    await loadLineOnBoard(line, START_FEN, title);
    setActiveTab("review");
  }, [loadLineOnBoard]);

  // ---------------------------------------------------------------- review sync
  const reviewMovesKey = useMemo(() => moves.map((move) => move.uci).join(" "), [moves]);
  const handleReviewReady = useCallback((review: GameReviewDTO) => {
    setReviewState({ review, key: reviewMovesKey });
  }, [reviewMovesKey]);

  // --------------------------------------------------------------- engine reply
  const onEngineBestMove = useCallback((move: string) => {
    if (!state || state.is_game_over || inReplay || isReviewing) return;
    void submitMove(move);
  }, [state, inReplay, isReviewing, submitMove]);

  // ------------------------------------------------------------- play a book move
  const onPlayBookMove = useCallback((uci: string) => {
    if (!state || state.is_game_over || inReplay || isReviewing) return;
    void submitMove(uci);
  }, [state, inReplay, isReviewing, submitMove]);

  // ---------------------------------------------------------------- keyboard keys
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
      if (event.key === "f" || event.key === "F") {
        setOrientation((value) => (value === "white" ? "black" : "white"));
      } else if (event.key === "Escape") {
        if (promotion) { setPromotion(null); return; }
        if (newGameOpen) { setNewGameOpen(false); return; }
        setActiveTab(null);
      } else if (event.key === "ArrowLeft") {
        setViewPly((ply) => Math.max(0, (ply ?? activePly) - 1));
      } else if (event.key === "ArrowRight") {
        setViewPly((ply) => Math.min(inReplay ? replayTotal : livePly, (ply ?? activePly) + 1));
      } else if (event.key === "Home") {
        setViewPly(0);
      } else if (event.key === "End") {
        setViewPly(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [promotion, newGameOpen, activePly, inReplay, replayTotal, livePly]);

  // ------------------------------------------------------------------- autoplay
  useEffect(() => {
    if (!autoplay || replayTotal === 0) return;
    const timer = window.setInterval(() => {
      setViewPly((ply) => {
        const current = ply ?? activePly;
        if (current >= replayTotal) { setAutoplay(false); return replayTotal; }
        return current + 1;
      });
    }, speed);
    return () => window.clearInterval(timer);
  }, [autoplay, replayTotal, speed, activePly]);

  // ------------------------------------------------------------------- derived
  const boardTheme = useMemo(
    () => BOARD_THEMES.find((option) => option.id === settings.boardFinish) ?? BOARD_THEMES[0],
    [settings.boardFinish],
  );

  const captured = useMemo(() => {
    const source: MoveAnalysis[] = inReplay
      ? replayRecords.map((record) => ({
          ply: record.ply, move_uci: record.uci, move_san: record.san,
          side: record.ply % 2 === 1 ? "white" : "black", classification: "", cp_loss: 0,
          eval_before_cp: null, eval_after_cp: null, best_move_uci: "", best_move_san: "",
          comment: "", motifs: [], phase: "", accuracy: 0, captured: record.captured,
        })).slice(0, activePly)
      : analyzedMoves.slice(0, activePly);
    return getCapturedPieces(source);
  }, [inReplay, replayRecords, analyzedMoves, activePly]);

  const materialWhite = captured.whiteValue;
  const materialBlack = captured.blackValue;
  const whiteDiff = Math.max(0, materialWhite - materialBlack);
  const blackDiff = Math.max(0, materialBlack - materialWhite);

  const result = state?.result ?? "*";
  const gameOver = Boolean(state?.is_game_over) || result !== "*";
  const drawOffer = state?.draw_offer ?? null;
  const humanColor: "white" | "black" = state?.engine_side
    ? (state.engine_side === "white" ? "black" : "white")
    : (state?.human_player === state?.black ? "black" : "white");
  const practiceOpponentTurn = Boolean(
    practiceOpening
    && state
    && !gameOver
    && ((state.moves?.length ?? 0) % 2 === 0 ? "white" : "black") !== practiceSide,
  );
  const humanTurn = state?.engine_side ? state.turn === humanColor : !practiceOpponentTurn;
  // In human-vs-human play the same person answers the offer; against the engine
  // only an offer coming from the engine side can be accepted or declined.
  const drawOfferAnswerable = Boolean(drawOffer && (!state?.engine_side || drawOffer !== humanColor));
  const engineThinking = Boolean(state?.engine_side && state.turn === state.engine_side && !gameOver);
  const interactionDisabled = !state || gameOver || engineThinking || !humanTurn;

  const statusText = useMemo(() => {
    if (!state) return "Connecting…";
    if (practiceOpening) return `Opening training · ${practiceOpening}`;
    if (puzzle) return puzzleSolved ? "Puzzle solved" : `Puzzle · ${puzzle.theme}`;
    if (state.is_game_over) return state.stopped_reason || (state.is_checkmate ? "Checkmate" : state.is_stalemate ? "Stalemate" : "Game over");
    if (engineThinking) return "Engine thinking…";
    if (state.is_check) return "Check";
    return `${sideName(state.turn)} to move`;
  }, [state, practiceOpening, puzzle, puzzleSolved, engineThinking]);

  const dockTabs = useMemo<DockTab[]>(() => {
    const movesTab: DockTab = {
      id: "moves", label: "Moves", icon: "≡", title: "Move history", kicker: "Score sheet & captures",
      content: (
        <div className="dock-scroll">
          <MoveList
            moves={analyzedMoves}
            selectedPly={activePly || null}
            onMoveClick={(ply) => { setReplayLine(null); setViewPly(ply); }}
            maxHeight={340}
          />
          <div className="dock-section" style={{ marginTop: 14 }}>
            <div className="dock-label"><span>Reviewed move</span></div>
            {analyzedMoves.find((move) => move.ply === activePly) ? (
              (() => {
                const reviewed = analyzedMoves.find((move) => move.ply === activePly)!;
                return (
                  <div className="info-card">
                    <h4>{reviewed.move_san}{reviewed.classification ? ` · ${reviewed.classification}` : ""}</h4>
                    <p>{reviewed.comment || (reviewed.eval_after_cp != null ? `Engine assessment: ${formatEval(reviewed.eval_after_cp)}` : "Select a move to inspect it.")}</p>
                  </div>
                );
              })()
            ) : <div className="dock-empty">Select a move to inspect it.</div>}
          </div>
        </div>
      ),
    };

    const evaluationTab: DockTab = {
      id: "evaluation", label: "Evaluation", icon: "◈", title: "Evaluation", kicker: "Engine assessment",
      content: (
        <div className="dock-scroll">
          <div className="dock-section">
            <div className="dock-label"><span>Evaluation graph</span><span>{moves.length} plies</span></div>
            <EvaluationGraph
              evaluations={evaluationPoints}
              currentPly={activePly}
              onSeek={(ply) => { setReplayLine(null); setViewPly(ply); }}
            />
          </div>
          <div className="dock-section">
            <div className="dock-label"><span>Engine</span></div>
            <EnginePanel fen={displayFen} sideToMove={displayState.turn} visible={activeTab === "evaluation" || activeTab === "lines"} onAnalysis={setAnalysis} />
          </div>
        </div>
      ),
    };

    const linesTab: DockTab = {
      id: "lines", label: "Engine", icon: "⌕", title: "Engine", kicker: "MultiPV calculation",
      content: (
        <EnginePanel
          fen={displayFen}
          sideToMove={displayState.turn}
          visible={activeTab === "lines"}
          allowBestMove={settings.engineSuggestions && !interactionDisabled}
          showEvaluationBar={settings.evaluationBar}
          onAnalysis={setAnalysis}
          onBestMove={onEngineBestMove}
        />
      ),
    };

    const coachTab: DockTab = {
      id: "coach", label: "Coach", icon: "♞", title: "Coach", kicker: "Guided thinking",
      content: (
        <CoachPanel
          fen={displayFen}
          analysis={analysis}
          moves={analyzedMoves}
          selectedPly={activePly || null}
          enabled={settings.coaching}
          showCandidates={settings.candidateMoves}
        />
      ),
    };

    const trainingTab: DockTab = {
      id: "training", label: "Training", icon: "◎", title: "Training", kicker: "Tactics & drills",
      content: (
        <TrainingPanel
          active={activeTab === "training" || workspace === "training"}
          currentPuzzle={puzzle}
          puzzleFeedback={puzzleFeedback}
          puzzleSolved={puzzleSolved}
          onStartPuzzle={onStartPuzzle}
          onStopPuzzle={onStopPuzzle}
          onPuzzleSolved={onPuzzleSolved}
        />
      ),
    };

    const timelineTab: DockTab = {
      id: "timeline", label: "Replay", icon: "▷", title: "Game replay", kicker: "Navigate the game",
      content: (
        <div className="dock-scroll">
          <div className="dock-section">
            <div className="dock-label"><span>Replay position</span><span>{activePly}/{inReplay ? replayTotal : livePly}</span></div>
            <ReplayControls
              onFirst={() => setViewPly(0)}
              onPrevious={() => setViewPly(Math.max(0, activePly - 1))}
              onNext={() => setViewPly(Math.min(inReplay ? replayTotal : livePly, activePly + 1))}
              onLast={() => setViewPly(inReplay ? replayTotal : livePly)}
              onToggleAutoplay={() => setAutoplay((value) => !value)}
              onSeek={(ply) => setViewPly(ply)}
              isPlaying={autoplay}
              currentPly={activePly}
              totalPlies={inReplay ? replayTotal : livePly}
              speed={speed}
              onSpeedChange={setSpeed}
            />
          </div>
          {inReplay && (
            <div className="dock-section">
              <div className="dock-label"><span>Study line</span></div>
              <div className="info-card">
                <h4>{replayLine?.title ?? "Replay"}</h4>
                <p>{replayRecords.length} plies · use the controls above to step through the line.</p>
                <button type="button" className="soft-button" style={{ width: "100%", marginTop: 8 }} onClick={quitReplay}>Return to live game</button>
              </div>
            </div>
          )}
          <div className="dock-section">
            <div className="dock-label"><span>Captured pieces</span></div>
            <div className="mini-grid">
              <div className="metric-tile"><strong>{materialWhite}</strong><span>White material</span></div>
              <div className="metric-tile"><strong>{materialBlack}</strong><span>Black material</span></div>
            </div>
          </div>
        </div>
      ),
    };

    const reviewTab: DockTab = {
      id: "review", label: "Review", icon: "✎", title: "Game review", kicker: "Accuracy & mistakes",
      content: (
        <ReviewPanel
          moves={moves.map((move) => move.uci)}
          startFen={START_FEN}
          selectedPly={activePly || null}
          onReviewReady={handleReviewReady}
          onSelectMove={(ply) => { setReplayLine(null); setViewPly(ply); }}
        />
      ),
    };

    const openingTab: DockTab = {
      id: "opening", label: "Openings", icon: "♜", title: "Opening explorer", kicker: "Plans & statistics",
      content: (
        <OpeningExplorer
          moves={moves.slice(0, activePly).map((move) => move.uci)}
          onPlayMove={onPlayBookMove}
          onLoadLine={(line) => { void loadLineOnBoard(line, START_FEN, "Opening line"); }}
          onStartTraining={onStartOpeningTraining}
          onReplayExample={onReplayExample}
          practiceOpening={practiceOpening}
          onStopPractice={onStopOpeningTraining}
        />
      ),
    };

    const databaseTab: DockTab = {
      id: "database", label: "Database", icon: "▤", title: "Game database", kicker: "Search your library",
      content: (
        <DatabasePanel
          onLoadGame={onLoadGame}
          onReviewGame={onReviewDatabaseGame}
          refreshKey={libraryRefresh}
        />
      ),
    };

    const settingsTab: DockTab = {
      id: "settings", label: "Settings", icon: "⚙", title: "Settings", kicker: "Appearance & board",
      content: (
        <Settings
          themeConfig={themeConfig}
          onThemeChange={(next) => { const value = next as Theme; setTheme(value); setSettings((prev) => ({ ...prev, appTheme: value })); }}
          settings={settings}
          onSettingsChange={(patch) => setSettings((prev) => ({ ...prev, ...patch }))}
          boardThemes={BOARD_THEMES}
        />
      ),
    };

    const all: DockTab[] = [movesTab, evaluationTab, linesTab, coachTab, trainingTab, timelineTab, reviewTab, openingTab, databaseTab, settingsTab];
    const byId = (id: string) => all.find((tab) => tab.id === id)!;

    let ids: string[];
    switch (workspace) {
      case "grandmaster": ids = ["moves", "coach", "opening", "database", "settings"]; break;
      case "analysis": ids = ["evaluation", "lines", "moves", "coach", "review", "settings"]; break;
      case "training": ids = ["training", "coach", "moves", "evaluation", "settings"]; break;
      case "replay": ids = ["timeline", "moves", "evaluation", "review", "database", "settings"]; break;
      case "opening": ids = ["opening", "database", "moves", "evaluation", "settings"]; break;
      default: ids = ["moves", "review", "database", "settings"];
    }
    return ids.map(byId);
  }, [
    activePly, activeTab, analyzedMoves, analysis, autoplay, boardTheme, displayFen, displayState.turn,
    evaluationPoints, handleReviewReady, inReplay, interactionDisabled, libraryRefresh, livePly,
    loadLineOnBoard, moves, onEngineBestMove, onLoadGame, onPlayBookMove, onPuzzleSolved,
    onReplayExample, onReviewDatabaseGame, onStartOpeningTraining, onStartPuzzle,
    onStopOpeningTraining, onStopPuzzle, practiceOpening, puzzle, puzzleFeedback, puzzleSolved,
    replayLine?.title, replayRecords.length, replayTotal, settings, speed, themeConfig, quitReplay,
    setTheme, workspace,
  ]);

  // -------------------------------------------------------------------- render
  const playerInfo = (side: "white" | "black") => ({
    name: side === "white" ? (state?.white ?? "White") : (state?.black ?? "Black"),
    rating: side === "white" ? 1850 : 2800,
    side,
    status: (state?.turn === side && !gameOver ? "thinking" : "idle") as "thinking" | "idle",
  });

  const clockFor = (side: "white" | "black"): ReactNode => {
    if (!clockEnabled || !liveClock) return null;
    const base = side === "white" ? liveClock.white_ms : liveClock.black_ms;
    const offset = clockOffsetFor(side);
    return (
      <ChessClock
        side={side}
        milliseconds={Math.max(0, base - offset)}
        incrementMs={liveClock.increment_ms}
        delayMs={liveClock.delay_ms}
        active={liveClock.active_color === side && !gameOver}
        running={clockRunning}
        enabled={clockEnabled}
        style={settings.clockStyle === "digital" ? "digital" : "classic"}
      />
    );
  };

  const topPlayer = orientation === "white" ? "black" : "white";
  const bottomPlayer = orientation === "white" ? "white" : "black";

  const boardSettings = useMemo(() => ({
    showCoordinates: settings.coordinates,
    showLegalMoves: settings.legalMoveIndicators,
    moveHints: settings.moveHints,
    movementArrows: settings.movementArrows,
    showBestMove: false,
    animations: settings.animations,
    light: boardTheme.light,
    dark: boardTheme.dark,
  }), [settings, boardTheme]);

  const bestMoveHint = useMemo(() => {
    if (!settings.moveHints) return null;
    const line = analysis?.lines?.[0];
    return line?.bestMove ?? null;
  }, [analysis, settings.moveHints]);

  return (
    <div className="app-root">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">♞</div>
          <div>
            <div className="brand-title">{BRAND}</div>
            <div className="brand-subtitle">Play · Study · Master</div>
          </div>
        </div>
        <nav className="workspace-switcher" aria-label="Workspace mode">
          {WORKSPACES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`mode-button ${workspace === item.id ? "active" : ""}`}
              onClick={() => setWorkspace(item.id)}
              aria-current={workspace === item.id ? "page" : undefined}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <div className="connection-state" title={connected ? "Connected to local chess service" : "Local chess service not connected"}>
          <span className={`connection-dot ${connected ? "online" : ""}`} />
          <span>{connected ? "Live" : "Offline"}</span>
        </div>
      </header>

      {error && (
        <div role="alert" style={{ position: "fixed", left: 16, bottom: 16, maxWidth: 340, padding: "10px 13px", borderRadius: 9, border: "1px solid rgba(231,93,85,.4)", background: "rgba(38,20,20,.96)", color: "#efc2bd", fontSize: 11, lineHeight: 1.45, zIndex: 50 }}>
          {error}
          <button type="button" className="chip" style={{ marginLeft: 8 }} onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      <div className="workspace-stage">
        <section className="board-stage" aria-label="Chess board stage" ref={setStageNode}>
          <div className="board-column" style={{ width: boardSize, maxWidth: "100%" }}>
            <PlayerInfo
              side={topPlayer}
              player={playerInfo(topPlayer)}
              active={!inReplay && !isReviewing && state?.turn === topPlayer && !gameOver}
              check={!inReplay && !isReviewing && Boolean(state?.is_check) && state?.turn === topPlayer}
              captured={topPlayer === "white" ? captured.whiteCaptured : captured.blackCaptured}
              materialDiff={topPlayer === "white" ? whiteDiff : blackDiff}
              clock={clockFor(topPlayer)}
            />

            <div style={{ position: "relative" }}>
              <Board
                fen={displayFen}
                orientation={orientation}
                selectedSquare={selectedSquare}
                legalUci={legalUci}
                lastMove={lastMove}
                lastMoveUci={lastMoveUci}
                bestMove={bestMoveHint}
                promotion={promotion}
                onPromotionPick={onPromotionPick}
                onPromotionCancel={() => { setPromotion(null); setSelectedSquare(null); }}
                onSquareSelect={onSquareSelect}
                onSquareDrop={onSquareDrop}
                interactionDisabled={interactionDisabled}
                settings={boardSettings}
              />

              {gameOver && !inReplay && (
                <div className="position-curtain">
                  <div className="result-card">
                    <strong>{resultHeadline(state)}</strong>
                    <span>{resultDetail(state)}</span>
                    <div className="button-row" style={{ marginTop: 12 }}>
                      <button type="button" className="gold-button" onClick={() => setNewGameOpen(true)}>New game</button>
                      <button type="button" className="soft-button" onClick={() => { setViewPly(0); setReplayLine(null); }}>Review</button>
                    </div>
                  </div>
                </div>
              )}

              {drawOffer && !gameOver && (
                <div className="position-curtain">
                  <div className="result-card">
                    <strong>Draw offered</strong>
                    <span>{drawOfferAnswerable ? "Accept or decline the draw offer." : "Waiting for your opponent…"}</span>
                    <div className="button-row" style={{ marginTop: 12 }}>
                      {drawOfferAnswerable && <button type="button" className="gold-button" onClick={onAcceptDraw}>Accept ½</button>}
                      <button type="button" className="soft-button" onClick={onDeclineDraw}>{drawOfferAnswerable ? "Decline" : "Withdraw"}</button>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <PlayerInfo
              side={bottomPlayer}
              player={playerInfo(bottomPlayer)}
              active={!inReplay && !isReviewing && state?.turn === bottomPlayer && !gameOver}
              check={!inReplay && !isReviewing && Boolean(state?.is_check) && state?.turn === bottomPlayer}
              captured={bottomPlayer === "white" ? captured.whiteCaptured : captured.blackCaptured}
              materialDiff={bottomPlayer === "white" ? whiteDiff : blackDiff}
              clock={clockFor(bottomPlayer)}
            />

            <div className="board-status">
              <span className={state?.is_check ? "status-accent" : ""}>{statusText}</span>
              <span>{state ? `Move ${state.fullmove_number} · ${moves.length} plies` : "Connecting…"}</span>
            </div>

            <div className="palette-row">
              <GameControls
                onNewGame={() => setNewGameOpen(true)}
                onResign={onResign}
                onOfferDraw={onOfferDraw}
                onAcceptDraw={onAcceptDraw}
                onDeclineDraw={onDeclineDraw}
                onUndo={onUndo}
                onRedo={onRedo}
                onFlipBoard={() => setOrientation((value) => (value === "white" ? "black" : "white"))}
                onSettings={() => setActiveTab((tab) => (tab === "settings" ? null : "settings"))}
                onFullscreen={() => {
                  if (!document.fullscreenElement) void document.documentElement.requestFullscreen?.().catch(() => {});
                  else void document.exitFullscreen?.().catch(() => {});
                }}
                onPauseClock={onPauseClock}
                onResumeClock={onResumeClock}
                canUndo={moves.length > 0}
                canRedo={Boolean(state?.can_redo)}
                gameOver={gameOver}
                drawOfferPending={Boolean(drawOffer)}
                drawOfferFromOpponent={Boolean(drawOffer && drawOfferAnswerable)}
                clockRunning={clockRunning}
                liveView={!inReplay && !isReviewing}
                onReturnLive={onReturnLive}
                activeTab={activeTab}
                onToggleTab={(tab) => setActiveTab((current) => (current === tab ? null : tab))}
              />
            </div>
          </div>
        </section>

        <WorkspaceDock tabs={dockTabs} activeTab={activeTab} onSelect={setActiveTab} />
      </div>

      <NewGameModal
        open={newGameOpen}
        defaultPlayAs={orientation}
        onClose={() => setNewGameOpen(false)}
        onStart={startNewGame}
      />
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AppInner />
    </ThemeProvider>
  );
}
