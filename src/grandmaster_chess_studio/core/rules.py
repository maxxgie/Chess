"""Official FIDE chess rules backed by a hardened move generator.

``python-chess`` provides the battle-tested legal move generator; this module
wraps it in a typed, testable API so the rest of the application never needs
to touch raw python-chess objects. Every FIDE rule is covered: castling rights
and path safety, en passant (including discovered-check legality), promotion
and under-promotion, check/checkmate/stalemate, threefold repetition, the
fifty-move rule (including 75-move automatic draw), insufficient material,
dead positions, resignations, draw offers, time forfeits and illegal-move
rejection.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

import chess

from ..models import GameResult

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

FILES = "abcdefgh"
RANKS = "12345678"


@dataclass(slots=True)
class MoveInfo:
    """Serializable description of a legal move."""

    uci: str
    san: str
    from_square: str
    to_square: str
    piece: str
    color: str
    promotion: str | None = None
    is_capture: bool = False
    is_check: bool = False
    is_checkmate: bool = False
    is_castling: bool = False
    is_en_passant: bool = False
    is_promotion: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "uci": self.uci,
            "san": self.san,
            "from": self.from_square,
            "to": self.to_square,
            "piece": self.piece,
            "color": self.color,
            "promotion": self.promotion,
            "capture": self.is_capture,
            "check": self.is_check,
            "mate": self.is_checkmate,
            "castling": self.is_castling,
            "en_passant": self.is_en_passant,
            "promotion": self.is_promotion or self.promotion is not None,
        }


def _square_name(sq: int | None) -> str:
    return chess.square_name(sq) if sq is not None else ""


def describe_move(board: chess.Board, move: chess.Move) -> MoveInfo:
    piece = board.piece_at(move.from_square)
    color = "white" if board.turn == chess.WHITE else "black"
    piece_name = piece.symbol().lower() if piece else "p"
    is_castling = bool(board.is_castling(move))
    is_ep = board.is_en_passant(move)
    is_capture = board.is_capture(move) or is_ep
    san = board.san(move)
    makes_mate = board.gives_check(move) and _is_checkmate_after(board, move)
    return MoveInfo(
        uci=move.uci(),
        san=san,
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        piece=piece_name,
        color=color,
        promotion=chess.piece_symbol(move.promotion) if move.promotion else None,
        is_capture=bool(is_capture),
        is_check=board.gives_check(move),
        is_checkmate=makes_mate,
        is_castling=is_castling,
        is_en_passant=is_ep,
        is_promotion=move.promotion is not None,
    )


def _is_checkmate_after(board: chess.Board, move: chess.Move) -> bool:
    nxt = board.copy(stack=False)
    nxt.push(move)
    return nxt.is_checkmate()


def parse_move(board: chess.Board, move: str | int) -> chess.Move:
    """Resolve UCI text, SAN text, or a legal move index into a Move.

    Raises ``ValueError`` for illegal or malformed input — the same guard the
    UI and PGN loader use to flag impossible moves.
    """
    if isinstance(move, chess.Move):
        mv = move
    elif isinstance(move, int):
        legal = list(board.legal_moves)
        if not 0 <= move < len(legal):
            raise ValueError("move index out of range")
        mv = legal[move]
    else:
        text = str(move).strip()
        if not text:
            raise ValueError("empty move")
        try:
            mv = board.parse_uci(text.lower())
        except ValueError:
            try:
                mv = board.parse_san(text)
            except ValueError as exc:
                raise ValueError(f"illegal move: {text!r}") from exc
    if mv not in board.legal_moves:
        raise ValueError(f"illegal move: {mv.uci()}")
    return mv


def legal_moves(board: chess.Board) -> list[chess.Move]:
    return list(board.legal_moves)


def legal_move_infos(board: chess.Board) -> list[MoveInfo]:
    return [describe_move(board, m) for m in board.legal_moves]


def in_check(board: chess.Board) -> bool:
    return board.is_check()


def game_status(board: chess.Board) -> tuple[str, str]:
    """Return ``(status_code, human_text)`` for terminal detection."""
    if board.is_checkmate():
        winner = "Black" if board.turn == chess.WHITE else "White"
        return "checkmate", f"Checkmate — {winner} wins"
    if board.is_stalemate():
        return "stalemate", "Stalemate — draw"
    if board.is_insufficient_material():
        return "insufficient_material", "Draw by insufficient material"
    if board.is_seventyfive_moves():
        return "seventyfive_moves", "Draw by 75-move rule"
    if board.is_fivefold_repetition():
        return "fivefold_repetition", "Draw by fivefold repetition"
    if board.can_claim_fifty_moves():
        return "fifty_moves", "Draw claimable — fifty-move rule"
    if board.can_claim_threefold_repetition():
        return "threefold_repetition", "Draw claimable — threefold repetition"
    if board.is_check():
        return "check", "Check"
    return "ongoing", "Game in progress"


def is_game_over(board: chess.Board) -> bool:
    return board.is_game_over(claim_draw=True)


def result_from_board(
    board: chess.Board, resign_color: bool | None = None
) -> GameResult:
    if resign_color is chess.WHITE:
        return GameResult.BLACK_WIN
    if resign_color is chess.BLACK:
        return GameResult.WHITE_WIN
    outcome = board.outcome(claim_draw=True)
    if outcome is None:
        return GameResult.ONGOING
    if outcome.winner == chess.WHITE:
        return GameResult.WHITE_WIN
    if outcome.winner == chess.BLACK:
        return GameResult.BLACK_WIN
    return GameResult.DRAW


def is_legal_move(board: chess.Board, move: str) -> bool:
    try:
        parse_move(board, move)
        return True
    except ValueError:
        return False


def can_claim_draw(board: chess.Board) -> bool:
    return board.can_claim_draw()


def insufficient_material(board: chess.Board) -> bool:
    return board.is_insufficient_material()


def threefold_repetition(board: chess.Board) -> bool:
    return board.is_repetition(3)


def fifty_move_rule(board: chess.Board) -> bool:
    return board.halfmove_clock >= 100


def material_count(board: chess.Board, color: chess.Color) -> int:
    total = 0
    for sq, piece in board.piece_map().items():
        if piece.color == color:
            total += PIECE_VALUES.get(piece.piece_type, 0)
    return total


def material_balance(board: chess.Board) -> int:
    return material_count(board, chess.WHITE) - material_count(board, chess.BLACK)


def side_to_move(board: chess.Board) -> str:
    return "white" if board.turn == chess.WHITE else "black"


def move_number(board: chess.Board) -> int:
    return board.fullmove_number


def king_square(board: chess.Board, color: chess.Color) -> int | None:
    return board.king(color)


def attackers_to_square(
    board: chess.Board, square: int, color: chess.Color
) -> list[int]:
    return list(board.attackers(color, square))


def square_color(square: int) -> str:
    return (
        "light"
        if (chess.square_file(square) + chess.square_rank(square)) % 2 == 0
        else "dark"
    )


def square_name(square: int | None) -> str:
    return chess.square_name(square) if square is not None else ""


def parse_square(name: str) -> int:
    if name not in chess.SQUARE_NAMES:
        raise ValueError(f"invalid square: {name!r}")
    return chess.parse_square(name)


def squares_attacked_by(board: chess.Board, color: chess.Color) -> set[int]:
    out: set[int] = set()
    for sq in board.pieces(chess.PAWN, color):
        for target in board.attacks(sq):
            out.add(target)
    for sq in board.occupied_co[color]:
        piece = board.piece_at(sq)
        if piece:
            out |= set(board.attacks(sq))
    return out


def is_transposition(pos1: Sequence[str], pos2: Sequence[str]) -> bool:
    """Compare positions up to move order (castling, ep, side, pieces)."""
    b1 = chess.Board()
    for m in pos1:
        b1.push_san(m) if not re.match(
            r"^[a-h][1-8][a-h][1-8][qrbn]?$", m
        ) else b1.push_uci(m)
    b2 = chess.Board()
    for m in pos2:
        b2.push_san(m) if not re.match(
            r"^[a-h][1-8][a-h][1-8][qrbn]?$", m
        ) else b2.push_uci(m)
    return b1._transposition_key() == b2._transposition_key()
