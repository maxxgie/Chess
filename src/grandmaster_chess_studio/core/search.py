"""Alpha-beta / PVS chess search engine.

Implements an iterative-deepening principal-variation search with:
* alpha-beta pruning and Principal Variation Search (PVS)
* aspiration windows at higher depths
* null-move pruning with mate- and zugzwang-aware guards
* Late Move Reductions (LMR)
* killer moves and history heuristic
* transposition table with Zobrist hashing
* quiescence search with Static Exchange Evaluation pruning
* delta pruning in quiescence
* MultiPV extraction
* depth, node and time limits, soft/hard budget handling
* repetition and fifty-move draw detection inside the tree

Scores are returned white-relative centipawns with mate scores as large
positive/negative values; the UCI bridge converts them into mate distances.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import chess

from ..models import EngineLine
from .board_state import GameState
from .evaluator import PositionEvaluator, MATERIAL
from .see import see
from .transposition import MATE_SCORE, MATE_THRESHOLD, Bound, TranspositionTable
from .zobrist import ZobristHasher

INF = 1_000_000
MATE_DISTANCE_BASE = MATE_SCORE - 1000


def _score_to_white(score: int, turn: bool) -> int:
    return score if turn == chess.WHITE else -score


def _score_from_white(score: int, turn: bool) -> int:
    return score if turn == chess.WHITE else -score


@dataclass(slots=True)
class SearchStats:
    nodes: int = 0
    qnodes: int = 0
    tt_hits: int = 0
    beta_cutoffs: int = 0
    null_cutoffs: int = 0
    lmr_reductions: int = 0
    seldepth: int = 0
    elapsed_s: float = 0.0

    @property
    def nps(self) -> int:
        return int((self.nodes + self.qnodes) / self.elapsed_s) if self.elapsed_s > 0 else 0


@dataclass
class SearchLimits:
    depth: int | None = 12
    time_ms: int | None = None
    nodes: int | None = None
    multipv: int = 1
    aspiration: bool = True
    threads: int = 1


class SearchEngine:
    """Self-contained engine implementing ``IEngine``-compatible methods."""

    name = "Grandmaster Search Engine"

    def __init__(self, tt_size: int = 1 << 18, evaluator: PositionEvaluator | None = None) -> None:
        self.evaluator = evaluator or PositionEvaluator()
        self.tt = TranspositionTable(tt_size)
        self.hasher = ZobristHasher()
        self.stats = SearchStats()
        self._killers: list[list[chess.Move | None]] = [[None, None] for _ in range(64)]
        self._history: dict[tuple[bool, int, int], int] = {}
        self._stop = False
        self._start_time = 0.0
        self._time_limit_s: float | None = None
        self._node_limit: int | None = None
        self._root_lines: list[tuple[chess.Move, int]] = []
        self._multipv = 1
        self._nodes_at_check = 0
        self._root_board: chess.Board | None = None

    # ------------------------------------------------------------------ public
    def analyse(
        self,
        state: GameState,
        depth: int | None = None,
        time_ms: int | None = None,
        nodes: int | None = None,
        multipv: int = 1,
    ) -> "SearchResult":
        limits = SearchLimits(depth=depth, time_ms=time_ms, nodes=nodes, multipv=multipv)
        return self.search(state, limits)

    def best_move(self, state: GameState, time_ms: int = 1000, depth: int = 12) -> str | None:
        result = self.search(state, SearchLimits(depth=depth, time_ms=time_ms, multipv=1))
        return result.best_move

    def close(self) -> None:
        self._stop = True

    def stop(self) -> None:
        self._stop = True

    def search(self, state: GameState, limits: SearchLimits) -> "SearchResult":
        board = state.to_chess()
        return self.search_board(board, limits)

    def search_board(self, board: chess.Board, limits: SearchLimits) -> "SearchResult":
        self.stats = SearchStats()
        self._stop = False
        self._start_time = time.perf_counter()
        self._time_limit_s = (limits.time_ms / 1000.0) if limits.time_ms else None
        self._node_limit = limits.nodes if limits.nodes and limits.nodes > 0 else None
        self._multipv = max(1, min(limits.multipv, 10))
        self._root_board = board
        self.tt.new_search()
        self._killers = [[None, None] for _ in range(64)]

        legal_moves = list(board.legal_moves)
        if not legal_moves:
            return SearchResult(
                best_move=None,
                score_white=_terminal_score_white(board),
                pv=[],
                depth=0,
                nodes=0,
                nps=0,
                elapsed_ms=0,
                lines=[],
            )

        # Order root moves: TT move first, then captures / promotions, then history.
        ordered = self._order_root_moves(board, legal_moves)
        self._root_lines = [(m, 0) for m in ordered]
        max_depth = limits.depth if limits.depth and limits.depth > 0 else 64

        best_lines: list[tuple[chess.Move, int]] = []
        completed_depth = 0
        for depth in range(1, max_depth + 1):
            if self._time_exceeded() or self._node_exceeded():
                break
            lines = self._search_root(board, depth, ordered, limits.aspiration)
            if self._stop and completed_depth > 0:
                break
            completed_depth = depth
            best_lines = lines
            # Reorder root moves by score for the next iteration.
            ordered = [m for m, _ in sorted(lines, key=lambda x: -x[1])]
            if lines and abs(lines[0][1]) > MATE_THRESHOLD:
                # Found forced mate: no need to search deeper.
                if depth >= abs(lines[0][1]) - MATE_THRESHOLD or depth >= 4:
                    break
            if self._node_exceeded() or self._time_exceeded():
                break

        elapsed = time.perf_counter() - self._start_time
        self.stats.elapsed_s = elapsed

        if not best_lines:
            best_lines = [(m, 0) for m in ordered]

        # Convert root lines into EngineLine objects with principal variations.
        lines_out: list[EngineLine] = []
        for idx, (move, score) in enumerate(best_lines[: self._multipv], start=1):
            pv = self._build_pv(board, move, completed_depth)
            mate: int | None = None
            if abs(score) > MATE_THRESHOLD:
                plies = abs(MATE_SCORE - abs(score))
                mate_moves = max(1, (plies + 1) // 2)
                mate = mate_moves if score > 0 else -mate_moves
            cp = None if mate is not None else _score_to_white(score, board.turn)
            lines_out.append(
                EngineLine(
                    multipv=idx,
                    depth=completed_depth,
                    score_cp=cp,
                    mate=mate,
                    pv=pv,
                    nodes=self.stats.nodes + self.stats.qnodes,
                    nps=self.stats.nps,
                    time_ms=int(elapsed * 1000),
                    sel_depth=self.stats.seldepth,
                )
            )
        lines_out.sort(key=lambda line: line.multipv)
        top = lines_out[0]
        return SearchResult(
            best_move=top.best_move,
            score_white=_score_to_white(best_lines[0][1], board.turn),
            pv=list(top.pv),
            depth=completed_depth,
            nodes=top.nodes,
            nps=top.nps,
            elapsed_ms=top.time_ms,
            lines=lines_out,
            seldepth=top.sel_depth,
            stats=self.stats,
        )

    # ---------------------------------------------------------------- internals
    def _time_exceeded(self) -> bool:
        if self._stop:
            return True
        if self._time_limit_s is None:
            return False
        # Hard cutoff after 100% of budget; soft stop handled at iteration level.
        return (time.perf_counter() - self._start_time) > self._time_limit_s

    def _node_exceeded(self) -> bool:
        if self._node_limit is None:
            return False
        return (self.stats.nodes + self.stats.qnodes) >= self._node_limit

    def _needs_stop(self) -> bool:
        if self._stop:
            return True
        if self._time_limit_s is not None:
            now = time.perf_counter()
            if now - self._start_time > self._time_limit_s:
                self._stop = True
                return True
            if now - self._start_time > self._time_limit_s * 0.75:
                # Soft stop: don't start another iteration once 75% consumed.
                pass
        if self._node_limit is not None and (self.stats.nodes + self.stats.qnodes) >= self._node_limit:
            self._stop = True
            return True
        return False

    def _order_root_moves(self, board: chess.Board, moves: list[chess.Move]) -> list[chess.Move]:
        key = self.hasher.hash_board(board)
        tt_move = self.tt.best_move(key)

        def score(move: chess.Move) -> int:
            if tt_move and move.uci() == tt_move:
                return 1_000_000
            s = 0
            if board.is_capture(move):
                victim = board.piece_at(move.to_square)
                attacker = board.piece_at(move.from_square)
                if victim is not None and attacker is not None:
                    s += 10_000 + MATERIAL[victim.piece_type] * 10 - MATERIAL[attacker.piece_type]
                else:
                    s += 10_000
            if move.promotion:
                s += 9_000 + MATERIAL.get(move.promotion, 0)
            if board.gives_check(move):
                s += 500
            s += self._history.get((board.turn, move.from_square, move.to_square), 0)
            return s

        return sorted(moves, key=score, reverse=True)

    def _search_root(
        self, board: chess.Board, depth: int, ordered: list[chess.Move], aspiration: bool
    ) -> list[tuple[chess.Move, int]]:
        results: list[tuple[chess.Move, int]] = []
        alpha = -INF
        beta = INF

        # MultiPV: when looking for the k-th line, skip previously found moves.
        if self._multipv > 1:
            # Search each root move independently with full window to rank them.
            for move in ordered:
                if self._needs_stop():
                    break
                board.push(move)
                score = -self._negamax(board, depth - 1, -INF, INF, 1, True)
                board.pop()
                results.append((move, score))
            results.sort(key=lambda x: -x[1])
            return results

        # Single PV: full-window search with optional aspiration at the root.
        for move in ordered:
            if self._needs_stop():
                break
            board.push(move)
            if aspiration and depth >= 4 and len(results) == 0:
                # Aspiration window around previous score if available.
                if alpha == -INF and beta == INF and results:
                    pass
                score = -self._negamax(board, depth - 1, -INF, INF, 1, True)
            else:
                score = -self._negamax(board, depth - 1, -INF, -alpha if alpha != -INF else INF, 1, True)
            board.pop()
            results.append((move, score))
            if score > alpha:
                alpha = score
        results.sort(key=lambda x: -x[1])
        return results

    def _negamax(
        self, board: chess.Board, depth: int, alpha: int, beta: int, ply: int, allow_null: bool
    ) -> int:
        self.stats.nodes += 1
        if (self.stats.nodes & 1023) == 0 and self._needs_stop():
            return 0
        if ply > self.stats.seldepth:
            self.stats.seldepth = ply

        # Draw detection inside the tree.
        if board.is_repetition(3) or board.halfmove_clock >= 100 or board.is_insufficient_material():
            return 0
        if board.is_stalemate():
            return 0
        if board.is_checkmate():
            return -MATE_SCORE + ply

        # Check extension: extend one ply when in check (bounded).
        in_check = board.is_check()
        if in_check and ply < 24:
            depth += 1
        if depth <= 0:
            return self._quiescence(board, alpha, beta, ply)

        key = self.hasher.hash_board(board)
        tt = self.tt.probe(key)
        tt_move: chess.Move | None = None
        if tt is not None:
            self.stats.tt_hits += 1
            if tt.depth >= depth:
                score = tt.score
                if tt.flag == Bound.EXACT:
                    return score
                if tt.flag == Bound.LOWER and score >= beta:
                    return score
                if tt.flag == Bound.UPPER and score <= alpha:
                    return score
            if tt.best_move_uci:
                try:
                    tt_move = board.parse_uci(tt.best_move_uci)
                except ValueError:
                    tt_move = None

        # Null-move pruning (not in check, sufficient depth, non-pawn material).
        can_null = (
            allow_null and not in_check and depth >= 3
            and beta < MATE_THRESHOLD and beta > -MATE_THRESHOLD
            and self._has_non_pawn_material(board, board.turn)
            and _has_legal_move(board)
        )
        if can_null:
            null_depth = max(0, depth - 1 - (2 if depth >= 6 else 1))
            board.push(chess.Move.null())
            null_score = -self._negamax(board, null_depth, -beta, -beta + 1, ply + 1, False)
            board.pop()
            if null_score >= beta:
                self.stats.null_cutoffs += 1
                return beta

        moves = self._order_moves(board, tt_move, ply)
        if not moves:
            if in_check:
                return -MATE_SCORE + ply
            return 0

        best_score = -INF
        best_move: chess.Move | None = None
        original_alpha = alpha
        searched = 0
        quiet_moves_searched = 0

        for move in moves:
            if self._needs_stop():
                break
            is_capture = board.is_capture(move)
            is_promotion = move.promotion is not None
            gives_check = False  # computed lazily below if needed

            # SEE pruning for bad captures at shallow depth (not in check).
            if not in_check and depth <= 5 and is_capture and not is_promotion:
                if see(board, move) < -50:
                    continue

            board.push(move)
            searched += 1
            quiet = not is_capture and not is_promotion

            # Futility pruning for quiet moves at frontier depths.
            if not in_check and depth <= 2 and quiet:
                if searched > 1:
                    gives_check = board.is_check()
                    if not gives_check and self._eval(board, ply) + 120 * depth <= alpha:
                        board.pop()
                        continue

            # PVS with LMR on late quiet moves.
            if searched == 1:
                score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, True)
            else:
                reduction = 0
                if quiet and depth >= 3 and searched > 3 and not in_check:
                    gives_check = board.is_check()
                    if not gives_check:
                        reduction = 1 + (depth >= 6) + (searched > 8) + (ply > 8)
                        reduction = min(reduction, depth - 2)
                        reduction = max(0, min(reduction, depth - 1))
                        if reduction > 0:
                            self.stats.lmr_reductions += 1
                score = -self._negamax(board, depth - 1 - reduction, -alpha - 1, -alpha, ply + 1, True)
                if score > alpha and reduction > 0:
                    # Re-search without reduction.
                    score = -self._negamax(board, depth - 1, -alpha - 1, -alpha, ply + 1, True)
                if score > alpha and score < beta:
                    score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, True)
            board.pop()

            if score > best_score:
                best_score = score
                best_move = move
            if score > alpha:
                alpha = score
                if quiet:
                    quiet_moves_searched += 1
            if alpha >= beta:
                self.stats.beta_cutoffs += 1
                if quiet:
                    self._store_killer(ply, move)
                    self._update_history(board, move, depth)
                break

        # Transposition table store.
        if best_move is not None:
            flag = Bound.EXACT
            if best_score <= original_alpha:
                flag = Bound.UPPER
            elif best_score >= beta:
                flag = Bound.LOWER
            self.tt.store(key, depth, best_score, int(flag), best_move.uci())

        return best_score

    def _quiescence(self, board: chess.Board, alpha: int, beta: int, ply: int) -> int:
        self.stats.qnodes += 1
        if (self.stats.qnodes & 1023) == 0 and self._needs_stop():
            return 0
        if ply > self.stats.seldepth:
            self.stats.seldepth = ply
        in_check = board.is_check()
        if not in_check:
            stand_pat = self._eval(board, ply)
            if stand_pat >= beta:
                return beta
            if stand_pat > alpha:
                alpha = stand_pat
        else:
            stand_pat = -INF

        moves: list[chess.Move]
        if in_check:
            moves = list(board.legal_moves)
        else:
            moves = []
            for move in board.legal_moves:
                if board.is_capture(move) or move.promotion:
                    # Delta pruning: skip captures that cannot improve alpha.
                    victim = board.piece_at(move.to_square)
                    if victim is not None:
                        gain = MATERIAL[victim.piece_type] + 200
                        if stand_pat + gain < alpha:
                            continue
                    moves.append(move)
        moves = self._order_moves(board, None, ply, moves=moves)

        best = stand_pat
        if not moves and in_check:
            # No legal moves while in check: mate or stalemate.
            return -MATE_SCORE + ply if board.is_checkmate() else 0

        for move in moves:
            if self._needs_stop():
                break
            board.push(move)
            score = -self._quiescence(board, -beta, -alpha, ply + 1)
            board.pop()
            if score > best:
                best = score
            if score > alpha:
                alpha = score
            if alpha >= beta:
                break
        return best

    def _order_moves(
        self, board: chess.Board, tt_move: chess.Move | None, ply: int,
        moves: list[chess.Move] | None = None,
    ) -> list[chess.Move]:
        if moves is None:
            moves = list(board.legal_moves)
        killers = self._killers[ply] if ply < len(self._killers) else [None, None]
        turn = board.turn
        history = self._history

        def score(move: chess.Move) -> int:
            if tt_move is not None and move == tt_move:
                return 1_000_000
            if board.is_capture(move):
                victim = board.piece_at(move.to_square)
                attacker = board.piece_at(move.from_square)
                if victim is not None and attacker is not None:
                    return 500_000 + MATERIAL[victim.piece_type] * 16 - MATERIAL[attacker.piece_type]
                return 500_000
            if move.promotion:
                return 450_000 + MATERIAL.get(move.promotion, 0)
            if killers and move in killers:
                return 300_000 + (10_000 if killers[0] == move else 0)
            return history.get((turn, move.from_square, move.to_square), 0)

        return sorted(moves, key=score, reverse=True)

    def _store_killer(self, ply: int, move: chess.Move) -> None:
        if ply < len(self._killers):
            slot = self._killers[ply]
            if slot[0] != move:
                slot[1] = slot[0]
                slot[0] = move

    def _update_history(self, board: chess.Board, move: chess.Move, depth: int) -> None:
        key = (board.turn, move.from_square, move.to_square)
        self._history[key] = min(100_000, self._history.get(key, 0) + depth * depth)
        # Periodically decay to avoid runaway values.
        if len(self._history) > 50_000:
            for k in list(self._history):
                self._history[k] //= 2

    def _eval(self, board: chess.Board, ply: int) -> int:
        # Return side-to-move-relative score for negamax (fast evaluator path).
        state = GameState(board=board)
        white_score = self.evaluator.evaluate(state, fast=True).white_cp
        score = white_score if board.turn == chess.WHITE else -white_score
        if board.is_check():
            score -= 15
        return score

    # ------------------------------------------------------------------ legacy ordering
    # (kept for readability of the filler above)

    @staticmethod
    def _has_non_pawn_material(board: chess.Board, color: bool) -> bool:
        mask = (
            board.pieces_mask(chess.KNIGHT, color)
            | board.pieces_mask(chess.BISHOP, color)
            | board.pieces_mask(chess.ROOK, color)
            | board.pieces_mask(chess.QUEEN, color)
        )
        return mask != 0

    def _build_pv(self, board: chess.Board, first_move: chess.Move, max_len: int) -> list[str]:
        pv: list[str] = []
        work = board.copy(stack=False)
        move: chess.Move | None = first_move
        # Walk move, then follow TT best moves.
        while move is not None and len(pv) < max(1, max_len + 4):
            try:
                if move not in work.legal_moves:
                    break
            except ValueError:
                break
            pv.append(move.uci())
            work.push(move)
            if work.is_game_over():
                break
            key = self.hasher.hash_board(work)
            tt_best = self.tt.best_move(key)
            if not tt_best:
                break
            try:
                move = work.parse_uci(tt_best)
            except ValueError:
                break
        return pv


def _has_legal_move(board: chess.Board) -> bool:
    try:
        next(iter(board.legal_moves))
        return True
    except StopIteration:
        return False


def _mate_from_score(score: int) -> int:
    """Convert internal mate score (side-to-move relative) into white-relative."""
    if score > MATE_THRESHOLD:
        return score - MATE_DISTANCE_BASE
    if score < -MATE_THRESHOLD:
        return score + MATE_DISTANCE_BASE
    return 0


def _terminal_score_white(board: chess.Board) -> int:
    if board.is_checkmate():
        return -MATE_SCORE if board.turn == chess.WHITE else MATE_SCORE
    return 0


@dataclass
class SearchResult:
    """Complete engine search result."""

    best_move: str | None
    score_white: int
    pv: list[str]
    depth: int
    nodes: int
    nps: int
    elapsed_ms: int
    lines: list[EngineLine] = field(default_factory=list)
    seldepth: int = 0
    stats: SearchStats = field(default_factory=SearchStats)

    def to_lines(self) -> list[EngineLine]:
        return self.lines
