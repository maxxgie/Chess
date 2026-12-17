"""Training modes: puzzles, opening trainer, endgame trainer, guess-move, tactics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import chess

from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.openings import OpeningBook
from ..data.puzzles import Puzzle, PuzzleRepository


@dataclass
class TrainingSession:
    mode: str
    puzzle_id: str = ""
    start_fen: str = chess.STARTING_FEN
    solution: list[str] = field(
        default_factory=list
    )  # expected UCI line (player + opponent replies)
    index: int = 0
    mistakes: int = 0
    hints_used: int = 0
    completed: bool = False
    correct: bool = False
    started_at: float = 0.0
    elapsed_ms: int = 0
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def expected_move(self) -> str | None:
        if self.index < len(self.solution):
            return self.solution[self.index]
        return None

    def is_player_turn(self) -> bool:
        return self.index % 2 == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "puzzle_id": self.puzzle_id,
            "fen": self.start_fen,
            "solution": self.solution,
            "index": self.index,
            "mistakes": self.mistakes,
            "hints_used": self.hints_used,
            "completed": self.completed,
            "correct": self.correct,
            "elapsed_ms": self.elapsed_ms,
            "message": self.message,
        }


class TrainingManager:
    """Drives puzzle/tactic/endgame/opening/guess-move training sessions."""

    def __init__(
        self,
        engine: EngineService | None = None,
        puzzle_repo: PuzzleRepository | None = None,
        opening_book: OpeningBook | None = None,
        database=None,
    ) -> None:
        self.engine = engine or EngineService()
        self.puzzles = puzzle_repo or PuzzleRepository()
        self.opening_book = opening_book or OpeningBook()
        self.database = database
        self.session: TrainingSession | None = None
        self._board = chess.Board()
        self._opening_target: list[str] = []

    # --------------------------------------------------------------- session API
    def start_puzzle(self, puzzle: Puzzle, mode: str = "puzzle") -> TrainingSession:
        import time

        self.session = TrainingSession(
            mode=mode,
            puzzle_id=puzzle.id,
            start_fen=puzzle.fen,
            solution=list(puzzle.solution),
            started_at=time.monotonic(),
            data={
                "theme": puzzle.theme,
                "rating": puzzle.rating,
                "description": puzzle.description,
            },
        )
        self._board = chess.Board(puzzle.fen)
        return self.session

    def start_opening_trainer(
        self, opening_name: str, line: list[str] | None = None
    ) -> TrainingSession:
        """Train a chosen opening line; the user replays the moves from move 1."""
        import time

        if line is None:
            opening = None
            for info in self.opening_book.all_openings():
                if opening_name.lower() in info.name.lower():
                    opening = info
                    break
            # Find builtin line moves
            from ..core.openings_data import BUILTIN_OPENINGS

            line = []
            for raw in BUILTIN_OPENINGS:
                if opening_name.lower() in raw["name"].lower():
                    line = list(raw["moves"])
                    break
        self.session = TrainingSession(
            mode="opening",
            puzzle_id=opening_name,
            start_fen=chess.STARTING_FEN,
            solution=self._san_to_uci(line),
            started_at=time.monotonic(),
            data={"opening": opening_name},
        )
        self._board = chess.Board()
        return self.session

    def _san_to_uci(self, moves_san: list[str]) -> list[str]:
        board = chess.Board()
        out: list[str] = []
        for san in moves_san:
            try:
                m = board.parse_san(san)
            except ValueError:
                break
            out.append(m.uci())
            board.push(m)
        return out

    def start_endgame_trainer(
        self, fen: str, solution: list[str] | None = None, theme: str = "Endgame"
    ) -> TrainingSession:
        import time

        self.session = TrainingSession(
            mode="endgame",
            puzzle_id=theme,
            start_fen=fen,
            solution=list(solution or []),
            started_at=time.monotonic(),
            data={"theme": theme},
        )
        self._board = chess.Board(fen)
        return self.session

    def start_guess_best_move(
        self, fen: str, best_moves: list[str] | None = None
    ) -> TrainingSession:
        """User must guess the engine's top move; '' best_moves triggers on-demand engine analysis."""
        import time

        self.session = TrainingSession(
            mode="guess",
            puzzle_id="guess-best",
            start_fen=fen,
            solution=list(best_moves or []),
            started_at=time.monotonic(),
        )
        self._board = chess.Board(fen)
        return self.session

    def start_tactic_challenge(self, puzzle: Puzzle | None = None) -> TrainingSession:
        p = puzzle or self.puzzles.all()[0]
        return self.start_puzzle(p, mode="tactic")

    def start_time_challenge(self, puzzle: Puzzle | None = None) -> TrainingSession:
        session = self.start_puzzle(puzzle or self.puzzles.all()[0], mode="time")
        session.data["limit_ms"] = 30000
        return session

    # ------------------------------------------------------------- move handling
    def player_move(self, move_uci: str) -> TrainingSession:
        import time

        session = self.session
        if session is None:
            raise RuntimeError("No active training session")
        if session.completed:
            return session
        try:
            parsed = self._board.parse_uci(move_uci)
        except ValueError:
            session.message = "Illegal move — try again."
            return session
        if parsed not in self._board.legal_moves:
            session.message = "Illegal move — try again."
            return session

        expected = session.expected_move()
        if session.mode == "guess" and not expected and self.engine is not None:
            state = GameState(board=self._board)
            analysis = self.engine.analyse(state, depth=10, time_ms=600, multipv=3)
            session.solution = [
                line.best_move for line in analysis.lines if line.best_move
            ]
            expected = session.solution[0] if session.solution else None

        session.elapsed_ms = int((time.monotonic() - session.started_at) * 1000)

        if expected is None:
            # Endgame / free play mode: any legal move continues.
            self._board.push(parsed)
            session.index += 1
            session.message = "Move accepted."
            return session

        if move_uci != expected:
            if session.mode in ("puzzle", "tactic", "time"):
                session.mistakes += 1
                session.message = (
                    f"Not the best move ({move_uci}). Try again or take a hint."
                )
                if session.mistakes >= 3:
                    session.message = (
                        "Three mistakes — take a hint or reveal the solution."
                    )
                return session
            # Opening trainer, guess-the-move and endgame modes accept deviations
            # and give immediate feedback instead of blocking progress.
            self._board.push(parsed)
            session.index += 1
            session.mistakes += 1
            session.message = (
                f"Played {move_uci}, but the recommended line was {expected}."
            )
            if session.index >= len(session.solution):
                session.completed = True
                session.correct = False
            return session

        # Correct move: apply, then auto-play opponent reply from solution.
        self._board.push(parsed)
        session.index += 1
        if session.index >= len(session.solution):
            session.completed = True
            session.correct = session.mistakes == 0
            session.message = (
                "Solved! Well done."
                if session.correct
                else "Solved, with some help. Review the line."
            )
            if session.mode == "time" and session.elapsed_ms > session.data.get(
                "limit_ms", 99999
            ):
                session.message = "Solved, but over the time limit."
            self._record()
            return session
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
            session.message = (
                "Solved! Well done."
                if session.correct
                else "Line complete — review and try again for accuracy."
            )
            self._record()
        else:
            session.message = "Correct! Find the next move."
        return session

    def hint(self) -> str:
        session = self.session
        if session is None:
            return "Start a training session first."
        session.hints_used += 1
        if session.mode == "puzzle" or session.mode == "tactic":
            if session.hints_used == 1:
                return f"Theme: {session.data.get('theme', 'tactics')}. Look for a forcing move."
            if session.hints_used == 2:
                expected = session.expected_move()
                if expected:
                    return f"Piece to move: from {expected[:2]}."
            if session.hints_used >= 3:
                expected = session.expected_move()
                return f"Best move: {expected}" if expected else "No move available."
        if session.mode == "opening":
            expected = session.expected_move()
            if expected:
                try:
                    san = self._board.san(self._board.parse_uci(expected))
                except ValueError:
                    san = expected
                return f"Opening line move: {san}"
        if session.mode == "guess":
            return "Consider the move that most improves your worst-placed piece."
        return "Look for the most forcing continuation."

    def reveal_solution(self) -> str:
        session = self.session
        if session is None:
            return ""
        try:
            san_moves = []
            b = chess.Board(session.start_fen)
            for uci in session.solution:
                m = b.parse_uci(uci)
                san_moves.append(b.san(m))
                b.push(m)
            return " ".join(san_moves)
        except ValueError:
            return " ".join(session.solution)

    def current_state(self) -> GameState:
        return GameState(board=self._board)

    def current_fen(self) -> str:
        return self._board.fen()

    def _record(self) -> None:
        if self.database is None or self.session is None:
            return
        s = self.session
        try:
            self.database.record_training(
                s.mode,
                s.puzzle_id,
                s.correct and s.mistakes == 0,
                s.elapsed_ms,
                rating=s.data.get("rating", 0),
                details={"mistakes": s.mistakes, "hints": s.hints_used},
            )
        except Exception:
            pass
