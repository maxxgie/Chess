"""Game manager: play-mode rules, clocks, draw offers, movetime tracking, live analysis."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

import chess

from ..core.board_state import GameState
from ..core.board_state import perft  # noqa: F401  (re-export convenience)
from ..core import rules
from ..models import AnalysisResult, GameResult, MoveAnalysis
from ..core.move_classifier import classify_move


@dataclass
class ClockState:
    white_ms: int
    black_ms: int
    increment_ms: int = 0
    delay_ms: int = 0
    running: bool = False
    last_tick: float = 0.0
    active_color: bool | None = None
    move_elapsed_ms: int = 0

    def start(self, color: bool, now: float | None = None) -> None:
        self.running = True
        self.active_color = color
        self.move_elapsed_ms = 0
        self.last_tick = now if now is not None else time.monotonic()

    def stop(self) -> None:
        self.running = False
        self.active_color = None

    def tick(self, now: float | None = None) -> bool:
        """Accumulate elapsed time for the active side; returns False on flag."""
        if not self.running or self.active_color is None:
            return True
        now = now if now is not None else time.monotonic()
        elapsed_ms = max(0, int((now - self.last_tick) * 1000))
        self.last_tick = now
        before = self.move_elapsed_ms
        self.move_elapsed_ms += elapsed_ms
        charged = elapsed_ms if not self.delay_ms else max(0, self.move_elapsed_ms - self.delay_ms) - max(0, before - self.delay_ms)
        if self.active_color == chess.WHITE:
            self.white_ms = max(0, self.white_ms - charged)
            return self.white_ms > 0
        self.black_ms = max(0, self.black_ms - charged)
        return self.black_ms > 0

    def remaining(self, color: bool) -> int:
        return self.white_ms if color == chess.WHITE else self.black_ms

    def switch(self, color: bool, now: float | None = None) -> None:
        now = now if now is not None else time.monotonic()
        if self.increment_ms:
            if color == chess.WHITE:
                self.white_ms += self.increment_ms
            else:
                self.black_ms += self.increment_ms
        self.active_color = color
        self.move_elapsed_ms = 0
        self.last_tick = now


@dataclass
class GameSession:
    """A single human/engine or human/human game."""

    white: str = "Player"
    black: str = "Grandmaster Engine"
    state: GameState = field(default_factory=GameState)
    result: GameResult = GameResult.ONGOING
    pgn_moves: list[str] = field(default_factory=list)  # UCI
    san_moves: list[str] = field(default_factory=list)
    move_times_ms: list[int] = field(default_factory=list)
    redo_stack: list[tuple[str, str, int]] = field(default_factory=list)
    clock: ClockState | None = None
    draw_offer: str | None = None
    resigned: bool | None = None
    start_time: float = field(default_factory=time.time)
    end_time: float | None = None
    last_move_time: float = field(default_factory=time.time)
    stopped_reason: str = ""
    engine_side: str | None = None
    engine_elo: int = 0
    engine_depth: int = 8
    engine_time_ms: int = 800
    human_player: str = "Player"
    game_saved: bool = False

    def is_over(self) -> bool:
        return self.result != GameResult.ONGOING or self.state.is_game_over


class GameManager:
    """Owns the active game session, move legality, clocks and termination."""

    def __init__(self) -> None:
        self.session = GameSession()
        self.listeners: list[Callable[[str, Any], None]] = []

    def add_listener(self, callback: Callable[[str, Any], None]) -> None:
        self.listeners.append(callback)

    def _emit(self, event: str, payload: Any = None) -> None:
        for cb in list(self.listeners):
            try:
                cb(event, payload)
            except Exception:
                import logging

                logging.getLogger(__name__).exception("GameManager listener failed")

    # ------------------------------------------------------------- lifecycle
    def new_game(
        self,
        white: str = "Player",
        black: str = "Grandmaster Engine",
        clock_minutes: float = 10,
        increment_seconds: float = 0,
        delay_seconds: float = 0,
        start_fen: str | None = None,
        enable_clock: bool = True,
        engine_side: str | None = None,
        engine_elo: int = 0,
        engine_depth: int = 8,
        engine_time_ms: int = 800,
        human_player: str = "Player",
    ) -> GameSession:
        state = GameState(fen=start_fen) if start_fen else GameState()
        clock = None
        if enable_clock and clock_minutes > 0:
            ms = int(clock_minutes * 60 * 1000)
            clock = ClockState(
                ms,
                ms,
                int(increment_seconds * 1000),
                int(delay_seconds * 1000),
            )
            # The first move is not charged against the clock; after that the
            # active side starts immediately so clocks and moves stay in sync.
            clock.start(state.turn_color)
        session = GameSession(
            white=white,
            black=black,
            state=state,
            clock=clock,
            last_move_time=time.monotonic(),
            engine_side=engine_side if engine_side in ("white", "black") else None,
            engine_elo=int(engine_elo),
            engine_depth=max(1, int(engine_depth)),
            engine_time_ms=max(50, int(engine_time_ms)),
            human_player=human_player,
        )
        self.session = session
        self._emit("game_started", session)
        return session

    def make_move(self, move: str | chess.Move, source: str = "human") -> GameState:
        session = self.session
        if session.is_over():
            raise RuntimeError("Game is already over")
        # Tick clock before recording time.
        if session.clock is not None:
            ok = session.clock.tick()
            if not ok:
                self._finish_by_flag()
                raise RuntimeError("Time forfeit")
        now = time.monotonic()
        elapsed_ms = int((now - session.last_move_time) * 1000)
        before = session.state
        try:
            parsed = before.parse_move(move)
        except ValueError:
            raise
        san = before.board.san(parsed)
        uci = parsed.uci()
        after = before.make_move(parsed)
        session.state = after
        session.pgn_moves.append(uci)
        session.san_moves.append(san)
        session.move_times_ms.append(max(0, elapsed_ms))
        session.redo_stack.clear()
        session.last_move_time = now
        session.draw_offer = None
        if session.clock is not None:
            session.clock.switch(after.turn_color)
            session.clock.start(after.turn_color)

        status_code, status_text = after.status()
        result = after.result()
        if result != GameResult.ONGOING:
            session.result = result
            session.end_time = time.time()
            session.stopped_reason = status_text
            if session.clock is not None:
                session.clock.stop()
            self._emit("game_over", session)
        self._emit("move", {"move": uci, "san": san, "source": source, "state": after})
        return after

    def engine_move(self, move: str | chess.Move, source: str = "engine") -> GameState:
        """Apply an engine move through the same legality/clock pipeline as a human move."""
        return self.make_move(move, source=source)

    def engine_turn(self) -> bool:
        session = self.session
        return bool(
            not session.is_over()
            and session.engine_side is not None
            and session.state.turn == session.engine_side
        )

    def clear_draw_offer(self) -> None:
        self.session.draw_offer = None

    def pause_clock(self) -> None:
        if self.session.clock is not None and self.session.clock.running:
            self.session.clock.tick()
            self.session.clock.running = False

    def resume_clock(self) -> None:
        if self.session.clock is not None and not self.session.is_over():
            self.session.clock.start(self.session.state.turn_color)

    def check_time(self) -> bool:
        """Tick the active clock and finish the game on flag; returns True if still alive."""
        if self.session.clock is None or not self.session.clock.running:
            return True
        if not self.session.clock.tick():
            self._finish_by_flag()
            return False
        return True

    def _finish_by_flag(self) -> None:
        session = self.session
        if session.state.turn_color == chess.WHITE:
            session.result = GameResult.BLACK_WIN
        else:
            session.result = GameResult.WHITE_WIN
        session.stopped_reason = "Time forfeit"
        session.end_time = time.time()
        if session.clock:
            session.clock.stop()
        self._emit("game_over", session)

    def resign(self, color: bool) -> None:
        session = self.session
        if session.is_over():
            return
        session.resigned = color
        session.result = (
            GameResult.BLACK_WIN if color == chess.WHITE else GameResult.WHITE_WIN
        )
        session.stopped_reason = "Resignation"
        session.end_time = time.time()
        if session.clock:
            session.clock.stop()
        self._emit("game_over", session)

    def offer_draw(self, by_color: bool) -> None:
        session = self.session
        session.draw_offer = "white" if by_color == chess.WHITE else "black"
        self._emit("draw_offer", session.draw_offer)

    def accept_draw(self) -> None:
        session = self.session
        if session.is_over():
            return
        session.result = GameResult.DRAW
        session.stopped_reason = "Draw agreed"
        session.end_time = time.time()
        if session.clock:
            session.clock.stop()
        self._emit("game_over", session)

    def decline_draw(self) -> None:
        self.session.draw_offer = None
        self._emit("draw_declined", None)

    def claim_draw(self) -> bool:
        board = self.session.state.board
        if board.can_claim_draw():
            self.session.result = GameResult.DRAW
            self.session.stopped_reason = "Draw claimed"
            self.session.end_time = time.time()
            if self.session.clock:
                self.session.clock.stop()
            self._emit("game_over", self.session)
            return True
        return False

    def undo(self, plies: int = 1) -> GameState:
        session = self.session
        for _ in range(plies):
            if session.state.ply == 0:
                break
            uci = session.pgn_moves[-1] if session.pgn_moves else ""
            san = session.san_moves[-1] if session.san_moves else ""
            elapsed = session.move_times_ms[-1] if session.move_times_ms else 0
            session.state = GameState(board=session.state.board)
            session.state.pop()
            if session.pgn_moves:
                session.pgn_moves.pop()
            if session.san_moves:
                session.san_moves.pop()
            if session.move_times_ms:
                session.move_times_ms.pop()
            session.redo_stack.append((uci, san, elapsed))
        if session.result != GameResult.ONGOING:
            session.result = GameResult.ONGOING
            session.stopped_reason = ""
            session.end_time = None
        if session.clock is not None:
            session.clock.start(session.state.turn_color)
        session.last_move_time = time.monotonic()
        self._emit("undo", session.state)
        return session.state

    def redo(self, plies: int = 1) -> GameState:
        """Re-apply moves previously removed by :meth:`undo`."""
        session = self.session
        for _ in range(plies):
            if not session.redo_stack:
                break
            if session.is_over():
                session.result = GameResult.ONGOING
                session.stopped_reason = ""
                session.end_time = None
            uci, san, elapsed = session.redo_stack.pop()
            before = session.state
            try:
                parsed = before.parse_move(uci)
            except ValueError:
                break
            after = before.make_move(parsed)
            session.state = after
            session.pgn_moves.append(parsed.uci())
            session.san_moves.append(san or before.board.san(parsed))
            session.move_times_ms.append(elapsed)
            status_code, status_text = after.status()
            result = after.result()
            if result != GameResult.ONGOING:
                session.result = result
                session.end_time = time.time()
                session.stopped_reason = status_text
        if session.clock is not None and not session.is_over():
            session.clock.start(session.state.turn_color)
        session.last_move_time = time.monotonic()
        self._emit("redo", session.state)
        return session.state

    # --------------------------------------------------------------- queries
    def legal_moves(self) -> list[chess.Move]:
        return self.session.state.legal_moves()

    def is_over(self) -> bool:
        return self.session.is_over()

    def result(self) -> GameResult:
        return self.session.result

    def tick_clock(self) -> int:
        """Call from UI timer; returns remaining ms for active side or -1."""
        session = self.session
        if session.clock is None or not session.clock.running:
            return -1
        ok = session.clock.tick()
        if not ok:
            self._finish_by_flag()
        if session.clock.active_color is None:
            return 0
        return session.clock.remaining(session.clock.active_color)

    def classify_played_move(
        self,
        before: GameState,
        move_uci: str,
        before_analysis: AnalysisResult,
        after_analysis: AnalysisResult | None,
    ) -> MoveAnalysis:
        return classify_move(
            before,
            before.make_move(move_uci),
            move_uci,
            before.board.san(before.board.parse_uci(move_uci)),
            before_analysis,
            after_analysis,
        )

    def summary(self) -> dict[str, Any]:
        return {
            "white": self.session.white,
            "black": self.session.black,
            "result": self.session.result.value,
            "moves": list(self.session.pgn_moves),
            "reason": self.session.stopped_reason,
        }
