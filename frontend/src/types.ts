export interface EngineLine {
  multipv: number;
  depth: number;
  score_cp: number | null;
  mate: number | null;
  pv: string[];
  nodes: number;
  nps: number;
  time_ms: number;
  sel_depth: number;
  bestMove: string | null;
  scoreText: string;
}

export interface EvaluationBreakdown {
  white_cp: number;
  material: number;
  pawn_structure: number;
  king_safety: number;
  mobility: number;
  piece_activity: number;
  center_control: number;
  tactical: number;
  endgame: number;
  phase: string;
  explanations: string[];
  total: number;
}

export interface TacticalMotif {
  name: string;
  description: string;
  squares: string[];
  moves: string[];
  side: string;
  severity: number;
}

export interface ThreatReport {
  threats: string[];
  hanging_pieces: string[];
  weak_squares: string[];
  mating_attack: boolean;
  forced_sequence: string[];
  king_weakness: string;
}

export interface AnalysisResult {
  fen: string;
  side_to_move: string;
  lines: EngineLine[];
  evaluation: EvaluationBreakdown | null;
  motifs: TacticalMotif[];
  threats: ThreatReport | null;
  source: string;
  depth: number;
  nodes: number;
  nps: number;
  elapsed_ms: number;
  opening: Record<string, unknown> | null;
}

export interface MoveRecord {
  ply: number;
  uci: string;
  san: string;
  captured: string | null;
  fen: string;
}

export interface ClockDTO {
  white_ms: number;
  black_ms: number;
  increment_ms: number;
  delay_ms?: number;
  running: boolean;
  active_color: "white" | "black" | null;
  enabled?: boolean;
}

export interface GameStateDTO {
  fen: string;
  turn: string;
  fullmove_number: number;
  halfmove_clock: number;
  ply: number;
  is_check: boolean;
  is_checkmate: boolean;
  is_stalemate: boolean;
  is_game_over: boolean;
  result: string;
  legal_uci: string[];
  material_balance: number;
  piece_map: Record<string, string>;
  white?: string;
  black?: string;
  moves?: MoveRecord[];
  clock?: ClockDTO | null;
  draw_offer?: string | null;
  stopped_reason?: string;
  human_player?: string;
  engine_side?: "white" | "black" | null;
  can_redo?: boolean;
  engine_thinking?: boolean;
}

export interface AppSettings {
  moveHints: boolean;
  candidateMoves: boolean;
  engineSuggestions: boolean;
  coaching: boolean;
  evaluationBar: boolean;
  legalMoveIndicators: boolean;
  movementArrows: boolean;
  coordinates: boolean;
  animations: boolean;
  sounds: boolean;
  pieceSet: string;
  clockStyle: string;
  workspaceLayout: string;
  boardFinish: string;
  appTheme: string;
}

export interface ReviewMove {
  ply: number;
  move_uci: string;
  move_san: string;
  side: string;
  classification: string;
  cp_loss: number;
  eval_before_cp: number | null;
  eval_after_cp: number | null;
  best_move_uci: string;
  best_move_san: string;
  comment: string;
  motifs: string[];
  phase: string;
  accuracy: number;
}

export interface GameReviewDTO {
  accuracy_white: number;
  accuracy_black: number;
  avg_cp_loss_white: number;
  avg_cp_loss_black: number;
  eval_graph: (number | null)[];
  opening: Record<string, unknown> | null;
  critical_moments: number[];
  counts: Record<string, Record<string, number>>;
  summary: string;
  phase_accuracy: Record<string, Record<string, number>>;
  moves: ReviewMove[];
  timeline?: Record<string, unknown>[];
}

export interface OpeningSummary {
  eco: string;
  name: string;
  family?: string;
  variation?: string;
  moves?: string[];
  move_uci?: string[];
  plans?: string[];
  ideas?: string[];
  tactical_themes?: string[];
  common_mistakes?: string[];
  popular_continuations?: string[];
  stats?: { white_win?: number; draw?: number; black_win?: number; games?: number; elo_brackets?: Record<string, number> };
  example_games?: string[];
}

export type Theme = "classic" | "tournament" | "midnight" | "walnut";

export interface ChessColors {
  light: string;
  dark: string;
  lightSel: string;
  darkSel: string;
  lastMove: string;
  check: string;
  legal: string;
  capture: string;
  bestMove: string;
}

export interface AppTheme {
  name: Theme;
  bg: string;
  surface: string;
  card: string;
  hover: string;
  border: string;
  activeBorder: string;
  text: string;
  textSecondary: string;
  textMuted: string;
  primary: string;
  primaryHover: string;
  secondary: string;
  secondaryText: string;
  chess: ChessColors;
  grandmasterBg: string;
}

export interface MoveAnalysis {
  ply: number;
  move_uci: string;
  move_san: string;
  side: string;
  classification: string;
  cp_loss: number;
  eval_before_cp: number | null;
  eval_after_cp: number | null;
  best_move_uci: string;
  best_move_san: string;
  comment: string;
  motifs: string[];
  phase: string;
  accuracy: number;
  captured?: string | null;
  fen?: string;
}

export interface PlayerInfo {
  name: string;
  rating: number;
  side: "white" | "black";
  avatar?: string;
  status: "playing" | "thinking" | "idle";
}

export interface ClockTime {
  white: number;
  black: number;
  increment: number;
}
