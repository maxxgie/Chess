"""Full game review: per-move classification, accuracy, timeline and graph."""

from __future__ import annotations

import logging
from typing import Callable

import chess

from ..models import (
    AnalysisResult,
    GamePhase,
    GameReview,
    MoveAnalysis,
    MoveClassification,
)
from .board_state import GameState
from .coach import CoachEngine
from .engine_service import EngineService
from .move_classifier import classify_move, _accuracy_smooth
from .openings import OpeningBook

log = logging.getLogger(__name__)


def compute_game_review(
    game_state_start: GameState,
    moves: list[str],
    engine: EngineService,
    opening_book: OpeningBook | None = None,
    depth: int = 8,
    per_move_time_ms: int = 250,
    progress: Callable[[int, int], None] | None = None,
) -> GameReview:
    """Analyse a complete game and return a detailed review."""
    book = opening_book or OpeningBook()
    review = GameReview()
    move_analyses: list[MoveAnalysis] = []
    eval_graph: list[int | None] = []
    timeline: list[dict] = []
    states: list[GameState] = [game_state_start]
    sans: list[str] = []

    # Build main-line states
    current = game_state_start
    for uci_or_san in moves:
        try:
            san = current.san(uci_or_san)
            current = current.make_move(uci_or_san)
        except ValueError:
            log.warning("Skipping illegal move in review: %s", uci_or_san)
            break
        states.append(current)
        sans.append(san)

    # Pre-analyse each position once (using the side to move).
    analyses: list[AnalysisResult] = []
    total = len(states)
    for idx, st in enumerate(states):
        if st.is_game_over and idx < len(states) - 1:
            analyses.append(AnalysisResult(fen=st.fen, side_to_move=st.turn))
        else:
            result = engine.analyse(
                st, depth=depth, time_ms=per_move_time_ms, multipv=2
            )
            analyses.append(result)
        if progress:
            progress(idx + 1, total)

    # Opening recognition along the line
    current_opening: dict | None = None
    for ply in range(1, len(states)):
        state_before = states[ply - 1]
        state_after = states[ply]
        uci = state_after.uci_stack()[-1]
        san = sans[ply - 1]
        before_analysis = analyses[ply - 1]
        after_analysis = analyses[ply] if ply < len(analyses) else None

        opening = book.info_for_state(state_after)
        if opening:
            current_opening = opening.to_dict()
        is_book = (
            book.is_book_move(state_before.board, uci)
            or opening is not None
            and ply <= 12
        )

        forcing = state_before.is_check or (len(state_before.legal_moves()) == 1)
        ma = classify_move(
            state_before,
            state_after,
            uci,
            san,
            before_analysis,
            after_analysis,
            is_book=is_book,
            forcing=forcing,
        )
        # Enhance comment with coach narrative for inaccuracies and worse.
        if ma.classification in (
            MoveClassification.INACCURACY,
            MoveClassification.MISTAKE,
            MoveClassification.BLUNDER,
            MoveClassification.MISSED_WIN,
            MoveClassification.MISSED_MATE,
        ):
            ma.comment += " " + _short_tactical_note(state_after)
        move_analyses.append(ma)

        # Evaluation graph: white-relative centipawns after each move.
        line = after_analysis.best_line if after_analysis is not None else None
        if line is not None:
            if line.mate is not None:
                graph_cp = (1000 if line.mate > 0 else -1000) * (
                    1 if line.mate > 0 else 1
                )
            else:
                graph_cp = line.score_cp
            eval_graph.append(graph_cp)
        else:
            eval_graph.append(None)

        timeline.append(
            {
                "ply": ply,
                "move": san,
                "uci": uci,
                "side": ma.side,
                "classification": ma.classification.value,
                "cp_loss": ma.cp_loss,
                "eval_cp": eval_graph[-1],
                "phase": ma.phase,
            }
        )

    # Aggregate accuracy and CP loss per player.
    white_analyses = [m for m in move_analyses if m.side == "white"]
    black_analyses = [m for m in move_analyses if m.side == "black"]
    review.accuracy_white = (
        _mean([m.accuracy for m in white_analyses]) if white_analyses else 0.0
    )
    review.accuracy_black = (
        _mean([m.accuracy for m in black_analyses]) if black_analyses else 0.0
    )
    # ACPL is a human-readable average; mate-scale losses (~100000 cp) would
    # dominate it, so cap individual losses at a decisive 1000 cp.
    acpl_cap = 1000
    review.avg_cp_loss_white = (
        _mean([min(m.cp_loss, acpl_cap) for m in white_analyses]) if white_analyses else 0.0
    )
    review.avg_cp_loss_black = (
        _mean([min(m.cp_loss, acpl_cap) for m in black_analyses]) if black_analyses else 0.0
    )
    review.moves = move_analyses
    review.eval_graph = eval_graph
    review.timeline = timeline
    review.opening = current_opening
    review.critical_moments = [
        m.ply
        for m in move_analyses
        if m.classification
        in (
            MoveClassification.BLUNDER,
            MoveClassification.MISTAKE,
            MoveClassification.MISSED_WIN,
            MoveClassification.MISSED_MATE,
            MoveClassification.BRILLIANT,
        )
    ]
    review.counts = _counts(move_analyses)
    review.phase_accuracy = _phase_accuracy(move_analyses)
    review.summary = _summary(review)
    return review


def _short_tactical_note(state: GameState) -> str:
    """A compact note about what the opponent now threatens."""
    from .tactics import detect_threats

    report = detect_threats(state)
    if report.hanging_pieces:
        return "Watch out: " + report.hanging_pieces[0] + "."
    if report.mating_attack:
        return "Watch out: a mating threat exists."
    return ""


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _counts(moves: list[MoveAnalysis]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {"white": {}, "black": {}}
    for move in moves:
        bucket = out[move.side]
        bucket[move.classification.value] = bucket.get(move.classification.value, 0) + 1
    return out


def _phase_accuracy(moves: list[MoveAnalysis]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for phase in (
        GamePhase.OPENING.value,
        GamePhase.MIDDLEGAME.value,
        GamePhase.ENDGAME.value,
    ):
        white = [m.accuracy for m in moves if m.phase == phase and m.side == "white"]
        black = [m.accuracy for m in moves if m.phase == phase and m.side == "black"]
        out[phase] = {
            "white": _mean(white) if white else 0.0,
            "black": _mean(black) if black else 0.0,
        }
    return out


def _summary(review: GameReview) -> str:
    cw = review.counts.get("white", {})
    cb = review.counts.get("black", {})
    parts = [
        f"White accuracy {review.accuracy_white:.1f}% (ACPL {review.avg_cp_loss_white:.0f}), "
        f"Black accuracy {review.accuracy_black:.1f}% (ACPL {review.avg_cp_loss_black:.0f}).",
    ]
    blunders = cw.get(MoveClassification.BLUNDER.value, 0) + cb.get(
        MoveClassification.BLUNDER.value, 0
    )
    mistakes = cw.get(MoveClassification.MISTAKE.value, 0) + cb.get(
        MoveClassification.MISTAKE.value, 0
    )
    inaccuracies = cw.get(MoveClassification.INACCURACY.value, 0) + cb.get(
        MoveClassification.INACCURACY.value, 0
    )
    parts.append(
        f"Errors: {blunders} blunders, {mistakes} mistakes, {inaccuracies} inaccuracies."
    )
    if review.critical_moments:
        parts.append(
            f"Critical moments at plies: {', '.join(str(p) for p in review.critical_moments[:8])}."
        )
    if review.opening:
        parts.append(
            f"Opening: {review.opening.get('name')} ({review.opening.get('eco')})."
        )
    return " ".join(parts)
