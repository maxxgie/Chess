"""Higher-level engine service uniting internal search, Stockfish UCI, evaluator and motifs."""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import chess

from ..config import EngineConfig
from ..models import AnalysisResult, EngineLine
from .board_state import GameState
from .evaluator import PositionEvaluator
from .search import SearchEngine, SearchLimits
from .uci import UCIEngine, UCIInfo, locate_stockfish

log = logging.getLogger(__name__)


class EngineService:
    """Facade used by the UI worker thread.

    Lazily starts Stockfish when configured and available, otherwise falls
    back transparently to the built-in PVS engine. Emits progressive results
    through ``on_update`` callbacks.
    """

    def __init__(self, config: EngineConfig | None = None) -> None:
        self.config = config or EngineConfig()
        self.evaluator = PositionEvaluator()
        self.internal = SearchEngine(evaluator=self.evaluator)
        self.stockfish: UCIEngine | None = None
        self._locked = threading.RLock()
        self._last_result: AnalysisResult | None = None
        self._cancel = threading.Event()

    # ------------------------------------------------------------ availability
    def stockfish_path(self) -> str | None:
        return locate_stockfish(self.config.stockfish_path or None)

    def has_stockfish(self) -> bool:
        return self.stockfish_path() is not None

    def _ensure_stockfish(self) -> UCIEngine | None:
        with self._locked:
            if self.stockfish is not None and self.stockfish.available:
                return self.stockfish
            if not self.config.use_stockfish:
                return None
            path = self.stockfish_path()
            if not path:
                return None
            engine = UCIEngine(path)
            if engine.start():
                engine.configure(
                    hash_mb=self.config.hash_mb,
                    threads=self.config.threads,
                    multipv=self.config.multipv,
                    elo=self.config.elo_limit if self.config.elo_limit else None,
                )
                if not self.config.elo_limit:
                    engine.configure(limit_strength=False)
                engine.new_game()
                self.stockfish = engine
                log.info("Stockfish UCI engine started: %s", path)
                return engine
            return None

    def active_engine_name(self) -> str:
        return (
            "Stockfish" if self._ensure_stockfish() is not None else self.internal.name
        )

    def close(self) -> None:
        with self._locked:
            if self.stockfish is not None:
                self.stockfish.close()
                self.stockfish = None
            self.internal.close()

    def cancel(self) -> None:
        self._cancel.set()
        if self.stockfish:
            self.stockfish.stop()
        self.internal.stop()

    # --------------------------------------------------------------- analysis
    def analyse(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int | None = None,
        on_progress: Callable[[AnalysisResult], None] | None = None,
    ) -> AnalysisResult:
        """Synchronously analyse a position (runs in worker threads ideally)."""
        self._cancel.clear()
        depth = depth if depth is not None else self.config.depth
        time_ms = time_ms if time_ms is not None else self.config.time_ms
        nodes = nodes if nodes is not None else (self.config.nodes or None)
        multipv = multipv or self.config.multipv
        started = time.perf_counter()
        source = "internal"
        lines: list[EngineLine] = []

        sf = self._ensure_stockfish() if self.config.use_stockfish else None
        if sf is not None and not self._cancel.is_set():
            try:
                def on_info(info: UCIInfo) -> None:
                    if on_progress is None:
                        return
                    partial = self._partial_result(state, [info], "stockfish", depth)
                    try:
                        on_progress(partial)
                    except Exception:  # pragma: no cover
                        log.exception("progress callback failed")

                lines, _ = sf.analyse_sync(
                    state,
                    depth=depth,
                    time_ms=time_ms,
                    nodes=nodes,
                    multipv=multipv,
                    callback=on_info,
                )
                source = "stockfish"
            except Exception:
                log.exception("Stockfish analysis failed; falling back to internal engine")
                lines = []

        if not lines and not self._cancel.is_set():
            sf = None if self.config.use_stockfish else sf
            try:
                limits = SearchLimits(
                    depth=depth or 10, time_ms=time_ms, nodes=nodes or None, multipv=multipv
                )
                result = self.internal.search(state, limits)
                lines = result.lines or [
                    EngineLine(
                        multipv=1,
                        depth=result.depth,
                        score_cp=result.score_white,
                        mate=None,
                        pv=list(result.pv),
                        nodes=result.nodes,
                        nps=result.nps,
                        time_ms=result.elapsed_ms,
                    )
                ]
                source = "internal"
            except Exception:
                log.exception("Internal engine analysis failed; returning legal fallback")
                lines = []

        if not lines and not state.is_game_over:
            legal = sorted(state.legal_uci())
            if legal:
                lines = [EngineLine(multipv=1, depth=0, score_cp=0, mate=None, pv=[legal[0]])]
                source = "fallback"

        elapsed = int((time.perf_counter() - started) * 1000)
        analysis = AnalysisResult(
            fen=state.fen,
            side_to_move=state.turn,
            lines=lines,
            evaluation=self.evaluator.evaluate(state),
            source=source,
            depth=max((l.depth for l in lines), default=0),
            nodes=max((l.nodes for l in lines), default=0),
            nps=max((l.nps for l in lines), default=0),
            elapsed_ms=elapsed,
        )
        self._last_result = analysis
        return analysis

    def _partial_result(
        self, state: GameState, infos: list[UCIInfo], source: str, depth: int
    ) -> AnalysisResult:
        by_pv: dict[int, UCIInfo] = {}
        for info in infos:
            prev = by_pv.get(info.multipv)
            if prev is None or info.depth >= prev.depth:
                by_pv[info.multipv] = info
        # UCIInfo.to_engine_line flips side-to-move scores to White perspective
        # when state.turn_color is black, so always pass state.turn_color.
        lines = [by_pv[k].to_engine_line(state.turn_color) for k in sorted(by_pv)]
        return AnalysisResult(
            fen=state.fen,
            side_to_move=state.turn,
            lines=lines,
            evaluation=self.evaluator.evaluate(state),
            source=source,
            depth=max((l.depth for l in lines), default=0),
        )

    def analyse_async(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int | None = None,
        on_done: Callable[[AnalysisResult], None] | None = None,
        on_progress: Callable[[AnalysisResult], None] | None = None,
    ) -> threading.Thread:
        def worker() -> None:
            try:
                result = self.analyse(
                    state, depth, time_ms, nodes, multipv, on_progress
                )
            except Exception:  # pragma: no cover
                log.exception("Analysis worker failed")
                return
            if on_done and not self._cancel.is_set():
                on_done(result)

        thread = threading.Thread(target=worker, name="analysis-worker", daemon=True)
        thread.start()
        return thread

    def best_move(
        self, state: GameState, time_ms: int | None = None, depth: int | None = None
    ) -> str | None:
        if state.is_game_over:
            return None
        result = self.analyse(
            state,
            depth=depth or self.config.depth,
            time_ms=time_ms or self.config.time_ms,
            multipv=1,
        )
        candidate = result.best_line.best_move if result.best_line else None
        if candidate and state.is_legal(candidate):
            return candidate
        legal = sorted(state.legal_uci())
        return legal[0] if legal else None

    def quick_score(
        self, state: GameState, depth: int = 6, time_ms: int | None = None
    ) -> AnalysisResult:
        """Fast analysis for move classification, accuracy and review."""
        return self.analyse(state, depth=depth, time_ms=time_ms, multipv=2)
