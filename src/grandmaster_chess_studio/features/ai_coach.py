"""AI Coach conversation layer: natural-language concepts, study plans, profiles."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.board_state import GameState
from ..core.coach import CoachEngine
from ..core.engine_service import EngineService
from ..core.openings import OpeningBook
from ..models import AnalysisResult, GameReview
from ..data.statistics import StatisticsEngine


@dataclass
class CoachMessage:
    role: str  # "user" | "coach"
    text: str
    topic: str = ""
    data: dict[str, Any] = field(default_factory=dict)


GLOSSARY: dict[str, str] = {
    "pin": "A pin is an attack on a piece that cannot move because it would expose a more valuable piece (usually the king) behind it.",
    "fork": "A fork is a move that simultaneously attacks two or more enemy pieces with one piece.",
    "skewer": "A skewer is like a pin in reverse: the more valuable piece is attacked first and must move, exposing the piece behind it.",
    "discovered": "A discovered attack occurs when moving one piece reveals an attack from another piece behind it.",
    "zwischenzug": "Zwischenzug (German for 'in-between move') is an unexpected intermediate move that interrupts a sequence of captures.",
    "zugzwang": "Zugzwang is a situation where any move by the player to move worsens their position.",
    "prophylaxis": "Prophylaxis is a move that prevents the opponent's plans before they can start.",
    "opposition": "In king-and-pawn endings, the opposition is when kings face each other with one square between them; the player who is not on move holds the advantage.",
    "opposition_endgame": "In king-and-pawn endings, the opposition is when kings face each other with one square between them; the player who is not on move holds the advantage.",
    "lucena": "The Lucena position is a winning rook-and-king vs rook ending where the stronger side builds a bridge for the king.",
    "philidor": "The Philidor position is a drawing rook-and-king vs rook defence using the third rank and checking distance.",
    "triangulation": "Triangulation is a king manoeuvre that loses a tempo to force the opponent into zugzwang.",
    "tempo": "Tempo is a 'move' counted in time; losing a tempo means wasting a move compared to ideal play.",
    "outpost": "An outpost is a square (often for a knight) protected by a pawn and safe from enemy pawns.",
    "open file": "An open file has no pawns on it at all; rooks can move freely along it.",
    "half-open file": "A half-open file has only enemy pawns; a rook can target a pawn on it.",
    "battery": "A battery arranges two or three pieces (e.g. queen and bishop) on the same line to attack together.",
    "boden": "The Boden mate is a diagonal mate delivered by two bishops crossing on opposite diagonals.",
    "back-rank": "A back-rank mate occurs when the enemy king is trapped on its home rank by its own pawns.",
    "smothered": "A smothered mate is a checkmate by a knight, with the enemy king surrounded by its own pieces.",
    "fork_piece": "Knights are especially good at forks because they attack multiple squares at once.",
}

CONCEPT_TOPICS: dict[str, str] = {
    "opening": (
        "Opening principles: control the centre, develop knights and bishops, castle early, "
        "connect the rooks, and avoid moving the same piece twice without reason. Each move "
        "should serve development or the fight for the centre."
    ),
    "middlegame": (
        "Middlegame: create a plan based on the pawn structure. Improve your worst piece, "
        "identify weak squares, attack the enemy king with pieces, and defend with efficiency. "
        "Look for tactics — pins, forks, discovered attacks and loose pieces — before every move."
    ),
    "endgame": (
        "Endgame: activate your king, push a passed pawn, put rooks behind passed pawns, "
        "keep the pieces coordinated, and use opposition and triangulation in king-and-pawn endings."
    ),
    "sacrifice": (
        "A sacrifice is only sound when it wins material back, forces a favorable structural "
        "advantage, or leads to a forced attack/mate. Check the forcing line and verify your "
        "king remains safe before playing a sacrifice."
    ),
    "material": "Material values: pawn=1, knight/bishop=3, rook=5, queen=9. Exchange sacrifice = giving a rook for a minor piece.",
    "development": "Development means moving pieces from their starting squares to active, central squares. Knights before bishops, then castle.",
    "center": "The central squares d4, e4, d5, e5 are the most valuable real estate because pieces placed there have the most activity.",
    "king safety": "King safety means castling early, keeping a pawn shield, and opening files carefully around your king.",
    "calculation": "Calculation: identify forcing moves (checks, captures, threats), work out a tree to a quiescent position, and compare resulting positions.",
}


class AICoach:
    """High-level AI coach that answers questions and creates study plans."""

    def __init__(
        self,
        engine: EngineService | None = None,
        opening_book: OpeningBook | None = None,
        database=None,
        statistics: StatisticsEngine | None = None,
    ) -> None:
        self.engine = engine or EngineService()
        self.opening_book = opening_book or OpeningBook()
        self.database = database
        self.statistics = statistics or (
            StatisticsEngine(database) if database else None
        )
        self.coach = CoachEngine()
        self.history: list[CoachMessage] = []
        self.current_opening_name: str = ""

    # --------------------------------------------------------------- chat API
    def ask(
        self,
        question: str,
        state: GameState | None = None,
        analysis: AnalysisResult | None = None,
        review: GameReview | None = None,
    ) -> CoachMessage:
        self.history.append(CoachMessage(role="user", text=question))
        q = question.strip().lower()
        answer = ""
        topic = ""
        if not q:
            answer = "Ask me about the position, an opening, tactics, endgames, or your study plan."
        elif q in ("help", "what can you do", "commands"):
            answer = self._help_text()
            topic = "help"
        elif "study plan" in q or "what should i study" in q or q.startswith("plan"):
            answer = self._study_plan_answer()
            topic = "study"
        elif "why" in q and state is not None:
            if analysis is None and self.engine is not None:
                analysis = self.engine.analyse(state, depth=10, time_ms=600, multipv=3)
            answer = (
                self.coach.answer_why(state, analysis)
                if analysis
                else "Run engine analysis first so I can explain."
            )
            topic = "why"
        elif any(
            key in q
            for key in ("opening", "play against", "what should i play", "good move")
        ):
            answer = self._opening_answer(state)
            topic = "opening"
        elif any(
            term in q
            for term in ("explain", "what is", "what are", "define", "how does")
        ):
            key = (
                q.replace("explain", "")
                .replace("what is", "")
                .replace("what are", "")
                .replace("define", "")
                .strip(" ?.")
            )
            answer = self._glossary_answer(key) or self._concept_answer(q)
            topic = "glossary"
        elif "endgame" in q:
            answer = self._endgame_answer(state, q)
            topic = "endgame"
        elif "sacrifice" in q:
            answer = self._sacrifice_answer(state, analysis, q)
            topic = "sacrifice"
        elif (
            "weakness" in q
            or "weaknesses" in q
            or "improve" in q
            or "analyze me" in q
            or "analyse me" in q
        ):
            answer = self._weakness_answer(review)
            topic = "weakness"
        elif "exercise" in q or "drill" in q or "puzzle" in q:
            answer = self._exercise_answer()
            topic = "exercise"
        elif state is not None:
            answer = self._position_answer(state, analysis)
            topic = "position"
        else:
            answer = (
                "I can explain chess concepts, discuss your position, suggest a study plan, "
                "and point out recurring weaknesses. Try asking: 'What should I study?', "
                "'Explain the position', or 'Why is that the best move?'"
            )
        msg = CoachMessage(role="coach", text=answer, topic=topic)
        self.history.append(msg)
        return msg

    # --------------------------------------------------------------- answers
    def _help_text(self) -> str:
        return (
            "Coach commands:\n"
            "• 'Explain the position' — overview of the current position.\n"
            "• 'Why is that the best move?' — engine explanation with plans.\n"
            "• 'What should I study?' — personalised study plan from your statistics.\n"
            "• 'Explain the opening' — plans and ideas for the current opening.\n"
            "• 'What is a pin/fork/... ' — glossary definitions.\n"
            "• 'Teach me an endgame' — endgame principles and techniques.\n"
            "• 'Explain sacrifice' — how to evaluate sacrifices.\n"
            "• 'Detect my weaknesses' — recurring mistakes and what to practise."
        )

    def _glossary_answer(self, key: str) -> str:
        clean = key.replace("a ", "", 1).strip()
        for term, definition in GLOSSARY.items():
            if term in clean or clean in term:
                return definition
        return ""

    def _concept_answer(self, query: str) -> str:
        for topic, text in CONCEPT_TOPICS.items():
            if topic in query:
                return text
        return (
            "I don't have a specific definition for that term, but here's a good habit: "
            "before every move, ask what your opponent threatens, what your forcing moves are, "
            "and whether any piece is loose."
        )

    def _opening_answer(self, state: GameState | None) -> str:
        if state is None:
            return self.coach.explain_opening(None)
        info = self.opening_book.info_for_state(state)
        if info is not None:
            self.current_opening_name = info.name
            return self.coach.explain_opening(info.to_dict())
        return (
            "You are out of the opening book. Replay the opening principles: develop pieces, "
            "control the centre and castle. Tell me which opening you want to learn and I can "
            "lay out its plans, typical continuations and common mistakes."
        )

    def _endgame_answer(self, state: GameState | None, query: str) -> str:
        from ..core.endgame import endgame_key_ideas, explain_position

        if state is None:
            return self.coach.study_plan(["endgames"])
        q = query.lower()
        extra = ""
        ideas = endgame_key_ideas()
        for concept, text in ideas.items():
            if concept.lower() in q:
                extra = f"{concept}: {text}"
                break
        return (explain_position(state) + " " + extra).strip()

    def _sacrifice_answer(
        self, state: GameState | None, analysis: AnalysisResult | None, query: str
    ) -> str:
        text = CONCEPT_TOPICS["sacrifice"]
        if (
            state is not None
            and analysis is not None
            and analysis.best_line is not None
            and analysis.best_line.best_move
        ):
            try:
                san = state.san(analysis.best_line.best_move)
                if state.board.is_capture(
                    state.board.parse_uci(analysis.best_line.best_move)
                ):
                    text += f" In the current position, {san} is a forcing capture recommended by the engine."
            except ValueError:
                pass
        return text

    def _personal_coach(self):
        if self.database is None:
            return None
        try:
            from .personal_coach import PersonalCoach

            return PersonalCoach(self.database, self.engine, self.opening_book)
        except Exception:
            return None

    def _study_plan_answer(self) -> str:
        pc = self._personal_coach()
        if pc is not None:
            return pc.profile_text()
        weaknesses: list[str] = []
        if self.statistics is not None:
            stats = self.statistics.compute()
            if stats.games_played:
                score_rate = (stats.wins + 0.5 * stats.draws) / stats.games_played
                if score_rate < 0.5:
                    weaknesses.append("openings")
                if stats.avg_cp_loss > 60:
                    weaknesses.append("tactics")
        if not weaknesses:
            weaknesses = ["tactics", "openings", "endgames"]
        return self.coach.study_plan(weaknesses)

    def _weakness_answer(self, review: GameReview | None) -> str:
        if review is not None:
            totals: dict[str, int] = {}
            for side in ("white", "black"):
                for k, v in review.counts.get(side, {}).items():
                    totals[k] = totals.get(k, 0) + v
            blunders = totals.get("Blunder", 0)
            mistakes = totals.get("Mistake", 0)
            inaccuracies = totals.get("Inaccuracy", 0)
            if blunders or mistakes:
                return (
                    f"You had {blunders} blunders, {mistakes} mistakes and {inaccuracies} inaccuracies. "
                    "Most errors came from tactical oversights; solve puzzles daily and do a "
                    "pre-move checklist: checks, captures, threats."
                )
            return "Your game was accurate — keep playing and focus on longer calculations."
        pc = self._personal_coach()
        if pc is not None:
            report = pc.detect_weaknesses()
            if report.has_any():
                return report.to_text()
        if self.statistics is not None:
            stats = self.statistics.compute()
            if stats.games_played:
                return (
                    f"You have played {stats.games_played} games with a {stats.wins}/{stats.losses}/"
                    f"{stats.draws} record and {stats.avg_cp_loss:.0f} ACPL. Focus first on tactics "
                    "and your worst-scoring openings."
                )
        return "Play a few games or review one and I'll pinpoint your recurring weaknesses."

    def _exercise_answer(self) -> str:
        pc = self._personal_coach()
        if pc is not None:
            exercises = pc.generate_exercises(limit=5)
            if exercises:
                return (
                    "Personalised exercises from your games: "
                    + "; ".join(e.description[:80] for e in exercises[:3])
                    + ". Open Chess Intelligence → Personal Coach to practise them."
                )
        return (
            "Personalised exercises: open Training → Puzzle mode for tactical motifs, "
            "Guess the Best Move for calculation, and Endgame Trainer for technique. "
            "Aim for 10 puzzles a day and retry any you miss."
        )

    def _position_answer(
        self, state: GameState, analysis: AnalysisResult | None
    ) -> str:
        if analysis is None and self.engine is not None:
            analysis = self.engine.analyse(state, depth=8, time_ms=500, multipv=2)
        if analysis is None:
            return "I need engine analysis to describe the position."
        opening_info = analysis.opening or (
            self.opening_book.info_for_state(state).to_dict()
            if self.opening_book.info_for_state(state)
            else None
        )
        parts = []
        if analysis.evaluation is not None:
            parts.append(" ".join(analysis.evaluation.explanations[:4]))
        if analysis.best_line is not None:
            parts.append(self.coach.full_explanation(state, analysis.best_line))
        if opening_info:
            parts.insert(0, self.coach.explain_opening(opening_info))
        return " ".join(p for p in parts if p) or "The position is roughly balanced."

    def quick_topics(self) -> list[str]:
        return [
            "Explain the position",
            "Why is that the best move?",
            "What should I study?",
            "Explain the opening",
            "Teach me an endgame",
            "Detect my weaknesses",
            "What is a pin?",
            "What is a fork?",
        ]
