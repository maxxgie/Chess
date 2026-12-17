"""Opening preparation and repertoire intelligence.

Builds and manages personal repertoires (trees of moves for a colour), detects
where a player deviates from their repertoire, compares repertoire moves with
the engine's recommendations, and reports strengths/weaknesses per opening.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import chess

from ..models import OpeningInfo
from .board_state import GameState
from .engine_service import EngineService
from .openings import OpeningBook


@dataclass
class RepertoireNode:
    id: int | None = None
    ply: int = 0
    move_uci: str = ""
    move_san: str = ""
    comment: str = ""
    parent_id: int | None = None
    children: list["RepertoireNode"] = field(default_factory=list)
    is_main: bool = True


@dataclass
class OpeningGap:
    fen: str
    ply: int
    played_move: str
    suggested_move: str
    opening_name: str = ""
    reason: str = ""


class Repertoire:
    """In-memory tree of opening moves for one side."""

    def __init__(self, name: str, side: str = "white", description: str = "") -> None:
        self.id: int | None = None
        self.name = name
        self.side = side
        self.description = description
        self.root = RepertoireNode(ply=0)

    # ---------------------------------------------------------------- building
    def add_line(
        self,
        moves_uci: list[str],
        moves_san: list[str] | None = None,
        comment: str = "",
    ) -> RepertoireNode:
        node = self.root
        for idx, uci in enumerate(moves_uci):
            found = next((c for c in node.children if c.move_uci == uci), None)
            if found is None:
                san = moves_san[idx] if moves_san and idx < len(moves_san) else ""
                found = RepertoireNode(
                    ply=node.ply + 1,
                    move_uci=uci,
                    move_san=san,
                    parent_id=node.id,
                )
                node.children.append(found)
            node = found
        if comment:
            node.comment = comment
        return node

    def lines(self) -> list[list[str]]:
        out: list[list[str]] = []

        def walk(node: RepertoireNode, path: list[str]) -> None:
            if not node.children and path:
                out.append(list(path))
                return
            for child in node.children:
                walk(child, path + [child.move_uci])

        walk(self.root, [])
        return out

    def all_moves_at(self, uci_prefix: list[str]) -> list[str]:
        node = self.root
        for uci in uci_prefix:
            node = next((c for c in node.children if c.move_uci == uci), None)  # type: ignore[assignment]
            if node is None:
                return []
        return [c.move_uci for c in node.children]

    def contains(self, uci_line: list[str]) -> bool:
        node = self.root
        for uci in uci_line:
            node = next((c for c in node.children if c.move_uci == uci), None)  # type: ignore[assignment]
            if node is None:
                return False
        return True

    def get_node(self, uci_line: list[str]) -> RepertoireNode | None:
        node = self.root
        for uci in uci_line:
            next_node = next((c for c in node.children if c.move_uci == uci), None)
            if next_node is None:
                return None
            node = next_node
        return node

    def main_lines_for_side(self) -> list[list[str]]:
        """Return lines (as UCI) where it is the repertoire side's move."""
        out: list[list[str]] = []
        side_white = self.side == "white"

        def walk(node: RepertoireNode, path: list[str]) -> None:
            for child in node.children:
                new_path = path + [child.move_uci]
                moved_white = len(new_path) % 2 == 1
                if moved_white == side_white or not child.children:
                    if not child.children:
                        out.append(new_path)
                walk(child, new_path)

        walk(self.root, [])
        return out or self.lines()


class OpeningPreparation:
    """Opening prep assistant: repertoire practice, gaps, engine comparison."""

    def __init__(
        self,
        book: OpeningBook | None = None,
        engine: EngineService | None = None,
        database=None,
    ) -> None:
        self.book = book or OpeningBook()
        self.engine = engine
        self.database = database

    # ---------------------------------------------------------------- repertoire
    def create_repertoire(
        self, name: str, side: str = "white", description: str = ""
    ) -> Repertoire:
        rep = Repertoire(name, side, description)
        if self.database is not None:
            rep.id = self.database.create_repertoire(name, side, description)
        return rep

    def save_repertoire(self, rep: Repertoire) -> int:
        if self.database is None:
            return rep.id or 0
        if rep.id is None:
            rep.id = self.database.create_repertoire(
                rep.name, rep.side, rep.description
            )
        for line in rep.lines():
            self.database.add_repertoire_line(rep.id, line, comment="")
        return rep.id

    def load_repertoire(self, repertoire_id: int) -> Repertoire | None:
        if self.database is None:
            return None
        data = self.database.get_repertoire(repertoire_id)
        if data is None:
            return None
        rep = Repertoire(data["name"], data["side"], data["description"])
        rep.id = data["id"]
        # Rebuild tree from flat nodes
        nodes = {
            n["id"]: RepertoireNode(
                id=n["id"],
                ply=n["ply"],
                move_uci=n["move_uci"],
                move_san=n["move_san"],
                comment=n["comment"],
                parent_id=n["parent_id"],
                is_main=n["is_main"],
            )
            for n in data["moves"]
        }
        for n in data["moves"]:
            node = nodes[n["id"]]
            if n["parent_id"] is None:
                rep.root.children.append(node)
            elif n["parent_id"] in nodes:
                nodes[n["parent_id"]].children.append(node)
        return rep

    def list_repertoires(self) -> list[dict[str, Any]]:
        if self.database is None:
            return []
        return self.database.list_repertoires()

    def add_opening_to_repertoire(self, rep: Repertoire, opening_name: str) -> bool:
        """Import a built-in opening line into a repertoire."""
        from .openings_data import BUILTIN_OPENINGS

        for raw in BUILTIN_OPENINGS:
            if opening_name.lower() in raw["name"].lower():
                board = chess.Board()
                uci_moves: list[str] = []
                san_moves: list[str] = []
                for san in raw["moves"]:
                    mv = board.parse_san(san)
                    uci_moves.append(mv.uci())
                    san_moves.append(san)
                    board.push(mv)
                rep.add_line(uci_moves, san_moves)
                return True
        return False

    # ------------------------------------------------------------ practice/train
    def expected_reply(self, rep: Repertoire, state: GameState) -> list[str]:
        """Moves from the repertoire that are legal in ``state``."""
        moves = set(state.legal_uci())
        prefix = state.uci_stack()
        return [u for u in rep.all_moves_at(prefix) if u in moves]

    def check_move(self, rep: Repertoire, state: GameState, move_uci: str) -> bool:
        expected = self.expected_reply(rep, state)
        return move_uci in expected

    def practice_positions(self, rep: Repertoire) -> list[dict[str, Any]]:
        """All positions where it is the repertoire side's turn to move."""
        out: list[dict[str, Any]] = []
        side_white = rep.side == "white"

        def walk(node: RepertoireNode, state: GameState, path_san: list[str]) -> None:
            for child in node.children:
                try:
                    move_san = state.san(child.move_uci)
                except ValueError:
                    move_san = child.move_san or child.move_uci
                nxt = state.make_move(child.move_uci)
                new_san = path_san + [move_san]
                moved_white = nxt.turn_color == chess.BLACK  # white just moved
                if moved_white == side_white and child.children:
                    out.append(
                        {
                            "fen": state.fen,
                            "expected": [c.move_uci for c in child.children],
                            "line_san": list(path_san),
                            "played_san": new_san[-1],
                        }
                    )
                walk(child, nxt, new_san)

        walk(rep.root, GameState(), [])
        if not out:
            # Simple repertoire of one move: practice from start position.
            first = [c.move_uci for c in rep.root.children]
            if first:
                out.append(
                    {
                        "fen": chess.STARTING_FEN,
                        "expected": first,
                        "line_san": [],
                        "played_san": "",
                    }
                )
        return out

    def compare_with_engine(
        self, state: GameState, depth: int = 8, time_ms: int = 400
    ) -> dict[str, Any]:
        """Compare the player's repertoire options with the engine's top move."""
        if self.engine is None:
            return {}
        analysis = self.engine.analyse(state, depth=depth, time_ms=time_ms, multipv=3)
        best = analysis.best_line
        return {
            "fen": state.fen,
            "engine_best": best.best_move if best else None,
            "engine_score": best.white_score_text() if best else "0.00",
            "candidates": [
                {"move": ln.best_move, "score": ln.white_score_text()}
                for ln in analysis.lines
            ],
        }

    # ------------------------------------------------------------- gap analysis
    def find_opening_gaps(
        self,
        moves_uci: list[str],
        side: str = "white",
        depth: int = 8,
        time_ms: int = 250,
    ) -> list[OpeningGap]:
        """Walk a played game and flag deviations from book/engine best moves."""
        gaps: list[OpeningGap] = []
        if self.engine is None:
            return gaps
        state = GameState()
        side_white = side == "white"
        for ply, uci in enumerate(moves_uci[:30], start=1):
            moved_white = state.turn_color == chess.WHITE
            if moved_white != side_white:
                state = state.make_move(uci)
                continue
            analysis = self.engine.analyse(
                state, depth=min(depth, 8), time_ms=time_ms, multipv=1
            )
            best = analysis.best_line
            if best is None or best.best_move is None:
                break
            if best.best_move != uci:
                after = state.make_move(uci)
                after_analysis = self.engine.analyse(
                    after, depth=min(depth, 8), time_ms=time_ms, multipv=1
                )
                from .move_classifier import classify_move

                ma = classify_move(
                    state, after, uci, state.san(uci), analysis, after_analysis
                )
                if ma.cp_loss >= 60:  # meaningful deviation only
                    opening = self.book.info_for_state(state)
                    gaps.append(
                        OpeningGap(
                            fen=state.fen,
                            ply=ply,
                            played_move=uci,
                            suggested_move=best.best_move,
                            opening_name=opening.name if opening else "",
                            reason=f"{ma.classification.value}: lost {ma.cp_loss} cp.",
                        )
                    )
            state = state.make_move(uci)
        return gaps

    def opening_strengths(
        self, opening_name: str, side: str = "white"
    ) -> dict[str, Any]:
        """Aggregate win/loss stats for an opening from the local database."""
        if self.database is None:
            return {"games": 0, "score": 0.5}
        stats = self.database.opening_statistics(opening_name, side)
        return {
            "games": stats["games"],
            "score_white": stats.get("score_white", 0.5),
            "score_for_side": stats.get("score_white", 0.5)
            if side == "white"
            else 1.0 - stats.get("score_white", 0.5),
        }

    def weak_openings(
        self, side: str = "white", limit: int = 5
    ) -> list[dict[str, Any]]:
        """Openings that score worst for the player from database games."""
        if self.database is None:
            return []
        games = self.database.search_games(source="user", limit=2000)
        buckets: dict[str, list[float]] = {}
        for g in games:
            if not g.opening:
                continue
            player_is_white = side == "white"
            if g.result == "1-0":
                score = 1.0 if player_is_white else 0.0
            elif g.result == "0-1":
                score = 0.0 if player_is_white else 1.0
            else:
                score = 0.5
            buckets.setdefault(g.opening, []).append(score)
        ranked = [
            {"opening": name, "games": len(vals), "score": sum(vals) / len(vals)}
            for name, vals in buckets.items()
            if len(vals) >= 1
        ]
        ranked.sort(key=lambda x: (x["score"], -x["games"]))
        return ranked[:limit]
