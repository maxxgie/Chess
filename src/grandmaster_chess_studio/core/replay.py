"""Replay engine and variation tree.

A ``VariationTree`` stores an arbitrary number of branches from any move.
The ``ReplayEngine`` drives the main line (or any chosen branch) with step,
jump, autoplay, variable speed, resume, and dynamic analysis hooks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterator

import chess

from ..models import AnalysisResult, GameReview, OpeningInfo
from .board_state import GameState
from .engine_service import EngineService
from .game_review import compute_game_review


@dataclass
class VariationNode:
    """One node in a variation tree."""

    ply: int
    move_uci: str = ""
    move_san: str = ""
    comment: str = ""
    nags: list[str] = field(default_factory=list)
    eval_cp: int | None = None
    parent: "VariationNode | None" = None
    children: list["VariationNode"] = field(default_factory=list)
    is_main: bool = True

    def add_child(
        self, move_uci: str, move_san: str, is_main: bool = False
    ) -> "VariationNode":
        # If a child with same move exists, return it (transposition in tree)
        for child in self.children:
            if child.move_uci == move_uci:
                if is_main:
                    child.is_main = True
                return child
        node = VariationNode(
            ply=self.ply + 1,
            move_uci=move_uci,
            move_san=move_san,
            parent=self,
            is_main=is_main,
        )
        self.children.append(node)
        if is_main:
            # Keep the main child first
            self.children.sort(key=lambda n: not n.is_main)
        return node

    def path_to_root(self) -> list["VariationNode"]:
        nodes: list[VariationNode] = []
        cur: VariationNode | None = self
        while cur is not None:
            nodes.append(cur)
            cur = cur.parent
        return list(reversed(nodes))

    def main_child(self) -> "VariationNode | None":
        for c in self.children:
            if c.is_main:
                return c
        return self.children[0] if self.children else None

    def leaf(self) -> "VariationNode":
        node = self
        while True:
            child = node.main_child()
            if child is None:
                return node
            node = child

    def uci_line(self) -> list[str]:
        return [n.move_uci for n in self.path_to_root() if n.move_uci]

    def san_line(self) -> list[str]:
        return [n.move_san for n in self.path_to_root() if n.move_san]


class VariationTree:
    """Rooted tree of variations starting from a position."""

    def __init__(self, start_fen: str | None = None) -> None:
        self.start_fen = start_fen or chess.STARTING_FEN
        self.root = VariationNode(ply=0)
        self._size = 1

    @property
    def size(self) -> int:
        return self._size

    def add_line(self, moves: list[str], is_main: bool = False) -> VariationNode:
        """Add a move sequence; moves may be SAN or UCI."""
        node = self.root
        board = chess.Board(self.start_fen)
        for move in moves:
            try:
                parsed = (
                    board.parse_san(move)
                    if not _looks_uci(move)
                    else board.parse_uci(move)
                )
            except ValueError:
                try:
                    parsed = board.parse_uci(move)
                except ValueError:
                    break
            if parsed not in board.legal_moves:
                break
            san = board.san(parsed)
            uci = parsed.uci()
            node = node.add_child(uci, san, is_main=is_main)
            board.push(parsed)
        self._recount()
        return node

    def _recount(self) -> None:
        def count(n: VariationNode) -> int:
            return 1 + sum(count(c) for c in n.children)

        self._size = count(self.root)

    def main_line(self) -> list[VariationNode]:
        out: list[VariationNode] = []
        node: VariationNode | None = self.root.main_child()
        while node is not None:
            out.append(node)
            node = node.main_child()
        return out

    def main_line_uci(self) -> list[str]:
        return [n.move_uci for n in self.main_line()]

    def state_at(self, node: VariationNode) -> GameState:
        state = GameState(fen=self.start_fen)
        for move_uci in node.uci_line():
            state = state.make_move(move_uci)
        return state

    def promote_to_main(self, node: VariationNode) -> None:
        """Make the branch ending at ``node`` the main line."""
        path = node.path_to_root()[1:]
        # Clear main flags on old line, set along new path.
        cur: VariationNode | None = self.root
        while cur is not None:
            for c in cur.children:
                c.is_main = False
            cur = cur.main_child() if False else None
            break
        for child in path:
            child.is_main = True
            if child.parent is not None:
                child.parent.children.sort(key=lambda n: not n.is_main)
                # Only the chosen child remains main among siblings.
                for sib in child.parent.children:
                    if sib is not child:
                        sib.is_main = False
            # Continue along the chosen branch by following child
        # Ensure each node along path is the main child of its parent (already set)
        # Reorder recursively for all ancestors.
        for child in path:
            if child.parent is not None:
                child.parent.children.sort(key=lambda n: not n.is_main)

    def find_node(self, uci_line: list[str]) -> VariationNode | None:
        node = self.root
        for uci in uci_line:
            found = None
            for c in node.children:
                if c.move_uci == uci:
                    found = c
                    break
            if found is None:
                return None
            node = found
        return node


def _looks_uci(move: str) -> bool:
    return (
        len(move) in (4, 5)
        and move[0] in "abcdefgh"
        and move[2] in "abcdefgh"
        and move[1] in "12345678"
    )


class ReplayEngine:
    """Interactive replay timeline built over a ``VariationTree``."""

    def __init__(
        self,
        tree: VariationTree | None = None,
        engine: EngineService | None = None,
        opening_book=None,
    ) -> None:
        self.tree = tree or VariationTree()
        self.engine = engine
        self.opening_book = opening_book
        self._current: VariationNode = self.tree.root
        self._playing = False
        self.playback_speed_ms = 700
        self._timer_cb: Callable[[], None] | None = None
        self.last_analysis: AnalysisResult | None = None
        self._review: GameReview | None = None

    # --------------------------------------------------------------- navigation
    @property
    def current_node(self) -> VariationNode:
        return self._current

    @property
    def current_state(self) -> GameState:
        return self.tree.state_at(self._current)

    @property
    def ply(self) -> int:
        return self._current.ply

    @property
    def total_plies(self) -> int:
        return len(self.tree.main_line())

    def set_start_fen(self, fen: str) -> None:
        self.tree = VariationTree(fen)
        self._current = self.tree.root
        self._review = None

    def load_moves(self, moves: list[str], start_fen: str | None = None) -> None:
        self.tree = VariationTree(start_fen or chess.STARTING_FEN)
        self.tree.add_line(moves, is_main=True)
        self._current = self.tree.root
        self._review = None

    def step_forward(self) -> bool:
        child = self._current.main_child()
        if child is None:
            self._playing = False
            return False
        self._current = child
        return True

    def step_backward(self) -> bool:
        if self._current.parent is None:
            return False
        self._current = self._current.parent
        return True

    def jump_to(self, ply: int) -> GameState:
        """Jump to main-line ply ``ply`` (0 = start)."""
        line = self.tree.main_line()
        ply = max(0, min(ply, len(line)))
        self._current = self.tree.root if ply == 0 else line[ply - 1]
        return self.current_state

    def jump_to_start(self) -> None:
        self._current = self.tree.root

    def jump_to_end(self) -> None:
        line = self.tree.main_line()
        if line:
            self._current = line[-1]

    def restart(self) -> None:
        self.jump_to_start()
        self._playing = False

    def resume(self) -> None:
        self._playing = True

    def set_current_node(self, node: VariationNode) -> None:
        self._current = node

    def switch_branch(self, branch_index: int) -> bool:
        siblings = self._current.children
        if 0 <= branch_index < len(siblings):
            self._current = siblings[branch_index]
            return True
        return False

    def add_variation(
        self, moves: list[str], from_current: bool = True
    ) -> VariationNode:
        """Create a side variation from the current node (auto-promotes if first)."""
        node = self._current
        for move in moves:
            state = self.tree.state_at(node)
            try:
                parsed = (
                    state.board.parse_san(move)
                    if not _looks_uci(move)
                    else state.board.parse_uci(move)
                )
            except ValueError:
                break
            san = state.board.san(parsed)
            is_main = not node.children  # first child becomes main automatically
            node = node.add_child(parsed.uci(), san, is_main=is_main)
        return node

    def play(
        self, on_tick: Callable[[GameState], None] | None = None
    ) -> Iterator[GameState]:
        """Yield successive states; enables simple autoplay in scripts/tests."""
        self._playing = True
        while self._playing:
            state = self.current_state
            yield state
            if not self.step_forward():
                self._playing = False
                break

    def stop(self) -> None:
        self._playing = False

    @property
    def is_playing(self) -> bool:
        return self._playing

    # ---------------------------------------------------------------- analysis
    def analyse_current(
        self, depth: int = 10, time_ms: int = 800, multipv: int = 3
    ) -> AnalysisResult:
        if self.engine is None:
            raise RuntimeError("No engine attached to ReplayEngine")
        state = self.current_state
        result = self.engine.analyse(
            state, depth=depth, time_ms=time_ms, multipv=multipv
        )
        if self.opening_book is not None:
            opening = self.opening_book.info_for_state(state)
            if opening is not None:
                result.opening = opening.to_dict()
        self.last_analysis = result
        return result

    def review(
        self, depth: int = 8, per_move_time_ms: int = 200, force: bool = False
    ) -> GameReview:
        if self._review is None or force:
            if self.engine is None:
                raise RuntimeError("No engine attached to ReplayEngine")
            self._review = compute_game_review(
                GameState(fen=self.tree.start_fen),
                self.tree.main_line_uci(),
                self.engine,
                self.opening_book,
                depth=depth,
                per_move_time_ms=per_move_time_ms,
            )
        return self._review

    def main_line_san(self) -> list[str]:
        return [n.move_san for n in self.tree.main_line()]

    def main_line_uci(self) -> list[str]:
        return self.tree.main_line_uci()
