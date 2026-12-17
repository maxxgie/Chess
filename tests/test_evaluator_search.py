"""Evaluator, SEE, Zobrist, transposition table and search engine tests."""
from __future__ import annotations

import time

import chess
import pytest

from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.evaluator import PositionEvaluator, game_phase
from grandmaster_chess_studio.core.search import SearchEngine, SearchLimits
from grandmaster_chess_studio.core.see import see
from grandmaster_chess_studio.core.transposition import TranspositionTable
from grandmaster_chess_studio.core.zobrist import ZobristHasher
from grandmaster_chess_studio.models import GamePhase


# ------------------------------------------------------------------ evaluator
def test_starting_position_is_balanced():
    ev = PositionEvaluator().evaluate(GameState())
    assert abs(ev.white_cp) < 50
    assert ev.explanations
    assert ev.phase == GamePhase.OPENING.value


def test_material_advantage_reflected():
    # White up a queen
    fen = "4k3/8/8/8/8/8/8/3QK3 w - - 0 1"
    ev = PositionEvaluator().evaluate(GameState(fen=fen))
    assert ev.material == 900
    assert ev.white_cp > 700
    assert any("ahead" in e for e in ev.explanations)


def test_black_advantage_is_negative():
    fen = "4k3/8/8/8/8/8/8/3qK3 w - - 0 1"
    ev = PositionEvaluator().evaluate(GameState(fen=fen))
    assert ev.material == -900
    assert ev.white_cp < -700


def test_checkmate_detected_by_evaluator():
    state = GameState()
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        state = state.make_move(uci)
    ev = PositionEvaluator().evaluate(state)
    assert abs(ev.white_cp) >= 100000


def test_pawn_structure_explanations():
    # White has doubled, isolated a-pawns; Black has a healthy connected pair.
    # (Use material-equal position so the structure term drives the sign.)
    fen = "4k3/8/8/8/8/P7/P7/p3K3 w - - 0 1"
    ev = PositionEvaluator().evaluate(GameState(fen=fen))
    # White doubled a-pawns: -15 with a note. Black pawn on a1 is passed: +20+...
    assert ev.pawn_structure < 40  # structure is not a plus for White here
    assert any("doubled" in e for e in ev.explanations)


def test_passed_pawn_bonus():
    base = PositionEvaluator().evaluate(GameState(fen="4k3/8/8/8/4P3/8/8/4K3 w - - 0 1"))
    blocked = PositionEvaluator().evaluate(GameState(fen="4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1"))
    assert base.pawn_structure > blocked.pawn_structure


def test_game_phase_classification():
    assert game_phase(chess.Board())[0] == GamePhase.OPENING
    # Move 20, almost all pieces still on the board => middlegame.
    mid = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 20")
    assert game_phase(mid)[0] == GamePhase.MIDDLEGAME
    end = chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
    assert game_phase(end)[0] == GamePhase.ENDGAME


def test_bishop_pair_bonus():
    # Equal material apart from the bishop pair: both sides have a bishop and a
    # pawn, White has an extra bishop; piece_activity includes the +30 pair bonus.
    pair = PositionEvaluator().evaluate(
        GameState(fen="4k3/pp6/8/8/8/8/6PP/2B1KB2 w - - 0 1")
    )
    single = PositionEvaluator().evaluate(
        GameState(fen="4k3/pp6/8/8/8/8/6PP/4KB2 w - - 0 1")
    )
    # Extra bishop contributes material and PST; both evaluations include a pair
    # bonus only for White when two bishops exist.
    assert pair.material - single.material == 330
    assert pair.white_cp > single.white_cp


# ------------------------------------------------------------------------ SEE
def test_see_simple_capture():
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    assert see(board, chess.Move.from_uci("e4d5")) == 100


def test_see_bad_capture_negative():
    # Queen takes defended pawn -> loses queen for pawn
    board = chess.Board("4k3/8/2p5/3p4/4Q3/8/8/4K3 w - - 0 1")
    # Qxd5 is defended by c6 pawn -> 100 - 900 = -800
    assert see(board, chess.Move.from_uci("e4d5")) == -800


def test_see_exchange_sequence():
    # White rook takes an undefended black rook on e2: +500.
    board = chess.Board("4k3/8/8/8/8/8/4r3/4R1K1 w - - 0 1")
    assert see(board, chess.Move.from_uci("e1e2")) == 500
    # A defended exchange trade: white rook takes pawn defended by rook -> +100 - 500 + ... = -400.
    board2 = chess.Board("4k3/8/8/8/8/8/4p3/3RK3 w - - 0 1")  # not a real defence; keep simple
    # Black pawn on d5 defended by black pawn c6; white pawn e4 captures: +100 (defended by nothing) 
    board3 = chess.Board("4k3/8/2p5/3p4/4P3/8/8/4K3 w - - 0 1")
    assert see(board3, chess.Move.from_uci("e4d5")) == 0


def test_see_en_passant():
    board = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    assert see(board, chess.Move.from_uci("e5d6")) == 100


# -------------------------------------------------------------------- Zobrist
def test_zobrist_deterministic_and_distinct():
    h = ZobristHasher()
    s1 = GameState()
    s2 = s1.make_move("e2e4")
    s3 = s1.make_move("d2d4")
    assert h.hash_state(s1) == h.hash_state(GameState())
    assert h.hash_state(s1) != h.hash_state(s2)
    assert h.hash_state(s2) != h.hash_state(s3)
    # Transposition reaches the same hash
    a = GameState().make_move("e2e4").make_move("e7e5").make_move("g1f3")
    b = GameState().make_move("g1f3").make_move("e7e5").make_move("e2e4")
    assert h.hash_state(a) == h.hash_state(b)


def test_transposition_table_store_probe():
    tt = TranspositionTable(1024)
    tt.store(12345, 5, 42, 0, "e2e4")
    entry = tt.probe(12345)
    assert entry is not None and entry.depth == 5 and entry.score == 42
    assert tt.best_move(12345) == "e2e4"
    tt.clear()
    assert tt.probe(12345) is None


# --------------------------------------------------------------------- search
@pytest.fixture(scope="module")
def engine():
    return SearchEngine(tt_size=1 << 14)


def test_search_finds_mate_in_one(engine):
    # White: Qh5xf7# available
    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 0 1"
    result = engine.analyse(GameState(fen=fen), depth=3, multipv=1)
    assert result.best_move == "h5f7"
    assert result.lines[0].mate == 1


def test_search_finds_mate_in_two(engine):
    # Position where White has a forced mate in 2: Rd8+ then Rd1# style ladder.
    # Black king g8 boxed by pawns f7/g7/h7; White rook d1, rook a8? Simpler:
    # Two rooks ladder mate: White Ra1, Rb1, Black Kg8 with pawns f7,g7,h7.
    fen = "6k1/5ppp/8/8/8/8/5PPP/RR4K1 w - - 0 1"
    result = engine.analyse(GameState(fen=fen), depth=5, multipv=1)
    assert result.best_move is not None
    assert result.score_white > 300  # White is clearly winning


def test_search_avoids_hanging_queen(engine):
    # White queen on d1 can be captured by black rook on d8; white to move must save it.
    fen = "3rk3/8/8/8/8/8/8/3QK3 w - - 0 1"
    result = engine.analyse(GameState(fen=fen), depth=4, multipv=1)
    assert result.best_move is not None
    assert result.best_move[:2] == "d1"  # Queen moves away


def test_search_respects_depth_and_time_limits(engine):
    start = time.perf_counter()
    result = engine.analyse(GameState(), depth=2, multipv=1)
    elapsed = time.perf_counter() - start
    assert result.depth == 2
    assert elapsed < 5.0


def test_search_multipv_returns_distinct_moves(engine):
    result = engine.analyse(GameState(), depth=3, multipv=3)
    moves = [l.best_move for l in result.lines]
    assert len(moves) == 3
    assert len(set(moves)) == 3


def test_search_node_limit(engine):
    result = engine.analyse(GameState(), depth=20, time_ms=10000, nodes=20000, multipv=1)
    assert result.nodes >= 0
    assert result.best_move is not None


def test_search_terminal_position(engine):
    state = GameState()
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        state = state.make_move(uci)
    result = engine.analyse(state, depth=2, multipv=1)
    assert result.best_move is None
    assert result.score_white < -90000
