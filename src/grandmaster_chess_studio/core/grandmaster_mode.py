"""Advanced "Think Like a Grandmaster" mode.

A professional training workflow for intermediate/advanced players:

1. **Independent thinking** — the player is given a critical position and
   thinks without interruption (may analyse, try candidate moves, calculate).
2. **Commit** — the player commits to a move (or selects candidates).
3. **Deep review** — a Grandmaster Thinking Report explains what a strong
   player notices first, the critical factors, the candidate move comparison,
   a calculation report, and practical advice.
4. **Reveal** — after committing, the player sees their idea, the stronger
   idea, and the Grandmaster approach (difference in thinking).

Positions can come from the user's own games, the built-in GM game/tactic
library, engine analysis, or opening mistakes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import chess

from ..models import AnalysisResult, EngineLine, MoveAnalysis, MoveClassification
from .board_state import GameState
from .coach import CoachEngine
from .endgame import assess_endgame
from .evaluator import PositionEvaluator, game_phase
from .tactics import detect_motifs, detect_threats


# --------------------------------------------------------------------------
# Data models
# --------------------------------------------------------------------------
@dataclass
class CriticalFactor:
    """One critical factor of the position."""

    category: str  # strategic | tactical | plan | dynamic | defensive | calculation
    text: str
    importance: int = 1  # 1..3


@dataclass
class CandidateMove:
    """A candidate move with professional-style commentary."""

    move_uci: str
    move_san: str
    evaluation_text: str  # e.g. "+1.2"
    white_cp: int | None = None
    mate: int | None = None
    idea: str = ""
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    resulting: str = ""
    is_best: bool = False
    pv: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "move_uci": self.move_uci, "move_san": self.move_san,
            "evaluation": self.evaluation_text, "white_cp": self.white_cp,
            "mate": self.mate, "idea": self.idea, "strengths": list(self.strengths),
            "weaknesses": list(self.weaknesses), "resulting": self.resulting,
            "is_best": self.is_best, "pv": list(self.pv),
        }


@dataclass
class PositionAssessment:
    """What the position demands; who is better; what type of position it is."""

    summary: str
    demands: str
    advantage: str
    position_type: str
    first_notice: str
    eval_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary, "demands": self.demands,
            "advantage": self.advantage, "position_type": self.position_type,
            "first_notice": self.first_notice, "eval_text": self.eval_text,
        }


@dataclass
class CandidateComparison:
    """Side-by-side comparison of the player's move vs the GM candidate."""

    player: CandidateMove | None = None
    grandmaster: CandidateMove | None = None
    delta_text: str = ""
    verdict: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "player": self.player.to_dict() if self.player else None,
            "grandmaster": self.grandmaster.to_dict() if self.grandmaster else None,
            "delta": self.delta_text, "verdict": self.verdict,
        }


@dataclass
class CalculationNote:
    """One line of the calculation report."""

    line: str
    verdict: str  # "works" | "fails" | "unclear"
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {"line": self.line, "verdict": self.verdict,
                "explanation": self.explanation}


@dataclass
class ThinkingReport:
    """The full Grandmaster Thinking Report for one committed move."""

    fen: str
    committed_move: str
    committed_san: str
    side_to_move: str
    assessment: PositionAssessment
    critical_factors: list[CriticalFactor] = field(default_factory=list)
    candidates: list[CandidateMove] = field(default_factory=list)
    comparison: CandidateComparison = field(default_factory=CandidateComparison)
    calculation: list[CalculationNote] = field(default_factory=list)
    practical_advice: str = ""
    mistake_analysis: str = ""
    your_idea: str = ""
    stronger_idea: str = ""
    gm_approach: str = ""
    classification: MoveClassification = MoveClassification.GOOD
    cp_loss: int = 0
    accuracy: float = 100.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "fen": self.fen, "committed_move": self.committed_move,
            "committed_san": self.committed_san, "side_to_move": self.side_to_move,
            "assessment": self.assessment.to_dict(),
            "critical_factors": [f.__dict__ for f in self.critical_factors],
            "candidates": [c.to_dict() for c in self.candidates],
            "comparison": self.comparison.to_dict(),
            "calculation": [c.to_dict() for c in self.calculation],
            "practical_advice": self.practical_advice,
            "mistake_analysis": self.mistake_analysis,
            "your_idea": self.your_idea, "stronger_idea": self.stronger_idea,
            "gm_approach": self.gm_approach,
            "classification": self.classification.value,
            "cp_loss": self.cp_loss, "accuracy": self.accuracy,
        }


@dataclass
class TrainingPosition:
    """A critical position presented to the player."""

    id: str
    fen: str
    source: str  # "user_game" | "gm_game" | "engine" | "opening" | "tactic"
    theme: str
    description: str
    solution_uci: str = ""
    solution_san: str = ""
    difficulty: int = 2  # 1..3
    game_id: int | None = None
    ply: int = 0
    side_to_move: str = "white"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "fen": self.fen, "source": self.source,
            "theme": self.theme, "description": self.description,
            "solution_uci": self.solution_uci, "solution_san": self.solution_san,
            "difficulty": self.difficulty, "game_id": self.game_id,
            "ply": self.ply, "side_to_move": self.side_to_move,
        }


# --------------------------------------------------------------------------
# Position analysis helpers
# --------------------------------------------------------------------------
def _piece_name(piece_type: int) -> str:
    return {
        chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop",
        chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king",
    }.get(piece_type, "piece")


def _is_light_square(sq: int) -> bool:
    return (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 0


def _describe_weak_squares(board: chess.Board) -> str:
    """Find weak colour-complex squares (e.g. weak dark squares)."""
    # Count enemy pawns on light/dark squares for the side to move.
    turn = board.turn
    dark_attacked = light_attacked = 0
    for sq in chess.SQUARES:
        if board.piece_at(sq) is not None:
            continue
        if board.is_attacked_by(not turn, sq) and not board.is_attacked_by(turn, sq):
            if _is_light_square(sq):
                light_attacked += 1
            else:
                dark_attacked += 1
    if dark_attacked > light_attacked + 1:
        return f"{'White' if turn else 'Black'} has weak dark squares ({dark_attacked} undefended dark squares attacked)."
    if light_attacked > dark_attacked + 1:
        return f"{'White' if turn else 'Black'} has weak light squares ({light_attacked} undefended light squares attacked)."
    return ""


def _describe_space(board: chess.Board) -> str:
    evaluator = PositionEvaluator()
    # Try to get explanations for a richer sentence.
    try:
        breakdown = evaluator.evaluate(GameState(board=board))
    except Exception:
        return ""
    notes = []
    for exp in breakdown.explanations:
        if "space" in exp.lower() or "mobility" in exp.lower() or "controls" in exp.lower():
            notes.append(exp)
    return " ".join(notes[:2])


def build_position_assessment(
    state: GameState, analysis: AnalysisResult | None = None
) -> PositionAssessment:
    """Explain what the position demands, who is better and what type it is."""
    board = state.board
    phase, fraction = game_phase(board)
    endgame = assess_endgame(state)
    best_line = analysis.best_line if analysis else None
    eval_text = best_line.white_score_text() if best_line else "0.00"

    side = "White" if board.turn == chess.WHITE else "Black"
    white_cp = 0
    if best_line is not None:
        if best_line.mate is not None:
            white_cp = 1000 if best_line.mate > 0 else -1000
        else:
            white_cp = best_line.score_cp or 0

    if abs(white_cp) < 40:
        advantage = "The position is roughly balanced — neither side has a clear advantage."
    elif white_cp > 0:
        advantage = (
            f"White is better ({eval_text}). White should press and avoid unnecessary exchanges."
            if white_cp < 150 else
            f"White has a clear advantage ({eval_text}) and should convert it carefully."
        )
    else:
        advantage = (
            f"Black is better ({eval_text}). Black should press and avoid unnecessary exchanges."
            if white_cp > -150 else
            f"Black has a clear advantage ({eval_text}) and should convert it carefully."
        )
    if endgame.is_endgame:
        advantage += " This is an endgame — king activity and pawn structure dominate."

    breakdown_notes = analysis.evaluation.explanations if analysis and analysis.evaluation else []
    first_notice_parts: list[str] = []
    weak = _describe_weak_squares(board)
    if weak:
        first_notice_parts.append(weak)
    # Tactical opportunities
    motifs = detect_motifs(state)
    if motifs:
        top = motifs[0]
        first_notice_parts.append(f"A tactical motif is present: {top.name} — {top.description}")
    # Imbalances: material, space, bishop pair
    space_note = _describe_space(board)
    if space_note:
        first_notice_parts.append(space_note)
    if breakdown_notes:
        first_notice_parts.extend(breakdown_notes[:2])
    if not first_notice_parts:
        first_notice_parts.append(
            "There is no immediate tactical imbalance; the main features are piece activity and pawn structure."
        )
    first_notice = " ".join(first_notice_parts[:3])

    position_type = _classify_position_type(board, phase.value, motifs)
    demands = _position_demands(board, position_type, motifs, endgame)

    summary = (
        f"{position_type}. {advantage} {side} to move."
    )
    return PositionAssessment(
        summary=summary, demands=demands, advantage=advantage,
        position_type=position_type, first_notice=first_notice, eval_text=eval_text,
    )


def _classify_position_type(board: chess.Board, phase: str, motifs: list) -> str:
    material = sum(
        {chess.QUEEN: 9, chess.ROOK: 5, chess.BISHOP: 3, chess.KNIGHT: 3, chess.PAWN: 1}.get(
            p.piece_type, 0
        )
        for p in board.piece_map().values()
    )
    if phase == "Endgame" or material <= 24:
        return "Endgame — technical conversion and precision matter"
    if motifs:
        return f"Sharp/forcing middlegame with tactical chances ({motifs[0].name})"
    if phase == "Opening":
        return "Opening — development, king safety and central control"
    return "Strategic middlegame"


def _position_demands(board: chess.Board, position_type: str, motifs: list,
                      endgame) -> str:
    if endgame.is_endgame:
        return "Activate the king, create passed pawns and calculate precisely before exchanges."
    if motifs:
        return "Calculate forcing lines first — checks, captures and threats — and verify your king is safe."
    if "Opening" in position_type:
        return "Develop pieces, castle, contest the centre and avoid unnecessary pawn moves."
    return (
        "Improve your worst-placed piece, identify the opponent's main threat, "
        "and choose a plan that exploits a structural weakness."
    )


def build_critical_factors(
    state: GameState, analysis: AnalysisResult | None = None
) -> list[CriticalFactor]:
    """Return strategic, tactical, plan, dynamic, defensive and calculation factors."""
    board = state.board
    factors: list[CriticalFactor] = []
    cands = build_candidates(state, analysis, limit=3)
    best_tactical = cands and any("check" in c.idea.lower() or "fork" in c.idea.lower()
                                  or "capture" in c.idea.lower() for c in cands)

    # Strategic imbalances
    breakdown = (
        analysis.evaluation
        if analysis is not None and analysis.evaluation is not None
        else PositionEvaluator().evaluate(state)
    )
    if breakdown.material:
        lead = "White" if breakdown.material > 0 else "Black"
        factors.append(CriticalFactor(
            "strategic", f"Material: {lead} leads by {abs(breakdown.material) / 100:.1f} pawns.", 3))
    if breakdown.pawn_structure:
        side = "White" if breakdown.pawn_structure > 0 else "Black"
        factors.append(CriticalFactor("strategic", f"Pawn structure favours {side}.", 2))
    if breakdown.king_safety:
        side = "White" if breakdown.king_safety > 0 else "Black"
        factors.append(CriticalFactor("strategic", f"King safety favours {side}.", 2))
    weak = _describe_weak_squares(board)
    if weak:
        factors.append(CriticalFactor("strategic", weak, 2))

    # Tactical opportunities
    motifs = detect_motifs(state)
    if motifs:
        top = motifs[0]
        factors.append(CriticalFactor(
            "tactical", f"{top.name}: {top.description}", 3))
    elif best_tactical:
        factors.append(CriticalFactor("tactical", "Forcing moves are available — checks, captures or threats.", 2))

    # Long-term plans
    phase, _ = game_phase(board)
    if str(phase.value) == "Opening":
        factors.append(CriticalFactor("plan", "Complete development and castle before launching an attack.", 2))
    elif str(phase.value) == "Endgame":
        factors.append(CriticalFactor("plan", "Centralise the king and push passed pawns.", 2))
    else:
        factors.append(CriticalFactor(
            "plan", "Improve the worst-placed piece and create a target on a weak square.", 2))

    # Dynamic advantages
    if breakdown.mobility > 20:
        factors.append(CriticalFactor("dynamic", "Piece mobility is an important dynamic advantage.", 1))
    if breakdown.center_control:
        side = "White" if breakdown.center_control > 0 else "Black"
        factors.append(CriticalFactor("dynamic", f"Centre control favours {side}.", 1))

    # Defensive resources
    threats = detect_threats(state)
    if threats.hanging_pieces:
        factors.append(CriticalFactor(
            "defensive", "Watch out: " + threats.hanging_pieces[0], 2))
    if threats.mating_attack:
        factors.append(CriticalFactor("defensive", "A mating threat exists — defend accurately.", 3))
    if not factors:
        factors.append(CriticalFactor("defensive", "No immediate defensive emergency; stay alert to threats.", 1))

    # Calculation requirements
    if motifs or board.is_check():
        factors.append(CriticalFactor(
            "calculation", "Calculate forcing variations accurately; quiet moves can wait.", 2))
    else:
        factors.append(CriticalFactor(
            "calculation", "Compare candidate moves with concrete lines rather than intuition alone.", 1))

    # De-duplicate by text
    seen: set[str] = set()
    unique: list[CriticalFactor] = []
    for f in factors:
        if f.text not in seen:
            seen.add(f.text)
            unique.append(f)
    return unique[:10]


def _line_motifs(board: chess.Board, move: chess.Move) -> list[str]:
    nxt = board.copy(stack=False)
    try:
        nxt.push(move)
    except Exception:
        return []
    return [m.name for m in detect_motifs(GameState(board=nxt)) if move.uci() in m.moves]


def build_candidates(
    state: GameState, analysis: AnalysisResult | None, limit: int = 4
) -> list[CandidateMove]:
    """Turn the engine's MultiPV lines into professional candidate descriptions."""
    board = state.board
    out: list[CandidateMove] = []
    lines: list[EngineLine] = list(analysis.lines) if analysis and analysis.lines else []
    if not lines and analysis is not None and analysis.best_line is not None:
        lines = [analysis.best_line]
    for idx, line in enumerate(lines[:limit]):
        if not line.best_move:
            continue
        try:
            move = board.parse_uci(line.best_move)
            san = board.san(move)
        except ValueError:
            continue
        idea = _candidate_idea(board, move, san, line)
        strengths = _candidate_strengths(board, move, line)
        weaknesses = _candidate_weaknesses(board, move)
        resulting = _resulting_position_text(board, move, line)
        out.append(CandidateMove(
            move_uci=move.uci(), move_san=san,
            evaluation_text=line.white_score_text(),
            white_cp=line.score_cp, mate=line.mate,
            idea=idea, strengths=strengths, weaknesses=weaknesses,
            resulting=resulting, is_best=(idx == 0), pv=list(line.pv),
        ))
    return out


def _candidate_idea(board: chess.Board, move: chess.Move, san: str,
                    line: EngineLine) -> str:
    ideas: list[str] = []
    if board.is_castling(move):
        ideas.append("castles to safeguard the king and connect the rooks")
    if board.is_capture(move):
        victim = board.piece_at(move.to_square)
        if victim is not None:
            ideas.append(f"captures the {_piece_name(victim.piece_type)} on {chess.square_name(move.to_square)}")
    if move.promotion is not None:
        ideas.append("promotes the pawn")
    if board.gives_check(move):
        ideas.append("gives check to force a response")
    motifs = _line_motifs(board, move)
    if motifs:
        ideas.append(f"creates a {motifs[0]}")
    piece = board.piece_at(move.from_square)
    if piece is not None and not ideas:
        ideas.append(
            f"improves the {_piece_name(piece.piece_type)} from {chess.square_name(move.from_square)} "
            f"to {chess.square_name(move.to_square)}"
        )
    if len(line.pv) > 1:
        ideas.append("keeps the initiative and follows with a clear plan")
    return "; ".join(ideas).capitalize() if ideas else "A solid continuation."


def _candidate_strengths(board: chess.Board, move: chess.Move,
                         line: EngineLine) -> list[str]:
    strengths: list[str] = []
    if board.gives_check(move):
        strengths.append("Forcing — the opponent must respond.")
    if board.is_capture(move):
        strengths.append("Wins material or exchanges favorably.")
    motifs = _line_motifs(board, move)
    if motifs:
        strengths.append(f"Creates a tactical theme ({motifs[0]}).")
    if board.is_castling(move):
        strengths.append("Improves king safety.")
    if line.score_cp is not None and line.score_cp > 50:
        strengths.append("Maintains a strong evaluation.")
    elif (line.score_cp or 0) >= 0:
        strengths.append("Keeps the position balanced or slightly better.")
    if not strengths:
        strengths.append("Improves coordination without creating weaknesses.")
    return strengths[:4]


def _candidate_weaknesses(board: chess.Board, move: chess.Move) -> list[str]:
    weaknesses: list[str] = []
    nxt = board.copy(stack=False)
    try:
        nxt.push(move)
    except Exception:
        return weaknesses
    piece = nxt.piece_at(move.to_square)
    if piece is not None:
        attackers = list(nxt.attackers(not piece.color, move.to_square))
        defenders = list(nxt.attackers(piece.color, move.to_square))
        if attackers and not defenders:
            weaknesses.append("The piece may be undefended on its new square.")
        elif attackers and defenders:
            cheapest = min(nxt.piece_at(a).piece_type for a in attackers)
            if cheapest < piece.piece_type:
                weaknesses.append("The piece could become a target of a cheaper attacker.")
    if nxt.is_check() and not board.is_check():
        weaknesses.append("Allows a check — verify king safety.")
    if not weaknesses:
        weaknesses.append("No obvious drawback, but check the opponent's counterplay.")
    return weaknesses[:2]


def _resulting_position_text(board: chess.Board, move: chess.Move,
                             line: EngineLine) -> str:
    nxt = board.copy(stack=False)
    nxt.push(move)
    phase, _ = game_phase(nxt)
    eval_text = line.white_score_text()
    if nxt.is_checkmate():
        return f"Checkmate! ({eval_text})"
    motif_names = ", ".join(m.name for m in detect_motifs(GameState(board=nxt))[:2])
    text = f"{phase.value} position, evaluation {eval_text}."
    if motif_names:
        text += f" Themes: {motif_names}."
    return text


# --------------------------------------------------------------------------
# Calculation report, comparison and thinking report
# --------------------------------------------------------------------------
def build_calculation_report(
    state: GameState, analysis: AnalysisResult | None, committed_uci: str | None = None
) -> list[CalculationNote]:
    """Explain the key variations: what mattered and why moves failed."""
    board = state.board
    notes: list[CalculationNote] = []
    lines = list(analysis.lines) if analysis and analysis.lines else []
    if not lines:
        notes.append(CalculationNote(
            "No engine lines available", "unclear",
            "Run engine analysis to generate a calculation report.",
        ))
        return notes
    best = lines[0]
    best_san = _san(board, best.best_move)
    notes.append(CalculationNote(
        line=_pv_text(board, best.pv[:6]),
        verdict="works",
        explanation=(
            f"The main line: {best_san} evaluates {best.white_score_text()}. "
            "This is the variation a strong player calculates first."
        ),
    ))
    # Committed move if it differs from the best.
    if committed_uci and committed_uci != best.best_move:
        try:
            nxt = state.make_move(committed_uci)
            ma_board = state.board
            committed_san = _san(ma_board, committed_uci)
            # Find the matching candidate or note the failure.
            same = next((l for l in lines if l.best_move == committed_uci), None)
            if same is not None:
                notes.append(CalculationNote(
                    line=_pv_text(board, same.pv[:6]),
                    verdict="unclear",
                    explanation=(
                        f"Your move {committed_san} evaluates {same.white_score_text()} — "
                        "a viable but slightly less precise continuation."
                    ),
                ))
            else:
                notes.append(CalculationNote(
                    line=committed_san,
                    verdict="fails",
                    explanation=(
                        f"Your move {committed_san} was not among the engine's top lines; "
                        "it allowed a stronger reply. Check the candidate comparison for the improvement."
                    ),
                ))
        except ValueError:
            pass
    for line in lines[1:3]:
        if not line.best_move:
            continue
        san = _san(board, line.best_move)
        notes.append(CalculationNote(
            line=_pv_text(board, line.pv[:5]),
            verdict="works",
            explanation=(
                f"{san} ({line.white_score_text()}) is a strong alternative — "
                "the key tactical detail is to keep the initiative."
            ),
        ))
    return notes[:4]


def _san(board: chess.Board, uci: str | None) -> str:
    if not uci:
        return ""
    try:
        return board.san(board.parse_uci(uci))
    except ValueError:
        return uci


def _pv_text(board: chess.Board, pv: list[str]) -> str:
    """Return a readable PV: '1. e4 e5 2. Nf3' with white move numbers."""
    replay = board.copy(stack=False)
    parts: list[str] = []
    for i, uci in enumerate(pv):
        try:
            mv = replay.parse_uci(uci)
            san = replay.san(mv)
        except ValueError:
            break
        if replay.turn == chess.WHITE:
            parts.append(f"{replay.fullmove_number}. {san}")
        else:
            if i == 0:
                parts.append(f"{replay.fullmove_number}... {san}")
            else:
                parts.append(san)
        replay.push(mv)
    return " ".join(parts) or "(no variation)"


def compare_candidate_moves(
    state: GameState,
    analysis: AnalysisResult,
    committed_uci: str,
) -> CandidateComparison:
    """Compare the player's committed move with the Grandmaster candidate."""
    board = state.board
    candidates = build_candidates(state, analysis, limit=5)
    gm = candidates[0] if candidates else None
    player = next((c for c in candidates if c.move_uci == committed_uci), None)
    if player is None and committed_uci:
        # Build a candidate entry for an unlisted move from the analysis.
        try:
            mv = board.parse_uci(committed_uci)
            player = CandidateMove(
                move_uci=mv.uci(), move_san=board.san(mv),
                evaluation_text=_evaluation_after_move(state, committed_uci),
                idea=_candidate_idea(board, mv, board.san(mv), EngineLine(1, 8, 0, None)),
                strengths=_candidate_strengths(board, mv, EngineLine(1, 8, 0, None)),
                weaknesses=_candidate_weaknesses(board, mv),
                resulting="",
            )
            nxt = state.make_move(committed_uci)
            after_lines = nxt.board and None  # placeholder for clarity
        except ValueError:
            player = None
    delta_text = ""
    verdict = ""
    if player is not None and gm is not None:
        player_cp = player.white_cp
        gm_cp = gm.white_cp
        if player_cp is not None and gm_cp is not None:
            delta = gm_cp - player_cp
            sign = "+" if delta >= 0 else ""
            delta_text = f"{sign}{delta / 100:.2f} pawns"
        if player.move_uci == gm.move_uci:
            verdict = "You found the Grandmaster move!"
        elif player.mate is not None and player.mate > 0:
            verdict = "Forcing result — check the calculation report."
        elif player_cp is not None and gm_cp is not None and gm_cp - player_cp <= 30:
            verdict = "Close — your move is nearly as good as the engine's top choice."
        else:
            verdict = "The Grandmaster candidate is stronger — see why below."
    elif gm is not None:
        verdict = "The strongest continuation is shown above."
    return CandidateComparison(player=player, grandmaster=gm,
                               delta_text=delta_text, verdict=verdict)


def _evaluation_after_move(state: GameState, uci: str) -> str:
    """Fallback: evaluate the resulting position statically (white-relative)."""
    try:
        after = state.make_move(uci)
    except ValueError:
        return "n/a"
    breakdown = PositionEvaluator().evaluate(after)
    return f"{breakdown.white_cp / 100:+.2f}"


def analyse_mistake(
    state: GameState, committed_uci: str, committed_san: str,
    classification: MoveClassification, cp_loss: int,
    comparison: CandidateComparison, assessment: PositionAssessment,
) -> str:
    """Explain the chess reason behind a mistake — not just a number.

    Always returns a short evaluation of the move: for sound moves it explains
    why the move is good/acceptable, for mistakes it explains the deeper chess
    reason behind the error.
    """
    if classification in (
        MoveClassification.BEST, MoveClassification.EXCELLENT,
        MoveClassification.BOOK, MoveClassification.GREAT,
        MoveClassification.BRILLIANT, MoveClassification.FORCED,
        MoveClassification.ONLY_MOVE,
    ) and cp_loss <= 30:
        gm = comparison.grandmaster
        if gm is not None and gm.move_uci == committed_uci:
            return (
                f"{committed_san} is sound: it matches the Grandmaster's top choice "
                f"({gm.evaluation_text}) and keeps the position on course."
            )
        note = (
            f"{committed_san} is a sound move (loss {cp_loss} cp). "
            "No serious mistake here — keep checking the critical factors before committing."
        )
        if gm is not None and gm.move_uci != committed_uci:
            note += f" The Grandmaster candidate {gm.move_san} ({gm.evaluation_text}) is slightly more precise."
        return note
    parts: list[str] = []
    if classification in (MoveClassification.BLUNDER, MoveClassification.MISTAKE,
                          MoveClassification.MISSED_WIN, MoveClassification.MISSED_MATE):
        parts.append(f"{committed_san} was a {classification.value.lower()} (lost {cp_loss} cp).")
    else:
        parts.append(f"{committed_san} was an {classification.value.lower()} (lost {cp_loss} cp).")
    gm = comparison.grandmaster
    if gm is not None and gm.move_uci != committed_uci:
        reasons: list[str] = []
        if "check" in gm.idea.lower() or "forcing" in gm.idea.lower():
            reasons.append("it plays forcing chess and takes the initiative")
        if "capture" in gm.idea.lower():
            reasons.append("it resolves the tension in your favour")
        if "castl" in gm.idea.lower():
            reasons.append("it prioritizes king safety")
        if "creates a" in gm.idea.lower():
            reasons.append(gm.idea.split(";")[0].lower())
        if reasons:
            parts.append(
                f"The deeper issue: the stronger move {gm.move_san} works because "
                + "; ".join(reasons[:2]) + "."
            )
        else:
            parts.append(
                f"The stronger move was {gm.move_san} ({gm.evaluation_text}), keeping the position on course."
            )
    weaknesses = comparison.player.weaknesses if comparison.player else []
    if weaknesses:
        parts.append("Your move's drawback: " + weaknesses[0].rstrip("."))
    if assessment.demands:
        parts.append("Ask what the position demands: " + assessment.demands)
    return " ".join(parts)


def build_gm_approach(
    comparison: CandidateComparison, assessment: PositionAssessment,
) -> str:
    """Explain the difference between the player's thinking and a GM's."""
    gm = comparison.grandmaster
    player = comparison.player
    if gm is None:
        return "A strong player would first identify the position's critical factors, then calculate forcing lines."
    if player is not None and player.move_uci == gm.move_uci:
        return (
            "Your thinking matched the Grandmaster approach: you identified the critical factor "
            f"({assessment.first_notice}) and found the strongest continuation."
        )
    parts = [
        f"A Grandmaster first evaluates the position: {assessment.summary}",
        f"They notice: {assessment.first_notice}",
    ]
    if player is not None:
        parts.append(
            f"Your move {player.move_san} addresses part of the position ({player.idea.lower()})."
        )
    parts.append(
        f"The stronger idea {gm.move_san} ({gm.evaluation_text}) is preferred because: "
        + " ".join(gm.strengths[:2])
    )
    if comparison.delta_text:
        parts.append(f"The difference in evaluation is about {comparison.delta_text}.")
    return " ".join(parts)


def build_thinking_report(
    state: GameState, committed_uci: str,
    analysis_before: AnalysisResult,
    analysis_after: AnalysisResult | None = None,
    opening_name: str = "",
) -> ThinkingReport:
    """Produce the full Grandmaster Thinking Report for a committed move."""
    from .move_classifier import classify_move

    board = state.board
    try:
        committed_san = board.san(board.parse_uci(committed_uci))
    except ValueError:
        committed_san = committed_uci
    after = state.make_move(committed_uci)
    ma = classify_move(state, after, committed_uci, committed_san,
                      analysis_before, analysis_after)
    assessment = build_position_assessment(state, analysis_before)
    factors = build_critical_factors(state, analysis_before)
    candidates = build_candidates(state, analysis_before, limit=4)
    comparison = compare_candidate_moves(state, analysis_before, committed_uci)
    calculation = build_calculation_report(state, analysis_before, committed_uci)
    mistake_analysis = analyse_mistake(
        state, committed_uci, committed_san, ma.classification, ma.cp_loss,
        comparison, assessment,
    )
    practical = _practical_advice(state, assessment, ma)
    your_idea = _your_idea_text(comparison.player, committed_san)
    gm_cand = comparison.grandmaster
    stronger_idea = ""
    if gm_cand is not None:
        stronger_idea = (
            f"{gm_cand.move_san} ({gm_cand.evaluation_text}): {gm_cand.idea} "
            + " ".join(gm_cand.strengths[:2])
        )
    gm_approach = build_gm_approach(comparison, assessment)
    return ThinkingReport(
        fen=state.fen, committed_move=committed_uci, committed_san=committed_san,
        side_to_move=state.turn, assessment=assessment,
        critical_factors=factors, candidates=candidates, comparison=comparison,
        calculation=calculation, practical_advice=practical,
        mistake_analysis=mistake_analysis, your_idea=your_idea,
        stronger_idea=stronger_idea, gm_approach=gm_approach,
        classification=ma.classification, cp_loss=ma.cp_loss,
        accuracy=ma.accuracy,
    )


def _your_idea_text(player: CandidateMove | None, committed_san: str) -> str:
    if player is None:
        return f"You chose {committed_san}. Evaluate whether it addresses the position's critical factors."
    return (
        f"{committed_san} ({player.evaluation_text}): {player.idea} "
        + ("Strengths: " + " ".join(player.strengths[:2]) if player.strengths else "")
    )


def _practical_advice(state: GameState, assessment: PositionAssessment,
                      ma: MoveAnalysis) -> str:
    advice: list[str] = []
    if ma.classification in (MoveClassification.BLUNDER, MoveClassification.MISTAKE):
        advice.append(
            "Do not rush: after calculating a forcing line, check one more time for the opponent's best defence."
        )
        advice.append("Run a CCT scan: Checks, Captures, Threats on every move.")
    elif ma.classification in (MoveClassification.BEST, MoveClassification.BRILLIANT,
                               MoveClassification.GREAT):
        advice.append(
            "Good decision-making: you identified the critical factor and converted it into a concrete move."
        )
        advice.append("Write down the plan behind this move so you can recognize similar positions."
                      )
    else:
        advice.append(
            "Compare your move with the strongest candidate: which one better exploits the imbalance?"
        )
    phase, _ = game_phase(state.board)
    if str(phase.value) == "Endgame":
        advice.append("In endgames, verify king activity and pawn races precisely before exchanging.")
    elif str(phase.value) == "Opening":
        advice.append("In the opening, prioritize development, king safety and central control.")
    else:
        advice.append("In the middlegame, improve your worst piece and attack weaknesses with pieces.")
    if assessment.first_notice:
        advice.append(f"Focus point: {assessment.first_notice}")
    return " ".join(advice[:4])


# --------------------------------------------------------------------------
# Training position library
# --------------------------------------------------------------------------
# Built-in Grandmaster-style critical positions (verified legal).
BUILTIN_GM_POSITIONS: list[dict[str, Any]] = [
    {
        "id": "gm001",
        "fen": "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1",
        "source": "gm_game", "theme": "Italian Game — development and timing",
        "description": "White to move. Find the strongest continuation (the Italian main line).",
        "difficulty": 1,
    },
    {
        "id": "gm002",
        "fen": "r1bqkb1r/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1",
        "source": "gm_game", "theme": "Italian Game — castling vs. centre",
        "description": "White to move. Decide between castling, d3 and d4 setups.",
        "difficulty": 1,
    },
    {
        "id": "gm003",
        "fen": "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 0 1",
        "source": "gm_game", "theme": "Four Knights — central tension",
        "description": "White to move. Find the best plan in the symmetrical centre.",
        "difficulty": 2,
    },
    {
        "id": "gm004",
        "fen": "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 8",
        "source": "engine", "theme": "Middlegame — central break and piece placement",
        "description": "White to move. Find the strongest continuation in this strategic middlegame.",
        "difficulty": 2,
    },
    {
        "id": "gm005",
        "fen": "r2qkb1r/pp2pppp/2p2n2/3p4/2PP4/2N2N2/PP2PPPP/R1BQKB1R w KQkq - 0 1",
        "source": "opening", "theme": "Slav — the centre and bishop development",
        "description": "White to move. Find the best continuation out of the opening.",
        "difficulty": 2,
    },
    {
        "id": "gm006",
        "fen": "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1",
        "source": "engine", "theme": "Endgame — king activity and opposition",
        "description": "White to move. What is the strongest endgame continuation?",
        "difficulty": 2,
    },
    {
        "id": "gm007",
        "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
        "source": "tactic", "theme": "Tactic — back-rank mate",
        "description": "White to move. Find the strongest continuation.",
        "difficulty": 1,
    },
    {
        "id": "gm008",
        "fen": "2rr3k/pp3pp1/1nnqbN1p/3pN3/2pP4/2P3Q1/PPB4P/R4RK1 w - - 0 1",
        "source": "tactic", "theme": "Mating attack — queen sacrifice",
        "description": "White to move. Find the strongest continuation — a famous combination.",
        "difficulty": 3,
    },
]


class GrandmasterTrainer:
    """Drives the 'Think Like a Grandmaster' training flow."""

    def __init__(self, engine=None, opening_book=None, database=None) -> None:
        self.engine = engine
        self.opening_book = opening_book
        self.database = database
        self.position: TrainingPosition | None = None
        self.report: ThinkingReport | None = None
        self.phase: str = "idle"  # idle | thinking | revealed
        self.analysis_before: AnalysisResult | None = None
        self._state: GameState = GameState()

    # ---------------------------------------------------------------- positions
    def builtin_positions(self) -> list[TrainingPosition]:
        out: list[TrainingPosition] = []
        for raw in BUILTIN_GM_POSITIONS:
            try:
                state = GameState(fen=raw["fen"])
            except ValueError:
                continue
            out.append(TrainingPosition(
                id=raw["id"], fen=raw["fen"], source=raw["source"],
                theme=raw["theme"], description=raw["description"],
                difficulty=int(raw.get("difficulty", 2)),
                side_to_move=state.turn,
            ))
        return out

    def positions_from_personal_games(self, limit: int = 10) -> list[TrainingPosition]:
        """Extract critical positions (mistakes / turning points) from user games."""
        if self.database is None or self.engine is None:
            return []
        games = self.database.search_games(source="user", limit=30)
        out: list[TrainingPosition] = []
        from .game_review import compute_game_review

        for game in games:
            moves = game.moves.split() if game.moves else []
            if len(moves) < 6:
                continue
            try:
                review = compute_game_review(GameState(), moves, self.engine,
                                             self.opening_book, depth=4, per_move_time_ms=80)
            except Exception:
                continue
            state = GameState()
            states = [state]
            for uci in moves:
                try:
                    state = state.make_move(uci)
                    states.append(state)
                except ValueError:
                    break
            for ma in review.moves:
                if ma.classification in (
                    MoveClassification.BLUNDER, MoveClassification.MISTAKE,
                    MoveClassification.MISSED_WIN, MoveClassification.MISSED_MATE,
                ):
                    if ma.ply - 1 < len(states):
                        before = states[ma.ply - 1]
                        out.append(TrainingPosition(
                            id=f"ug-{game.id}-{ma.ply}", fen=before.fen,
                            source="user_game",
                            theme=f"{ma.classification.value} — {ma.phase}",
                            description=(
                                f"From your game: you played {ma.move_san} and lost "
                                f"{ma.cp_loss} cp. Find the strongest continuation."
                            ),
                            difficulty=2, game_id=game.id, ply=ma.ply,
                            side_to_move=before.turn,
                        ))
                        if len(out) >= limit:
                            return out
        return out

    def challenge_pool(self, include_personal: bool = True) -> list[TrainingPosition]:
        """All challenge positions: built-in GM positions + personal games."""
        pool = self.builtin_positions()
        if include_personal and self.database is not None:
            try:
                pool = self.positions_from_personal_games(limit=6) + pool
            except Exception:
                pass
        return pool

    # ------------------------------------------------------------- training flow
    def start_position(self, position: TrainingPosition) -> TrainingPosition:
        """Enter the thinking phase — the player thinks independently."""
        self.position = position
        self.report = None
        self.analysis_before = None
        self.phase = "thinking"
        self._state = GameState(fen=position.fen)
        return position

    def start_builtin(self, index: int = 0) -> TrainingPosition:
        pool = self.builtin_positions()
        return self.start_position(pool[index % len(pool)])

    def prepare_analysis(self, depth: int = 12, time_ms: int = 1200,
                         multipv: int = 4) -> AnalysisResult | None:
        """Called to compute the reference analysis (does NOT interrupt the player)."""
        if self.position is None or self.engine is None:
            return None
        self.analysis_before = self.engine.analyse(
            self._state, depth=depth, time_ms=time_ms, multipv=multipv,
        )
        return self.analysis_before

    def commit_move(self, move_uci: str, analysis_after: AnalysisResult | None = None) -> ThinkingReport | None:
        """Player commits to a decision — generate the deep report."""
        if self.position is None:
            return None
        if not self._state.is_legal(move_uci):
            raise ValueError(f"Illegal move: {move_uci}")
        if self.analysis_before is None:
            self.prepare_analysis()
        if self.analysis_before is None:
            return None
        if analysis_after is None and self.engine is not None:
            try:
                after_state = self._state.make_move(move_uci)
                analysis_after = self.engine.analyse(after_state, depth=10, time_ms=600, multipv=2)
            except Exception:
                analysis_after = None
        opening_name = ""
        if self.opening_book is not None:
            info = self.opening_book.info_for_state(self._state)
            if info:
                opening_name = info.name
        self.report = build_thinking_report(
            self._state, move_uci, self.analysis_before, analysis_after,
            opening_name=opening_name,
        )
        self.phase = "revealed"
        return self.report

    def reveal(self) -> ThinkingReport | None:
        return self.report

    def state(self) -> GameState:
        return self._state

    def reset(self) -> None:
        self.position = None
        self.report = None
        self.phase = "idle"
        self.analysis_before = None
        self._state = GameState()
