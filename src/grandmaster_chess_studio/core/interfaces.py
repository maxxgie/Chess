"""Protocol interfaces decoupling domain subsystems.

UI code depends on these contracts rather than concrete implementations,
allowing engines, databases, and coaches to evolve or be replaced (plugins).
"""
from __future__ import annotations

from typing import Any, Protocol, Sequence

from .board_state import GameState
from ..models import AnalysisResult, EvaluationBreakdown, EngineLine, GameReview


class IEngine(Protocol):
    """Chess engine capable of returning MultiPV analysis synchronously."""

    name: str

    def analyse(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int = 3,
    ) -> AnalysisResult: ...

    def best_move(self, state: GameState, time_ms: int = 1000, depth: int = 12) -> str | None: ...

    def close(self) -> None: ...


class IEvaluator(Protocol):
    def evaluate(self, state: GameState) -> EvaluationBreakdown: ...


class IOpeningBook(Protocol):
    def lookup(self, moves: Sequence[Any]) -> dict[str, Any] | None: ...
    def suggest(self, moves: Sequence[Any], top: int = 5) -> list[dict[str, Any]]: ...


class ICoach(Protocol):
    def explain_move(self, before: GameState, san: str, analysis_before: AnalysisResult,
                     analysis_after: AnalysisResult | None) -> str: ...
    def hint(self, state: GameState, level: int, line: EngineLine) -> str: ...


class IGameDatabase(Protocol):
    def save_game(self, pgn: str, **meta: Any) -> int: ...
    def search_games(self, query: str = "", limit: int = 100, offset: int = 0) -> list[Any]: ...
    def get_game(self, game_id: int) -> Any | None: ...


class IReplayEngine(Protocol):
    def step_forward(self) -> bool: ...
    def step_backward(self) -> bool: ...
    def jump_to(self, ply: int) -> None: ...
    def current_state(self) -> GameState: ...
    def review(self) -> GameReview: ...


class IAnimationOrAudio(Protocol):
    def play(self, event: str) -> None: ...
