"""Rules and move generation tests (FIDE compliance + perft)."""

from __future__ import annotations

import chess
import pytest

from grandmaster_chess_studio.core import rules
from grandmaster_chess_studio.core.board_state import GameState, perft, validate_perft
from grandmaster_chess_studio.models import GameResult


def test_starting_position_legal_moves():
    state = GameState()
    assert len(state.legal_moves()) == 20
    assert state.turn == "white"
    assert state.fen == chess.STARTING_FEN


@pytest.mark.parametrize(
    "name,fen,expected",
    [
        ("startpos", chess.STARTING_FEN, [20, 400, 8902, 197281]),
        (
            "kiwipete",
            "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
            [48, 2039, 97862, 4085603],
        ),
        ("pos3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812, 43238]),
        (
            "pos4",
            "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
            [6, 264, 9467, 422333],
        ),
        (
            "pos5",
            "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
            [44, 1486, 62379, 2103487],
        ),
        (
            "pos6",
            "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
            [46, 2079, 89890, 3894594],
        ),
    ],
)
def test_perft_reference_suite(name, fen, expected):
    board = chess.Board(fen)
    for depth, count in enumerate(expected, start=1):
        assert perft(board, depth) == count, f"{name} depth {depth}"


def test_perft_divide_totals_match():
    from grandmaster_chess_studio.core.board_state import perft_divide

    board = chess.Board()
    divide = perft_divide(board, 2)
    assert sum(divide.values()) == 400
    assert divide["e2e4"] == 20


def test_castling_rules_and_through_check():
    # White king e1, rook h1, black rook attacks f1: O-O must be illegal.
    fen = "4k3/8/8/8/8/8/5r2/4K2R w K - 0 1"
    state = GameState(fen=fen)
    uci = state.legal_uci()
    assert "e1g1" not in uci
    # Clear board and allow castling
    state2 = GameState(fen="4k3/8/8/8/8/8/8/4K2R w K - 0 1")
    assert "e1g1" in state2.legal_uci()
    state3 = state2.make_move("e1g1")
    assert state3.piece_at("g1").symbol() == "K"
    assert state3.piece_at("f1").symbol() == "R"


def test_en_passant_and_underpromotion():
    # En passant capture
    state = GameState(fen="4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    assert "e5d6" in state.legal_uci()
    after = state.make_move("e5d6")
    assert after.piece_at("d5") is None
    assert after.piece_at("d6").symbol() == "P"
    # Underpromotion: all four promotions available
    promo = GameState(fen="4k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    moves = {
        m.uci()
        for m in promo.legal_moves()
        if m.from_square == chess.A7 and m.to_square == chess.A8
    }
    assert moves == {"a7a8q", "a7a8r", "a7a8b", "a7a8n"}


def test_en_passant_discovered_check_illegal():
    # White king on e1, black rook on e8, white pawn e5, black pawn d5 just moved.
    # Capturing en passant would expose the king along the e-file.
    fen = "4r3/8/8/3pP3/8/8/8/4K3 w - d6 0 1"
    state = GameState(fen=fen)
    assert "e5d6" not in state.legal_uci()


def test_check_checkmate_stalemate():
    # Fool's mate
    state = GameState()
    for uci in ["f2f3", "e7e5", "g2g4", "d8h4"]:
        state = state.make_move(uci)
    assert state.is_checkmate
    assert state.result() == GameResult.BLACK_WIN
    assert "Checkmate" in state.status()[1]
    # Stalemate
    stale = GameState(fen="7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stale.is_stalemate
    assert stale.result() == GameResult.DRAW


def test_insufficient_material_and_fifty_move():
    kvk = GameState(fen="4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    assert kvk.board.is_insufficient_material()
    assert kvk.result() == GameResult.DRAW
    # Fifty-move rule via halfmove clock
    fen = "4k3/8/8/8/8/8/4R3/4K3 w - - 100 80"
    state = GameState(fen=fen)
    assert state.board.can_claim_fifty_moves()
    assert "fifty" in state.status()[1].lower()


def test_threefold_repetition_detection():
    state = GameState()
    for _ in range(2):
        for uci in ["g1f3", "g8f6", "f3g1", "f6g8"]:
            state = state.make_move(uci)
    assert state.board.is_repetition(3)
    assert (
        "threefold" in state.status()[1].lower()
        or state.board.can_claim_threefold_repetition()
    )


def test_illegal_move_rejected():
    state = GameState()
    with pytest.raises(ValueError):
        state.make_move("e2e5")
    with pytest.raises(ValueError):
        state.make_move("not-a-move")
    assert not state.is_legal("e1e8")
    assert state.is_legal("e2e4")


def test_parse_san_and_uci_and_move_info():
    state = GameState()
    assert state.san("e2e4") == "e4"
    after = state.make_move("e4")
    info = rules.describe_move(after.board, after.board.parse_uci("e7e5"))
    assert info.san == "e5"
    assert info.piece == "p"


def test_resignation_result():
    state = GameState()
    assert (
        rules.result_from_board(state.board, resign_color=chess.WHITE)
        == GameResult.BLACK_WIN
    )
    assert (
        rules.result_from_board(state.board, resign_color=chess.BLACK)
        == GameResult.WHITE_WIN
    )


def test_game_state_immutability_and_stack():
    a = GameState()
    b = a.make_move("e2e4")
    assert a.ply == 0 and b.ply == 1
    assert b.uci_stack() == ["e2e4"]
    assert b.san_stack() == ["e4"]
    assert a.fen == chess.STARTING_FEN


def test_transposition_helper():
    assert rules.is_transposition(["e4", "e5", "Nf3"], ["Nf3", "e5", "e4"])
    assert not rules.is_transposition(["e4", "e5"], ["d4", "d5"])
