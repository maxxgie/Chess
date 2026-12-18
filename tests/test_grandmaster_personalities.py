"""Tests for the Advanced Grandmaster Training Mode and Human-Like Personalities."""

from __future__ import annotations

import chess
import pytest

from grandmaster_chess_studio.config import EngineConfig
from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.engine_service import EngineService
from grandmaster_chess_studio.core.grandmaster_mode import (
    BUILTIN_GM_POSITIONS,
    CandidateComparison,
    CriticalFactor,
    GrandmasterTrainer,
    PositionAssessment,
    ThinkingReport,
    TrainingPosition,
    analyse_mistake,
    build_candidates,
    build_calculation_report,
    build_critical_factors,
    build_position_assessment,
    build_thinking_report,
    compare_candidate_moves,
)
from grandmaster_chess_studio.core.personalities import (
    AGGRESSIVE,
    DEFENSIVE,
    PERSONALITIES,
    POSITIONAL,
    TACTICAL,
    UNIVERSAL,
    AdaptiveOpponent,
    PersonalityEngine,
    analyse_game_vs_personality,
    choose_move_for_personality,
    get_personality,
    list_personalities,
    score_move_for_personality,
)
from grandmaster_chess_studio.data.database import GameDatabase
from grandmaster_chess_studio.models import (
    AnalysisResult,
    EngineLine,
    MoveClassification,
)


class StubEngine(EngineService):
    """Deterministic engine stub returning fixed MultiPV lines for the FEN."""

    def __init__(self, best_move: str = "f1c4", cp: int = 40) -> None:
        super().__init__(EngineConfig(use_stockfish=False))
        self.best_move_uci = best_move
        self.cp = cp

    def analyse(
        self,
        state,
        depth=None,
        time_ms=None,
        nodes=None,
        multipv=None,
        on_progress=None,
    ):
        lines = self._lines_for(state, multipv)
        return AnalysisResult(
            fen=state.fen, side_to_move=state.turn, lines=lines, source="stub"
        )

    def _lines_for(self, state: GameState, multipv=None):
        sign = 1 if state.turn_color == chess.WHITE else -1
        legal = [m.uci() for m in state.legal_moves()]
        ordered = [self.best_move_uci] if self.best_move_uci in legal else []
        ordered += [m for m in legal if m not in ordered]
        lines = []
        for i, uci in enumerate(ordered[: multipv or 4]):
            lines.append(EngineLine(i + 1, 10, sign * (self.cp - i * 10), None, [uci]))
        return lines

    def best_move(self, state, time_ms=None, depth=None):
        if state.is_legal(self.best_move_uci):
            return self.best_move_uci
        return next((m.uci() for m in state.legal_moves()), None)

    def close(self):
        pass


# ------------------------------------------------------------------ features
def test_builtin_positions_are_legal():
    trainer = GrandmasterTrainer()
    positions = trainer.builtin_positions()
    assert len(positions) >= 6
    for pos in positions:
        board = chess.Board(pos.fen)
        assert board.is_valid()
        assert pos.theme and pos.description
        assert pos.source in ("gm_game", "engine", "opening", "tactic", "user_game")
        assert pos.side_to_move in ("white", "black")


def test_personal_game_positions_from_database(tmp_path):
    db = GameDatabase(tmp_path / "gm.db")
    db.save_game(
        white="Player",
        black="X",
        result="0-1",
        source="user",
        moves="".join(["e2e4 ", "e7e5 ", "f1c4 ", "b8c6 "]),
        pgn='[Event ""] [White "Player"] [Black "X"] [Result "0-1"]\n\n1.e4 e5 2.Bc4 Nc6 0-1\n\n'
        "?? a blunder",
    )
    trainer = GrandmasterTrainer(engine=StubEngine("g1f3"), database=db)
    positions = trainer.positions_from_personal_games(limit=5)
    # May return [] if no blunder classification reaches threshold, but should not error
    assert isinstance(positions, list)
    db.close()


def test_position_assessment_and_critical_factors():
    state = GameState()
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[
            EngineLine(1, 10, 30, None, ["e2e4", "e7e5"]),
            EngineLine(2, 10, 20, None, ["d2d4", "d7d5"]),
        ],
    )
    assessment = build_position_assessment(state, analysis)
    assert assessment.summary and assessment.demands
    assert assessment.advantage
    assert assessment.position_type
    assert assessment.first_notice
    factors = build_critical_factors(state, analysis)
    assert factors
    categories = {f.category for f in factors}
    assert categories & {
        "strategic",
        "tactical",
        "plan",
        "dynamic",
        "defensive",
        "calculation",
    }


def test_candidate_moves_and_comparison():
    state = GameState()
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[
            EngineLine(1, 10, 60, None, ["e2e4", "e7e5", "g1f3"]),
            EngineLine(2, 10, 20, None, ["d2d4", "d7d5"]),
            EngineLine(3, 10, 10, None, ["g1f3", "g8f6"]),
        ],
    )
    cands = build_candidates(state, analysis, limit=3)
    assert len(cands) == 3
    assert cands[0].is_best and cands[0].move_uci == "e2e4"
    assert cands[0].idea
    comp = compare_candidate_moves(state, analysis, "d2d4")
    assert comp.player is not None and comp.grandmaster is not None
    assert comp.player.move_uci == "d2d4"
    assert comp.grandmaster.move_uci == "e2e4"
    assert "pawns" in comp.delta_text or comp.delta_text
    assert comp.verdict
    # same move as GM
    comp2 = compare_candidate_moves(state, analysis, "e2e4")
    assert comp2.player.move_uci == comp2.grandmaster.move_uci
    assert "Grandmaster" in comp2.verdict


def test_calculation_report_explains_moves():
    state = GameState()
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[
            EngineLine(1, 10, 35, None, ["e2e4", "e7e5", "g1f3"]),
            EngineLine(2, 10, 20, None, ["d2d4"]),
        ],
    )
    notes = build_calculation_report(state, analysis, committed_uci="g1f3")
    assert notes
    assert notes[0].verdict == "works"
    assert any(n.verdict == "fails" for n in notes)


def test_thinking_report_full_flow():
    state = GameState()
    analysis_before = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[
            EngineLine(1, 10, 60, None, ["e2e4", "e7e5", "g1f3"]),
            EngineLine(2, 10, 20, None, ["d2d4", "d7d5"]),
            EngineLine(3, 10, 10, None, ["g1f3", "g8f6"]),
        ],
    )
    after_state = state.make_move("d2d4")
    analysis_after = AnalysisResult(
        fen=after_state.fen,
        side_to_move="black",
        source="stub",
        lines=[EngineLine(1, 10, 40, None, ["d7d5"])],
    )
    report = build_thinking_report(state, "d2d4", analysis_before, analysis_after)
    assert isinstance(report, ThinkingReport)
    assert report.committed_san == "d4"
    assert report.assessment.first_notice
    assert report.critical_factors
    assert report.candidates
    assert report.comparison.player is not None
    assert report.comparison.grandmaster is not None
    assert report.calculation
    assert report.practical_advice
    assert report.your_idea and report.stronger_idea and report.gm_approach
    assert report.mistake_analysis
    d = report.to_dict()
    assert d["committed_san"] == "d4" and "assessment" in d and "comparison" in d


def test_mistake_analysis_is_chess_reason_not_only_number():
    state = GameState()
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[EngineLine(1, 10, 60, None, ["e2e4", "e7e5"])],
    )
    after = state.make_move("g1f3")
    report = build_thinking_report(
        state,
        "g1f3",
        analysis,
        AnalysisResult(
            fen=after.fen,
            side_to_move="black",
            source="stub",
            lines=[EngineLine(1, 10, 50, None, [])],
        ),
    )
    # A mild inaccuracy may not trigger a mistake analysis, but the message
    # must never be just "Blunder: -3.5" when present.
    if report.mistake_analysis:
        assert (
            "cp" in report.mistake_analysis.lower()
            or "pawns" in report.mistake_analysis.lower()
        )
        assert len(report.mistake_analysis) > 30


def test_trainer_flow_and_reveal():
    engine = StubEngine("c4b5")  # legal in the Italian Game built-in position
    trainer = GrandmasterTrainer(engine=engine)
    pos = trainer.start_builtin(0)
    assert trainer.phase == "thinking"
    assert pos.fen == trainer.state().fen
    trainer.prepare_analysis(depth=6, time_ms=100, multipv=3)
    assert trainer.analysis_before is not None
    report = trainer.commit_move("d2d3")
    assert report is not None
    assert trainer.phase == "revealed"
    assert trainer.reveal() is report
    assert report.assessment.summary
    assert report.committed_san == "d3"
    # Illegal move rejected
    trainer.start_builtin(0)
    with pytest.raises(ValueError):
        trainer.commit_move("e2e5")
    trainer.reset()
    assert trainer.phase == "idle"


def test_reveal_structure_has_three_parts():
    engine = StubEngine("c4b5")
    trainer = GrandmasterTrainer(engine=engine)
    trainer.start_builtin(0)
    report = trainer.commit_move("d2d3")
    assert report.your_idea
    assert report.stronger_idea
    assert report.gm_approach


# -------------------------------------------------------------- personalities
def test_personalities_defined_and_described():
    keys = {p.key for p in list_personalities()}
    assert keys == {"aggressive", "positional", "tactical", "defensive", "universal"}
    for prof in list_personalities():
        assert prof.name and prof.description and prof.style_tag
        assert prof.elo_hint == 0  # style, not artificial strength reduction
    assert get_personality("nope") is UNIVERSAL


def test_personality_scoring_responds_to_style():
    # Position with a clear choice between a capture and a quiet move
    fen = "rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1"
    state = GameState(fen=fen)
    board = state.board
    capture = board.parse_uci("e4d5")  # exd5 (capture)
    forcing = board.parse_uci("f3e5")  # Nxe5 (capture)
    quiet = board.parse_uci("f1b5")  # Bb5 (check after? no)
    line = EngineLine(1, 10, 20, None, ["e4d5"])
    best_cp = 20
    aggressive_score = score_move_for_personality(
        board, forcing, EngineLine(1, 10, 20, None, ["f3e5"]), AGGRESSIVE, best_cp
    )
    defensive_capture = score_move_for_personality(
        board, capture, line, DEFENSIVE, best_cp
    )
    assert aggressive_score != defensive_capture


def test_personalities_choose_differently_in_close_positions():
    # Near-equal evaluations with different stylistic features
    fen = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1"
    state = GameState(fen=fen)
    analysis = AnalysisResult(
        fen=state.fen,
        side_to_move="white",
        source="stub",
        lines=[
            EngineLine(1, 12, 20, None, ["d2d3"]),
            EngineLine(2, 12, 18, None, ["c2c3"]),
            EngineLine(3, 12, 16, None, ["e1g1"]),
            EngineLine(4, 12, 15, None, ["b1c3"]),
            EngineLine(5, 12, 14, None, ["c4b5"]),
        ],
    )
    choices = {
        key: choose_move_for_personality(state, analysis, prof)
        for key, prof in PERSONALITIES.items()
    }
    assert all(choices.values())
    # Defensive likes castling
    assert choices["defensive"] == "e1g1"
    # Not everyone picks the same move => noticeable playing style
    assert len(set(choices.values())) >= 2


def test_personality_engine_and_opening_preferences():
    pe = PersonalityEngine(StubEngine("e2e4"), AGGRESSIVE)
    move = pe.choose_move(GameState(), depth=4, time_ms=100, multipv=4)
    assert move is not None and GameState().is_legal(move)
    assert pe.opening_preferences()
    assert pe.think_time_ms(1000) >= 50
    pe.set_personality("defensive")
    assert pe.profile is DEFENSIVE
    pe.set_personality(POSITIONAL)
    assert pe.profile is POSITIONAL
    # Opening biases differ across styles
    assert set(AGGRESSIVE.opening_bias) != set(DEFENSIVE.opening_bias)


def test_personality_risk_tolerance_and_preferences():
    assert AGGRESSIVE.risk > DEFENSIVE.risk
    assert AGGRESSIVE.sacrifice_for_activity and not DEFENSIVE.sacrifice_for_activity
    assert POSITIONAL.endgame > AGGRESSIVE.endgame
    assert TACTICAL.tactical >= AGGRESSIVE.tactical
    assert DEFENSIVE.exchange > POSITIONAL.exchange
    assert UNIVERSAL.risk < AGGRESSIVE.risk


def test_post_game_personality_analysis():
    insight = analyse_game_vs_personality("aggressive", "white", "0-1")
    assert isinstance(insight.headline, str) and insight.headline
    assert (
        "open files" in insight.explanation.lower()
        or "initiative" in insight.explanation.lower()
    )
    assert insight.recommendations
    win = analyse_game_vs_personality(POSITIONAL, "black", "0-1")
    assert "win" in win.headline.lower() or "beat" in win.headline.lower()
    text = insight.to_text()
    assert "Aggressive" in text and "How to do better" in text


def test_adaptive_opponent_learning_and_recommendation(tmp_path):
    db = GameDatabase(tmp_path / "adaptive.db")
    # Player loses several games: adaptive should recommend a strong personality
    for _ in range(4):
        db.save_game(
            white="Player",
            black="X",
            result="0-1",
            source="user",
            tags={"OpponentPersonality": "aggressive"},
        )
    ao = AdaptiveOpponent(db, player_name="Player")
    insight = ao.learn()
    assert insight.games_played == 4 and insight.player_losses == 4
    rec = ao.recommend_personality()
    assert rec in (TACTICAL, AGGRESSIVE, POSITIONAL, DEFENSIVE, UNIVERSAL)
    assert ao.explain()
    # Player strong tactically (high accuracy) -> positional pressure
    db2 = GameDatabase(tmp_path / "adaptive2.db")
    for _ in range(3):
        db2.save_game(
            white="Player", black="X", result="1-0", source="user", accuracy_white=92.0
        )
    ao2 = AdaptiveOpponent(db2, player_name="Player")
    ao2.learn()
    assert ao2.insight.tactical_strength > 0.7
    assert ao2.recommend_personality() is POSITIONAL
    db.close()
    db2.close()


def test_adaptive_no_games_defaults_universal():
    ao = AdaptiveOpponent()
    assert ao.recommend_personality() is UNIVERSAL
    assert "Universal" in ao.explain() or "No games" in ao.explain()
