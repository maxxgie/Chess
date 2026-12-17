"""Interactive analysis board navigation: arrows, highlights, markers, overlays."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import chess

from ..models import AnalysisResult


@dataclass
class Arrow:
    start: str
    end: str
    color: str = "#f2b134"  # amber default
    kind: str = "analysis"  # analysis | candidate | threat | defense | user
    label: str = ""
    opacity: float = 0.9

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "color": self.color,
            "kind": self.kind,
            "label": self.label,
            "opacity": self.opacity,
        }


@dataclass
class SquareHighlight:
    square: str
    color: str = "#f2b134"
    kind: str = "user"  # user | attack | defense | last_move | check | threat
    opacity: float = 0.45


@dataclass
class CandidateMarker:
    square: str
    rank: int = 1
    score: str = ""
    color: str = "#3fb950"


class NavigationController:
    """State of all board overlays for the interactive analysis board."""

    def __init__(self) -> None:
        self.arrows: list[Arrow] = []
        self.highlights: list[SquareHighlight] = []
        self.candidates: list[CandidateMarker] = []
        self.heat_map: dict[str, float] = {}
        self.influence: dict[str, float] = {}
        self.show_attacks: bool = False
        self.show_defenses: bool = False
        self.arrows_enabled: bool = True
        self.last_move: tuple[str, str] | None = None
        self.check_square: str | None = None

    # ------------------------------------------------------------- user edits
    def add_user_arrow(self, start: str, end: str, color: str = "#f2b134") -> Arrow:
        arrow = Arrow(start=start, end=end, color=color, kind="user")
        self.arrows = [
            a for a in self.arrows if not (a.start == start and a.end == end)
        ]
        self.arrows.append(arrow)
        return arrow

    def remove_arrow(self, start: str, end: str) -> bool:
        before = len(self.arrows)
        self.arrows = [
            a for a in self.arrows if not (a.start == start and a.end == end)
        ]
        return len(self.arrows) != before

    def clear_user_arrows(self) -> None:
        self.arrows = [a for a in self.arrows if a.kind != "user"]

    def toggle_highlight(self, square: str, color: str = "#f2b134") -> None:
        existing = [
            h for h in self.highlights if h.square == square and h.kind == "user"
        ]
        if existing:
            self.highlights = [
                h
                for h in self.highlights
                if not (h.square == square and h.kind == "user")
            ]
        else:
            self.highlights.append(
                SquareHighlight(square=square, color=color, kind="user")
            )

    def clear_user_highlights(self) -> None:
        self.highlights = [h for h in self.highlights if h.kind != "user"]

    def reset_user(self) -> None:
        self.clear_user_arrows()
        self.clear_user_highlights()

    # ------------------------------------------------------------ engine-driven
    def set_analysis(
        self, analysis: AnalysisResult | None, show_arrows: bool = True
    ) -> None:
        # Remove prior engine-derived overlays, keep user ones.
        self.arrows = [a for a in self.arrows if a.kind == "user"]
        self.highlights = [h for h in self.highlights if h.kind == "user"]
        self.candidates = []
        if analysis is None or not analysis.lines:
            return
        palette = ["#3fb950", "#58a6ff", "#f2b134", "#d29922", "#bc8cff"]
        for idx, line in enumerate(analysis.lines[:5]):
            if not line.best_move or len(line.best_move) < 4:
                continue
            start, end = line.best_move[:2], line.best_move[2:4]
            color = palette[idx % len(palette)]
            if show_arrows and idx < 3:
                self.arrows.append(
                    Arrow(
                        start=start,
                        end=end,
                        color=color,
                        kind="analysis",
                        label=line.white_score_text(),
                        opacity=0.95 - idx * 0.12,
                    )
                )
            self.candidates.append(
                CandidateMarker(
                    square=end, rank=idx + 1, score=line.white_score_text(), color=color
                )
            )
        if analysis.evaluation and analysis.evaluation.explanations:
            pass

    def set_last_move(self, start: str | None, end: str | None) -> None:
        self.last_move = (start, end) if start and end else None

    def set_check(self, square: str | None) -> None:
        self.check_square = square

    def set_threats(
        self, squares: list[str], arrows: list[tuple[str, str]] | None = None
    ) -> None:
        self.highlights = [
            h for h in self.highlights if h.kind not in ("threat", "attack")
        ]
        for sq in squares:
            self.highlights.append(
                SquareHighlight(square=sq, color="#f85149", kind="threat", opacity=0.55)
            )
        if arrows:
            for start, end in arrows:
                self.arrows.append(
                    Arrow(
                        start=start,
                        end=end,
                        color="#f85149",
                        kind="threat",
                        opacity=0.8,
                    )
                )

    def set_attack_overlay(self, board: chess.Board) -> None:
        """Highlight squares attacked by the side to move (or by both)."""
        self.highlights = [
            h for h in self.highlights if h.kind not in ("attack", "defense")
        ]
        if self.show_attacks:
            for color, kind, hex_color in (
                (board.turn, "attack", "#f85149"),
                (not board.turn, "defense", "#58a6ff"),
            ):
                if kind == "defense" and not self.show_defenses:
                    continue
                for sq in chess.SQUARES:
                    if board.is_attacked_by(color, sq):
                        self.highlights.append(
                            SquareHighlight(
                                square=chess.square_name(sq),
                                color=hex_color,
                                kind=kind,
                                opacity=0.22,
                            )
                        )

    def set_heat_map(self, values: dict[str, float]) -> None:
        self.heat_map = dict(values)

    def set_influence(self, values: dict[str, float]) -> None:
        self.influence = dict(values)

    def overlay_dict(self) -> dict[str, Any]:
        return {
            "arrows": [a.to_dict() for a in self.arrows],
            "highlights": [
                {
                    "square": h.square,
                    "color": h.color,
                    "kind": h.kind,
                    "opacity": h.opacity,
                }
                for h in self.highlights
            ],
            "candidates": [
                {"square": c.square, "rank": c.rank, "score": c.score, "color": c.color}
                for c in self.candidates
            ],
        }
