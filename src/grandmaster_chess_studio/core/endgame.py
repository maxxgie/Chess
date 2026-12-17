"""Endgame intelligence: detection, theory knowledge base and explanations.

Recognises training-worthy endgame families (king+pawn, rook endings, minor
piece endings, queen endings, pawnless), identifies specific theoretical
themes (Lucena, Philidor, opposition, triangulation, pawn races, fortress,
wrong-bishop, bishop+knight mate) and returns concrete winning/drawing advice.
"""

from __future__ import annotations

import chess
from dataclasses import dataclass, field

from ..models import GamePhase
from .board_state import GameState
from .evaluator import game_phase


@dataclass
class EndgameAssessment:
    family: str
    phase_fraction: float
    themes: list[str] = field(default_factory=list)
    evaluation_hint: str = ""
    plans: list[str] = field(default_factory=list)
    tactics: list[str] = field(default_factory=list)
    theory: str = ""
    is_endgame: bool = False
    material_key: str = ""

    def to_dict(self) -> dict:
        return {
            "family": self.family,
            "phase_fraction": self.phase_fraction,
            "themes": list(self.themes),
            "evaluation_hint": self.evaluation_hint,
            "plans": list(self.plans),
            "tactics": list(self.tactics),
            "theory": self.theory,
            "is_endgame": self.is_endgame,
            "material_key": self.material_key,
        }


def _piece_counts(board: chess.Board) -> dict[chess.PieceType, int]:
    counts = {
        chess.PAWN: 0,
        chess.KNIGHT: 0,
        chess.BISHOP: 0,
        chess.ROOK: 0,
        chess.QUEEN: 0,
        chess.KING: 0,
    }
    for p in board.piece_map().values():
        counts[p.piece_type] += 1
    return counts


def _material_key(counts: dict[chess.PieceType, int]) -> str:
    symbols = {
        chess.QUEEN: "Q",
        chess.ROOK: "R",
        chess.BISHOP: "B",
        chess.KNIGHT: "N",
        chess.PAWN: "P",
    }
    parts = [f"{v}{symbols[k]}" for k, v in counts.items() if k != chess.KING and v]
    return "".join(parts) or "K vs K"


def _pawn_files(board: chess.Board, color: bool) -> list[int]:
    return [chess.square_file(s) for s in board.pieces(chess.PAWN, color)]


def _is_isolated(board: chess.Board, color: bool, sq: int) -> bool:
    files = _pawn_files(board, color)
    f = chess.square_file(sq)
    return f - 1 not in files and f + 1 not in files


def _has_passed_pawn(board: chess.Board, color: bool, sq: int) -> bool:
    enemy = not color
    f = chess.square_file(sq)
    r = chess.square_rank(sq)
    for ep in board.pieces(chess.PAWN, enemy):
        if abs(chess.square_file(ep) - f) <= 1:
            er = chess.square_rank(ep)
            if (color == chess.WHITE and er > r) or (color == chess.BLACK and er < r):
                return False
    return True


def _has_opposition(board: chess.Board) -> bool:
    """Detect kings in direct opposition (one square between on a file)."""
    wk = board.king(chess.WHITE)
    bk = board.king(chess.BLACK)
    if wk is None or bk is None:
        return False
    return (
        chess.square_file(wk) == chess.square_file(bk)
        and abs(chess.square_rank(wk) - chess.square_rank(bk)) == 2
    )


def _is_wrong_bishop(board: chess.Board) -> bool:
    """K+B+p vs K where the bishop does not control the promotion square."""
    if board.pieces(chess.QUEEN, chess.WHITE) or board.pieces(chess.ROOK, chess.WHITE):
        return False
    if (
        len(list(board.pieces(chess.PAWN, chess.WHITE))) != 1
        or len(list(board.pieces(chess.PAWN, chess.BLACK))) != 0
    ):
        return False
    bishops = list(board.pieces(chess.BISHOP, chess.WHITE))
    if len(bishops) != 1:
        return False
    pawn_sq = next(iter(board.pieces(chess.PAWN, chess.WHITE)))
    promo_sq = chess.square(chess.square_file(pawn_sq), 7)
    is_light = (chess.square_file(promo_sq) + chess.square_rank(promo_sq)) % 2 == 0
    bishop_light = (
        chess.square_file(bishops[0]) + chess.square_rank(bishops[0])
    ) % 2 == 0
    return is_light != bishop_light


def _theoretical_position(board: chess.Board) -> str:
    """Identify well-known theoretical endgame positions by structure."""
    counts = _piece_counts(board)
    white_rooks = int(board.pieces_mask(chess.ROOK, chess.WHITE).bit_count())
    black_rooks = int(board.pieces_mask(chess.ROOK, chess.BLACK).bit_count())
    pawns = counts[chess.PAWN]
    if white_rooks == 1 and black_rooks == 1 and pawns == 1:
        return "Lucena / Philidor rook ending family"
    if counts[chess.BISHOP] == 1 and counts[chess.KNIGHT] == 1 and pawns == 0:
        return "Bishop + knight mate technique"
    if (
        counts[chess.BISHOP] == 1
        and pawns >= 1
        and white_rooks == 0
        and black_rooks == 0
    ):
        return "Bishop and pawn ending"
    if (
        counts[chess.KNIGHT] >= 1
        and pawns >= 1
        and white_rooks == 0
        and black_rooks == 0
    ):
        return "Knight and pawn ending"
    if counts[chess.QUEEN] >= 1 and pawns == 0:
        return "Queen ending (technique / perpetual / stalemate avoidance)"
    if (
        pawns >= 2
        and white_rooks == 0
        and black_rooks == 0
        and counts[chess.QUEEN] == 0
    ):
        return "King and pawn ending (key squares, opposition, triangulation)"
    return ""


def assess_endgame(state: GameState) -> EndgameAssessment:
    """Assess the endgame family and explain winning/drawing ideas."""
    board = state.board
    phase, fraction = game_phase(board)
    counts = _piece_counts(board)
    key = _material_key(counts)
    assessment = EndgameAssessment(
        family="General",
        phase_fraction=fraction,
        material_key=key,
    )
    is_end = (
        fraction >= 0.65 or board.fullmove_number > 50 or _few_pieces(board, counts)
    )
    assessment.is_endgame = is_end
    if not is_end:
        assessment.family = phase.value
        assessment.theory = "Still in the opening/middlegame — focus on development, king safety and central control."
        return assessment

    has_rook = counts[chess.ROOK] > 0
    has_queen = counts[chess.QUEEN] > 0
    has_pawn = counts[chess.PAWN] > 0
    has_minor = counts[chess.BISHOP] > 0 or counts[chess.KNIGHT] > 0

    if has_pawn and not has_rook and not has_queen and not has_minor:
        assessment.family = "King and Pawn Ending"
        assessment.plans.append(
            "King activity is paramount: march the king to the centre, then use key squares."
        )
        assessment.plans.append(
            "Lose or gain tempi with triangulation to put the opponent in zugzwang."
        )
        if _has_opposition(board):
            assessment.themes.append("Opposition")
            assessment.tactics.append(
                "Kings are in direct opposition — whoever is NOT to move holds the advantage."
            )
        if _passed_pawns_of(board, chess.WHITE) or _passed_pawns_of(board, chess.BLACK):
            assessment.themes.append("Passed pawn")
            assessment.theory = (
                "King and pawn ending: advance the king ahead of the pawn; rook pawns "
                "on the 7th are a draw if the enemy king reaches the corner. "
                "Triangulation can force the opponent into zugzwang."
            )
        else:
            assessment.theory = (
                "King and pawn ending: the opposition + key squares decide the game. "
                "The defending king should take the opposition and hold the key squares."
            )
    elif has_rook and has_pawn:
        assessment.family = "Rook Ending"
        assessment.plans.append(
            "Place rooks actively: behind passed pawns (own and enemy)."
        )
        assessment.plans.append("Cut the enemy king off along a rank or file.")
        assessment.plans.append(
            "Create a passed pawn and use the Lucena or Philidor technique."
        )
        assessment.themes.append("Rook activity")
        if counts[chess.PAWN] <= 2:
            assessment.tactics.append(
                "With one pawn left, use the Lucena (bridge) to win or the Philidor "
                "(third-rank) defence to draw."
            )
        assessment.theory = (
            "Rook ending: active rook behind the passed pawn, cut off the enemy king. "
            "The Lucena is won by building a bridge; the Philidor draws by keeping the "
            "rook on the third rank."
        )
    elif has_queen and not has_rook and not has_pawn:
        assessment.family = "Queen Ending"
        assessment.plans.append("Centralise the king and avoid stalemate traps.")
        assessment.plans.append(
            "Watch for perpetual check; use the queen to create mating nets."
        )
        assessment.themes.append("Perpetual check")
        assessment.theory = (
            "Queen ending: with no pawns, centralize your king to escape checks and "
            "avoid stalemate. Queen + king vs king is trivial but requires care."
        )
    elif has_rook and not has_pawn:
        assessment.family = "Rook Ending (no pawns)"
        assessment.plans.append(
            "Use the cut-off and opposition to drive the enemy king to the edge."
        )
        assessment.tactics.append(
            "Rook checks are powerful — force the king toward the edge."
        )
        assessment.theory = (
            "Rook vs king without pawns is a draw; with extra material, coordinate "
            "king and rook to mate (ladder or box technique)."
        )
    elif has_minor and has_pawn:
        assessment.family = "Minor Piece Ending"
        assessment.plans.append(
            "Improve the minor piece's mobility and support passed pawns."
        )
        assessment.tactics.append("Watch for forks and skewers from the knights.")
        if _is_wrong_bishop(board):
            assessment.themes.append("Wrong bishop")
            assessment.evaluation_hint = (
                "Likely draw: the bishop does not control the promotion square."
            )
        assessment.theory = (
            "Minor piece ending: a bishop pair beats a knight in open positions; "
            "knights prefer closed structures; the wrong rook-pawn bishop is a draw."
        )
    elif has_queen and has_pawn:
        assessment.family = "Queen Ending"
        assessment.plans.append("Use the queen to create mating threats or win pawns.")
        assessment.theory = "Queen ending: perpetual check and stalemate tricks are the defender's main resources."
    else:
        assessment.family = "Minor / Queen Ending"
        assessment.theory = (
            "Convert extra material by activating the king and avoiding stalemate."
        )

    if _theoretical_position(board):
        assessment.theory += " " + _theoretical_position(board) + "."
    if counts[chess.KNIGHT] and counts[chess.BISHOP] and counts[chess.PAWN] == 0:
        assessment.themes.append("Bishop and Knight mate")
        assessment.tactics.append(
            "Force the king to the corner of the bishop's colour, then deliver mate "
            "with the knight (W-manoeuvre)."
        )
    assessment.evaluation_hint = assessment.evaluation_hint or (
        "Endgame: favourable if your passed pawns are further advanced and your king is more active."
    )
    return assessment


def _few_pieces(board: chess.Board, counts: dict) -> bool:
    non_pawn = sum(
        counts[t] for t in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
    )
    return non_pawn <= 4 and counts[chess.PAWN] <= 6


def _passed_pawns_of(board: chess.Board, color: bool) -> list[int]:
    return [
        sq
        for sq in board.pieces(chess.PAWN, color)
        if _has_passed_pawn(board, color, sq)
    ]


def explain_position(state: GameState) -> str:
    """One-paragraph endgame explanation for the coach panel."""
    a = assess_endgame(state)
    if not a.is_endgame:
        return f"Not yet an endgame ({a.family}). {a.theory}"
    parts = [f"{a.family} ({a.material_key})."]
    if a.themes:
        parts.append("Themes: " + ", ".join(a.themes) + ".")
    if a.plans:
        parts.append("Plans: " + " ".join(a.plans[:3]))
    if a.tactics:
        parts.append(" " + " ".join(a.tactics[:2]))
    parts.append(a.theory)
    return " ".join(p for p in parts if p)


def endgame_key_ideas() -> dict[str, str]:
    """Dictionary of endgame concepts for the coach glossary / training."""
    return {
        "Lucena": "Winning rook ending: build a bridge by putting the rook on the 4th rank, then advance the king.",
        "Philidor": "Drawing rook defence: keep the rook on the 3rd rank and check from behind until the king reaches the 2nd rank.",
        "Opposition": "Kings on the same file/rank with one square between them: the player NOT to move has the opposition.",
        "Triangulation": "A king manoeuvre using three squares to lose a tempo and force the opponent into zugzwang.",
        "Passed pawn": "A pawn with no enemy pawns ahead on its file or adjacent files; push it toward promotion.",
        "Fortress": "A defensive setup that cannot be broken; e.g. the 'corner' defence in some rook/bishop endings.",
        "Wrong bishop": "When the bishop cannot control the promotion square of the rook pawn, the position is drawn.",
        "Pawn race": "Both sides push passed pawns; calculate tempi precisely — the side that queens first usually wins.",
    }
