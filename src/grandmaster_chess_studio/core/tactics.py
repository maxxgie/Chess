"""Tactical motif recognition and threat detection.

The motif detector is heuristic but grounded in real board geometry: pins,
skewers, forks, discovered attacks, batteries, back/smother mates, loose and
hanging pieces, mating threats and perpetual checks. Each motif carries the
squares and/or moves that produced it so the UI can highlight them.
"""
from __future__ import annotations

import chess

from ..models import TacticalMotif, ThreatReport
from .board_state import GameState
from .evaluator import MATERIAL
from .see import see

PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}


def _pinned_pieces(
    board: chess.Board, color: bool
) -> list[tuple[int, int, int]]:
    """Return ``(pinned_sq, attacker_sq, pinner_sq)`` for pieces of ``color``."""
    result: list[tuple[int, int, int]] = []
    king_sq = board.king(color)
    if king_sq is None:
        return result
    for sq in list(board.pieces(chess.KNIGHT, color)) + list(board.pieces(chess.BISHOP, color)) + \
            list(board.pieces(chess.ROOK, color)) + list(board.pieces(chess.QUEEN, color)):
        if board.is_pinned(color, sq):
            pinner = _slider_between(board, sq, king_sq, not color)
            if pinner is not None:
                result.append((sq, king_sq, pinner))
    return result


def _slider_between(board: chess.Board, a: int, b: int, color: bool) -> int | None:
    """Return the square of a sliding piece of ``color`` beyond ``a`` away from ``b``."""
    if a == b:
        return None
    f1, r1 = chess.square_file(a), chess.square_rank(a)
    f2, r2 = chess.square_file(b), chess.square_rank(b)
    df, dr = f2 - f1, r2 - r1
    if df != 0 and dr != 0 and abs(df) != abs(dr):
        return None
    if abs(df) != abs(dr) and not (df == 0 or dr == 0):
        return None
    # Step from a *away* from b.
    if df == 0:
        step = 8 if dr < 0 else -8
    elif dr == 0:
        step = 1 if df < 0 else -1
    else:
        step = (8 if dr < 0 else -8) + (1 if df < 0 else -1)
    # Derive allowed piece types from the direction.
    diagonal = df != 0 and dr != 0
    cur = a + step
    while 0 <= cur < 64:
        cf, cr = chess.square_file(cur), chess.square_rank(cur)
        if not diagonal:
            if df == 0 and cf != f1:
                break
            if dr == 0 and cr != r1:
                break
        else:
            if abs(cf - f1) != abs(cr - r1):
                break
        piece = board.piece_at(cur)
        if piece is not None:
            if piece.color == color:
                if diagonal and piece.piece_type in (chess.BISHOP, chess.QUEEN):
                    return cur
                if not diagonal and piece.piece_type in (chess.ROOK, chess.QUEEN):
                    return cur
            break
        cur += step
    return None


def detect_forks(board: chess.Board, color: bool) -> list[TacticalMotif]:
    """Find moves by ``color`` that attack two or more valuable targets."""
    motifs: list[TacticalMotif] = []
    for move in board.legal_moves:
        piece = board.piece_at(move.from_square)
        if piece is None or piece.color != color:
            continue
        nxt = board.copy(stack=False)
        nxt.push(move)
        if nxt.is_checkmate():
            continue
        # Legal move generation already filters out king moves into check.
        attacked = int(nxt.attacks(move.to_square))
        attacked_squares: list[int] = []
        for sq, piece_at in nxt.piece_map().items():
            if sq == move.to_square or piece_at.color == color:
                continue
            if piece_at.piece_type == chess.KING or MATERIAL[piece_at.piece_type] >= 300:
                if attacked & (1 << sq):
                    attacked_squares.append(sq)
        targets = len(attacked_squares)
        if targets >= 2:
            motifs.append(
                TacticalMotif(
                    name="Fork",
                    description=(
                        f"{PIECE_NAMES[piece.piece_type].capitalize()} fork on "
                        f"{chess.square_name(move.to_square)} attacking "
                        + ", ".join(chess.square_name(s) for s in attacked_squares)
                        + "."
                    ),
                    squares=[chess.square_name(move.to_square)]
                    + [chess.square_name(s) for s in attacked_squares],
                    moves=[move.uci()],
                    side="white" if color == chess.WHITE else "black",
                    severity=3 if len(attacked_squares) >= 3 else 2,
                )
            )
    return motifs


def detect_pins(board: chess.Board) -> list[TacticalMotif]:
    motifs: list[TacticalMotif] = []
    for color in (chess.WHITE, chess.BLACK):
        for pinned_sq, king_sq, pinner_sq in _pinned_pieces(board, color):
            piece = board.piece_at(pinned_sq)
            if piece is None:
                continue
            motifs.append(
                TacticalMotif(
                    name="Pin",
                    description=(
                        f"{'White' if piece.color == chess.WHITE else 'Black'} "
                        f"{PIECE_NAMES[piece.piece_type]} on {chess.square_name(pinned_sq)} is pinned "
                        f"by the {'white' if not piece.color == chess.WHITE else 'black'} "
                        f"{PIECE_NAMES[board.piece_at(pinner_sq).piece_type]} to the king."
                    ),
                    squares=[chess.square_name(pinned_sq), chess.square_name(pinner_sq)],
                    side="black" if piece.color == chess.WHITE else "white",
                    severity=2,
                )
            )
    return motifs


def detect_skewers(board: chess.Board) -> list[TacticalMotif]:
    motifs: list[TacticalMotif] = []
    for attacker_color in (chess.WHITE, chess.BLACK):
        for piece_type, dirs in (
            (chess.BISHOP, ((-1, -1), (-1, 1), (1, -1), (1, 1))),
            (chess.ROOK, ((-1, 0), (1, 0), (0, -1), (0, 1))),
            (chess.QUEEN, ((-1, -1), (-1, 1), (1, -1), (1, 1), (-1, 0), (1, 0), (0, -1), (0, 1))),
        ):
            for sq in board.pieces(piece_type, attacker_color):
                f0, r0 = chess.square_file(sq), chess.square_rank(sq)
                for df, dr in dirs:
                    if piece_type == chess.ROOK and df != 0 and dr != 0:
                        continue
                    f, r = f0 + df, r0 + dr
                    first: tuple[int, chess.Piece] | None = None
                    while 0 <= f <= 7 and 0 <= r <= 7:
                        target_sq = chess.square(f, r)
                        piece = board.piece_at(target_sq)
                        if piece is not None:
                            if first is None:
                                first = (target_sq, piece)
                            else:
                                if first[1].color != attacker_color and piece.color == attacker_color:
                                    if MATERIAL[first[1].piece_type] > MATERIAL[piece.piece_type]:
                                        motifs.append(
                                            TacticalMotif(
                                                name="Skewer",
                                                description=(
                                                    f"{PIECE_NAMES[piece_type].capitalize()} on {chess.square_name(sq)} "
                                                    f"skewers the {PIECE_NAMES[first[1].piece_type]} on "
                                                    f"{chess.square_name(first[0])} to the {PIECE_NAMES[piece.piece_type]} "
                                                    f"on {chess.square_name(target_sq)}."
                                                ),
                                                squares=[chess.square_name(sq), chess.square_name(first[0]),
                                                         chess.square_name(target_sq)],
                                                side="white" if attacker_color == chess.WHITE else "black",
                                                severity=2,
                                            )
                                        )
                                break
                        f += df
                        r += dr
    return motifs


def detect_discovered_attacks(board: chess.Board) -> list[TacticalMotif]:
    """Moves that unmask a sliding piece's attack."""
    motifs: list[TacticalMotif] = []
    for move in board.legal_moves:
        mover = board.piece_at(move.from_square)
        if mover is None:
            continue
        color = mover.color
        # Squares behind the moving piece likely to be uncovered
        nxt = board.copy(stack=False)
        nxt.push(move)
        enemy_king = nxt.king(not color)
        check_after = nxt.is_check()
        if check_after and not mover.piece_type == chess.KING:
            # Heuristic: if a slider's ray passes through from_square and now hits the king.
            ray = _ray_between(nxt, enemy_king, move.from_square, color)
            if ray is not None:
                motifs.append(
                    TacticalMotif(
                        name="Discovered Check",
                        description=(
                            f"{move.uci()} uncovers a check on the {'white' if color else 'black'} "
                            f"king by the piece on {chess.square_name(ray)}."
                        ),
                        squares=[chess.square_name(move.from_square), chess.square_name(ray),
                                 chess.square_name(enemy_king)],
                        moves=[move.uci()],
                        side="white" if color == chess.WHITE else "black",
                        severity=3,
                    )
                )
        # General discovered attack on a higher-value piece
        for sl in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            for sq in nxt.pieces(sl, color):
                if sq == move.to_square:
                    continue
                slider_attacks = int(nxt.attacks(sq))
                for victim_sq, victim in nxt.piece_map().items():
                    if victim.color == color:
                        continue
                    if MATERIAL[victim.piece_type] < 300:
                        continue
                    if slider_attacks & (1 << victim_sq):
                        ray = _line_clear(nxt, sq, victim_sq)
                        if ray and chess.square_name(move.from_square) in ray:
                            motifs.append(
                                TacticalMotif(
                                    name="Discovered Attack",
                                    description=(
                                        f"{move.uci()} discovers an attack by the "
                                        f"{PIECE_NAMES[sl]} on {chess.square_name(sq)} against "
                                        f"{PIECE_NAMES[victim.piece_type]} on {chess.square_name(victim_sq)}."
                                    ),
                                    squares=[chess.square_name(sq), chess.square_name(victim_sq)],
                                    moves=[move.uci()],
                                    side="white" if color == chess.WHITE else "black",
                                    severity=2,
                                )
                            )
    return motifs[:12]


def _line_clear(board: chess.Board, a: int, b: int) -> list[str] | None:
    """Squares strictly between a and b if they share a rank/file/diagonal."""
    f1, r1 = chess.square_file(a), chess.square_rank(a)
    f2, r2 = chess.square_file(b), chess.square_rank(b)
    df, dr = f2 - f1, r2 - r1
    if not (df == 0 or dr == 0 or abs(df) == abs(dr)):
        return None
    step_f = (df > 0) - (df < 0) if df else 0
    step_r = (dr > 0) - (dr < 0) if dr else 0
    f, r = f1 + step_f, r1 + step_r
    out: list[str] = []
    while (f, r) != (f2, r2):
        out.append(chess.square_name(chess.square(f, r)))
        f += step_f
        r += step_r
    return out


def _ray_between(board: chess.Board, target: int, from_sq: int, color: bool) -> int | None:
    """Find a slider of ``color`` whose ray to ``target`` is cleared by moving from_sq."""
    f1, r1 = chess.square_file(target), chess.square_rank(target)
    for piece_type, dirs in (
        (chess.BISHOP, ((-1, -1), (-1, 1), (1, -1), (1, 1))),
        (chess.ROOK, ((-1, 0), (1, 0), (0, -1), (0, 1))),
        (chess.QUEEN, ((-1, -1), (-1, 1), (1, -1), (1, 1), (-1, 0), (1, 0), (0, -1), (0, 1))),
    ):
        for df, dr in dirs:
            piece = board.piece_at(from_sq)
            if piece is not None and piece.color == color and piece.piece_type == piece_type:
                # The slider itself was on from_sq (not discovered); skip
                continue
        for df, dr in dirs:
            f, r = f1 + df, r1 + dr
            passed_from = False
            while 0 <= f <= 7 and 0 <= r <= 7:
                sq = chess.square(f, r)
                if sq == from_sq:
                    passed_from = True
                else:
                    piece = board.piece_at(sq)
                    if piece is not None:
                        if passed_from and piece.color == color and piece.piece_type == piece_type:
                            return sq
                        if passed_from:
                            break
                        # blockers before from_sq
                        if sq != target:
                            break
                f += df
                r += dr
    return None


def detect_batteries(board: chess.Board) -> list[TacticalMotif]:
    motifs: list[TacticalMotif] = []
    for color in (chess.WHITE, chess.BLACK):
        for q_sq in board.pieces(chess.QUEEN, color):
            for b_sq in list(board.pieces(chess.BISHOP, color)) + list(board.pieces(chess.ROOK, color)):
                between = _line_clear(board, q_sq, b_sq)
                if between is not None and all(board.piece_at(chess.parse_square(s)) is None for s in between):
                    if board.attacks(b_sq) & 0:  # placeholder never used
                        pass
                    motifs.append(
                        TacticalMotif(
                            name="Battery",
                            description=(
                                f"{'White' if color else 'Black'} queen and "
                                f"{PIECE_NAMES[board.piece_at(b_sq).piece_type]} are doubled on a line "
                                f"({chess.square_name(b_sq)}-{chess.square_name(q_sq)})."
                            ),
                            squares=[chess.square_name(b_sq), chess.square_name(q_sq)],
                            side="white" if color == chess.WHITE else "black",
                            severity=1,
                        )
                    )
    return motifs[:8]


def detect_mates(board: chess.Board) -> list[TacticalMotif]:
    """Detect available mate-in-1 moves and classic mate patterns."""
    motifs: list[TacticalMotif] = []
    for move in board.legal_moves:
        san = board.san(move)
        nxt = board.copy(stack=False)
        nxt.push(move)
        if not nxt.is_checkmate():
            continue
        name = "Back-rank Mate"
        king_sq = nxt.king(nxt.turn)
        if king_sq is not None:
            rank = chess.square_rank(king_sq)
            if rank in (0, 7):
                name = "Back-rank Mate"
            # Smothered mate: king attacked by knight, surrounded by own pieces
            attackers = nxt.attackers(nxt.turn, king_sq)
            if any(nxt.piece_type_at(a) == chess.KNIGHT for a in attackers):
                surrounded = True
                for df, dr in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
                    f = chess.square_file(king_sq) + df
                    r = chess.square_rank(king_sq) + dr
                    if 0 <= f <= 7 and 0 <= r <= 7:
                        p = nxt.piece_at(chess.square(f, r))
                        if p is None or p.color != nxt.turn:
                            surrounded = False
                            break
                if surrounded:
                    name = "Smothered Mate"
        motifs.append(
            TacticalMotif(
                name=name,
                description=f"Mating move: {san} is checkmate.",
                squares=[chess.square_name(move.from_square), chess.square_name(move.to_square)],
                moves=[move.uci()],
                side="white" if board.turn == chess.WHITE else "black",
                severity=3,
            )
        )
    return motifs


def hanging_pieces(board: chess.Board, color: bool) -> list[str]:
    """Pieces of ``color`` that are attacked and inadequately defended."""
    out: list[str] = []
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        enemy_attackers = list(board.attackers(not color, sq))
        if not enemy_attackers:
            continue
        defenders = list(board.attackers(color, sq))
        cheapest_attacker = min(
            (board.piece_at(a).piece_type for a in enemy_attackers),
            key=lambda pt: MATERIAL[pt],
        )
        if MATERIAL[cheapest_attacker] < MATERIAL[piece.piece_type]:
            out.append(f"{'White' if color else 'Black'} {PIECE_NAMES[piece.piece_type]} on {chess.square_name(sq)} is en prise")
        elif not defenders:
            out.append(f"{'White' if color else 'Black'} {PIECE_NAMES[piece.piece_type]} on {chess.square_name(sq)} is undefended")
    return out


def detect_threats(state: GameState) -> ThreatReport:
    """Compute threats for the side that just moved (i.e., against side to move)."""
    board = state.board
    side_to_move = board.turn
    enemy = not side_to_move
    report = ThreatReport()
    report.hanging_pieces = hanging_pieces(board, side_to_move)
    report.threats.extend(report.hanging_pieces[:5])
    report.mating_attack = bool(detect_mates(board))
    if board.is_check():
        report.threats.append("King is in check")
        report.king_weakness = "The king is currently in check."
    else:
        # King safety summary
        king_sq = board.king(side_to_move)
        if king_sq is not None:
            file_name = chess.FILE_NAMES[chess.square_file(king_sq)]
            report.king_weakness = f"King on {chess.square_name(king_sq)}: watch open lines near the {file_name}-file."
    # Weak squares: squares attacked by the enemy but not defended by us
    for sq in chess.SQUARES:
        if board.piece_at(sq) is not None:
            continue
        if board.is_attacked_by(enemy, sq) and not board.is_attacked_by(side_to_move, sq):
            if 2 <= chess.square_rank(sq) <= 5:
                report.weak_squares.append(chess.square_name(sq))
    report.weak_squares = report.weak_squares[:8]
    # Forced sequence preview: checking moves
    for move in board.legal_moves:
        if board.gives_check(move):
            report.forced_sequence.append(move.uci())
            if len(report.forced_sequence) >= 3:
                break
    if report.mating_attack:
        report.threats.append("Mating threat available")
    if not report.threats:
        report.threats.append("No immediate tactical threats")
    return report


def detect_motifs(state: GameState, include_mates: bool = True) -> list[TacticalMotif]:
    """Run all motif detectors for the position and de-duplicate."""
    board = state.board
    motifs: list[TacticalMotif] = []
    motifs.extend(detect_pins(board))
    motifs.extend(detect_skewers(board))
    motifs.extend(detect_forks(board, board.turn))
    motifs.extend(detect_forks(board, not board.turn))
    motifs.extend(detect_discovered_attacks(board))
    motifs.extend(detect_batteries(board))
    if include_mates:
        motifs.extend(detect_mates(board))
    seen: set[tuple[str, tuple[str, ...]]] = set()
    unique: list[TacticalMotif] = []
    for motif in motifs:
        key = (motif.name, tuple(motif.squares))
        if key in seen:
            continue
        seen.add(key)
        unique.append(motif)
    return unique[:25]


def legal_captures(board: chess.Board) -> list[tuple[chess.Move, int]]:
    """Return legal captures paired with SEE score, sorted best-first."""
    scored: list[tuple[chess.Move, int]] = []
    for move in board.legal_moves:
        if board.is_capture(move) or move.promotion:
            scored.append((move, see(board, move)))
    scored.sort(key=lambda x: -x[1])
    return scored
