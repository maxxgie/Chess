"""Position evaluator with human-readable explanations.

Evaluation is expressed in white-relative centipawns and combines material,
piece-square activity, pawn structure (isolated/doubled/backward/passed),
king safety, mobility, center control, bishop pair, rook activity, outposts,
space, tempo and endgame-specific scaling. It is intentionally deterministic
and fast enough to be called inside the search at every leaf, while also
producing an explanation list for the coach panel.
"""

from __future__ import annotations

import chess

from ..models import EvaluationBreakdown, GamePhase
from .board_state import GameState

# --- Piece-square tables (white perspective; mirrored for black) -----------
# Values are small positional bonuses in centipawns.
PAWN_PST = [
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    50,
    50,
    50,
    50,
    50,
    50,
    50,
    50,
    10,
    10,
    20,
    30,
    30,
    20,
    10,
    10,
    5,
    5,
    10,
    25,
    25,
    10,
    5,
    5,
    0,
    0,
    0,
    20,
    20,
    0,
    0,
    0,
    5,
    -5,
    -10,
    0,
    0,
    -10,
    -5,
    5,
    5,
    10,
    10,
    -20,
    -20,
    10,
    10,
    5,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
]
KNIGHT_PST = [
    -50,
    -40,
    -30,
    -30,
    -30,
    -30,
    -40,
    -50,
    -40,
    -20,
    0,
    0,
    0,
    0,
    -20,
    -40,
    -30,
    0,
    10,
    15,
    15,
    10,
    0,
    -30,
    -30,
    5,
    15,
    20,
    20,
    15,
    5,
    -30,
    -30,
    0,
    15,
    20,
    20,
    15,
    0,
    -30,
    -30,
    5,
    10,
    15,
    15,
    10,
    5,
    -30,
    -40,
    -20,
    0,
    5,
    5,
    0,
    -20,
    -40,
    -50,
    -40,
    -30,
    -30,
    -30,
    -30,
    -40,
    -50,
]
BISHOP_PST = [
    -20,
    -10,
    -10,
    -10,
    -10,
    -10,
    -10,
    -20,
    -10,
    0,
    0,
    0,
    0,
    0,
    0,
    -10,
    -10,
    0,
    5,
    10,
    10,
    5,
    0,
    -10,
    -10,
    5,
    5,
    10,
    10,
    5,
    5,
    -10,
    -10,
    0,
    10,
    10,
    10,
    10,
    0,
    -10,
    -10,
    10,
    10,
    10,
    10,
    10,
    10,
    -10,
    -10,
    5,
    0,
    0,
    0,
    0,
    5,
    -10,
    -20,
    -10,
    -10,
    -10,
    -10,
    -10,
    -10,
    -20,
]
ROOK_PST = [
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    5,
    10,
    10,
    10,
    10,
    10,
    10,
    5,
    -5,
    0,
    0,
    0,
    0,
    0,
    0,
    -5,
    -5,
    0,
    0,
    0,
    0,
    0,
    0,
    -5,
    -5,
    0,
    0,
    0,
    0,
    0,
    0,
    -5,
    -5,
    0,
    0,
    0,
    0,
    0,
    0,
    -5,
    -5,
    0,
    0,
    0,
    0,
    0,
    0,
    -5,
    0,
    0,
    0,
    5,
    5,
    0,
    0,
    0,
]
QUEEN_PST = [
    -20,
    -10,
    -10,
    -5,
    -5,
    -10,
    -10,
    -20,
    -10,
    0,
    0,
    0,
    0,
    0,
    0,
    -10,
    -10,
    0,
    5,
    5,
    5,
    5,
    0,
    -10,
    -5,
    0,
    5,
    5,
    5,
    5,
    0,
    -5,
    0,
    0,
    5,
    5,
    5,
    5,
    0,
    -5,
    -10,
    5,
    5,
    5,
    5,
    5,
    0,
    -10,
    -10,
    0,
    5,
    0,
    0,
    0,
    0,
    -10,
    -20,
    -10,
    -10,
    -5,
    -5,
    -10,
    -10,
    -20,
]
KING_MG_PST = [
    -30,
    -40,
    -40,
    -50,
    -50,
    -40,
    -40,
    -30,
    -30,
    -40,
    -40,
    -50,
    -50,
    -40,
    -40,
    -30,
    -30,
    -40,
    -40,
    -50,
    -50,
    -40,
    -40,
    -30,
    -30,
    -40,
    -40,
    -50,
    -50,
    -40,
    -40,
    -30,
    -20,
    -30,
    -30,
    -40,
    -40,
    -30,
    -30,
    -20,
    -10,
    -20,
    -20,
    -20,
    -20,
    -20,
    -20,
    -10,
    20,
    20,
    0,
    0,
    0,
    0,
    20,
    20,
    20,
    30,
    10,
    0,
    0,
    10,
    30,
    20,
]
KING_EG_PST = [
    -50,
    -40,
    -30,
    -20,
    -20,
    -30,
    -40,
    -50,
    -30,
    -20,
    -10,
    0,
    0,
    -10,
    -20,
    -30,
    -30,
    -10,
    20,
    30,
    30,
    20,
    -10,
    -30,
    -30,
    -10,
    30,
    40,
    40,
    30,
    -10,
    -30,
    -30,
    -10,
    30,
    40,
    40,
    30,
    -10,
    -30,
    -30,
    -10,
    20,
    30,
    30,
    20,
    -10,
    -30,
    -30,
    -30,
    0,
    0,
    0,
    0,
    -30,
    -30,
    -50,
    -30,
    -30,
    -30,
    -30,
    -30,
    -30,
    -50,
]

MATERIAL = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

PHASE_WEIGHTS = {
    chess.PAWN: 0,
    chess.KNIGHT: 1,
    chess.BISHOP: 1,
    chess.ROOK: 2,
    chess.QUEEN: 4,
    chess.KING: 0,
}
MAX_PHASE = 24  # 4 knights + 4 bishops + 4 rooks*2 + 2 queens*4


def _mirror(sq: int) -> int:
    return chess.square(chess.square_file(sq), 7 - chess.square_rank(sq))


def _pst_value(piece: chess.Piece, sq: int, endgame: bool) -> int:
    idx = sq if piece.color == chess.WHITE else _mirror(sq)
    if piece.piece_type == chess.PAWN:
        return PAWN_PST[idx]
    if piece.piece_type == chess.KNIGHT:
        return KNIGHT_PST[idx]
    if piece.piece_type == chess.BISHOP:
        return BISHOP_PST[idx]
    if piece.piece_type == chess.ROOK:
        return ROOK_PST[idx]
    if piece.piece_type == chess.QUEEN:
        return QUEEN_PST[idx]
    return (KING_EG_PST if endgame else KING_MG_PST)[idx]


def game_phase(board: chess.Board) -> tuple[GamePhase, float]:
    """Return ``(phase, endgame_fraction)`` where fraction 0 = opening, 1 = endgame."""
    non_pawn_material = 0
    for piece in board.piece_map().values():
        if piece.piece_type != chess.PAWN and piece.piece_type != chess.KING:
            non_pawn_material += MATERIAL[piece.piece_type]
    # Total non-pawn material ranges roughly 0..~6200 at start.
    fraction = 1.0 - min(1.0, non_pawn_material / 6200.0)
    if board.fullmove_number <= 10 and fraction < 0.25:
        return GamePhase.OPENING, fraction
    if fraction >= 0.65 or board.fullmove_number > 50:
        return GamePhase.ENDGAME, fraction
    return GamePhase.MIDDLEGAME, fraction


def _file_counts(board: chess.Board, color: bool) -> list[int]:
    counts = [0] * 8
    for sq in board.pieces(chess.PAWN, color):
        counts[chess.square_file(sq)] += 1
    return counts


def _passed_pawns(board: chess.Board, color: bool) -> list[int]:
    passed: list[int] = []
    enemy = not color
    enemy_pawns = board.pieces(chess.PAWN, enemy)
    for sq in board.pieces(chess.PAWN, color):
        f = chess.square_file(sq)
        r = chess.square_rank(sq)
        blocked = False
        for ep in enemy_pawns:
            ef = chess.square_file(ep)
            er = chess.square_rank(ep)
            if abs(ef - f) <= 1 and ((er > r) if color == chess.WHITE else (er < r)):
                blocked = True
                break
        if not blocked:
            passed.append(sq)
    return passed


def _pawn_structure(board: chess.Board, color: bool) -> tuple[int, list[str]]:
    score = 0
    notes: list[str] = []
    counts = _file_counts(board, color)
    for f, c in enumerate(counts):
        if c >= 2:
            score -= 15 * (c - 1)
            if c > 1:
                notes.append(
                    f"{'White' if color else 'Black'} has doubled pawns on the {chess.FILE_NAMES[f]}-file"
                )
    for f, c in enumerate(counts):
        if c == 1 and (f == 0 or counts[f - 1] == 0) and (f == 7 or counts[f + 1] == 0):
            score -= 18
            notes.append(
                f"{'White' if color else 'Black'} has an isolated pawn on the {chess.FILE_NAMES[f]}-file"
            )
    passed = _passed_pawns(board, color)
    for sq in passed:
        r = chess.square_rank(sq)
        advance = r if color == chess.WHITE else 7 - r
        bonus = 20 + advance * 18
        score += bonus
        if advance >= 4:
            notes.append(
                f"{'White' if color else 'Black'} has a dangerous passed pawn on {chess.square_name(sq)}"
            )
    return score, notes


def _king_safety(
    board: chess.Board, color: bool, endgame_fraction: float
) -> tuple[int, list[str]]:
    king_sq = board.king(color)
    if king_sq is None:
        return 0, []
    score = 0
    notes: list[str] = []
    king_file = chess.square_file(king_sq)
    king_rank = chess.square_rank(king_sq)
    home_rank = 0 if color == chess.WHITE else 7
    direction = 1 if color == chess.WHITE else -1
    # Pawn shield
    shield = 0
    for df in (-1, 0, 1):
        f = king_file + df
        if 0 <= f <= 7:
            for dr in (1, 2):
                r = home_rank + direction * dr
                if 0 <= r <= 7 and board.piece_at(chess.square(f, r)) == chess.Piece(
                    chess.PAWN, color
                ):
                    shield += 1
                    break
    score += shield * 12
    # Open files near king
    for df in (-1, 0, 1):
        f = king_file + df
        if 0 <= f <= 7:
            own = board.pieces_mask(chess.PAWN, color) & chess.BB_FILES[f]
            if own == 0:
                score -= 18
                if df == 0:
                    notes.append(
                        f"{'White' if color else 'Black'} king is on an open file"
                    )
    # King moved from home
    if king_rank != home_rank:
        score -= 15
        notes.append(f"{'White' if color else 'Black'} king has lost castling shelter")
    # Enemy attack density around the king
    zone = chess.BB_KING_ATTACKS[king_sq] | (1 << king_sq)
    attackers = 0
    enemy = not color
    for sq in board.pieces(chess.QUEEN, enemy):
        if board.attacks(sq) & zone:
            attackers += 1
    score -= attackers * 10
    # Scale king safety down in endgames
    score = int(score * (1.0 - 0.7 * endgame_fraction))
    return score, notes


def _bits(mask: int):
    """Yield set bit indices from a bitboard integer."""
    m = int(mask)
    while m:
        lsb = m & -m
        yield lsb.bit_length() - 1
        m ^= lsb


def _mobility(board: chess.Board, color: bool) -> int:
    total = 0
    own_pieces = int(board.occupied_co[color])
    for piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        for sq in board.pieces(piece_type, color):
            total += (int(board.attacks(sq)) & ~own_pieces).bit_count()
    return total


def _center_control(board: chess.Board, color: bool) -> int:
    center = int(chess.BB_CENTER)
    total = 0
    for square in _bits(board.occupied_co[color]):
        total += (int(board.attacks(square)) & center).bit_count()
    for sq in board.pieces(chess.PAWN, color):
        total += (int(board.attacks(sq)) & center).bit_count()
    return total


def _bishop_pair(board: chess.Board, color: bool) -> int:
    return 30 if board.pieces_mask(chess.BISHOP, color).bit_count() >= 2 else 0


def _outposts(board: chess.Board, color: bool) -> int:
    """Knights on squares that cannot be attacked by enemy pawns."""
    score = 0
    enemy_pawns = board.pieces(chess.PAWN, not color)
    for sq in board.pieces(chess.KNIGHT, color):
        r = chess.square_rank(sq)
        if (color == chess.WHITE and r >= 4) or (color == chess.BLACK and r <= 3):
            # Check if any enemy pawn could ever attack this square
            attacked = False
            for ep in enemy_pawns:
                if abs(chess.square_file(ep) - chess.square_file(sq)) <= 1:
                    er = chess.square_rank(ep)
                    if (color == chess.WHITE and er > r) or (
                        color == chess.BLACK and er < r
                    ):
                        attacked = True
                        break
            if not attacked:
                score += 20
    return score


def _rook_activity(board: chess.Board, color: bool) -> int:
    score = 0
    enemy_pawns = int(board.pieces_mask(chess.PAWN, not color))
    own_pawns = int(board.pieces_mask(chess.PAWN, color))
    for sq in board.pieces(chess.ROOK, color):
        f = chess.square_file(sq)
        file_mask = int(chess.BB_FILES[f])
        if enemy_pawns & file_mask == 0:
            score += 15
        if own_pawns & file_mask == 0:
            score += 5
    return score


def _space(board: chess.Board, color: bool) -> int:
    score = 0
    if color == chess.WHITE:
        area = int(chess.BB_RANKS[3] | chess.BB_RANKS[4] | chess.BB_RANKS[5])
    else:
        area = int(chess.BB_RANKS[2] | chess.BB_RANKS[3] | chess.BB_RANKS[4])
    for square in _bits(board.occupied_co[color]):
        piece = board.piece_at(square)
        if piece and piece.piece_type != chess.PAWN:
            score += (int(board.attacks(square)) & area).bit_count()
    return score // 4


class PositionEvaluator:
    """Fast, deterministic positional evaluator implementing ``IEvaluator``."""

    name = "Grandmaster Evaluator v1"

    def evaluate(self, state: GameState, fast: bool = False) -> EvaluationBreakdown:
        board = state.board
        phase, endgame_fraction = game_phase(board)
        endgame = endgame_fraction >= 0.65
        if board.is_checkmate():
            mate_score = -100000 if board.turn == chess.WHITE else 100000
            return EvaluationBreakdown(
                white_cp=mate_score,
                tactical=mate_score,
                phase=GamePhase.ENDGAME.value if endgame else phase.value,
                explanations=[f"Checkmate — {'Black' if board.turn == chess.WHITE else 'White'} wins"],
            )
        if board.is_stalemate() or board.is_insufficient_material():
            return EvaluationBreakdown(
                phase=phase.value,
                explanations=["Draw by insufficient material" if board.is_insufficient_material() else "Stalemate"],
            )

        material = 0
        pst = 0
        piece_squares: dict[bool, list[tuple[int, int]]] = {chess.WHITE: [], chess.BLACK: []}
        for sq, piece in board.piece_map().items():
            sign = 1 if piece.color == chess.WHITE else -1
            material += sign * MATERIAL[piece.piece_type]
            pst += sign * _pst_value(piece, sq, endgame)
            piece_squares[piece.color].append((sq, piece.piece_type))

        white_structure, white_notes = _pawn_structure(board, chess.WHITE)
        black_structure, black_notes = _pawn_structure(board, chess.BLACK)
        pawn_structure = white_structure - black_structure

        white_king, white_king_notes = _king_safety(board, chess.WHITE, endgame_fraction)
        black_king, black_king_notes = _king_safety(board, chess.BLACK, endgame_fraction)
        king_safety = white_king - black_king

        # Fast path: skip the expensive mobility/centre/outpost terms inside the search.
        if fast:
            tempo = 10 if board.turn == chess.WHITE else -10
            breakdown = EvaluationBreakdown(
                white_cp=0,
                material=material,
                pawn_structure=pawn_structure,
                king_safety=king_safety,
                piece_activity=pst,
                endgame=tempo,
                phase=phase.value,
                explanations=[],
            )
            breakdown.white_cp = breakdown.total
            return breakdown

        white_mob = _mobility(board, chess.WHITE)
        black_mob = _mobility(board, chess.BLACK)
        mobility = (white_mob - black_mob) * 2

        white_center = _center_control(board, chess.WHITE)
        black_center = _center_control(board, chess.BLACK)
        center_control = (white_center - black_center) * 4

        white_activity = (
            _bishop_pair(board, chess.WHITE)
            + _outposts(board, chess.WHITE)
            + _rook_activity(board, chess.WHITE)
            + pst
        )
        black_activity = (
            _bishop_pair(board, chess.BLACK)
            + _outposts(board, chess.BLACK)
            + _rook_activity(board, chess.BLACK)
            - pst
        )
        piece_activity = white_activity - black_activity

        white_space = _space(board, chess.WHITE)
        black_space = _space(board, chess.BLACK)
        space = (white_space - black_space) * 2

        tempo = 10 if board.turn == chess.WHITE else -10

        # Endgame scaling: drive enemy king to edge, reward own king activity
        endgame_term = 0
        if endgame:
            for color in (chess.WHITE, chess.BLACK):
                ksq = board.king(color)
                if ksq is None:
                    continue
                f = chess.square_file(ksq)
                r = chess.square_rank(ksq)
                center_dist = abs(f - 3.5) + abs(r - 3.5)
                sign = 1 if color == chess.WHITE else -1
                endgame_term += sign * int(center_dist * 4)
            # Passed pawn bonus already in structure; add rook ending scaling
            if not board.pieces(chess.QUEEN, chess.WHITE) and not board.pieces(
                chess.QUEEN, chess.BLACK
            ):
                endgame_term += int((white_king - black_king) * 0.2)

        # Initiative/tactical hook: side to move having a free high-value capture
        tactical = 0
        turn_sign = 15 if board.turn == chess.WHITE else -15
        for move in board.legal_moves:
            if board.is_capture(move):
                victim = board.piece_at(move.to_square)
                if victim is not None:
                    attacker = board.piece_at(move.from_square)
                    attacker_value = MATERIAL[attacker.piece_type] if attacker else 0
                    if MATERIAL[victim.piece_type] >= attacker_value + 200:
                        tactical = turn_sign
                        break

        breakdown = EvaluationBreakdown(
            white_cp=0,
            material=material,
            pawn_structure=pawn_structure,
            king_safety=king_safety,
            mobility=mobility,
            piece_activity=piece_activity,
            center_control=center_control,
            tactical=tactical,
            endgame=endgame_term + space + tempo,
            phase=phase.value,
            explanations=[],
        )
        # Assign white-relative total to white_cp
        breakdown.white_cp = breakdown.total

        notes: list[str] = []
        if abs(material) >= 100:
            side = "White" if material > 0 else "Black"
            notes.append(
                f"{side} is ahead by {abs(material) / 100:.1f} pawns of material"
            )
        else:
            notes.append("Material is balanced")
        notes.extend(white_notes[:2])
        notes.extend(black_notes[:2])
        notes.extend(white_king_notes[:1])
        notes.extend(black_king_notes[:1])
        if abs(center_control) >= 20:
            notes.append(
                f"{'White' if center_control > 0 else 'Black'} controls more central squares"
            )
        if abs(mobility) >= 20:
            notes.append(
                f"{'White' if mobility > 0 else 'Black'} has greater piece mobility"
            )
        if abs(pawn_structure) >= 30:
            notes.append(
                f"{'White' if pawn_structure > 0 else 'Black'} has the better pawn structure"
            )
        if white_activity - black_activity > 0 and _bishop_pair(board, chess.WHITE):
            notes.append("White enjoys the bishop pair")
        if _bishop_pair(board, chess.BLACK) and white_activity - black_activity < 0:
            notes.append("Black enjoys the bishop pair")
        breakdown.explanations = notes
        return breakdown

    def score_cp(self, state: GameState) -> int:
        return self.evaluate(state).white_cp
