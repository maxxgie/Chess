"""Chess knowledge base: searchable glossary of concepts, motifs, endgames and plans.

A lightweight offline encyclopedia that the AI coach, UI search boxes and
training modules query for definitions and explanations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class KnowledgeEntry:
    term: str
    category: str
    summary: str
    details: str = ""
    tips: tuple[str, ...] = field(default_factory=tuple)
    related: tuple[str, ...] = field(default_factory=tuple)


def _e(
    term: str,
    category: str,
    summary: str,
    details: str = "",
    tips: tuple[str, ...] = (),
    related: tuple[str, ...] = (),
) -> KnowledgeEntry:
    return KnowledgeEntry(term, category, summary, details, tips, related)


KNOWLEDGE_BASE: list[KnowledgeEntry] = [
    _e(
        "Pin",
        "Tactics",
        "An attack on a piece that cannot move because a more valuable piece (often the king) is behind it.",
        "Absolute pins are against the king and are illegal to break; relative pins are against a more valuable piece.",
        (
            "Look for pins against the king to win pieces.",
            "Unpin your own pieces with tempo.",
        ),
        ("Skewer", "Discovery"),
    ),
    _e(
        "Fork",
        "Tactics",
        "One piece attacks two or more enemy pieces at the same time.",
        "Knights fork especially well because they attack multiple squares and cannot be blocked.",
        ("Knights love forks on squares where the enemy king and a piece stand.",),
        ("Double attack", "Pin"),
    ),
    _e(
        "Skewer",
        "Tactics",
        "Like a pin in reverse: the more valuable piece is attacked first and must move, exposing the piece behind it.",
        "Rooks, bishops and queens deliver skewers along ranks, files and diagonals.",
        ("Scan lines through the enemy king or queen.",),
        ("Pin",),
    ),
    _e(
        "Discovery",
        "Tactics",
        "Moving one piece reveals an attack from another piece behind it.",
        "Discovered checks are extremely forcing because the opponent must answer the check.",
        (
            "Discovered checks often win material by moving the front piece with a threat.",
        ),
        ("Battery",),
    ),
    _e(
        "Double attack",
        "Tactics",
        "A move that creates two threats simultaneously, so the opponent can only answer one.",
        "Queen forks and knight forks are the common double attacks.",
        (),
        ("Fork",),
    ),
    _e(
        "Deflection",
        "Tactics",
        "Forcing a defender away from a key square or piece.",
        "Often done with checks or captures so the opponent has no time to reorganize.",
        (),
        ("Overloading", "Decoy"),
    ),
    _e(
        "Decoy",
        "Tactics",
        "Luring an enemy piece onto a square where it can be captured or mated.",
        "Sacrifices frequently act as decoys.",
        (),
        ("Deflection",),
    ),
    _e(
        "Overloading",
        "Tactics",
        "A defender is given more defensive tasks than it can handle.",
        "Attack a piece until the overloaded defender must abandon another.",
        (),
        ("Deflection",),
    ),
    _e(
        "Zwischenzug",
        "Tactics",
        "An in-between move that interrupts an expected capture sequence with a forcing threat.",
        "Also called the intermediate move.",
        (),
        ("Forced move",),
    ),
    _e(
        "Clearance",
        "Tactics",
        "Moving a piece off a line to free it for a stronger piece.",
        "Common on open files and diagonals.",
        (),
        ("Battery",),
    ),
    _e(
        "Interference",
        "Tactics",
        "Placing a piece on a square between an attacker and defender to break the defence.",
        "",
        (),
        ("Deflection",),
    ),
    _e(
        "Smothered mate",
        "Checkmate",
        "A mate delivered by a knight while the enemy king is surrounded by its own pieces.",
        "The classic pattern: Nf7+ Kg8 Nh6+ Kh8 Qg8+ Rxg8 Nf7#.",
        ("Watch for the queen sacrifice on g8 in the smothered pattern.",),
        ("Back-rank mate",),
    ),
    _e(
        "Back-rank mate",
        "Checkmate",
        "The enemy king is mated on its home rank because it is trapped by its own pawns.",
        "Create luft (a flight square) or active play to prevent it.",
        ("Creating a luft square is a common prophylactic measure.",),
        ("Battery",),
    ),
    _e(
        "Battery",
        "Strategy",
        "Two or three pieces doubled on the same line attack together.",
        "Queen and bishop on the b1-h7 diagonal is a classic attacking battery.",
        ("Batteries multiply force on a target file or diagonal.",),
        ("Discovery",),
    ),
    _e(
        "Windmill",
        "Tactics",
        "A repeated discovered check that wins material on both colours of squares.",
        "A rook and bishop (or queen) on adjacent lines create the windmill.",
        (),
        ("Discovery",),
    ),
    _e(
        "Mating net",
        "Checkmate",
        "A coordinated restriction of the enemy king's escape squares leading to mate.",
        "",
        (),
        ("Smothered mate", "Back-rank mate"),
    ),
    _e(
        "Perpetual check",
        "Defence",
        "A sequence of checks that cannot be escaped, forcing a draw.",
        "",
        (),
        ("Draw",),
    ),
    _e(
        "Zugzwang",
        "Endgame",
        "A position where the player to move must worsen their position because every move loses.",
        "",
        (),
        ("Opposition", "Triangulation"),
    ),
    _e(
        "Sacrifice",
        "Strategy",
        "Giving up material for a greater gain: a forced attack, promotion, or positional domination.",
        "Exchange sacrifice = giving a rook for a minor piece.",
        (),
        ("Decoy",),
    ),
    _e(
        "Prophylaxis",
        "Strategy",
        "Moves that prevent the opponent's plans before they can begin.",
        "Ask: what does my opponent want to play?",
        (),
        ("Plan",),
    ),
    _e(
        "Outpost",
        "Strategy",
        "A square (often for a knight) protected by a pawn and safe from enemy pawns.",
        "",
        (),
        ("Plan",),
    ),
    _e(
        "Passed pawn",
        "Endgame",
        "A pawn with no enemy pawns ahead on its file or adjacent files.",
        "The farther it advances, the more dangerous it becomes; rook behind it rules.",
        ("Put your rook behind a passed pawn.",),
        ("Lucena",),
    ),
    _e(
        "Opposition",
        "Endgame",
        "Kings face each other with one square between them; the player NOT to move has the advantage.",
        "It decides many king-and-pawn endings.",
        (),
        ("Triangulation", "Zugzwang"),
    ),
    _e(
        "Triangulation",
        "Endgame",
        "A king manoeuvre using three squares to lose a tempo and force zugzwang.",
        "",
        (),
        ("Opposition",),
    ),
    _e(
        "Lucena",
        "Endgame",
        "The winning rook ending technique: build a bridge for the king by placing the rook on the 4th rank.",
        "",
        (),
        ("Philidor", "Passed pawn"),
    ),
    _e(
        "Philidor",
        "Endgame",
        "The drawing rook ending defence: keep the rook on the third rank and check from behind.",
        "",
        (),
        ("Lucena",),
    ),
    _e(
        "Fortress",
        "Endgame",
        "A defensive setup that cannot be broken down, securing a draw despite material deficit.",
        "",
        (),
        ("Zugzwang",),
    ),
    _e(
        "Wrong bishop",
        "Endgame",
        "A bishop that does not control the promotion square of the rook pawn, so the position is drawn.",
        "",
        (),
        ("Passed pawn",),
    ),
    _e(
        "Pawn race",
        "Endgame",
        "Both sides advance passed pawns; calculate tempi exactly to see who queens first.",
        "",
        (),
        ("Passed pawn",),
    ),
    _e(
        "Isolated pawn",
        "Strategy",
        "A pawn with no friendly pawns on adjacent files; a weakness if it cannot advance.",
        "",
        (),
        ("Pawn structure",),
    ),
    _e(
        "Doubled pawns",
        "Strategy",
        "Two friendly pawns on the same file; they cannot defend each other and reduce mobility.",
        "",
        (),
        ("Isolated pawn",),
    ),
    _e(
        "Backward pawn",
        "Strategy",
        "A pawn that lags behind its neighbours and cannot be defended by another pawn.",
        "",
        (),
        ("Isolated pawn",),
    ),
    _e(
        "Pawn structure",
        "Strategy",
        "The arrangement of pawns that dictates long-term plans for both sides.",
        "",
        (),
        ("Isolated pawn", "Doubled pawns", "Backward pawn"),
    ),
    _e(
        "Bishop pair",
        "Strategy",
        "Having both bishops; an advantage in open positions because they cover different diagonals.",
        "",
        (),
        ("Plan",),
    ),
    _e(
        "Plan",
        "Strategy",
        "A strategic idea: improve the worst piece, attack the king, expand on a flank.",
        "",
        (),
        ("Prophylaxis", "Pawn structure"),
    ),
    _e(
        "Tempo",
        "Strategy",
        "One move counted as time; losing a tempo means wasting a move.",
        "",
        (),
        ("Zugzwang",),
    ),
    _e(
        "Development",
        "Opening",
        "Bringing pieces from their starting squares to active squares and castling early.",
        "",
        (),
        ("Center control",),
    ),
    _e(
        "Center control",
        "Opening",
        "Occupying and attacking the central squares d4, e4, d5, e5.",
        "",
        (),
        ("Development",),
    ),
    _e(
        "Draw",
        "Rules",
        "A drawn game: stalemate, insufficient material, threefold repetition, fifty-move rule or agreement.",
        "",
        (),
        ("Perpetual check",),
    ),
]


class KnowledgeBase:
    """Searchable wrapper over the glossary entries."""

    def __init__(self, entries: Iterable[KnowledgeEntry] | None = None) -> None:
        self.entries = list(entries or KNOWLEDGE_BASE)
        self._by_term = {e.term.lower(): e for e in self.entries}

    def get(self, term: str) -> KnowledgeEntry | None:
        return self._by_term.get(term.strip().lower())

    def search(self, query: str, limit: int = 20) -> list[KnowledgeEntry]:
        q = query.strip().lower()
        if not q:
            return self.entries[:limit]
        hits: list[tuple[int, KnowledgeEntry]] = []
        for e in self.entries:
            hay = f"{e.term} {e.category} {e.summary} {e.details}".lower()
            if q in hay:
                score = 0 if e.term.lower().startswith(q) else 1
                hits.append((score, e))
        hits.sort(key=lambda x: (x[0], x[1].term))
        return [e for _, e in hits[:limit]]

    def categories(self) -> list[str]:
        return sorted({e.category for e in self.entries})

    def explain(self, term: str) -> str:
        entry = self.get(term)
        if entry is None:
            matches = self.search(term, limit=1)
            if not matches:
                return f"No entry found for '{term}'."
            entry = matches[0]
        parts = [f"{entry.term} ({entry.category}): {entry.summary}"]
        if entry.details:
            parts.append(entry.details)
        if entry.tips:
            parts.append("Tips: " + " ".join(entry.tips))
        if entry.related:
            parts.append("Related: " + ", ".join(entry.related) + ".")
        return " ".join(parts)

    def __len__(self) -> int:
        return len(self.entries)
