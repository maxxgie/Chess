"""Automatic annotation: converts game review results into annotated PGN.

Each move gets a symbolic NAG plus a natural-language comment explaining the
classification, evaluation change and the tactical idea (from the coach).
"""

from __future__ import annotations

import chess
import chess.pgn

from ..data.pgn import SYMBOL_TO_NAG, _export_game_pgn
from ..models import GameReview, MoveAnalysis, MoveClassification
from .board_state import GameState
from .coach import CoachEngine

CLASSIFICATION_NAGS: dict[MoveClassification, str] = {
    MoveClassification.BRILLIANT: "!!",
    MoveClassification.GREAT: "!",
    MoveClassification.BEST: "",
    MoveClassification.EXCELLENT: "",
    MoveClassification.GOOD: "",
    MoveClassification.BOOK: "",
    MoveClassification.INACCURACY: "?!",
    MoveClassification.MISTAKE: "?",
    MoveClassification.BLUNDER: "??",
    MoveClassification.MISSED_WIN: "??",
    MoveClassification.MISSED_MATE: "??",
}


def annotate_review(
    review: GameReview,
    start_fen: str = chess.STARTING_FEN,
    headers: dict[str, str] | None = None,
    include_best: bool = False,
) -> str:
    """Build an annotated PGN string from a ``GameReview``."""
    root = chess.pgn.Game()
    if headers:
        for k, v in headers.items():
            root.headers[k] = v
    if start_fen != chess.STARTING_FEN:
        root.headers.setdefault("FEN", start_fen)
        root.headers.setdefault("SetUp", "1")
    if review.opening:
        root.headers.setdefault("ECO", str(review.opening.get("eco", "")))
        root.headers.setdefault("Opening", str(review.opening.get("name", "")))
    board = chess.Board(start_fen)
    node = root
    by_ply = {m.ply: m for m in review.moves}
    for idx, move_info in enumerate(review.moves, start=1):
        try:
            uci = move_info.move_uci
            move = board.parse_uci(uci)
        except (ValueError, AttributeError):
            break
        node = node.add_variation(move)
        nag = CLASSIFICATION_NAGS.get(move_info.classification, "")
        if nag and nag in SYMBOL_TO_NAG:
            node.nags.add(SYMBOL_TO_NAG[nag])
        node.comments = [_comment_for(move_info, include_best)]
        board.push(move)
    return _export_game_pgn(root)


def _comment_for(move: MoveAnalysis, include_best: bool) -> str:
    prefix = (
        f"{move.classification.value} ({move.cp_loss} cp)."
        if move.cp_loss
        else f"{move.classification.value}."
    )
    parts = [prefix]
    if move.comment:
        parts.append(move.comment)
    if include_best and move.best_move_san and move.best_move_uci != move.move_uci:
        parts.append(f"Best: {move.best_move_san}.")
    if move.motifs:
        parts.append("Themes: " + ", ".join(move.motifs) + ".")
    return " ".join(parts)


def annotate_game_from_pgn(
    pgn_text: str, review: GameReview, include_best: bool = False
) -> str:
    """Return an annotated copy of an existing PGN using the review."""
    stream = __import__("io").StringIO(pgn_text)
    game = chess.pgn.read_game(stream)
    if game is None:
        return pgn_text
    headers = {str(k): str(v) for k, v in game.headers.items()}
    start_fen = headers.get("FEN", chess.STARTING_FEN)
    return annotate_review(
        review, start_fen=start_fen, headers=headers, include_best=include_best
    )
