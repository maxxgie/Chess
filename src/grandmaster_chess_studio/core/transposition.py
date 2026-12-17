"""Transposition table with depth-preferred replacement and PV move storage."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

EXACT = 0
LOWER = 1
UPPER = 2
MATE_SCORE = 100_000
MATE_THRESHOLD = 95_000


class Bound(IntEnum):
    EXACT = 0
    LOWER = 1
    UPPER = 2


@dataclass(slots=True)
class TTEntry:
    key: int
    depth: int
    score: int
    flag: int
    best_move_uci: str | None = None
    generation: int = 0


class TranspositionTable:
    """Fixed-size direct-mapped transposition table.

    The size is a power of two for fast masking. Replacement prefers deeper
    searches, and entries from a previous search generation are overwritten
    first to keep the table fresh during long sessions.
    """

    def __init__(self, size: int = 1 << 18) -> None:
        if size & (size - 1) != 0:
            raise ValueError("TranspositionTable size must be a power of two")
        self.mask = size - 1
        self.table: list[TTEntry | None] = [None] * size
        self.generation = 0
        self.hits = 0
        self.writes = 0

    def clear(self) -> None:
        self.table = [None] * (self.mask + 1)
        self.generation += 1
        self.hits = 0
        self.writes = 0

    def new_search(self) -> None:
        self.generation += 1

    def probe(self, key: int) -> TTEntry | None:
        entry = self.table[key & self.mask]
        if entry is not None and entry.key == key:
            self.hits += 1
            return entry
        return None

    def store(self, key: int, depth: int, score: int, flag: int, best_move_uci: str | None) -> None:
        idx = key & self.mask
        current = self.table[idx]
        if current is None or current.key != key or depth >= current.depth or current.generation != self.generation:
            self.table[idx] = TTEntry(key, depth, score, int(flag), best_move_uci, self.generation)
            self.writes += 1

    def best_move(self, key: int) -> str | None:
        entry = self.probe(key)
        return entry.best_move_uci if entry else None
