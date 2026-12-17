"""Opening book: recognition, transpositions, suggestions, statistics."""

from __future__ import annotations

from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.core.openings import OpeningBook


def test_book_loads_dataset():
    book = OpeningBook()
    assert len(book) >= 25
    ecos = {info.eco for info in book.all_openings()}
    assert {"C50", "C60", "B20", "C00", "D30", "E60"}.issubset(ecos)


def test_lookup_italian_game():
    book = OpeningBook()
    info = book.lookup(["e4", "e5", "Nf3", "Nc6", "Bc4"])
    assert info is not None
    assert info["eco"] == "C50"
    assert "Italian" in info["name"]
    assert info["plans"] and info["ideas"]


def test_lookup_by_uci_moves():
    book = OpeningBook()
    info = book.lookup(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"])
    assert info is not None and info["eco"] == "C50"


def test_transposition_recognition():
    book = OpeningBook()
    # Ruy Lopez via a different move order reaches the same position after 5 plies:
    # 1.e4 e5 2.Nf3 Nc6 3.Bb5 vs 1.Nf3 Nc6 2.e4 e5 3.Bb5
    direct = book.lookup(["e4", "e5", "Nf3", "Nc6", "Bb5"])
    transposed = book.lookup(["Nf3", "Nc6", "e4", "e5", "Bb5"])
    assert direct is not None
    assert transposed is not None
    assert direct["eco"] == transposed["eco"] == "C60"


def test_suggestions_from_position():
    book = OpeningBook()
    suggestions = book.suggest(["e4"], top=5)
    assert suggestions
    assert all("san" in s and "uci" in s for s in suggestions)
    assert any(s["san"] == "e5" or s["san"] == "c5" for s in suggestions)
    assert book.is_book_move(GameState().make_move("e4").board, "c7c5")


def test_out_of_book_position_returns_none():
    book = OpeningBook()
    assert book.lookup(["a3", "a6", "h3", "h6"]) is None


def test_lookup_fen_and_state():
    book = OpeningBook()
    state = GameState()
    assert book.info_for_state(state) is None
    for san in ["e4", "c5", "Nf3", "d6", "d4", "cxd4", "Nxd4", "Nf6", "Nc3", "a6"]:
        state = state.make_move(san)
    info = book.lookup_fen(state.fen)
    assert info is not None
    assert info.eco == "B90"
    assert "Najdorf" in info.name
    assert info.stats["games"] > 0


def test_search_and_themes():
    book = OpeningBook()
    results = book.search("sicilian", limit=10)
    assert results and all("sicilian" in r.name.lower() for r in results)
    italian = book.lookup(["e4", "e5", "Nf3", "Nc6", "Bc4"])
    assert italian["tactical_themes"]
    assert italian["common_mistakes"]
    assert italian["popular_continuations"]
