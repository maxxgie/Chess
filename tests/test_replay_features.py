"""Replay, variation tree, navigation, game manager and training tests."""

from __future__ import annotations

import time

import chess
import pytest

from grandmaster_chess_studio.config import EngineConfig
from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.engine_service import EngineService
from grandmaster_chess_studio.core.openings import OpeningBook
from grandmaster_chess_studio.core.replay import ReplayEngine, VariationTree
from grandmaster_chess_studio.features.game_manager import ClockState, GameManager
from grandmaster_chess_studio.features.navigation import NavigationController
from grandmaster_chess_studio.features.training import TrainingManager
from grandmaster_chess_studio.data.puzzles import PuzzleRepository
from grandmaster_chess_studio.models import AnalysisResult, EngineLine, GameResult


class StubEngine(EngineService):
    """Deterministic engine stub for fast replay/training tests."""

    def __init__(self, best_move: str = "e2e4") -> None:
        super().__init__(EngineConfig(use_stockfish=False))
        self._best = best_move

    def analyse(
        self,
        state,
        depth=None,
        time_ms=None,
        nodes=None,
        multipv=None,
        on_progress=None,
    ):
        return AnalysisResult(
            fen=state.fen,
            side_to_move=state.turn,
            source="stub",
            lines=[
                EngineLine(
                    multipv=1,
                    depth=8,
                    score_cp=20,
                    mate=None,
                    pv=[self._best or "e2e4"],
                )
            ],
        )

    def best_move(self, state, time_ms=None, depth=None):
        return (
            self._best
            if self._best and state.is_legal(self._best)
            else next((m.uci() for m in state.legal_moves()), None)
        )

    def close(self):
        pass


# --------------------------------------------------------------- variation tree
def test_variation_tree_main_line_and_branching():
    tree = VariationTree()
    tree.add_line(["e4", "e5", "Nf3"], is_main=True)
    assert [n.move_san for n in tree.main_line()] == ["e4", "e5", "Nf3"]
    # Add a nested side variation from the position after 1.e4
    node_e4 = tree.main_line()[0]
    child = node_e4.add_child("c7c5", "c5", is_main=False)
    child.add_child("g1f3", "Nf3", is_main=True)
    assert node_e4.uci_line() == ["e2e4"]
    assert child.uci_line() == ["e2e4", "c7c5"]
    assert child.children[0].uci_line()[-1] == "g1f3"
    # Main line stays intact until promotion
    assert [n.move_san for n in tree.main_line()] == ["e4", "e5", "Nf3"]
    tree.promote_to_main(child)
    assert [n.move_san for n in tree.main_line()] == ["e4", "c5", "Nf3"]


def test_tree_rejects_illegal_moves():
    tree = VariationTree()
    tree.add_line(["e4", "e5", "Ke2", "badmove"])
    assert [n.move_san for n in tree.main_line()] == ["e4", "e5"]


def test_tree_state_at_node():
    tree = VariationTree()
    tree.add_line(["e4", "e5", "Nf3"], is_main=True)
    node = tree.find_node(["e2e4", "e7e5"])
    state = tree.state_at(node)
    assert state.turn == "white"
    assert state.ply == 2
    assert state.uci_stack() == ["e2e4", "e7e5"]


# ------------------------------------------------------------------ replay engine
def test_replay_navigation_step_jump_and_resume():
    moves = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"]
    replay = ReplayEngine(tree=VariationTree(), engine=StubEngine())
    replay.load_moves(moves)
    replay.jump_to_end()
    assert replay.ply == 6
    assert replay.current_state.turn == "white"
    assert replay.step_backward() is True
    assert replay.ply == 5
    # jump to ply 2
    state = replay.jump_to(2)
    assert state.uci_stack() == ["e2e4", "e7e5"]
    # jump start
    replay.jump_to_start()
    assert replay.ply == 0
    assert replay.step_forward() is True
    assert replay.ply == 1
    # restart
    replay.restart()
    assert replay.ply == 0
    # end boundary
    replay.jump_to_end()
    assert replay.step_forward() is False
    replay.jump_to(0)
    assert replay.step_backward() is False


def test_replay_add_variation_and_switch_branch():
    replay = ReplayEngine(tree=VariationTree(), engine=StubEngine())
    replay.load_moves(["e4", "e5", "Nf3"])
    replay.jump_to(1)  # after e4
    node = replay.add_variation(["c5", "Nf3"])
    assert node.uci_line() == ["e2e4", "c7c5", "g1f3"]
    replay.set_current_node(replay.tree.root)
    assert len(replay.tree.root.children) == 1
    # add second root branch manually
    replay.tree.root.add_child("d2d4", "d4", is_main=False)
    replay.set_current_node(replay.tree.root)
    assert len(replay.tree.root.children) == 2
    assert replay.switch_branch(1) is True
    assert replay.current_node.move_uci == "d2d4"


def test_replay_generator_autoplay():
    replay = ReplayEngine(tree=VariationTree(), engine=StubEngine())
    replay.load_moves(["e4", "e5", "Nf3"])
    replay.jump_to_start()
    states = list(replay.play())
    assert len(states) == 4  # root + 3 moves
    assert replay.ply == 3


def test_replay_analysis_updates_opening():
    book = OpeningBook()
    replay = ReplayEngine(tree=VariationTree(), engine=StubEngine(), opening_book=book)
    replay.load_moves(["e4", "e5", "Nf3", "Nc6", "Bc4"])
    replay.jump_to_end()
    result = replay.analyse_current(depth=4, time_ms=100)
    assert result.best_line is not None
    assert result.opening is not None
    assert result.opening["eco"] == "C50"


def test_replay_review_uses_engine():
    replay = ReplayEngine(tree=VariationTree(), engine=StubEngine())
    replay.load_moves(["e4", "e5", "Nf3"])
    review = replay.review(depth=2, per_move_time_ms=50)
    assert len(review.moves) == 3
    assert review.eval_graph


# ---------------------------------------------------------------- navigation
def test_navigation_arrows_highlights_and_analysis():
    nav = NavigationController()
    nav.add_user_arrow("e2", "e4")
    nav.add_user_arrow("g1", "f3", color="#58a6ff")
    assert len(nav.arrows) == 2
    assert nav.remove_arrow("e2", "e4") is True
    nav.toggle_highlight("d5")
    assert any(h.square == "d5" for h in nav.highlights)
    nav.toggle_highlight("d5")
    assert not any(h.square == "d5" for h in nav.highlights)
    # Engine overlay replaces engine arrows but keeps user arrow
    analysis = AnalysisResult(
        fen=chess.STARTING_FEN,
        side_to_move="white",
        lines=[
            EngineLine(
                multipv=1, depth=10, score_cp=25, mate=None, pv=["e2e4", "e7e5"]
            ),
            EngineLine(multipv=2, depth=10, score_cp=20, mate=None, pv=["d2d4"]),
        ],
    )
    nav.set_analysis(analysis)
    assert any(a.kind == "analysis" for a in nav.arrows)
    assert any(a.kind == "user" for a in nav.arrows)
    assert len(nav.candidates) == 2
    nav.set_threats(["f7"])
    assert any(h.kind == "threat" and h.square == "f7" for h in nav.highlights)
    nav.set_last_move("e2", "e4")
    assert nav.last_move == ("e2", "e4")
    overlay = nav.overlay_dict()
    assert "arrows" in overlay and "highlights" in overlay


# --------------------------------------------------------------- game manager
def test_game_manager_new_game_and_moves():
    gm = GameManager()
    session = gm.new_game("Alice", "Engine", clock_minutes=5, increment_seconds=2)
    assert session.clock is not None and session.clock.white_ms == 300_000
    state = gm.make_move("e2e4")
    assert state.uci_stack() == ["e2e4"]
    assert gm.session.san_moves == ["e4"]
    assert gm.session.clock.active_color == chess.BLACK
    # Increment applied to White after move? clock.switch increments the mover.
    gm.make_move("e7e5")
    assert gm.session.pgn_moves == ["e2e4", "e7e5"]
    # Undo
    gm.undo(1)
    assert gm.session.state.ply == 1
    assert not gm.is_over()


def test_game_manager_checkmate_and_result():
    gm = GameManager()
    gm.new_game(enable_clock=False)
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        gm.make_move(uci)
    assert gm.is_over()
    assert gm.result() == GameResult.BLACK_WIN
    assert "Checkmate" in gm.session.stopped_reason
    with pytest.raises(RuntimeError):
        gm.make_move("a2a3")


def test_game_manager_illegal_move_raises():
    gm = GameManager()
    gm.new_game(enable_clock=False)
    with pytest.raises(ValueError):
        gm.make_move("e2e5")


def test_game_manager_resign_draw_claim():
    gm = GameManager()
    gm.new_game(enable_clock=False)
    gm.resign(chess.WHITE)
    assert gm.result() == GameResult.BLACK_WIN
    gm.new_game(enable_clock=False)
    gm.offer_draw(chess.WHITE)
    assert gm.session.draw_offer == "white"
    gm.accept_draw()
    assert gm.result() == GameResult.DRAW
    gm.new_game(enable_clock=False)
    assert gm.claim_draw() is False


def test_clock_tick_and_flag():
    clock = ClockState(white_ms=1000, black_ms=1000)
    now = 100.0
    clock.start(chess.WHITE, now)
    assert clock.tick(now + 0.5) is True
    assert 400 <= clock.white_ms <= 600
    assert clock.tick(now + 2.0) is False
    assert clock.white_ms == 0


def test_game_manager_clock_time_forfeit():
    gm = GameManager()
    session = gm.new_game(clock_minutes=1, increment_seconds=0)
    session.clock.white_ms = 1
    session.clock.last_tick = time.monotonic() - 5.0
    with pytest.raises(RuntimeError):
        gm.make_move("e2e4")
    assert gm.is_over()
    assert gm.result() == GameResult.BLACK_WIN
    assert "Time forfeit" in gm.session.stopped_reason


# ------------------------------------------------------------------ training
def test_training_puzzle_solved_cleanly():
    tm = TrainingManager(engine=StubEngine())
    puzzle = tm.puzzles.get("p001")
    assert puzzle is not None
    session = tm.start_puzzle(puzzle)
    assert session.is_player_turn()
    # Wrong move first
    session = tm.player_move("e2e4")
    assert session.mistakes == 1 and not session.completed
    # Correct solution
    session = tm.player_move(puzzle.solution[0])
    assert session.completed
    assert session.correct is False  # had a mistake
    assert session.message


def test_training_puzzle_perfect_and_hint():
    tm = TrainingManager(engine=StubEngine())
    puzzle = tm.puzzles.get("p008")
    tm.start_puzzle(puzzle)
    hint1 = tm.hint()
    assert "Rook" in hint1 or "mate" in hint1.lower() or "forcing" in hint1.lower()
    tm.hint()
    tm.hint()
    assert "h1h8" in tm.hint()
    session = tm.player_move("h1h8")
    assert session.completed and session.correct
    assert session.hints_used == 3
    assert "h1h8" not in tm.reveal_solution() or "Rh8" in tm.reveal_solution()


def test_training_multi_move_solution():
    tm = TrainingManager(engine=StubEngine())
    puzzle = tm.puzzles.get("p009")
    assert puzzle is not None and len(puzzle.solution) == 2
    tm.start_puzzle(puzzle)
    session = tm.player_move(puzzle.solution[0])
    # Opponent reply auto-played, now it is player's turn again if more moves remain
    assert not session.completed
    assert session.index == 2
    assert session.is_player_turn()


def test_training_opening_and_endgame_modes():
    tm = TrainingManager(engine=StubEngine())
    session = tm.start_opening_trainer("Italian Game")
    assert session.mode == "opening" and len(session.solution) >= 5
    expected = session.expected_move()
    assert expected == "e2e4"
    assert tm.hint()
    tm.start_endgame_trainer("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", theme="Pawn ending")
    assert tm.current_fen().startswith("4k3/8/8/8/8/8/4P3/4K3")
    session = tm.player_move("e2e4")
    assert session.message != "" and not session.completed


def test_training_guess_best_move_uses_engine():
    tm = TrainingManager(engine=StubEngine(best_move="e2e4"))
    session = tm.start_guess_best_move(chess.STARTING_FEN)
    assert session.mode == "guess"
    session = tm.player_move("d2d4")
    # Engine lines computed on demand -> d2d4 is not e2e4, so a mistake
    assert session.mistakes == 1


def test_training_records_to_database(tmp_path):
    from grandmaster_chess_studio.data.database import GameDatabase

    db = GameDatabase(tmp_path / "t.db")
    tm = TrainingManager(engine=StubEngine(), database=db)
    tm.start_puzzle(tm.puzzles.get("p008"))
    tm.player_move("h1h8")
    stats = db.training_stats()
    assert stats["total"] == 1 and stats["correct"] == 1
    db.close()


def test_puzzle_repository_and_solutions_legal():
    repo = PuzzleRepository()
    assert len(repo.all()) >= 12
    assert repo.by_theme("mate")
    assert repo.by_rating(700)
    assert repo.themes()
    for puzzle in repo.all():
        board = chess.Board(puzzle.fen)
        for uci in puzzle.solution:
            move = board.parse_uci(uci)
            assert move in board.legal_moves, f"{puzzle.id}: {uci} illegal"
            board.push(move)
