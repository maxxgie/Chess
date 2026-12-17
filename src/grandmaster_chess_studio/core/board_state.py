"""Board state facade and efficient perft move-generation validation."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Iterable

import chess

from ..models import GameResult
from . import rules


# Reference perft counts for standard test positions (Stockfish / CPW suite).
PERFT_SUITE: list[tuple[str, str, list[int]]] = [
    (
        "startpos",
        chess.STARTING_FEN,
        [20, 400, 8902, 197281, 4865609],
    ),
    (
        "kiwipete",
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        [48, 2039, 97862, 4085603],
    ),
    (
        "position3",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        [14, 191, 2812, 43238, 674624],
    ),
    (
        "position4",
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        [6, 264, 9467, 422333],
    ),
    (
        "position5",
        "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
        [44, 1486, 62379, 2103487],
    ),
    (
        "position6",
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
        [46, 2079, 89890, 3894594],
    ),
]


def perft(board: chess.Board, depth: int) -> int:
    """Count leaf nodes at ``depth`` using the legal move generator."""
    if depth <= 0:
        return 1
    moves = board.legal_moves
    if depth == 1:
        count = 0
        for _ in moves:
            count += 1
        return count
    total = 0
    for move in moves:
        board.push(move)
        total += perft(board, depth - 1)
        board.pop()
    return total


def perft_divide(board: chess.Board, depth: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for move in board.legal_moves:
        board.push(move)
        counts[move.uci()] = perft(board, depth - 1)
        board.pop()
    return counts


@dataclass(slots=True)
class PerftResult:
    name: str
    depth: int
    nodes: int
    expected: int
    elapsed_s: float
    correct: bool

    @property
    def nps(self) -> int:
        return int(self.nodes / self.elapsed_s) if self.elapsed_s > 0 else 0


class GameState:
    """Immutable-friendly wrapper around a python-chess ``Board``.

    Every mutation returns a new ``GameState`` so analysis threads, replay
    timelines and variation trees can safely share states.
    """

    __slots__ = ("board",)

    def __init__(
        self, fen: str | None = None, board: chess.Board | None = None
    ) -> None:
        if board is not None:
            self.board = board.copy(stack=True)
        elif fen:
            self.board = chess.Board(fen)
        else:
            self.board = chess.Board()

    @classmethod
    def from_fen(cls, fen: str) -> "GameState":
        return cls(fen=fen)

    @classmethod
    def from_uci_list(
        cls, uci_moves: Iterable[str], start_fen: str | None = None
    ) -> "GameState":
        state = cls(fen=start_fen) if start_fen else cls()
        for uci in uci_moves:
            state = state.make_move(uci)
        return state

    def copy(self) -> "GameState":
        return GameState(board=self.board)

    @property
    def fen(self) -> str:
        return self.board.fen()

    @property
    def epd(self) -> str:
        return self.board.epd()

    @property
    def turn(self) -> str:
        return "white" if self.board.turn == chess.WHITE else "black"

    @property
    def turn_color(self) -> chess.Color:
        return self.board.turn

    @property
    def fullmove_number(self) -> int:
        return self.board.fullmove_number

    @property
    def halfmove_clock(self) -> int:
        return self.board.halfmove_clock

    @property
    def ply(self) -> int:
        return len(self.board.move_stack)

    @property
    def move_stack(self) -> list[chess.Move]:
        return list(self.board.move_stack)

    @property
    def is_check(self) -> bool:
        return self.board.is_check()

    @property
    def is_checkmate(self) -> bool:
        return self.board.is_checkmate()

    @property
    def is_stalemate(self) -> bool:
        return self.board.is_stalemate()

    @property
    def is_game_over(self) -> bool:
        return self.board.is_game_over(claim_draw=True)

    def status(self) -> tuple[str, str]:
        return rules.game_status(self.board)

    def result(self, resign_color: bool | None = None) -> GameResult:
        return rules.result_from_board(self.board, resign_color)

    def legal_moves(self) -> list[chess.Move]:
        return list(self.board.legal_moves)

    def legal_move_infos(self) -> list[rules.MoveInfo]:
        return rules.legal_move_infos(self.board)

    def legal_uci(self) -> set[str]:
        return {m.uci() for m in self.board.legal_moves}

    def is_legal(self, move: str | chess.Move) -> bool:
        try:
            rules.parse_move(self.board, move)
            return True
        except ValueError:
            return False

    def parse_move(self, move: str | chess.Move) -> chess.Move:
        return rules.parse_move(self.board, move)

    def make_move(self, move: str | chess.Move) -> "GameState":
        mv = self.parse_move(move)
        nxt = self.board.copy(stack=True)
        nxt.push(mv)
        return GameState(board=nxt)

    def push(self, move: str | chess.Move) -> None:
        self.board.push(self.parse_move(move))

    def pop(self) -> chess.Move | None:
        return self.board.pop() if self.board.move_stack else None

    def san(self, move: str | chess.Move) -> str:
        mv = self.parse_move(move)
        return self.board.san(mv)

    def uci_stack(self) -> list[str]:
        return [m.uci() for m in self.board.move_stack]

    def san_stack(self) -> list[str]:
        """Return the SAN of every move in the game history."""
        # Start from the game's initial position, not the current one.
        out: list[str] = []
        if not self.board.move_stack:
            return out
        root = self.board.root()
        replay = chess.Board(root.fen())
        for move in self.board.move_stack:
            out.append(replay.san(move))
            replay.push(move)
        return out

    def piece_map(self) -> dict[str, str]:
        return {
            chess.square_name(sq): piece.symbol()
            for sq, piece in self.board.piece_map().items()
        }

    def piece_at(self, square: str) -> chess.Piece | None:
        return self.board.piece_at(chess.parse_square(square))

    def side_to_move(self) -> str:
        return self.turn

    def check_status(self, move: str | chess.Move) -> tuple[bool, bool, bool]:
        """Return ``(is_check, is_checkmate, is_stalemate)`` after a move."""
        nxt = self.make_move(move)
        return nxt.is_check, nxt.is_checkmate, nxt.is_stalemate

    def material_balance(self) -> int:
        return rules.material_balance(self.board)

    def attackers(self, square: int, color: bool) -> list[int]:
        return list(self.board.attackers(color, square))

    def to_chess(self) -> chess.Board:
        return self.board.copy(stack=True)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GameState):
            return NotImplemented
        return self.fen == other.fen and self.uci_stack() == other.uci_stack()

    def __hash__(self) -> int:
        return hash((self.fen, tuple(self.uci_stack())))

    def __repr__(self) -> str:
        return f"GameState(fen={self.fen!r}, ply={self.ply}, turn={self.turn})"

    def to_dict(self) -> dict[str, Any]:
        status_code, status_text = self.status()
        return {
            "fen": self.fen,
            "turn": self.turn,
            "fullmove": self.fullmove_number,
            "halfmove": self.halfmove_clock,
            "check": self.is_check,
            "status": status_code,
            "status_text": status_text,
            "legal_moves": sorted(self.legal_uci()),
        }


def validate_perft(depths: int | None = None) -> list[PerftResult]:
    """Run the reference perft suite; useful for tests and CLI QA."""
    results: list[PerftResult] = []
    for name, fen, expected_list in PERFT_SUITE:
        board = chess.Board(fen)
        for depth, expected in enumerate(expected_list, start=1):
            if depths is not None and depth > depths:
                break
            start = time.perf_counter()
            nodes = perft(board, depth)
            elapsed = time.perf_counter() - start
            results.append(
                PerftResult(name, depth, nodes, expected, elapsed, nodes == expected)
            )
    return results


if __name__ == "__main__":  # pragma: no cover
    for r in validate_perft(depths=3):
        print(
            f"{r.name:10s} d{r.depth}: {r.nodes:>9d} {'OK' if r.correct else 'FAIL'} "
            f"({r.nps:,} nps)"
        )
