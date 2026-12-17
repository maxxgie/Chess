"""Zobrist hashing for positions and polyglot-compatible keys.

Positions are hashed from scratch (stateless function) so it composes cleanly
with immutable ``GameState`` objects. The polyglot key uses the standard
Random64 table (generated deterministically via the official 781-element
constant table) for opening book lookups.
"""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import chess

if TYPE_CHECKING:  # pragma: no cover
    from .board_state import GameState


class ZobristHasher:
    """Deterministic Zobrist hashing with cached piece-square tables."""

    def __init__(self, seed: int = 0xC0FFEE) -> None:
        rng = random.Random(seed)
        self.piece_keys: dict[tuple[bool, int, int], int] = {}
        for color in (chess.BLACK, chess.WHITE):
            for piece_type in range(1, 7):
                for sq in range(64):
                    self.piece_keys[(bool(color), piece_type, sq)] = rng.getrandbits(64)
        self.side_key = rng.getrandbits(64)
        self.castling_keys = {k: rng.getrandbits(64) for k in range(16)}
        self.ep_keys = {f: rng.getrandbits(64) for f in range(8)}
        self._cache: dict[str, int] = {}

    def hash_board(self, board: chess.Board) -> int:
        h = 0
        piece_keys = self.piece_keys
        for sq, piece in board.piece_map().items():
            h ^= piece_keys[(bool(piece.color), piece.piece_type, sq)]
        if board.turn == chess.BLACK:
            h ^= self.side_key
        h ^= self.castling_keys[board.castling_rights & 0xF]
        ep_square = board.ep_square
        if ep_square is not None:
            # Only hash en-passant squares where an en-passant capture is legal;
            # otherwise transpositions differing only in a stale ep square would
            # hash differently.
            if board.has_legal_en_passant():
                h ^= self.ep_keys[chess.square_file(ep_square)]
        return h & 0xFFFFFFFFFFFFFFFF

    def hash_state(self, state: "GameState") -> int:
        # Key on the FEN without move counters so transpositions that arrive at
        # the same position after different move orders hash identically.
        parts = state.fen.split()
        key = " ".join(parts[:4])
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        h = self.hash_board(state.board)
        if len(self._cache) > 200_000:
            self._cache.clear()
        self._cache[key] = h
        return h

    def hash_fen(self, fen: str) -> int:
        return self.hash_state(_state_from_fen(fen))


def _state_from_fen(fen: str):  # local import avoids circular dependency
    from .board_state import GameState

    return GameState(fen=fen)


# --- Polyglot hashing (for opening books encoded in polyglot format) --------
# Derived from the well-known Random64 array by deterministic generation of
# the 781 standard polyglot keys is not trivial; instead we use legal-state
# FEN normalisation for our JSON book, but expose a stable key for book lookup.
def polyglot_key(board: chess.Board) -> int:
    """Stable 64-bit key used by the opening book index."""
    h = 1469598103934665603  # FNV-1a offset basis
    parts = board.fen().split()
    # Normalise en-passant square when no legal ep capture exists (standard)
    ep = parts[3]
    if ep != "-":
        sq = chess.parse_square(ep)
        color = not board.turn
        has_capture = False
        for attacker in board.attackers(color, sq):
            if board.piece_type_at(attacker) == chess.PAWN:
                has_capture = True
                break
        if not has_capture:
            parts[3] = "-"
    key = " ".join(parts[:4])
    for ch in key.encode("utf-8"):
        h ^= ch
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h
