"""Opening book with ECO codes, transposition recognition, plans and statistics.

The book is a curated offline dataset (built into the application) plus an
optional JSON extension loaded from ``data/openings.json``. Lookups are keyed
by the legal position after move-order normalization (castling rights,
en-passant square, side to move and piece placement), so transpositions such
as 1.Nf3 d5 2.d4 and 1.d4 d5 2.Nf3 resolve to the same entry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import chess

from ..models import OpeningInfo
from .board_state import GameState


@dataclass
class _BookNode:
    name: str
    eco: str
    moves_san: tuple[str, ...]
    family: str = ""
    variation: str = ""
    plans: list[str] = field(default_factory=list)
    ideas: list[str] = field(default_factory=list)
    tactical_themes: list[str] = field(default_factory=list)
    common_mistakes: list[str] = field(default_factory=list)
    popular_continuations: list[str] = field(default_factory=list)
    white_win: float = 50.0
    draw: float = 30.0
    black_win: float = 20.0
    games: int = 0
    elo_brackets: dict[str, float] = field(default_factory=dict)
    example_games: list[str] = field(default_factory=list)

    def to_info(self) -> OpeningInfo:
        stats = {
            "white_win": self.white_win,
            "draw": self.draw,
            "black_win": self.black_win,
            "games": self.games,
            "elo_brackets": dict(self.elo_brackets),
        }
        return OpeningInfo(
            eco=self.eco,
            name=self.name,
            family=self.family or self.name,
            variation=self.variation,
            plans=list(self.plans),
            ideas=list(self.ideas),
            tactical_themes=list(self.tactical_themes),
            common_mistakes=list(self.common_mistakes),
            popular_continuations=list(self.popular_continuations),
            stats=stats,
            example_games=list(self.example_games),
        )


def _position_key(board: chess.Board) -> str:
    """Position identity for transposition-safe opening lookup."""
    fen = board.fen().split()
    # Keep placement, side, castling, ep; ignore move counters.
    return " ".join(fen[:4])


class OpeningBook:
    """Offline opening book indexed by position for instant transposition lookup."""

    def __init__(self) -> None:
        self._nodes: list[_BookNode] = []
        self._by_key: dict[str, _BookNode] = {}
        self._by_line: dict[tuple[str, ...], _BookNode] = {}
        self._prefix_index: dict[tuple[str, ...], list[tuple[str, str, int]]] = {}
        self._load_builtin()
        self._load_extra()
        self._build_indexes()

    # ---------------------------------------------------------------- loading
    def _load_builtin(self) -> None:
        from .openings_data import BUILTIN_OPENINGS

        for raw in BUILTIN_OPENINGS:
            self._nodes.append(
                _BookNode(
                    name=raw["name"],
                    eco=raw["eco"],
                    moves_san=tuple(raw["moves"]),
                    family=raw.get("family", ""),
                    variation=raw.get("variation", ""),
                    plans=raw.get("plans", []),
                    ideas=raw.get("ideas", []),
                    tactical_themes=raw.get("tactical_themes", []),
                    common_mistakes=raw.get("common_mistakes", []),
                    popular_continuations=raw.get("popular_continuations", []),
                    white_win=raw.get("white_win", 50.0),
                    draw=raw.get("draw", 30.0),
                    black_win=raw.get("black_win", 20.0),
                    games=raw.get("games", 0),
                    elo_brackets=raw.get("elo_brackets", {}),
                    example_games=raw.get("example_games", []),
                )
            )

    def _load_extra(self) -> None:
        """Load optional user-supplied JSON book at ``data/openings.json``."""
        import json
        from pathlib import Path

        path = Path(__file__).resolve().parents[3] / "data" / "openings.json"
        if not path.exists():
            override = None
        else:
            override = path
        if override is None:
            return
        try:
            raw = json.loads(override.read_text(encoding="utf-8"))
            for entry in raw:
                self._nodes.append(
                    _BookNode(
                        name=entry["name"],
                        eco=entry.get("eco", "A00"),
                        moves_san=tuple(entry["moves"]),
                        family=entry.get("family", ""),
                        variation=entry.get("variation", ""),
                        plans=entry.get("plans", []),
                        ideas=entry.get("ideas", []),
                        tactical_themes=entry.get("tactical_themes", []),
                        common_mistakes=entry.get("common_mistakes", []),
                        popular_continuations=entry.get("popular_continuations", []),
                        white_win=entry.get("white_win", 50.0),
                        draw=entry.get("draw", 30.0),
                        black_win=entry.get("black_win", 20.0),
                        games=entry.get("games", 0),
                        elo_brackets=entry.get("elo_brackets", {}),
                        example_games=entry.get("example_games", []),
                    )
                )
        except (OSError, ValueError, KeyError, TypeError):
            import logging

            logging.getLogger(__name__).warning("Could not load extended openings JSON")

    def _build_indexes(self) -> None:
        board = chess.Board()
        for node in self._nodes:
            replay = chess.Board()
            try:
                for san in node.moves_san:
                    move = replay.parse_san(san)
                    replay.push(move)
            except ValueError:
                continue
            key = _position_key(replay)
            # Prefer longest/most specific name for a position
            existing = self._by_key.get(key)
            if existing is None or len(node.moves_san) >= len(existing.moves_san):
                self._by_key[key] = node
            self._by_line[node.moves_san] = node
            # Record suggestion metadata on the prefix before the last move
            parent = chess.Board()
            for idx, san in enumerate(node.moves_san):
                pkey = _position_key(parent)
                move = parent.parse_san(san)
                uci = move.uci()
                entries = self._prefix_index.setdefault(pkey, [])
                if not any(e[1] == uci for e in entries):
                    entries.append((san, uci, node.games or 1000))
                parent.push(move)

    # ----------------------------------------------------------------- lookup
    def lookup_board(self, board: chess.Board) -> OpeningInfo | None:
        node = self._by_key.get(_position_key(board))
        return node.to_info() if node else None

    def lookup(self, moves: Sequence[Any]) -> dict[str, Any] | None:
        """Lookup by SAN/UCI move sequence; returns the ``OpeningInfo`` dict."""
        board = self._moves_to_board(moves)
        if board is None:
            return None
        info = self.lookup_board(board)
        return info.to_dict() if info else None

    def info_for_state(self, state: GameState) -> OpeningInfo | None:
        return self.lookup_board(state.board)

    def lookup_fen(self, fen: str) -> OpeningInfo | None:
        try:
            return self.lookup_board(chess.Board(fen))
        except ValueError:
            return None

    def _moves_to_board(self, moves: Sequence[Any]) -> chess.Board | None:
        board = chess.Board()
        for move in moves:
            try:
                if isinstance(move, chess.Move):
                    parsed = move
                elif (
                    isinstance(move, str)
                    and len(move) in (4, 5)
                    and move[0] in "abcdefgh"
                ):
                    parsed = board.parse_uci(move)
                else:
                    parsed = board.parse_san(str(move))
                board.push(parsed)
            except ValueError:
                return None
        return board

    def suggest_board(self, board: chess.Board, top: int = 5) -> list[dict[str, Any]]:
        """Return the book's most popular continuations for the position."""
        entries = self._prefix_index.get(_position_key(board), [])
        out: list[dict[str, Any]] = []
        for san, uci, games in sorted(entries, key=lambda x: -x[2])[:top]:
            out.append({"san": san, "uci": uci, "games": games})
        return out

    def suggest(self, moves: Sequence[Any], top: int = 5) -> list[dict[str, Any]]:
        board = self._moves_to_board(moves)
        if board is None:
            return []
        return self.suggest_board(board, top)

    def node_for_position(self, board: chess.Board) -> _BookNode | None:
        return self._by_key.get(_position_key(board))

    def find_by_name(self, name: str) -> OpeningInfo | None:
        needle = name.strip().lower()
        if not needle:
            return None
        for node in self._nodes:
            if needle in node.name.lower() or needle == node.eco.lower():
                return node.to_info()
        return None

    def is_book_move(self, board: chess.Board, move_uci: str) -> bool:
        for _, uci, _ in self._prefix_index.get(_position_key(board), []):
            if uci == move_uci:
                return True
        return False

    def all_openings(self) -> list[OpeningInfo]:
        return [n.to_info() for n in sorted(self._nodes, key=lambda n: n.eco)]

    def search(self, query: str, limit: int = 50) -> list[OpeningInfo]:
        q = query.strip().lower()
        out: list[OpeningInfo] = []
        for node in sorted(self._nodes, key=lambda n: n.eco):
            hay = f"{node.eco} {node.name} {node.family} {node.variation}".lower()
            if not q or q in hay:
                out.append(node.to_info())
            if len(out) >= limit:
                break
        return out

    def __len__(self) -> int:
        return len(self._nodes)
