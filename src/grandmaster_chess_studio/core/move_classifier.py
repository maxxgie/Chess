"""Move classification using engine evaluation changes and tactical context.

All ``EngineLine`` scores entering this module are white-relative
(positive = White ahead, as produced by ``EngineService`` and the UCI bridge).
``MoveAnalysis`` stores the mover-perspective evaluation before/after.
"""
from __future__ import annotations

import math

import chess

from ..models import AnalysisResult, EngineLine, MoveAnalysis, MoveClassification
from .board_state import GameState
from .tactics import detect_motifs

MATE_VALUE = 100_000


def _white_cp(line: EngineLine | None) -> int:
    """White-relative score for a line (mates map to +/- ~100000)."""
    if line is None:
        return 0
    if line.mate is not None:
        sign = 1 if line.mate > 0 else -1
        return sign * (MATE_VALUE - abs(line.mate) * 200)
    return line.score_cp or 0


def _for_mover(white_cp: int, color: bool) -> int:
    """Convert a white-relative score to the perspective of ``color``."""
    return white_cp if color == chess.WHITE else -white_cp


def cp_loss(before_cp: int | None, after_cp: int | None) -> int:
    """Centipawn loss (mover perspective): how much worse the move is."""
    if before_cp is None or after_cp is None:
        return 0
    return max(0, before_cp - after_cp)


def _accuracy_smooth(loss: int) -> float:
    """Map centipawn loss to a 0..100 accuracy percentage."""
    if loss <= 0:
        return 100.0
    return max(0.0, 100.0 * math.exp(-((loss / 130.0) ** 1.35)))


move_accuracy = _accuracy_smooth


def _played_move_score(
    before_analysis: AnalysisResult, move_uci: str, color: bool
) -> int | None:
    """Mover-perspective score if the played move is one of the analysed lines."""
    for line in before_analysis.lines:
        if line.best_move == move_uci:
            return _for_mover(_white_cp(line), color)
    return None


def classify_move(
    before_state: GameState,
    after_state: GameState,
    move_uci: str,
    move_san: str,
    before_analysis: AnalysisResult,
    after_analysis: AnalysisResult | None,
    is_book: bool = False,
    forcing: bool = False,
) -> MoveAnalysis:
    """Classify a played move in the context of both positions."""
    color = before_state.turn_color
    side = "white" if color == chess.WHITE else "black"
    best_line = before_analysis.best_line
    best_white = _white_cp(best_line) if best_line is not None else 0
    best_cp = _for_mover(best_white, color) if best_line is not None else None
    best_mate_white = best_line.mate if best_line is not None else None
    best_mate = None
    if best_mate_white is not None:
        # White-relative mate: positive means White delivers mate.
        best_mate = best_mate_white if color == chess.WHITE else -best_mate_white
    best_move_uci = best_line.best_move if best_line is not None and best_line.best_move else ""

    # Evaluation from the mover's perspective after the played move. Engine
    # line scores (score_cp and mate) are white-relative; positive mate = White
    # mates. Mover cp: positive = mover ahead.
    after_mate: int | None = None
    after_white: int | None = None
    if after_analysis is not None and after_analysis.best_line is not None:
        line = after_analysis.best_line
        after_white = _white_cp(line)
        if line.mate is not None:
            after_mate = line.mate if color == chess.WHITE else -line.mate
    else:
        played_score = _played_move_score(before_analysis, move_uci, color)
        if played_score is not None:
            after_white = played_score if color == chess.WHITE else -played_score
        elif best_white is not None:
            after_white = best_white
        else:
            after_white = 0

    after_cp = _for_mover(after_white, color) if after_white is not None else None

    loss = cp_loss(best_cp, after_cp)

    # ---- classification cascade -------------------------------------------
    classification = MoveClassification.GOOD
    if after_state.is_checkmate:
        classification = MoveClassification.BEST
        loss = 0
        after_cp = best_cp
    elif is_book:
        classification = MoveClassification.BOOK
    elif len(list(before_state.legal_moves())) == 1:
        classification = MoveClassification.ONLY_MOVE
    elif forcing and loss <= 20:
        classification = MoveClassification.FORCED
    else:
        # Missed forced mate
        if best_mate is not None and best_mate > 0:
            if after_mate is None or after_mate <= 0:
                classification = MoveClassification.MISSED_MATE
            elif move_uci == best_move_uci and after_state.is_checkmate:
                classification = MoveClassification.BEST
            elif move_uci == best_move_uci:
                classification = MoveClassification.BEST
            else:
                classification = (
                    MoveClassification.BEST if loss == 0 else MoveClassification.EXCELLENT
                )
        elif (
            best_cp is not None
            and best_cp >= 400
            and after_cp is not None
            and after_cp < 50
            and loss <= 350
        ):
            classification = MoveClassification.MISSED_WIN
        elif (
            best_cp is not None
            and best_cp >= 150
            and after_cp is not None
            and after_cp < 50
            and loss <= 350
        ):
            classification = MoveClassification.MISSED_WIN
        elif loss <= 8:
            if move_uci == best_move_uci:
                classification = MoveClassification.BEST
            else:
                classification = MoveClassification.EXCELLENT
        elif loss <= 30:
            classification = MoveClassification.EXCELLENT
        elif loss <= 40:
            classification = MoveClassification.GOOD
        elif loss <= 75:
            classification = MoveClassification.INACCURACY
        elif loss <= 250:
            classification = MoveClassification.MISTAKE
        else:
            classification = MoveClassification.BLUNDER

    motifs_after = detect_motifs(after_state)
    move_motifs = [m.name for m in motifs_after if move_uci in m.moves]
    accuracy = _accuracy_smooth(loss)
    return MoveAnalysis(
        ply=after_state.ply,
        move_uci=move_uci,
        move_san=move_san,
        side=side,
        classification=classification,
        cp_loss=loss,
        eval_before_cp=best_cp,
        eval_after_cp=after_cp,
        best_move_uci=best_move_uci,
        best_move_san=_uci_to_san(before_state, best_move_uci) if best_move_uci else "",
        comment=_default_comment(classification, loss, best_move_uci, best_cp, after_cp),
        motifs=move_motifs,
        phase=_phase_for_state(before_state),
        accuracy=accuracy,
    )


def _phase_for_state(state: GameState) -> str:
    from .evaluator import game_phase

    phase, _fraction = game_phase(state.board)
    return phase.value


def _uci_to_san(state: GameState, uci: str) -> str:
    try:
        return state.board.san(state.board.parse_uci(uci))
    except ValueError:
        return uci


def _default_comment(
    classification: MoveClassification,
    loss: int,
    best_uci: str,
    before_cp: int | None,
    after_cp: int | None,
) -> str:
    best = f" The strongest line was {best_uci}." if best_uci else ""
    # Mate-scale losses (MATE_VALUE ~ 100000 cp) read as nonsense in prose —
    # describe them as a forced-mate swing instead of a centipawn count.
    if loss >= 10000:
        loss_phrase = "allowing a forced mate"
    elif loss >= 1000:
        loss_phrase = "throwing away a decisive advantage"
    else:
        loss_phrase = f"costing about {loss} centipawns"
    if classification == MoveClassification.BRILLIANT:
        return "Brilliant move — a sound tactical sacrifice or deep idea." + best
    if classification == MoveClassification.BEST:
        return "Best move — matches the engine's top choice."
    if classification == MoveClassification.GREAT:
        return "Great move — an important, decisive continuation." + best
    if classification == MoveClassification.EXCELLENT:
        return "Excellent — keeps the position on course."
    if classification == MoveClassification.GOOD:
        return "Good — a reasonable move with minor accuracy cost."
    if classification == MoveClassification.BOOK:
        return "Book move — a standard, well-tested opening continuation."
    if classification == MoveClassification.INACCURACY:
        return (f"Inaccuracy — loses about {loss} centipawns of evaluation." if loss < 1000 else f"Inaccuracy — {loss_phrase}.") + best
    if classification == MoveClassification.MISTAKE:
        return (f"Mistake — the position worsened by about {loss} centipawns." if loss < 1000 else f"Mistake — {loss_phrase}.") + best
    if classification == MoveClassification.BLUNDER:
        return f"Blunder — a serious error {loss_phrase}." + best
    if classification == MoveClassification.MISSED_WIN:
        return "Missed win — a winning advantage slipped away." + best
    if classification == MoveClassification.MISSED_MATE:
        return "Missed mate — a forced checkmate was available." + best
    if classification == MoveClassification.ONLY_MOVE:
        return "Only move — the unique legal continuation."
    if classification == MoveClassification.FORCED:
        return "Forced — the only sensible reply to the threat."
    return "Analyzed."
