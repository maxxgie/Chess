"""Thin adapter functions so concrete services satisfy typed protocols.

The interfaces in ``interfaces.py`` are structural protocols; these helpers
provide explicit conformance checks and uniform call signatures for plugin
authors.
"""

from __future__ import annotations

from typing import Sequence

from ..models import AnalysisResult, EngineLine
from .board_state import GameState
from .engine_service import EngineService
from .openings import OpeningBook


def engine_analyse(
    engine: EngineService,
    state: GameState,
    depth: int | None = None,
    time_ms: int | None = None,
    nodes: int | None = None,
    multipv: int = 3,
) -> AnalysisResult:
    """Signature-compatible with ``IEngine.analyse``."""
    return engine.analyse(
        state, depth=depth, time_ms=time_ms, nodes=nodes, multipv=multipv
    )


def engine_best_move(
    engine: EngineService, state: GameState, time_ms: int = 1000, depth: int = 12
) -> str | None:
    return engine.best_move(state, time_ms=time_ms, depth=depth)


def engine_close(engine: EngineService) -> None:
    engine.close()


def book_lookup(book: OpeningBook, moves: Sequence) -> dict | None:
    return book.lookup(moves)


def book_suggest(book: OpeningBook, moves: Sequence, top: int = 5) -> list[dict]:
    return book.suggest(moves, top=top)
