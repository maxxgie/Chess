"""Background Qt workers so engine analysis, game review and imports never block the UI."""

from __future__ import annotations

from typing import Any

from PySide6 import QtCore

from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.game_review import compute_game_review
from ..core.openings import OpeningBook
from ..core.replay import ReplayEngine
from ..data.database import GameDatabase
from ..models import AnalysisResult, GameReview


class AnalysisWorker(QtCore.QThread):
    """Runs MultiPV analysis on a worker thread and emits progressive results."""

    progress = QtCore.Signal(object)  # AnalysisResult (partial)
    finishedResult = QtCore.Signal(object)  # AnalysisResult
    failed = QtCore.Signal(str)

    def __init__(
        self,
        engine: EngineService,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int | None = None,
        opening_book: OpeningBook | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.state = state
        self.depth = depth
        self.time_ms = time_ms
        self.nodes = nodes
        self.multipv = multipv
        self.opening_book = opening_book

    def run(self) -> None:  # noqa: D401
        try:

            def on_progress(partial: AnalysisResult) -> None:
                self.progress.emit(partial)

            result = self.engine.analyse(
                self.state,
                depth=self.depth,
                time_ms=self.time_ms,
                nodes=self.nodes,
                multipv=self.multipv,
                on_progress=on_progress,
            )
            if self.opening_book is not None:
                opening = self.opening_book.info_for_state(self.state)
                if opening is not None:
                    result.opening = opening.to_dict()
            self.finishedResult.emit(result)
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc))


class MoveReplyWorker(QtCore.QThread):
    """Computes the engine's reply move for play mode in the background."""

    moveReady = QtCore.Signal(str)  # UCI
    failed = QtCore.Signal(str)

    def __init__(
        self,
        engine: EngineService,
        state: GameState,
        depth: int = 10,
        time_ms: int = 800,
        parent: QtCore.QObject | None = None,
        personality=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.state = state
        self.depth = depth
        self.time_ms = time_ms
        self.personality = personality

    def run(self) -> None:  # noqa: D401
        try:
            move = None
            if self.personality is not None:
                # Personality play: analyse MultiPV and choose a style-fitting move
                from ..core.personalities import (
                    PersonalityEngine,
                    PersonalityProfile,
                    get_personality,
                )

                profile = (
                    get_personality(self.personality)
                    if isinstance(self.personality, str)
                    else self.personality
                )
                if isinstance(profile, PersonalityProfile):
                    pe = PersonalityEngine(self.engine, profile)
                    move = pe.choose_move(
                        self.state,
                        depth=self.depth,
                        time_ms=pe.think_time_ms(self.time_ms),
                        multipv=5,
                    )
            if not move:
                move = self.engine.best_move(
                    self.state, time_ms=self.time_ms, depth=self.depth
                )
            if move:
                self.moveReady.emit(move)
            else:
                self.failed.emit("No legal move found")
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc))


class ReviewWorker(QtCore.QThread):
    """Computes a complete game review in the background."""

    progress = QtCore.Signal(int, int)
    finishedReview = QtCore.Signal(object)  # GameReview
    failed = QtCore.Signal(str)

    def __init__(
        self,
        engine: EngineService,
        start_fen: str,
        moves: list[str],
        opening_book: OpeningBook | None = None,
        depth: int = 8,
        per_move_time_ms: int = 220,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.start_fen = start_fen
        self.moves = moves
        self.opening_book = opening_book
        self.depth = depth
        self.per_move_time_ms = per_move_time_ms

    def run(self) -> None:  # noqa: D401
        try:

            def cb(done: int, total: int) -> None:
                self.progress.emit(done, total)

            review = compute_game_review(
                GameState(fen=self.start_fen),
                self.moves,
                self.engine,
                self.opening_book,
                depth=self.depth,
                per_move_time_ms=self.per_move_time_ms,
                progress=cb,
            )
            self.finishedReview.emit(review)
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc))


class ImportWorker(QtCore.QThread):
    """Imports a multi-game PGN file into the database without freezing the UI."""

    progress = QtCore.Signal(int)
    finishedImport = QtCore.Signal(int)  # count
    failed = QtCore.Signal(str)

    def __init__(
        self,
        database: GameDatabase,
        path: str,
        source: str = "import",
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.path = path
        self.source = source

    def run(self) -> None:  # noqa: D401
        try:
            text = open(self.path, "r", encoding="utf-8", errors="replace").read()
            count = self.database.save_pgn_text(text, source=self.source)
            self.finishedImport.emit(count)
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc))
