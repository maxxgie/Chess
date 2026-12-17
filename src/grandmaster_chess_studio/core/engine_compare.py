"""Multi-engine comparison and mini engine tournaments.

Supports comparing 2+ engine providers (Stockfish UCI, built-in PVS, or any
callable returning a best move) on the same position, and running round-robin
tournaments where engines play each other to produce a standings table.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

import chess

from ..models import EngineLine
from .board_state import GameState
from .engine_service import EngineService
from .uci import UCIEngine, locate_stockfish

log = logging.getLogger(__name__)


class EngineProvider(Protocol):
    name: str

    def best_move(
        self, state: GameState, time_ms: int = 500, depth: int = 8
    ) -> str | None: ...


class InternalEngineProvider:
    """Adapter exposing the built-in engine in the provider interface."""

    def __init__(self, depth: int = 6, time_ms: int = 300) -> None:
        from ..config import EngineConfig

        self.engine = EngineService(EngineConfig(use_stockfish=False))
        self.name = "Grandmaster Internal"
        self.depth = depth
        self.time_ms = time_ms

    def best_move(
        self, state: GameState, time_ms: int | None = None, depth: int | None = None
    ) -> str | None:
        return self.engine.best_move(
            state, time_ms=time_ms or self.time_ms, depth=depth or self.depth
        )

    def close(self) -> None:
        self.engine.close()


class StockfishProvider:
    """Adapter exposing a Stockfish UCI engine (with Elo limit) as a provider."""

    def __init__(
        self,
        path: str | None = None,
        elo: int = 0,
        depth: int = 10,
        time_ms: int = 500,
        name: str | None = None,
    ) -> None:
        self.path = path or locate_stockfish()
        self.elo = elo
        self.depth = depth
        self.time_ms = time_ms
        self.name = name or f"Stockfish{(' ' + str(elo)) if elo else ''}"
        self._engine: UCIEngine | None = None

    def _ensure(self) -> UCIEngine | None:
        if self._engine is None and self.path:
            engine = UCIEngine(self.path)
            if engine.start():
                engine.configure(
                    depth=self.depth,
                    time_ms=self.time_ms,
                    elo=self.elo if self.elo else None,
                    limit_strength=False if not self.elo else None,
                )
                self._engine = engine
        return self._engine

    @property
    def available(self) -> bool:
        return self.path is not None and bool(locate_stockfish(self.path))

    def best_move(
        self, state: GameState, time_ms: int | None = None, depth: int | None = None
    ) -> str | None:
        engine = self._ensure()
        if engine is None:
            return None
        lines, best = engine.analyse_sync(
            state, depth=depth or self.depth, time_ms=time_ms or self.time_ms, multipv=1
        )
        return best or (lines[0].best_move if lines else None)

    def close(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None


@dataclass
class ComparisonEntry:
    engine: str
    best_move: str | None
    score_text: str
    depth: int
    nodes: int
    elapsed_ms: int
    lines: list[EngineLine] = field(default_factory=list)


def compare_engines(
    providers: list[EngineProvider],
    state: GameState,
    depth: int = 10,
    time_ms: int = 500,
) -> list[ComparisonEntry]:
    """Run all providers on the same position and return ranked results."""
    results: list[ComparisonEntry] = []
    for provider in providers:
        started = time.perf_counter()
        move = provider.best_move(state, time_ms=time_ms, depth=depth)
        elapsed = int((time.perf_counter() - started) * 1000)
        score_text = "—"
        lines: list[EngineLine] = []
        full_engine = getattr(provider, "engine", None)
        if full_engine is not None:
            analysis = full_engine.analyse(
                state, depth=depth, time_ms=time_ms, multipv=3
            )
            lines = analysis.lines
            if analysis.best_line:
                score_text = analysis.best_line.white_score_text()
        results.append(
            ComparisonEntry(
                engine=provider.name,
                best_move=move,
                score_text=score_text,
                depth=depth,
                nodes=lines[0].nodes if lines else 0,
                elapsed_ms=elapsed,
                lines=lines,
            )
        )
    return results


@dataclass
class TournamentGame:
    white: str
    black: str
    result: str  # "1-0" | "0-1" | "1/2-1/2"
    plies: int
    pgn_moves: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class TournamentResult:
    games: list[TournamentGame] = field(default_factory=list)
    standings: list[dict] = field(default_factory=list)
    rounds: int = 0
    elapsed_s: float = 0.0


def _play_game(
    white: EngineProvider,
    black: EngineProvider,
    start_fen: str = chess.STARTING_FEN,
    max_plies: int = 120,
    depth: int = 4,
    time_ms: int = 120,
) -> TournamentGame:
    state = GameState(fen=start_fen)
    moves: list[str] = []
    reason = "max plies"
    for _ in range(max_plies):
        if state.is_game_over:
            break
        color = state.turn_color
        provider = white if color == chess.WHITE else black
        try:
            move = provider.best_move(state, time_ms=time_ms, depth=depth)
        except Exception:
            log.exception("Engine %s failed during tournament", provider.name)
            move = None
        if not move or not state.is_legal(move):
            # Fall back to a random legal move to avoid a stall.
            legal = [m.uci() for m in state.legal_moves()]
            if not legal:
                break
            move = legal[0]
        state = state.make_move(move)
        moves.append(move)
    result = state.result()
    if result.value == "*":
        result_value = "1/2-1/2"
    else:
        result_value = result.value
    return TournamentGame(
        white=white.name,
        black=black.name,
        result=result_value,
        plies=len(moves),
        pgn_moves=moves,
        reason=reason,
    )


def run_tournament(
    providers: list[EngineProvider],
    rounds: int = 1,
    start_fen: str = chess.STARTING_FEN,
    max_plies: int = 120,
    depth: int = 4,
    time_ms: int = 120,
    progress: Callable[[int, int], None] | None = None,
) -> TournamentResult:
    """Round-robin tournament where every pair plays twice (white/black swap)."""
    started = time.perf_counter()
    games: list[TournamentGame] = []
    n = len(providers)
    total_games = rounds * n * (n - 1)
    played = 0
    for _round in range(rounds):
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                # Alternate colours across rounds.
                if (_round + i + j) % 2 == 0:
                    white_provider, black_provider = providers[i], providers[j]
                else:
                    white_provider, black_provider = providers[j], providers[i]
                game = _play_game(
                    white_provider, black_provider, start_fen, max_plies, depth, time_ms
                )
                games.append(game)
                played += 1
                if progress:
                    progress(played, total_games)
    result = TournamentResult(
        games=games, rounds=rounds, elapsed_s=time.perf_counter() - started
    )
    result.standings = compute_standings(games, [p.name for p in providers])
    return result


def compute_standings(
    games: list[TournamentGame], names: list[str] | None = None
) -> list[dict]:
    """Build standings from tournament games (1 win = 1 point, draw = 0.5)."""
    names_set = set(names or [])
    for g in games:
        names_set.add(g.white)
        names_set.add(g.black)
    table = {
        n: {
            "engine": n,
            "games": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "points": 0.0,
            "score_pct": 0.0,
        }
        for n in names_set
    }
    for g in games:
        w = table[g.white]
        b = table[g.black]
        if g.result == "1-0":
            w["wins"] += 1
            b["losses"] += 1
            w["points"] += 1.0
        elif g.result == "0-1":
            b["wins"] += 1
            w["losses"] += 1
            b["points"] += 1.0
        else:
            w["draws"] += 1
            b["draws"] += 1
            w["points"] += 0.5
            b["points"] += 0.5
        w["games"] += 1
        b["games"] += 1
    for stats in table.values():
        stats["score_pct"] = (
            (stats["points"] / stats["games"] * 100.0) if stats["games"] else 0.0
        )
    return sorted(
        table.values(), key=lambda s: (-s["points"], -s["score_pct"], s["engine"])
    )
