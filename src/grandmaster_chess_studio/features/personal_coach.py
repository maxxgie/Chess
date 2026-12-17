"""Personal chess coach: learns from the player's games to detect weaknesses and
generate personalized exercises and improvement plans.

Inputs: local database games and training history. Outputs: a structured
profile of recurring mistakes (tactical, opening, endgame, time management,
decision patterns), recommended training and ready-to-use exercise positions.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import chess

from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.move_classifier import classify_move
from ..core.openings import OpeningBook
from ..core.tactics import detect_motifs
from ..data.database import GameDatabase
from ..models import MoveClassification

log = logging.getLogger(__name__)


@dataclass
class WeaknessReport:
    """Aggregated weaknesses for one player."""

    tactical: list[str] = field(default_factory=list)
    opening: list[str] = field(default_factory=list)
    endgame: list[str] = field(default_factory=list)
    time_management: list[str] = field(default_factory=list)
    decision_patterns: list[str] = field(default_factory=list)
    ratings: dict[str, float] = field(default_factory=dict)

    def has_any(self) -> bool:
        return any(
            (
                self.tactical,
                self.opening,
                self.endgame,
                self.time_management,
                self.decision_patterns,
            )
        )

    def to_text(self) -> str:
        parts: list[str] = []
        for label, items in (
            ("Tactical", self.tactical),
            ("Opening", self.opening),
            ("Endgame", self.endgame),
            ("Time management", self.time_management),
            ("Decision patterns", self.decision_patterns),
        ):
            if items:
                parts.append(f"{label}: " + "; ".join(items[:3]))
        return (
            " ".join(parts)
            if parts
            else "No recurring weaknesses detected yet — play and review more games."
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tactical": list(self.tactical),
            "opening": list(self.opening),
            "endgame": list(self.endgame),
            "time_management": list(self.time_management),
            "decision_patterns": list(self.decision_patterns),
            "ratings": dict(self.ratings),
        }


@dataclass
class PersonalizedExercise:
    """An exercise derived from the player's own games or training history."""

    id: str
    source: str  # "game" | "theme" | "training"
    fen: str
    solution_moves: list[str]
    theme: str
    description: str
    rating: int = 1000
    game_id: int | None = None
    ply: int = 0
    mistakes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "fen": self.fen,
            "solution": list(self.solution_moves),
            "theme": self.theme,
            "description": self.description,
            "rating": self.rating,
            "game_id": self.game_id,
            "ply": self.ply,
            "mistakes": list(self.mistakes),
        }


@dataclass
class ImprovementPlan:
    focus_areas: list[str] = field(default_factory=list)
    daily_routine: list[str] = field(default_factory=list)
    weekly_goals: list[str] = field(default_factory=list)
    estimated_gain: str = ""
    summary: str = ""

    def to_text(self) -> str:
        lines = [self.summary or "Personal improvement plan"]
        if self.focus_areas:
            lines.append("Focus areas: " + ", ".join(self.focus_areas))
        for step in self.daily_routine:
            lines.append("• " + step)
        if self.weekly_goals:
            lines.append("Weekly goals: " + " ".join(self.weekly_goals))
        if self.estimated_gain:
            lines.append(self.estimated_gain)
        return "\n".join(lines)


class PersonalCoach:
    """Derives a player's improvement profile from games and training data."""

    def __init__(
        self,
        database: GameDatabase | None = None,
        engine: EngineService | None = None,
        opening_book: OpeningBook | None = None,
        player_name: str = "Player",
    ) -> None:
        self.database = database
        self.engine = engine
        self.opening_book = opening_book or OpeningBook()
        self.player_name = player_name

    # ------------------------------------------------------------ analysis
    def analyse_games(
        self,
        games: list[Any] | None = None,
        depth: int = 6,
        per_move_ms: int = 100,
        max_games: int = 30,
    ) -> list[dict[str, Any]]:
        """Review games (engine-guided when available) and return move errors."""
        if games is None and self.database is not None:
            games = self.database.search_games(query=self.player_name, limit=max_games)
        games = games or []
        results: list[dict[str, Any]] = []
        for game in games[:max_games]:
            moves = (
                game.moves.split()
                if isinstance(getattr(game, "moves", None), str)
                else []
            )
            if not moves:
                continue
            start_fen = chess.STARTING_FEN
            analysed = self._analyse_game_moves(start_fen, moves, depth, per_move_ms)
            results.append({"game": game, "moves": analysed})
        return results

    def _analyse_game_moves(
        self, start_fen: str, moves: list[str], depth: int, per_move_ms: int
    ) -> list[Any]:
        if self.engine is None:
            return []
        state = GameState(fen=start_fen)
        analyses: list[dict[str, Any]] = []
        for uci in moves:
            try:
                after = state.make_move(uci)
            except ValueError:
                break
            before_a = self.engine.analyse(
                state, depth=depth, time_ms=per_move_ms, multipv=2
            )
            after_a = self.engine.analyse(
                after, depth=depth, time_ms=per_move_ms, multipv=2
            )
            try:
                san = state.san(uci)
            except ValueError:
                san = uci
            ma = classify_move(state, after, uci, san, before_a, after_a)
            analyses.append(
                {
                    "state_before": state,
                    "state_after": after,
                    "analysis": ma,
                    "move_uci": uci,
                    "move_san": san,
                }
            )
            state = after
        return analyses

    # ---------------------------------------------------------- weaknesses
    def detect_weaknesses(
        self,
        reviews: list[dict[str, Any]] | None = None,
        training_history: list[dict[str, Any]] | None = None,
    ) -> WeaknessReport:
        report = WeaknessReport()
        player = self.player_name.lower()

        # 1) Training history signals
        if training_history is None and self.database is not None:
            training_history = self.database.training_history(limit=500)
        training_history = training_history or []
        if training_history:
            total = len(training_history)
            correct = sum(1 for t in training_history if t.get("correct"))
            accuracy = correct / total * 100.0 if total else 0.0
            report.ratings["training_accuracy"] = accuracy
            if accuracy < 70:
                report.tactical.append(
                    f"Training accuracy is {accuracy:.0f}% — tactical pattern recognition needs work."
                )
            modes = {}
            for t in training_history:
                modes.setdefault(t.get("mode", ""), []).append(t.get("correct"))
            for mode, results in modes.items():
                acc = sum(1 for r in results if r) / len(results) * 100.0
                if acc < 65 and mode:
                    report.decision_patterns.append(
                        f"Low accuracy in '{mode}' training ({acc:.0f}%)."
                    )

        # 2) Game review signals
        reviewed = reviews or []
        if not reviewed and self.database is not None and self.engine is not None:
            games = self.database.search_games(source="user", limit=10)
            reviewed = self.analyse_games(games, depth=5, per_move_ms=80)
        tactical_errors = 0
        opening_errors = 0
        endgame_errors = 0
        blunder_motifs: dict[str, int] = {}
        lost_positions_after_blunder = 0
        for entry in reviewed:
            game = entry.get("game")
            white = (getattr(game, "white", "") or "").lower() if game else ""
            played_white = white == player
            for move_info in entry.get("moves", []):
                ma = move_info["analysis"]
                # only moves by the player
                moved_white = move_info["state_before"].turn_color == chess.WHITE
                if moved_white != played_white:
                    continue
                if ma.classification in (
                    MoveClassification.BLUNDER,
                    MoveClassification.MISTAKE,
                    MoveClassification.MISSED_WIN,
                    MoveClassification.MISSED_MATE,
                ):
                    if ma.phase == "Opening":
                        opening_errors += 1
                    elif ma.phase == "Endgame":
                        endgame_errors += 1
                    else:
                        tactical_errors += 1
                    try:
                        after = move_info["state_after"]
                        for motif in detect_motifs(after):
                            if move_info["move_uci"] in motif.moves:
                                blunder_motifs[motif.name] = (
                                    blunder_motifs.get(motif.name, 0) + 1
                                )
                    except Exception:  # pragma: no cover
                        pass
        if tactical_errors:
            report.tactical.append(
                f"{tactical_errors} tactical error(s) in the middlegame across recent games."
            )
        if opening_errors:
            report.opening.append(
                f"{opening_errors} opening mistake(s) — review your repertoire and development."
            )
        if endgame_errors:
            report.endgame.append(
                f"{endgame_errors} endgame error(s) — study rook/pawn endings and active king play."
            )
        for motif, count in sorted(blunder_motifs.items(), key=lambda x: -x[1])[:3]:
            report.tactical.append(f"Repeatedly missed/fallen for: {motif}.")
            report.decision_patterns.append(
                f"Check for {motif.lower()} motifs before every move."
            )

        # 3) Opening performance from database
        if self.database is not None:
            games = self.database.search_games(source="user", limit=500)
            buckets: dict[str, list[float]] = {}
            for g in games:
                if not g.opening:
                    continue
                is_white = g.white.lower() == player
                if g.result == "1-0":
                    score = 1.0 if is_white else 0.0
                elif g.result == "0-1":
                    score = 0.0 if is_white else 1.0
                else:
                    score = 0.5
                buckets.setdefault(g.opening, []).append(score)
            weak = [
                (name, sum(v) / len(v), len(v))
                for name, v in buckets.items()
                if len(v) >= 2 and sum(v) / len(v) < 0.45
            ]
            weak.sort(key=lambda x: x[1])
            for name, score, count in weak[:3]:
                report.opening.append(
                    f"Low score in {name} ({score * 100:.0f}% over {count} games)."
                )
            report.ratings["opening_weaknesses"] = len(weak)

        # 4) Time management from game tags
        if self.database is not None:
            games = self.database.search_games(source="user", limit=500)
            times = []
            for g in games:
                raw = (g.tags or {}).get("TimePerMoveMs")
                if raw:
                    try:
                        times.append(float(raw))
                    except ValueError:
                        pass
            if times:
                avg = sum(times) / len(times)
                report.ratings["avg_time_per_move_ms"] = avg
                if avg < 300:
                    report.time_management.append(
                        f"Average time per move is only {avg:.0f} ms — you may be moving too fast."
                    )
                if max(times) > 10 * max(1.0, avg):
                    report.time_management.append(
                        "Your time per move varies wildly — try to budget time for critical decisions."
                    )

        return report

    # ----------------------------------------------------------- exercises
    def generate_exercises(
        self, reviews: list[dict[str, Any]] | None = None, limit: int = 20
    ) -> list[PersonalizedExercise]:
        """Create exercises from the player's own mistakes and training history."""
        exercises: list[PersonalizedExercise] = []
        if reviews is None and self.database is not None and self.engine is not None:
            games = self.database.search_games(query=self.player_name, limit=10)
            reviews = self.analyse_games(games, depth=5, per_move_ms=80)
        seen: set[str] = set()
        player = self.player_name.lower()
        for entry in reviews or []:
            game = entry.get("game")
            game_id = getattr(game, "id", None)
            if game_id is not None and game_id in seen:
                continue
            played_white = (getattr(game, "white", "") or "").lower() == player
            for move_info in entry.get("moves", []):
                ma = move_info["analysis"]
                moved_white = move_info["state_before"].turn_color == chess.WHITE
                if moved_white != played_white:
                    continue
                if ma.classification not in (
                    MoveClassification.BLUNDER,
                    MoveClassification.MISTAKE,
                    MoveClassification.MISSED_WIN,
                    MoveClassification.MISSED_MATE,
                    MoveClassification.INACCURACY,
                ):
                    continue
                before_state: GameState = move_info["state_before"]
                best = ma.best_move_uci
                if not best:
                    continue
                exercises.append(
                    PersonalizedExercise(
                        id=f"game{game_id}-ply{ma.ply}",
                        source="game",
                        fen=before_state.fen,
                        solution_moves=[best],
                        theme=ma.classification.value
                        + (f" — {ma.motifs[0]}" if ma.motifs else ""),
                        description=(
                            f"From your game (#{game_id}), you played {ma.move_san} "
                            f"which lost {ma.cp_loss} cp. Find the best move {ma.best_move_san}."
                        ),
                        rating=1200 + min(ma.cp_loss, 800),
                        game_id=game_id,
                        ply=ma.ply,
                        mistakes=[
                            f"{ma.move_san} ({ma.classification.value}, -{ma.cp_loss} cp)"
                        ],
                    )
                )
                if len(exercises) >= limit:
                    return exercises

        # Fill with thematic exercises from training history weak spots
        if self.database is not None and len(exercises) < limit:
            history = self.database.training_history(limit=200)
            wrong = [h for h in history if not h.get("correct")]
            for h in wrong[: limit - len(exercises)]:
                theme = h.get("puzzle_id", "puzzle")
                from ..data.puzzles import PuzzleRepository

                repo = PuzzleRepository()
                puzzle = repo.get(theme)
                if puzzle is None:
                    continue
                if any(e.fen == puzzle.fen for e in exercises):
                    continue
                exercises.append(
                    PersonalizedExercise(
                        id=f"retry-{puzzle.id}",
                        source="training",
                        fen=puzzle.fen,
                        solution_moves=list(puzzle.solution),
                        theme=puzzle.theme,
                        description=f"Retry: {puzzle.description}",
                        rating=puzzle.rating,
                    )
                )
        return exercises

    # --------------------------------------------------------------- plan
    def build_plan(self, weaknesses: WeaknessReport | None = None) -> ImprovementPlan:
        weaknesses = weaknesses or self.detect_weaknesses()
        focus: list[str] = []
        routine: list[str] = []
        goals: list[str] = []

        if weaknesses.tactical or not weaknesses.has_any():
            focus.append("Tactics")
            routine.append(
                "Solve 10 tactical puzzles daily (forks, pins, discovered attacks)."
            )
            routine.append(
                "Before each move, run a CCT scan: Checks, Captures, Threats."
            )
            goals.append("Raise puzzle accuracy above 85%.")
        if weaknesses.opening:
            focus.append("Opening repertoire")
            routine.append(
                "Review your repertoire lines for 15 minutes before playing."
            )
            routine.append(
                "Play longer games from your main openings and note deviations."
            )
            goals.append("Cut opening mistakes in reviewed games in half.")
        if weaknesses.endgame:
            focus.append("Endgames")
            routine.append(
                "Practise king+pawn, rook and minor-piece endings for 15 minutes."
            )
            routine.append("Learn Lucena, Philidor, opposition and triangulation.")
            goals.append("Win one endgame training set without hints.")
        if weaknesses.time_management:
            focus.append("Time management")
            routine.append("Play with a clock and track your average time per move.")
            routine.append(
                "Spend extra time on critical positions (king safety, tactics)."
            )
            goals.append("Keep a consistent 20-60 seconds per move in slow games.")
        if not focus:
            focus = ["Tactics", "Positional play", "Endgames"]
        plan = ImprovementPlan(
            focus_areas=focus,
            daily_routine=routine,
            weekly_goals=goals,
            estimated_gain="With consistent practice expect +50 to +100 rating points in 4-8 weeks.",
            summary=(
                "Your personalized plan is based on "
                + (", ".join(focus) if focus else "general improvement")
                + "."
            ),
        )
        return plan

    def profile_text(self) -> str:
        report = self.detect_weaknesses()
        plan = self.build_plan(report)
        return report.to_text() + "\n\n" + plan.to_text()
