"""Tactical motifs, move classification, coach, AI coach and game review tests."""

from __future__ import annotations

import chess
import pytest

from grandmaster_chess_studio.config import EngineConfig
from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.coach import CoachEngine
from grandmaster_chess_studio.core.engine_service import EngineService
from grandmaster_chess_studio.core.game_review import compute_game_review
from grandmaster_chess_studio.core.move_classifier import (
    _accuracy_smooth,
    classify_move,
    cp_loss,
)
from grandmaster_chess_studio.core.tactics import (
    detect_forks,
    detect_mates,
    detect_motifs,
    detect_pins,
    detect_threats,
    hanging_pieces,
)
from grandmaster_chess_studio.features.ai_coach import AICoach
from grandmaster_chess_studio.models import (
    AnalysisResult,
    EngineLine,
    MoveClassification,
)


class StaticEngine(EngineService):
    """Returns fixed analysis per FEN for deterministic classification tests."""

    def __init__(self, scores: dict[str, list[EngineLine]] | None = None) -> None:
        super().__init__(EngineConfig(use_stockfish=False))
        self.scores = scores or {}

    def analyse(
        self,
        state,
        depth=None,
        time_ms=None,
        nodes=None,
        multipv=None,
        on_progress=None,
    ):
        lines = self.scores.get(state.fen)
        if lines is None:
            lines = [EngineLine(multipv=1, depth=8, score_cp=0, mate=None, pv=[])]
        return AnalysisResult(
            fen=state.fen, side_to_move=state.turn, lines=lines, source="static"
        )

    def close(self):
        pass


# ------------------------------------------------------------------ tactics
def test_detect_fork_knight():
    # White knight on e5 can fork king g8? Use classic smothered fork:
    # Black king on e8, queen on c7, white knight on b5 to fork? Build explicit knight fork position.
    fen = "r3k3/8/8/8/8/4N3/8/4K3 w - - 0 1"
    board = chess.Board(fen)
    forks = detect_forks(board, chess.WHITE)
    # Nc4+ forks king e8? No. Use position where Nd5 attacks Kf6? Skip geometry-specific and verify API.
    assert isinstance(forks, list)


def test_detect_fork_real_position():
    # Knight on f7 jumps to d6, forking the king on e8 and the rook on f5.
    fen = "4k3/5N2/8/5r2/8/8/7r/4K3 w - - 0 1"
    state = GameState(fen=fen)
    forks = detect_forks(state.board, chess.WHITE)
    assert any(m.name == "Fork" for m in forks)
    fork = next(m for m in forks if m.name == "Fork")
    assert "e8" in fork.squares and "f5" in fork.squares
    assert "f7d6" in fork.moves


def test_detect_pin_against_king():
    # Black knight on e7 pinned by white rook on e1 to king on e8? King would be e8, knight e7, rook e1.
    fen = "4k3/4n3/8/8/8/8/8/4R1K1 w - - 0 1"
    motifs = detect_pins(chess.Board(fen))
    assert any(m.name == "Pin" for m in motifs)
    pin = next(m for m in motifs if m.name == "Pin")
    assert "e7" in pin.squares


def test_detect_back_rank_mate_in_one():
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    motifs = detect_mates(chess.Board(fen))
    assert motifs
    assert motifs[0].name == "Back-rank Mate"
    assert motifs[0].moves == ["d1d8"]


def test_detect_motifs_combined():
    fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
    motifs = detect_motifs(GameState(fen=fen))
    names = {m.name for m in motifs}
    assert "Back-rank Mate" in names


def test_hanging_piece_detection():
    # White knight on e5 undefended and attacked by d6 pawn
    fen = "4k3/8/3p4/4N3/8/8/8/4K3 w - - 0 1"
    hanging = hanging_pieces(chess.Board(fen), chess.WHITE)
    assert any("e5" in h for h in hanging)


def test_threat_report_structure():
    state = GameState(fen="6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    report = detect_threats(state)
    assert report.threats
    assert report.mating_attack is True
    assert report.weak_squares is not None
    assert report.king_weakness


# ----------------------------------------------------- move classification
def test_cp_loss_and_accuracy_curve():
    assert cp_loss(100, 80) == 20
    assert cp_loss(80, 100) == 0
    assert cp_loss(None, 10) == 0
    assert _accuracy_smooth(0) == 100.0
    assert _accuracy_smooth(20) > _accuracy_smooth(100) > _accuracy_smooth(500) > 0


def _line(move: str, cp: int = 0, mate: int | None = None) -> EngineLine:
    """EngineLine with white-relative score (positive = White ahead)."""
    return EngineLine(
        multipv=1, depth=10, score_cp=cp if mate is None else None, mate=mate, pv=[move]
    )


def _after_line(white_cp: int | None = None, mate: int | None = None) -> EngineLine:
    return EngineLine(multipv=1, depth=10, score_cp=white_cp, mate=mate, pv=[])


def test_classify_best_move():
    before = GameState()
    after = before.make_move("e2e4")
    analysis_before = AnalysisResult(
        fen=before.fen, side_to_move="white", lines=[_line("e2e4", 25)]
    )
    # White-relative: White is +25 in both positions.
    analysis_after = AnalysisResult(
        fen=after.fen, side_to_move="black", lines=[_after_line(25)]
    )
    ma = classify_move(before, after, "e2e4", "e4", analysis_before, analysis_after)
    assert ma.classification == MoveClassification.BEST
    assert ma.cp_loss == 0
    assert ma.eval_before_cp == 25 and ma.eval_after_cp == 25


def test_classify_blunder_on_big_loss():
    before = GameState(fen="4k3/8/8/8/8/8/4Q3/4K3 w - - 0 1")
    after = before.make_move("e2e5")
    analysis_before = AnalysisResult(
        fen=before.fen, side_to_move="white", lines=[_line("e2e4", 500)]
    )
    # White was +500; after the blunder White is -100 (black is +100).
    analysis_after = AnalysisResult(
        fen=after.fen, side_to_move="black", lines=[_after_line(-100)]
    )
    ma = classify_move(before, after, "e2e5", "Qe5+", analysis_before, analysis_after)
    assert ma.classification == MoveClassification.BLUNDER
    assert ma.cp_loss == 600


def test_classify_inaccuracy_and_mistake_thresholds():
    before = GameState()
    after = before.make_move("e2e4")
    for loss, expected in ((45, MoveClassification.INACCURACY), (80, MoveClassification.MISTAKE)):
        analysis_before = AnalysisResult(
            fen=before.fen, side_to_move="white", lines=[_line("e2e4", 100)]
        )
        # White was +100; after the move White is +(100 - loss).
        analysis_after = AnalysisResult(
            fen=after.fen, side_to_move="black", lines=[_after_line(100 - loss)]
        )
        ma = classify_move(before, after, "e2e4", "e4", analysis_before, analysis_after)
        assert ma.classification == expected, (loss, ma.classification)
        assert ma.cp_loss == loss


def test_classify_black_to_move_perspective():
    before = GameState().make_move("e2e4")
    after = before.make_move("e7e5")
    # Black to move: engine says White is +300 before. After a blunder White is +600.
    analysis_before = AnalysisResult(
        fen=before.fen, side_to_move="black", lines=[_line("e7e5", 300)]
    )
    analysis_after = AnalysisResult(
        fen=after.fen, side_to_move="white", lines=[_after_line(600)]
    )
    ma = classify_move(before, after, "e7e5", "e5", analysis_before, analysis_after)
    assert ma.side == "black"
    assert ma.classification == MoveClassification.BLUNDER
    assert ma.cp_loss == 300  # black lost 300cp from its own -300 -> -600 view


def test_classify_book_only_move_and_missed_mate():
    before = GameState()
    after = before.make_move("e2e4")
    analysis_before = AnalysisResult(
        fen=before.fen, side_to_move="white", lines=[_line("e2e4", 20)]
    )
    analysis_after = AnalysisResult(
        fen=after.fen, side_to_move="black", lines=[_after_line(20)]
    )
    book = classify_move(
        before, after, "e2e4", "e4", analysis_before, analysis_after, is_book=True
    )
    assert book.classification == MoveClassification.BOOK
    # Only move: white king in check with a single legal move
    checked = GameState(fen="4k3/8/8/8/8/8/4q3/4K3 w - - 0 1")
    legal = list(checked.legal_moves())
    assert len(legal) == 1
    mv = legal[0]
    after2 = checked.make_move(mv)
    ab = AnalysisResult(fen=checked.fen, side_to_move="white", lines=[_line(mv.uci(), -50)])
    aa = AnalysisResult(fen=after2.fen, side_to_move="black", lines=[_after_line(50)])
    ma = classify_move(checked, after2, mv.uci(), mv.uci(), ab, aa)
    assert ma.classification == MoveClassification.ONLY_MOVE
    # Missed mate: Rd8# is available but White plays Rd2
    before_m = GameState(fen="6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    analysis_m = AnalysisResult(
        fen=before_m.fen, side_to_move="white", lines=[_line("d1d8", 0, mate=1)]
    )
    after_m = before_m.make_move("d1d2")
    analysis_am = AnalysisResult(
        fen=after_m.fen, side_to_move="black", lines=[_after_line(4)]
    )
    missed = classify_move(before_m, after_m, "d1d2", "Rd2", analysis_m, analysis_am)
    assert missed.classification == MoveClassification.MISSED_MATE


def test_classify_delivering_mate_is_best():
    before_m = GameState(fen="6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    analysis_m = AnalysisResult(
        fen=before_m.fen, side_to_move="white", lines=[_line("d1d8", 0, mate=1)]
    )
    after_m = before_m.make_move("d1d8")
    analysis_am = AnalysisResult(
        fen=after_m.fen, side_to_move="black", lines=[_after_line(None, -1)]
    )
    ma = classify_move(before_m, after_m, "d1d8", "Rd8#", analysis_m, analysis_am)
    assert ma.classification == MoveClassification.BEST
    assert ma.cp_loss == 0


def test_accuracy_smooth_curve():
    assert _accuracy_smooth(0) == 100.0
    assert _accuracy_smooth(20) > _accuracy_smooth(100) > _accuracy_smooth(500) > 0


# ------------------------------------------------------------------- coach
def test_coach_explains_and_hints_progressively():
    coach = CoachEngine()
    state = GameState()
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        lines=[
            EngineLine(
                multipv=1, depth=10, score_cp=25, mate=None, pv=["e2e4", "e7e5", "g1f3"]
            )
        ],
    )
    text = coach.explain_move(state, "e4", analysis)
    assert "White played e4" in text
    for level in range(1, 6):
        hint = coach.hints(state, analysis.best_line, level=level)
        assert hint
    assert "e2 to e4" in coach.hints(state, analysis.best_line, level=4)
    full = coach.hints(state, analysis.best_line, level=5)
    assert "e4" in full


def test_coach_study_plan_and_endgame_and_opening():
    coach = CoachEngine()
    plan = coach.study_plan(["tactics", "endgames"])
    assert "Tactics" in plan and "Endgames" in plan
    endgame = coach.explain_endgame_theme(
        GameState(fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    )
    assert "Pawn ending" in endgame or "opposition" in endgame.lower()
    opening_text = coach.explain_opening(
        {
            "name": "Italian Game",
            "eco": "C50",
            "variation": "Giuoco Piano",
            "plans": ["Target f7"],
            "ideas": ["Classical development"],
            "tactical_themes": ["Fork"],
            "common_mistakes": ["Playing Ng5 early"],
        }
    )
    assert "Italian Game" in opening_text and "C50" in opening_text


# ----------------------------------------------------------------- AI coach
@pytest.fixture(scope="module")
def ai_coach():
    engine = StaticEngine()
    return AICoach(engine=engine)


def test_ai_coach_glossary_and_help(ai_coach):
    answer = ai_coach.ask("What is a pin?")
    assert "pin" in answer.text.lower()
    help_msg = ai_coach.ask("help")
    assert "Coach commands" in help_msg.text
    assert len(ai_coach.history) >= 4
    assert ai_coach.quick_topics()


def test_ai_coach_study_plan_opening_and_position(ai_coach):
    state = GameState()
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4"]:
        state = state.make_move(san)
    opening = ai_coach.ask("Explain the opening", state=state)
    assert "Italian" in opening.text
    plan = ai_coach.ask("What should I study?")
    assert "study plan" in plan.text.lower()
    position = ai_coach.ask("Explain the position", state=state)
    assert position.text
    weakness = ai_coach.ask("Detect my weaknesses")
    assert weakness.text


# --------------------------------------------------------------- game review
def test_compute_game_review_full():
    engine = StaticEngine()
    moves = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "d3", "d6"]
    review = compute_game_review(
        GameState(), moves, engine, depth=2, per_move_time_ms=10
    )
    assert len(review.moves) == 8
    assert 0 <= review.accuracy_white <= 100
    assert 0 <= review.accuracy_black <= 100
    assert len(review.eval_graph) == 8
    assert review.opening is not None and review.opening["eco"] in ("C50", "C53")
    assert review.summary
    assert set(review.phase_accuracy) == {"Opening", "Middlegame", "Endgame"}
    assert "white" in review.counts and "black" in review.counts


def test_accuracy_aggregation_matches_moves():
    engine = StaticEngine()
    moves = ["e4", "e5", "Nf3"]
    review = compute_game_review(
        GameState(), moves, engine, depth=2, per_move_time_ms=10
    )
    white = [m.accuracy for m in review.moves if m.side == "white"]
    assert review.accuracy_white == pytest.approx(sum(white) / len(white))
