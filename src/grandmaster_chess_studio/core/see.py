"""Static Exchange Evaluation (SEE) implementation."""

from __future__ import annotations

import chess

PIECE_VALUE = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}


def _least_valuable_attacker(
    board: chess.Board, square: int, color: bool
) -> tuple[int, int] | None:
    attackers = int(board.attackers(color, square))
    if not attackers:
        return None
    for piece_type in (
        chess.PAWN,
        chess.KNIGHT,
        chess.BISHOP,
        chess.ROOK,
        chess.QUEEN,
        chess.KING,
    ):
        candidates = attackers & int(board.pieces_mask(piece_type, color))
        if candidates:
            sq = (candidates & -candidates).bit_length() - 1
            return sq, piece_type
    return None


def _apply_capture_board(board: chess.Board, move: chess.Move) -> chess.Board:
    """Apply a capture while keeping turn/legality consistent after the move."""
    nxt = board.copy(stack=False)
    mover = board.color_at(move.from_square)
    if mover is None:
        return nxt
    if nxt.is_en_passant(move):
        ep_sq = move.to_square + (-8 if mover == chess.WHITE else 8)
        nxt.remove_piece_at(ep_sq)
    moving = nxt.remove_piece_at(move.from_square)
    if moving is not None:
        nxt.set_piece_at(move.to_square, moving)
    nxt.turn = not mover
    nxt.ep_square = None
    return nxt


def _legal_recapture(board: chess.Board, attacker_sq: int, target_sq: int, color: bool) -> bool:
    """True if ``color`` can legally capture on ``target_sq`` with the attacker."""
    if board.turn != color:
        # Simulate the turn switch for legality checking.
        probe = board.copy(stack=False)
        probe.turn = color
    else:
        probe = board
    move = chess.Move(attacker_sq, target_sq)
    if move not in probe.legal_moves:
        return False
    probe.push(move)
    return not probe.is_check() or True  # legal_moves already excludes self-check


def _see_trade(board: chess.Board, move: chess.Move) -> int:
    mover = board.color_at(move.from_square)
    moving = board.piece_at(move.from_square)
    if mover is None or moving is None:
        return 0
    nxt = _apply_capture_board(board, move)
    attacker = _least_valuable_attacker(nxt, move.to_square, not mover)
    if attacker is None:
        return 0
    attacker_sq, attacker_type = attacker
    if not _legal_recapture(nxt, attacker_sq, move.to_square, not mover):
        return 0
    capture_gain = PIECE_VALUE[moving.piece_type] * 100
    response = chess.Move(attacker_sq, move.to_square)
    further = _see_trade(nxt, response)
    return max(0, capture_gain - further)


def see(board: chess.Board, move: chess.Move) -> int:
    """Static exchange evaluation in centipawns for ``move``."""
    mover = board.color_at(move.from_square)
    moving = board.piece_at(move.from_square)
    if mover is None or moving is None:
        return 0
    if board.is_en_passant(move):
        captured_value = PIECE_VALUE[chess.PAWN] * 100
    else:
        captured = board.piece_at(move.to_square)
        captured_value = PIECE_VALUE[captured.piece_type] * 100 if captured else 0
    opponent_best = _see_trade(board, move)
    if captured_value == 0:
        return -opponent_best
    return captured_value - opponent_best


def score_move(board: chess.Board, move: chess.Move) -> int:
    return see(board, move)
