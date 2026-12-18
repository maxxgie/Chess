"""Advanced training modes: evaluation guess, mistake correction, drills."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import chess

from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.openpiece import noop as _noop  # type: ignore  # placeholder removed below
from ..models import AnalysisResult


@dataclass
class EvalGuessResult:
    true_white_cp: int
    guess_white_cp: int
    error_cp: int
    score: float  # 0..100
    feedback: str
    engine_best_move: str = ""
    source: str = "engine"


class EvaluationTrainer:
    """Position evaluation training: estimate White's advantage in pawns."""

    def __init__(self, engine: EngineService | None = None) -> None:
        self.engine = engine or EngineService()

    def evaluate_task(
        self, state: GameState, depth: int = 10, time_ms: int = 800
    ) -> AnalysisResult:
        return self.engine.analyse(state, depth=depth, time_ms=time_ms, multipv=1)

    def score_guess(
        self, analysis: AnalysisResult, guess_white_cp: int
    ) -> EvalGuessResult:
        line = analysis.best_line
        true_cp = 0
        if line is not None:
            if line.mate is not None:
                true_cp = 1500 if line.mate > 0 else -1500
            else:
                true_cp = line.score_cp or 0
        error = abs(true_cp - guess_white_cp)
        if error <= 25:
            score = 100.0
        elif error <= 100:
            score = 100.0 - (error - 25) * 0.3
        elif error <= 200:
            score = 80.0 - (error - 100) * 0.25
        elif error <= 400:
            score = 55.0 - (error - 200) * 0.125
        else:
            score = max(0.0, 30.0 - (error - 400) * 0.04)
        if error <= 25:
            feedback = "Excellent — spot on evaluation!"
        elif error <= 100:
            feedback = "Good — close estimate. Look for the main positional factors."
        elif error <= 200:
            feedback = "Reasonable — keep improving by counting material and activity."
        else:
            feedback = (
                "Off target — re-evaluate material, king safety and piece activity."
            )
        return EvalGuessResult(
            true_white_cp=true_cp,
            guess_white_cp=guess_white_cp,
            error_cp=error,
            score=round(score, 1),
            feedback=feedback,
            engine_best_move=line.best_move if line else "",
        )


@dataclass
class MistakeCorrectionItem:
    id: str
    fen: str
    player_color: str
    played_move: str
    played_san: str
    best_move: str
    best_san: str
    cp_loss: int
    classification: str
    explanation: str
    game_id: int | None = None
    ply: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "fen": self.fen,
            "player_color": self.player_color,
            "played_move": self.played_move,
            "played_san": self.played_san,
            "best_move": self.best_move,
            "best_san": self.best_san,
            "cp_loss": self.cp_loss,
            "classification": self.classification,
            "explanation": self.explanation,
            "game_id": self.game_id,
            "ply": self.ply,
        }


class MistakeCorrectionTrainer:
    """Replays the player's own mistakes and asks for the better move."""

    def __init__(
        self, engine: EngineService | None = None, personal_coach=None
    ) -> None:
        self.engine = engine
        self.coach = personal_coach

    def build_items_from_reviews(
        self, reviews: list[dict[str, Any]], limit: int = 20
    ) -> list[MistakeCorrectionItem]:
        from ..models import MoveClassification

        items: list[MistakeCorrectionItem] = []
        for entry in reviews or []:
            game = entry.get("game")
            game_id = getattr(game, "id", None)
            for move_info in entry.get("moves", []):
                ma = move_info["analysis"]
                if ma.classification not in (
                    MoveClassification.BLUNDER,
                    MoveClassification.MISTAKE,
                    MoveClassification.INACCURACY,
                    MoveClassification.MISSED_WIN,
                    MoveClassification.MISSED_MATE,
                ):
                    continue
                state_before: GameState = move_info["state_before"]
                if not ma.best_move_uci:
                    continue
                items.append(
                    MistakeCorrectionItem(
                        id=f"mc-{game_id}-{ma.ply}",
                        fen=state_before.fen,
                        player_color=state_before.turn,
                        played_move=ma.move_uci,
                        played_san=ma.move_san,
                        best_move=ma.best_move_uci,
                        best_san=ma.best_move_san,
                        cp_loss=ma.cp_loss,
                        classification=ma.classification.value,
                        explanation=(
                            f"You played {ma.move_san} ({ma.classification.value}, -{ma.cp_loss} cp). "
                            f"Better was {ma.best_move_san}. {ma.comment}"
                        ),
                        game_id=game_id,
                        ply=ma.ply,
                    )
                )
                if len(items) >= limit:
                    return items
        return items

    def grade(
        self, item: MistakeCorrectionItem, move_uci: str, state: GameState | None = None
    ) -> dict[str, Any]:
        correct = move_uci == item.best_move
        return {
            "correct": correct,
            "played": move_uci,
            "best": item.best_move,
            "feedback": (
                "Correct! You found the improvement."
                if correct
                else f"Not quite — {item.best_san} was the best move."
            ),
        }


@dataclass
class DrillSession:
    """A single personalized drill exercise."""

    exercise_id: str
    fen: str
    solution: list[str]
    theme: str
    description: str
    rating: int = 1000
    index: int = 0
    mistakes: int = 0
    completed: bool = False
    correct: bool = False
    started_at: float = field(default_factory=time.time)
    source: str = "theme"
    game_id: int | None = None


class PersonalizedDrillTrainer:
    """Plays through exercises generated by ``PersonalCoach``."""

    def __init__(self, personal_coach=None) -> None:
        self.coach = personal_coach
        self.session: DrillSession | None = None
        self._board = chess.Board()

    def start(self, exercise) -> DrillSession:
        self.session = DrillSession(
            exercise_id=exercise.id,
            fen=exercise.fen,
            solution=list(exercise.solution_moves),
            theme=exercise.theme,
            description=exercise.description,
            rating=exercise.rating,
            source=getattr(exercise, "source", "theme"),
            game_id=getattr(exercise, "game_id", None),
        )
        self._board = chess.Board(exercise.fen)
        return self.session

    def expected(self) -> str | None:
        if self.session is None:
            return None
        if self.session.index >= len(self.session.solution):
            return None
        return self.session.solution[self.session.index]

    def play(self, move_uci: str) -> dict[str, Any]:
        session = self.session
        if session is None:
            return {"ok": False, "message": "No active drill."}
        try:
            parsed = self._board.parse_uci(move_uci)
        except ValueError:
            return {"ok": False, "message": "Illegal move."}
        if parsed not in self._board.legal_moves:
            return {"ok": False, "message": "Illegal move."}
        expected = self.expected()
        if expected and move_uci != expected:
            session.mistakes += 1
            return {"ok": False, "message": "Not the best move. Try again or reveal."}
        self._board.push(parsed)
        session.index += 1
        if session.index < len(session.solution) and session.index % 2 == 1:
            reply_uci = session.solution[session.index]
            try:
                reply = self._board.parse_uci(reply_uci)
                if reply in self._board.legal_moves:
                    self._board.push(reply)
                    session.index += 1
            except ValueError:
                pass
        if session.index >= len(session.solution):
            session.completed = True
            session.correct = session.mistakes == 0
            return {
                "ok": True,
                "completed": True,
                "correct": session.correct,
                "message": "Drill complete!"
                if session.correct
                else "Completed with mistakes — try again.",
            }
        return {"ok": True, "completed": False, "message": "Correct! Keep going."}

    def current_state(self) -> GameState:
        return GameState(board=self._board)

    def reveal(self) -> str:
        if self.session is None:
            return ""
        board = chess.Board(self.session.fen)
        sans = []
        for uci in self.session.solution:
            try:
                m = board.parse_uci(uci)
                sans.append(board.san(m))
                board.push(m)
            except ValueError:
                break
        return " ".join(sans)


class TrainingScheduler:
    """Tracks training sessions and surfaces recommended next actions."""

    def __init__(self, database=None) -> None:
        self.database = database
        self.current_mode: str = ""
        self.current_session: Any = None
        self.started_at: float = 0.0

    def start(self, mode: str, session: Any) -> None:
        self.current_mode = mode
        self.current_session = session
        self.started_at = time.time()

    def elapsed_s(self) -> float:
        return time.time() - self.started_at if self.started_at else 0.0

    def summary(self) -> dict[str, Any]:
        return {
            "mode": self.current_mode,
            "elapsed_s": self.elapsed_s(),
            "has_session": self.current_session is not None,
        }
