"""AI Coach: natural-language move explanations, hints, and study guidance."""

from __future__ import annotations

import chess

from ..models import AnalysisResult, EngineLine, MoveClassification, TacticalMotif
from .board_state import GameState
from .tactics import detect_motifs, detect_threats
from .evaluator import MATERIAL, game_phase

PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}

STUDY_PLANS = {
    "tactics": [
        "Solve 10 puzzles daily, focusing on pins, forks and discovered attacks.",
        "Review every missed tactic from your games and note the pattern.",
    ],
    "endgames": [
        "Practice rook-and-king vs king, then Lucena and Philidor positions.",
        "Spend 15 minutes a day on basic matings with bishop+knight and queen.",
    ],
    "openings": [
        "Learn the ideas and typical plans behind one opening for each colour.",
        "Play blitz games from your main openings and note deviations.",
    ],
    "positional": [
        "Study pawn structures (isolated, doubled, passed) and piece activity.",
        "Annotate three master games per week focusing on plans, not moves.",
    ],
    "time": [
        "Play longer time controls and track time per move in the statistics panel.",
        "Use a clock with increment and practise spending time on critical moves.",
    ],
}


class CoachEngine:
    """Explains moves, produces progressive hints, and gives study advice."""

    def explain_move(
        self,
        before: GameState,
        san: str,
        analysis_before: AnalysisResult,
        analysis_after: AnalysisResult | None = None,
        classification: MoveClassification | None = None,
    ) -> str:
        """Return a natural-language explanation of the played move."""
        parts: list[str] = []
        best_line = analysis_before.best_line
        best_move = best_line.best_move if best_line else None
        color = before.turn_color
        side_word = "White" if color == chess.WHITE else "Black"

        if classification is not None:
            parts.append(f"{side_word} played {san} ({classification.value}).")
        else:
            parts.append(f"{side_word} played {san}.")

        # Compare evaluation
        if analysis_after is not None and analysis_after.best_line is not None:
            after_cp = analysis_after.best_line.score_cp
            before_cp = best_line.score_cp if best_line else None
            if before_cp is not None and after_cp is not None:
                delta = after_cp - before_cp
                if color == chess.BLACK:
                    delta = -delta
                if delta >= 50:
                    parts.append(
                        f"This improves {side_word}'s position by about {abs(delta) / 100:.1f} pawns."
                    )
                elif delta <= -80:
                    parts.append(
                        f"This drops the evaluation by about {abs(delta) / 100:.1f} pawns."
                    )

        # Motifs in the resulting position
        after_state = before.make_move(san)
        motifs = detect_motifs(after_state)
        if motifs:
            top = motifs[0]
            parts.append(f"Tactical theme: {top.name} — {top.description}")

        # Resulting threats against the opponent
        threats = detect_threats(after_state)
        if threats.hanging_pieces:
            parts.append("Additionally, " + "; ".join(threats.hanging_pieces[:2]) + ".")
        if threats.mating_attack:
            parts.append("There is a mating threat to deal with.")

        # Best move advice
        try:
            played_uci = before.parse_move(san).uci()
        except ValueError:
            played_uci = ""
        if (
            best_move
            and best_move != played_uci
            and classification
            not in (
                MoveClassification.BEST,
                MoveClassification.BRILLIANT,
                MoveClassification.BOOK,
                MoveClassification.FORCED,
                MoveClassification.ONLY_MOVE,
            )
        ):
            try:
                best_san = before.san(best_move)
            except ValueError:
                best_san = best_move
            parts.append(f"Engine recommendation: {best_san}.")
        elif best_line and best_line.pv:
            parts.extend(self._explain_pv(before, best_line.pv[:5]))

        parts.append(self._piece_improvement_note(before, san))
        parts.append(self._plan_note(before))
        return " ".join(p for p in parts if p)

    def _explain_pv(self, state: GameState, pv: list[str]) -> list[str]:
        notes: list[str] = []
        board = state.to_chess()
        for uci in pv[:4]:
            try:
                move = board.parse_uci(uci)
                san = board.san(move)
            except ValueError:
                break
            piece = board.piece_at(move.from_square)
            if piece is not None:
                if piece.piece_type == chess.PAWN:
                    note = (
                        f"...{san}"
                        if board.turn == chess.BLACK
                        else f"{state.fullmove_number}.{san}"
                    )
                    notes.append(note)
                elif board.is_capture(move):
                    notes.append(f"capture {san} wins material")
                elif board.gives_check(move):
                    notes.append(f"check {san} forces a response")
            board.push(move)
        if notes:
            return ["Main line: " + ", ".join(notes) + "."]
        return []

    def _piece_improvement_note(self, before: GameState, san: str) -> str:
        try:
            move = before.parse_move(san)
        except ValueError:
            return ""
        piece = before.board.piece_at(move.from_square)
        if piece is None:
            return ""
        name = PIECE_NAMES[piece.piece_type]
        if piece.piece_type == chess.KNIGHT:
            return f"The {name} moves to {chess.square_name(move.to_square)}, increasing activity."
        if piece.piece_type == chess.BISHOP:
            return f"The {name} repositions to {chess.square_name(move.to_square)}, eyeing diagonals."
        if piece.piece_type == chess.ROOK:
            return f"The rook shifts to {chess.square_name(move.to_square)} to improve its file."
        if piece.piece_type == chess.KING and before.board.is_castling(move):
            return "Castling completes development and tucks the king away safely."
        return ""

    def _plan_note(self, before: GameState) -> str:
        phase, _ = game_phase(before.board)
        if str(phase.value) == "Opening":
            return "In the opening, prioritise development, king safety and central control."
        if str(phase.value) == "Middlegame":
            return "Middlegame plan: improve your worst-placed piece and target the opponent's king."
        return "In the endgame, activate the king and push passed pawns."

    def hints(
        self, state: GameState, best_line: EngineLine | None, level: int = 1
    ) -> str:
        """Progressive hints (1..5) without revealing the answer immediately."""
        if best_line is None or not best_line.best_move:
            return "No engine line available — try running analysis first."
        uci = best_line.best_move
        try:
            move = state.board.parse_uci(uci)
        except ValueError:
            return "Hint unavailable: the engine move could not be parsed."
        piece = state.board.piece_at(move.from_square)
        piece_name = PIECE_NAMES[piece.piece_type] if piece else "piece"
        from_sq = chess.square_name(move.from_square)
        to_sq = chess.square_name(move.to_square)
        level = max(1, min(5, level))
        if level == 1:
            return self._idea_hint(state, move, piece_name)
        if level == 2:
            return f"Look at moving your {piece_name} that is on {from_sq}."
        if level == 3:
            # Candidate squares: the best target plus two nearby alternatives
            targets = [to_sq]
            for sq in state.board.attacks(move.from_square):
                name = chess.square_name(sq)
                if name not in targets and not state.board.is_attacked_by(
                    not state.board.turn, sq
                ):
                    targets.append(name)
                if len(targets) >= 3:
                    break
            return "Consider moving it to one of: " + ", ".join(targets) + "."
        if level == 4:
            return f"Best move: {from_sq} to {to_sq} ({self._san(state, move)})."
        return self.full_explanation(state, best_line)

    def _idea_hint(self, state: GameState, move: chess.Move, piece_name: str) -> str:
        board = state.board
        if board.gives_check(move):
            return "Look for an active checking move to seize the initiative."
        if board.is_capture(move):
            return "Look for a favorable capture or exchange."
        if board.is_castling(move):
            return "King safety is the priority — consider castling."
        return (
            "Improve the activity of your pieces and look for a forcing continuation."
        )

    def _san(self, state: GameState, move: chess.Move) -> str:
        try:
            return state.board.san(move)
        except ValueError:
            return move.uci()

    def full_explanation(self, state: GameState, best_line: EngineLine) -> str:
        if not best_line.best_move:
            return "No best move available."
        start = state.copy()
        best_uci = best_line.best_move
        try:
            san = state.san(best_uci)
        except ValueError:
            san = best_uci
        after = state.make_move(best_uci)
        motifs = detect_motifs(after)
        eval_text = best_line.white_score_text()
        parts = [f"Best move: {san} (evaluation {eval_text})."]
        if motifs:
            parts.append(f"It creates a {motifs[0].name}: {motifs[0].description}")
        pv = best_line.pv
        if len(pv) > 1:
            parts.extend(self._explain_pv(start, pv[:5]))
        parts.append(self._plan_note(state))
        return " ".join(parts)

    def answer_why(self, state: GameState, analysis: AnalysisResult) -> str:
        """Answer follow-up 'why' questions about the position."""
        lines = analysis.lines
        if not lines or lines[0].best_move is None:
            return "There is no engine suggestion for this position."
        best = lines[0]
        explanation = self.full_explanation(state, best)
        if len(lines) > 1:
            alternatives = []
            for line in lines[1:3]:
                if line.best_move:
                    try:
                        alternatives.append(state.san(line.best_move))
                    except ValueError:
                        pass
            if alternatives:
                explanation += (
                    " Other candidate moves: " + ", ".join(alternatives) + "."
                )
        return explanation

    def explain_opening(self, opening: dict | None) -> str:
        if not opening:
            return "This position is out of the book; rely on general principles."
        parts = [
            f"{opening['name']} ({opening['eco']}) — {opening.get('variation', '')}.",
        ]
        plans = opening.get("plans") or []
        if plans:
            parts.append("Typical plans: " + " ".join(plans[:2]))
        ideas = opening.get("ideas") or []
        if ideas:
            parts.append("Key ideas: " + " ".join(ideas[:2]))
        themes = opening.get("tactical_themes") or []
        if themes:
            parts.append("Tactical themes: " + ", ".join(themes) + ".")
        mistakes = opening.get("common_mistakes") or []
        if mistakes:
            parts.append("Common mistakes: " + " ".join(mistakes[:2]))
        return " ".join(parts)

    def study_plan(self, weaknesses: list[str] | None = None) -> str:
        weaknesses = weaknesses or ["tactics", "openings", "endgames"]
        parts = ["Personalised study plan:"]
        for key in weaknesses:
            plan = STUDY_PLANS.get(key)
            if plan:
                parts.append(f"• {key.title()}: " + " ".join(plan))
        return "\n".join(parts)

    def explain_endgame_theme(self, state: GameState) -> str:
        board = state.board
        material = [
            (chess.square_name(sq), board.piece_at(sq).piece_type)
            for sq in board.piece_map()
        ]
        # Count pieces
        counts: dict[int, int] = {}
        for sq, piece in board.piece_map().items():
            counts[piece.piece_type] = counts.get(piece.piece_type, 0) + 1
        has_rook = counts.get(chess.ROOK, 0) > 0
        has_pawn = counts.get(chess.PAWN, 0) > 0
        if has_rook and has_pawn:
            return (
                "Rook ending: place your rook on the active file and consider Lucena "
                "(building a bridge) or Philidor (third-rank defence) techniques."
            )
        if not has_pawn and counts.get(chess.QUEEN, 0) == 1:
            return "Queen ending: centralize your king and keep checks in reserve; avoid stalemate traps."
        if not has_pawn and counts.get(chess.ROOK, 0) == 1:
            return "Rook ending: use the opposition and cut-off the enemy king to win."
        if counts.get(chess.BISHOP, 0) and counts.get(chess.KNIGHT, 0):
            return "Minor-piece ending: coordinate the bishop and knight to mate or support a passed pawn."
        if counts.get(chess.PAWN, 0) > 0 and counts.get(chess.ROOK, 0) == 0:
            return "Pawn ending: king activity and the opposition (triangulation) decide the game."
        return "Endgame principle: activate the king and create a passed pawn."

    def analyze_weaknesses(self, reviews: list[dict] | None = None) -> list[str]:
        """Infer recurring weaknesses from aggregated statistics/reviews."""
        weaknesses: list[str] = []
        if not reviews:
            return ["tactics", "openings", "endgames"]
        blunders = sum(r.get("blunders", 0) for r in reviews)
        if blunders >= 2:
            weaknesses.append("tactics")
        return weaknesses or ["tactics", "openings", "endgames"]
