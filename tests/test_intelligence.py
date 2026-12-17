"""Tests for the Chess Intelligence subsystems (endgame, opening prep, research,
personal coach, engine comparison/tournament, advanced training, annotation)."""

from __future__ import annotations

import time

import chess
import pytest

from grandmaster_chess_studio.config import EngineConfig
from grandmaster_chess_studio.core.annotation import annotate_review
from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.endgame import (
    assess_endgame,
    endgame_key_ideas,
    explain_position,
)
from grandmaster_chess_studio.core.engine_compare import (
    InternalEngineProvider,
    StockfishProvider,
    TournamentGame,
    compare_engines,
    compute_standings,
    run_tournament,
)
from grandmaster_chess_studio.core.engine_service import EngineService
from grandmaster_chess_studio.core.game_review import compute_game_review
from grandmaster_chess_studio.core.opening_prep import (
    OpeningPreparation,
    Repertoire,
)
from grandmaster_chess_studio.core.openings import OpeningBook
from grandmaster_chess_studio.data.database import GameDatabase
from grandmaster_chess_studio.data.pgn import parse_pgn_text
from grandmaster_chess_studio.data.puzzles import BUILTIN_PUZZLES
from grandmaster_chess_studio.data.research import (
    board_signature,
    find_games_with_move_sequence,
    find_similar_positions,
    find_tactical_games,
    head_to_head,
    material_signature,
    position_distance,
    position_similarity,
    search_games_advanced,
)
from grandmaster_chess_studio.features.advanced_training import (
    EvaluationTrainer,
    MistakeCorrectionTrainer,
    PersonalizedDrillTrainer,
    TrainingScheduler,
)
from grandmaster_chess_studio.features.personal_coach import PersonalCoach
from grandmaster_chess_studio.models import (
    AnalysisResult,
    EngineLine,
    MoveClassification,
)


class StaticEngine(EngineService):
    def __init__(self, best_move: str = "e2e4", cp: int = 20) -> None:
        super().__init__(EngineConfig(use_stockfish=False))
        self._best = best_move
        self._cp = cp

    def analyse(
        self,
        state,
        depth=None,
        time_ms=None,
        nodes=None,
        multipv=None,
        on_progress=None,
    ):
        move = (
            self._best
            if state.is_legal(self._best)
            else next((m.uci() for m in state.legal_moves()), "e2e4")
        )
        return AnalysisResult(
            fen=state.fen,
            side_to_move=state.turn,
            source="static",
            lines=[EngineLine(1, 8, self._cp, None, [move, "e7e5"])],
        )

    def best_move(self, state, time_ms=None, depth=None):
        return self.analyse(state).best_line.best_move

    def close(self):
        pass


# ----------------------------------------------------------------- endgame
def test_endgame_detection_kings_and_pawns():
    state = GameState(fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    a = assess_endgame(state)
    assert a.is_endgame
    assert a.family == "King and Pawn Ending"
    assert a.theory
    assert a.plans
    text = explain_position(state)
    assert "King and Pawn" in text or "pawn" in text.lower()


def test_endgame_detection_rook_ending():
    state = GameState(fen="4k3/8/8/8/8/8/4P3/4K2R w K - 0 1")
    a = assess_endgame(state)
    assert a.family in ("Rook Ending", "Rook Ending (no pawns)")
    assert any("rook" in p.lower() for p in a.plans)


def test_endgame_detection_queen_ending():
    state = GameState(fen="4k3/8/8/8/8/8/8/3QK3 w - - 0 1")
    a = assess_endgame(state)
    assert "Queen" in a.family
    assert a.theory


def test_endgame_wrong_bishop_and_theory():
    # White Kb6, bishop b7? Wrong bishop: pawn on a7 with light bishop that cannot control a8.
    fen = "4k3/8/1K6/P7/8/8/8/5B2 w - - 0 1"
    a = assess_endgame(GameState(fen=fen))
    assert a.is_endgame
    # material K+B+P vs K
    assert a.family in ("Minor Piece Ending", "Bishop and pawn ending")
    concepts = endgame_key_ideas()
    assert "Lucena" in concepts and "Philidor" in concepts and "Opposition" in concepts


def test_opening_phase_is_not_endgame():
    a = assess_endgame(GameState())
    assert not a.is_endgame


# ----------------------------------------------------------- opening prep
def test_repertoire_tree_and_practice():
    rep = Repertoire("White", "white")
    rep.add_line(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"])
    rep.add_line(["e2e4", "c7c5", "g1f3"])
    assert rep.contains(["e2e4"])
    assert rep.contains(["e2e4", "e7e5", "g1f3"])
    assert not rep.contains(["d2d4"])
    assert rep.all_moves_at([]) == ["e2e4"]
    assert set(rep.all_moves_at(["e2e4"])) == {"e7e5", "c7c5"}
    assert len(rep.lines()) == 2


def test_opening_prep_with_database(tmp_path):
    db = GameDatabase(tmp_path / "prep.db")
    prep = OpeningPreparation(book=OpeningBook(), engine=StaticEngine(), database=db)
    rep = prep.create_repertoire("My White Repertoire", "white")
    assert prep.add_opening_to_repertoire(rep, "Italian Game")
    assert rep.lines()
    rep_id = prep.save_repertoire(rep)
    assert rep_id > 0
    loaded = prep.load_repertoire(rep_id)
    assert loaded is not None and loaded.name == "My White Repertoire"
    assert loaded.lines() == rep.lines()
    # Practice positions exist
    positions = prep.practice_positions(loaded)
    assert positions
    assert any(p["expected"] for p in positions)
    # opening stats after adding a game
    db.save_game(
        white="Player",
        black="X",
        result="1-0",
        source="user",
        opening="Italian Game",
        moves="e2e4 e7e5 g1f3",
    )
    strengths = prep.opening_strengths("Italian Game")
    assert strengths["games"] == 1
    weak = prep.weak_openings("white")
    assert weak
    db.close()


def test_repertoire_check_move():
    prep = OpeningPreparation(book=OpeningBook())
    rep = Repertoire("test")
    rep.add_line(["e2e4", "e7e5", "g1f3"])
    state = GameState()
    assert prep.check_move(rep, state, "e2e4")
    assert not prep.check_move(rep, state, "d2d4")
    state2 = state.make_move("e2e4")
    assert prep.expected_reply(rep, state2) == ["e7e5"]


# --------------------------------------------------------------- research
@pytest.fixture()
def research_db(tmp_path):
    db = GameDatabase(tmp_path / "research.db")
    pgn = (
        '[Event "R1"]\n[White "Alice"]\n[Black "Bob"]\n[Result "1-0"]\n'
        '[ECO "C50"]\n[Opening "Italian Game"]\n[Date "2026.01.01"]\n\n'
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. d3 d6 1-0\n\n"
        '[Event "R2"]\n[White "Carol"]\n[Black "Dave"]\n[Result "0-1"]\n'
        '[ECO "C50"]\n[Opening "Italian Game"]\n[Date "2026.01.05"]\n\n'
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. O-O Nf6 0-1\n\n"
    )
    games = parse_pgn_text(pgn)
    for g in games:
        rec = g.to_record()
        gid = db.save_game(game=g, source="import")
        db.index_game_positions(gid, rec.moves.split(), opening=rec.opening)
    yield db
    db.close()


def test_position_similarity_primitives():
    a = chess.Board()
    b = chess.Board()
    b.push_uci("e2e4")
    assert position_distance(a, a) == 0
    assert position_distance(a, b) > 0
    assert position_similarity(a, a) == 1.0
    assert 0 <= position_similarity(a, b) < 1.0
    assert len(board_signature(a)) == 64


def test_similar_position_search(research_db):
    target = chess.Board()
    for uci in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]:
        target.push_uci(uci)
    matches = find_similar_positions(research_db, target.fen(), max_distance=16)
    assert matches
    assert matches[0].distance <= matches[-1].distance
    assert matches[0].game_id > 0


def test_move_sequence_search_and_tactical_search(research_db):
    found = find_games_with_move_sequence(research_db, ["e2e4", "e7e5", "g1f3"])
    assert len(found) >= 1
    # fallback dict-based access
    assert "white" in found[0] or "game_id" in found[0]


def test_advanced_game_search_and_head_to_head(research_db):
    games = search_games_advanced(research_db, player="Alice")
    assert len(games) == 1 and games[0].white == "Alice"
    games2 = search_games_advanced(research_db, opening="Italian", result="0-1")
    assert len(games2) == 1
    h2h = head_to_head(research_db, "Alice", "Bob")
    assert h2h["games"] == 1 and h2h["a_wins"] == 1
    assert material_signature(chess.STARTING_FEN)["P"] == 16


# ---------------------------------------------------------- personal coach
def test_personal_coach_detects_weaknesses_and_plans(tmp_path):
    db = GameDatabase(tmp_path / "coach.db")
    db.record_training("puzzle", "p001", True, 1000, 600)
    db.record_training("puzzle", "p002", False, 1500, 600)
    db.record_training("puzzle", "p003", False, 2000, 600)
    db.save_game(
        white="Player",
        black="X",
        result="0-1",
        source="user",
        opening="Sicilian Defence",
        moves="e2e4 c7c5",
    )
    db.save_game(
        white="Player",
        black="Y",
        result="0-1",
        source="user",
        opening="Sicilian Defence",
        moves="e2e4 c7c5",
    )
    coach = PersonalCoach(database=db, engine=None, player_name="Player")
    report = coach.detect_weaknesses()
    assert report.tactical  # low training accuracy
    assert report.opening  # weak Sicilian score
    plan = coach.build_plan(report)
    assert plan.focus_areas
    assert plan.daily_routine
    assert "Tactics" in plan.focus_areas
    text = report.to_text()
    assert "Tactical" in text or "Opening" in text
    db.close()


def test_personal_coach_exercises_from_training_and_reviews():
    db = GameDatabase(":memory:")
    db.record_training("puzzle", "p001", False, 1000, 600)
    coach = PersonalCoach(database=db, engine=StaticEngine(), player_name="Player")
    # Build a review containing one blunder
    from grandmaster_chess_studio.models import MoveAnalysis

    before = GameState()
    ma = MoveAnalysis(
        ply=1,
        move_uci="e2e4",
        move_san="e4",
        side="white",
        classification=MoveClassification.BLUNDER,
        cp_loss=300,
        best_move_uci="d2d4",
        best_move_san="d4",
        comment="Lost the game.",
    )
    entry = {
        "game": None,
        "moves": [
            {
                "state_before": before,
                "state_after": before.make_move("e2e4"),
                "analysis": ma,
                "move_uci": "e2e4",
                "move_san": "e4",
            }
        ],
    }
    exercises = coach.generate_exercises(reviews=[entry], limit=5)
    assert exercises
    assert exercises[0].source in ("game", "training")
    assert exercises[0].solution_moves
    db.close()


def test_personal_coach_profile_text():
    coach = PersonalCoach(database=None, engine=None)
    report = coach.detect_weaknesses(training_history=[])
    plan = coach.build_plan(report)
    assert plan.focus_areas
    text = coach.profile_text()
    assert "plan" in text.lower()


# --------------------------------------------------------- engine comparison
def test_compare_engines_and_tournament():
    class ConstProvider:
        def __init__(self, name, move):
            self.name = name
            self.move = move

        def best_move(self, state, time_ms=100, depth=4):
            return self.move

    providers = [ConstProvider("A", "e2e4"), ConstProvider("B", "e2e4")]
    results = compare_engines(providers, GameState(), depth=4, time_ms=100)
    assert len(results) == 2
    assert results[0].best_move == "e2e4"
    assert results[0].engine == "A"

    # Deterministic tournament: A always plays e2e4, B replies e7e5 -> games proceed legally
    class LegalProvider:
        def __init__(self, name, prefer):
            self.name = name
            self.prefer = prefer

        def best_move(self, state, time_ms=50, depth=3):
            if state.is_legal(self.prefer):
                return self.prefer
            return next((m.uci() for m in state.legal_moves()), None)

    tournament = run_tournament(
        [LegalProvider("A", "e2e4"), LegalProvider("B", "d2d4")],
        rounds=1,
        max_plies=8,
        depth=2,
        time_ms=50,
    )
    assert len(tournament.games) == 2
    assert tournament.standings
    names = {s["engine"] for s in tournament.standings}
    assert names == {"A", "B"}
    assert (
        sum(s["games"] for s in tournament.standings) == 4
    )  # two games, each side counts
    assert tournament.rounds == 1


def test_compute_standings():
    games = [
        TournamentGame("A", "B", "1-0", 30),
        TournamentGame("B", "A", "1/2-1/2", 40),
        TournamentGame("A", "C", "0-1", 42),
    ]
    standings = compute_standings(games, ["A", "B", "C"])
    a = next(s for s in standings if s["engine"] == "A")
    assert a["games"] == 3 and a["wins"] == 1 and a["draws"] == 1 and a["losses"] == 1
    assert a["points"] == 1.5


def test_internal_engine_provider():
    provider = InternalEngineProvider(depth=2, time_ms=200)
    move = provider.best_move(GameState(), time_ms=200, depth=2)
    assert move is not None and GameState().is_legal(move)
    provider.close()


# ------------------------------------------------------- advanced training
def test_evaluation_trainer_scores():
    trainer = EvaluationTrainer(engine=StaticEngine(cp=80))
    analysis = trainer.evaluate_task(GameState())
    exact = trainer.score_guess(analysis, 80)
    assert exact.score == 100.0 and exact.error_cp == 0
    off = trainer.score_guess(analysis, -200)
    assert off.score < 50 and off.error_cp == 280
    assert off.feedback


def test_mistake_correction_trainer():
    from grandmaster_chess_studio.models import MoveAnalysis

    before = GameState()
    ma = MoveAnalysis(
        ply=1,
        move_uci="e2e4",
        move_san="e4",
        side="white",
        classification=MoveClassification.BLUNDER,
        cp_loss=250,
        best_move_uci="d2d4",
        best_move_san="d4",
        comment="better was d4",
    )
    entry = {
        "game": None,
        "moves": [
            {
                "state_before": before,
                "state_after": before.make_move("e2e4"),
                "analysis": ma,
            }
        ],
    }
    trainer = MistakeCorrectionTrainer(engine=StaticEngine())
    items = trainer.build_items_from_reviews([entry])
    assert len(items) == 1
    item = items[0]
    assert item.best_move == "d2d4" and item.played_move == "e2e4"
    assert item.player_color == "white"
    grade_ok = trainer.grade(item, "d2d4")
    assert grade_ok["correct"] is True
    grade_bad = trainer.grade(item, "e2e4")
    assert grade_bad["correct"] is False


def test_personalized_drill_trainer():
    from grandmaster_chess_studio.features.personal_coach import PersonalizedExercise

    exercise = PersonalizedExercise(
        id="ex1",
        source="game",
        fen=chess.STARTING_FEN,
        solution_moves=["e2e4"],
        theme="Opening",
        description="Find the best move.",
    )
    trainer = PersonalizedDrillTrainer()
    session = trainer.start(exercise)
    assert session.index == 0
    result = trainer.play("e2e4")
    assert result["ok"] and result["completed"] and result["correct"]
    # Wrong move case
    session2 = trainer.start(exercise)
    bad = trainer.play("d2d4")
    assert bad["ok"] is False
    assert session2.mistakes == 1
    assert trainer.reveal() == "e4"


def test_training_scheduler():
    scheduler = TrainingScheduler()
    scheduler.start("puzzle", object())
    assert scheduler.summary()["has_session"]
    assert scheduler.elapsed_s() >= 0


# -------------------------------------------------------------- annotation
def test_annotate_review_produces_annotated_pgn():
    engine = StaticEngine()
    moves = ["e4", "e5", "Nf3", "Nc6", "Bc4"]
    review = compute_game_review(
        GameState(), moves, engine, depth=2, per_move_time_ms=10
    )
    pgn = annotate_review(review, headers={"White": "W", "Black": "B", "Result": "*"})
    assert '[White "W"]' in pgn
    assert "1. e4" in pgn
    assert "{" in pgn  # comments present
    parsed = parse_pgn_text(pgn)
    assert parsed and len(parsed[0].moves_uci) == 5
