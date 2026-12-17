"""Shared domain models and value objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class GamePhase(str, Enum):
    OPENING = "Opening"
    MIDDLEGAME = "Middlegame"
    ENDGAME = "Endgame"


class MoveClassification(str, Enum):
    BRILLIANT = "Brilliant"
    GREAT = "Great"
    BEST = "Best"
    EXCELLENT = "Excellent"
    GOOD = "Good"
    BOOK = "Book"
    INTERESTING = "Interesting"
    INACCURACY = "Inaccuracy"
    MISTAKE = "Mistake"
    BLUNDER = "Blunder"
    MISSED_WIN = "Missed Win"
    MISSED_MATE = "Missed Mate"
    FORCED = "Forced"
    ONLY_MOVE = "Only Move"


class GameResult(str, Enum):
    WHITE_WIN = "1-0"
    BLACK_WIN = "0-1"
    DRAW = "1/2-1/2"
    ONGOING = "*"


@dataclass(slots=True)
class EngineLine:
    """One principal variation returned by an engine."""

    multipv: int
    depth: int
    score_cp: int | None  # white-relative centipawns
    mate: int | None  # white-relative mate distance (positive = white mates)
    pv: list[str] = field(default_factory=list)
    nodes: int = 0
    nps: int = 0
    time_ms: int = 0
    sel_depth: int = 0

    @property
    def best_move(self) -> str | None:
        return self.pv[0] if self.pv else None

    def white_score_text(self) -> str:
        return format_score(self.score_cp, self.mate)

    def to_dict(self) -> dict[str, Any]:
        return {
            "multipv": self.multipv,
            "depth": self.depth,
            "score_cp": self.score_cp,
            "mate": self.mate,
            "pv": list(self.pv),
            "nodes": self.nodes,
            "nps": self.nps,
            "time_ms": self.time_ms,
            "sel_depth": self.sel_depth,
        }


def format_score(score_cp: int | None, mate: int | None) -> str:
    if mate is not None:
        return f"#{mate}" if mate > 0 else f"#-{abs(mate)}"
    if score_cp is None:
        return "0.00"
    return f"{score_cp / 100:+.2f}"


@dataclass(slots=True)
class EvaluationBreakdown:
    """Human-readable position evaluation."""

    white_cp: int = 0
    material: int = 0
    pawn_structure: int = 0
    king_safety: int = 0
    mobility: int = 0
    piece_activity: int = 0
    center_control: int = 0
    tactical: int = 0
    endgame: int = 0
    phase: str = GamePhase.OPENING.value
    explanations: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return (
            self.material
            + self.pawn_structure
            + self.king_safety
            + self.mobility
            + self.piece_activity
            + self.center_control
            + self.tactical
            + self.endgame
        )


@dataclass(slots=True)
class TacticalMotif:
    name: str
    description: str
    squares: list[str] = field(default_factory=list)
    moves: list[str] = field(default_factory=list)
    side: str = ""  # "white" | "black"
    severity: int = 1  # 1..3


@dataclass(slots=True)
class ThreatReport:
    threats: list[str] = field(default_factory=list)
    hanging_pieces: list[str] = field(default_factory=list)
    weak_squares: list[str] = field(default_factory=list)
    mating_attack: bool = False
    forced_sequence: list[str] = field(default_factory=list)
    king_weakness: str = ""


@dataclass(slots=True)
class AnalysisResult:
    fen: str
    side_to_move: str
    lines: list[EngineLine] = field(default_factory=list)
    evaluation: EvaluationBreakdown | None = None
    motifs: list[TacticalMotif] = field(default_factory=list)
    threats: ThreatReport | None = None
    source: str = "internal"
    depth: int = 0
    nodes: int = 0
    nps: int = 0
    elapsed_ms: int = 0
    opening: dict[str, Any] | None = None

    @property
    def best_line(self) -> EngineLine | None:
        return self.lines[0] if self.lines else None

    def score_for_side_to_move_cp(self) -> int | None:
        line = self.best_line
        if line is None or line.mate is not None:
            return None
        cp = line.score_cp or 0
        return cp if self.side_to_move == "white" else -cp


@dataclass(slots=True)
class MoveAnalysis:
    ply: int
    move_uci: str
    move_san: str
    side: str
    classification: MoveClassification
    cp_loss: int = 0
    eval_before_cp: int | None = None
    eval_after_cp: int | None = None
    best_move_uci: str = ""
    best_move_san: str = ""
    comment: str = ""
    motifs: list[str] = field(default_factory=list)
    phase: str = GamePhase.OPENING.value
    accuracy: float = 100.0


@dataclass(slots=True)
class GameReview:
    accuracy_white: float = 0.0
    accuracy_black: float = 0.0
    avg_cp_loss_white: float = 0.0
    avg_cp_loss_black: float = 0.0
    moves: list[MoveAnalysis] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    eval_graph: list[int | None] = field(default_factory=list)
    opening: dict[str, Any] | None = None
    critical_moments: list[int] = field(default_factory=list)
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    summary: str = ""
    phase_accuracy: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "accuracy_white": self.accuracy_white,
            "accuracy_black": self.accuracy_black,
            "avg_cp_loss_white": self.avg_cp_loss_white,
            "avg_cp_loss_black": self.avg_cp_loss_black,
            "eval_graph": self.eval_graph,
            "opening": self.opening,
            "critical_moments": self.critical_moments,
            "counts": self.counts,
            "summary": self.summary,
            "phase_accuracy": self.phase_accuracy,
        }


@dataclass(slots=True)
class OpeningInfo:
    eco: str
    name: str
    family: str = ""
    variation: str = ""
    plans: list[str] = field(default_factory=list)
    ideas: list[str] = field(default_factory=list)
    tactical_themes: list[str] = field(default_factory=list)
    common_mistakes: list[str] = field(default_factory=list)
    popular_continuations: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    example_games: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "eco": self.eco,
            "name": self.name,
            "family": self.family,
            "variation": self.variation,
            "plans": list(self.plans),
            "ideas": list(self.ideas),
            "tactical_themes": list(self.tactical_themes),
            "common_mistakes": list(self.common_mistakes),
            "popular_continuations": list(self.popular_continuations),
            "stats": dict(self.stats),
            "example_games": list(self.example_games),
        }


@dataclass(slots=True)
class PositionRecord:
    id: int
    fen: str
    epd: str
    piece_count: int
    material: int
    opening: str = ""
    source_game: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GameRecord:
    id: int
    white: str
    black: str
    result: str
    date: str = ""
    event: str = ""
    site: str = ""
    round: str = ""
    eco: str = ""
    opening: str = ""
    moves: str = ""
    pgn: str = ""
    source: str = "user"
    accuracy_white: float | None = None
    accuracy_black: float | None = None
    time_control: str = ""
    annotated: bool = False
    tags: dict[str, str] = field(default_factory=dict)
