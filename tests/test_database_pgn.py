"""PGN/FEN/EPD round-tripping and SQLite database integrity tests."""

from __future__ import annotations

import chess
import pytest

from grandmaster_chess_studio.core.board_state import GameState
from grandmaster_chess_studio.data.database import GameDatabase
from grandmaster_chess_studio.data.pgn import (
    build_pgn_from_moves,
    export_annotated_pgn,
    export_epd,
    export_fen,
    export_pgn,
    import_fen,
    load_pgn_file,
    parse_epd,
    parse_pgn_text,
)

SAMPLE_PGN = """[Event "Test Open"]
[Site "Local"]
[Date "2026.01.01"]
[Round "1"]
[White "Alice"]
[Black "Bob"]
[Result "1-0"]
[ECO "C50"]
[Opening "Italian Game"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 6. Nxf7 Kxf7 1-0

[Event "Test Draw"]
[Site "Local"]
[Date "2026.01.02"]
[Round "2"]
[White "Carol"]
[Black "Dave"]
[Result "1/2-1/2"]

1. e4 e5 2. Nf3 Nf6 3. Nxe5 d6 4. Nf3 Nxe4 5. d4 d5 6. Bd3 Bd6 7. O-O O-O 1/2-1/2
"""


def test_parse_multiple_pgn_games():
    games = parse_pgn_text(SAMPLE_PGN)
    assert len(games) == 2
    assert games[0].headers["White"] == "Alice"
    assert games[0].moves_san[:3] == ["e4", "e5", "Nf3"]
    assert games[0].moves_uci[0] == "e2e4"
    assert "Nxf7" in games[0].moves_san or "Kxf7" in games[0].moves_san[-1]
    assert games[1].headers["Result"] == "1/2-1/2"
    assert len(games[1].moves_uci) == 14


def test_parse_nags_and_comments():
    pgn = '[Event "Annotated"]\n[Result "*"]\n\n1. e4! e5?! 2. Nf3 $1 {Good development} Nc6 *'
    games = parse_pgn_text(pgn)
    assert len(games) == 1
    game = games[0]
    assert game.nags.get(1) == ["!"]
    assert game.nags.get(2) == ["?!"]
    assert game.comments.get(3, "").startswith("Good development")


def test_record_roundtrip_and_export():
    games = parse_pgn_text(SAMPLE_PGN, max_games=1)
    record = games[0].to_record()
    assert record.white == "Alice" and record.eco == "C50"
    text = export_pgn(record)
    reparsed = parse_pgn_text(text, max_games=1)[0]
    assert reparsed.moves_uci == games[0].moves_uci
    assert reparsed.headers["White"] == "Alice"


def test_annotated_pgn_export_with_comments():
    state = GameState()
    for san in ["e4", "e5", "Nf3"]:
        state = state.make_move(san)
    text = export_annotated_pgn(
        state,
        comments={1: "King's pawn opening", 3: "Develops."},
        headers={"White": "W", "Black": "B"},
    )
    reparsed = parse_pgn_text(text, max_games=1)[0]
    assert reparsed.moves_uci == state.uci_stack()
    assert "King's pawn opening" in text


def test_fen_and_epd_roundtrip():
    fen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 2 2"
    state = import_fen(fen)
    assert state.fen.startswith(fen.split(" ")[0])
    assert export_fen(state) == state.fen
    epd = export_epd(state)
    assert epd
    parsed = parse_epd(epd)
    assert parsed.board.board_fen() == state.board.board_fen()


def test_import_fen_rejects_garbage():
    with pytest.raises(ValueError):
        import_fen("this is not a fen")


def test_build_pgn_from_moves_stops_at_illegal():
    pgn = build_pgn_from_moves(["e4", "e5", "Zz9"], {"White": "A", "Black": "B"})
    assert "e5" in pgn and "Zz9" not in pgn


# ------------------------------------------------------------------ database
@pytest.fixture()
def db(tmp_path):
    database = GameDatabase(tmp_path / "studio.db")
    yield database
    database.close()


def test_database_save_and_search_games(db):
    text = export_pgn(parse_pgn_text(SAMPLE_PGN, max_games=1)[0])
    game_id = db.save_game(
        pgn=text,
        white="Alice",
        black="Bob",
        result="1-0",
        event="Test Open",
        eco="C50",
        opening="Italian Game",
        moves="e2e4 e7e5 g1f3",
        source="user",
    )
    assert game_id > 0
    fetched = db.get_game(game_id)
    assert fetched is not None and fetched.white == "Alice"
    assert len(db.search_games("Alice")) == 1
    assert len(db.search_games(eco="C50")) == 1
    assert db.count_games(source="user") == 1
    assert db.delete_game(game_id)
    assert db.get_game(game_id) is None


def test_database_pgn_text_bulk_import(db):
    count = db.save_pgn_text(SAMPLE_PGN, source="import")
    assert count == 2
    assert db.count_games(source="import") == 2
    games = db.search_games(query="Italian")
    assert games and games[0].result == "1-0"


def test_database_positions_and_analysis(db):
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    pid = db.save_position(fen, opening="Pawn ending", tags=["endgame"])
    assert pid > 0
    found = db.search_positions(opening="Pawn")
    assert found and found[0].piece_count == 3
    db.save_analysis(fen, "stockfish", 20, "e2e4", 42, None, [{"pv": ["e2e4"]}])
    cached = db.get_analysis(fen)
    assert cached is not None and cached["best_move"] == "e2e4"


def test_database_annotations_variations_and_bookmarks(db):
    db.save_annotation(1, 4, "Nice move", ["!"])
    notes = db.annotations_for_game(1)
    assert notes and notes[0]["comment"] == "Nice move"
    db.save_variation(1, None, 1, "e2e4", "e4", "main", True)
    db.add_bookmark("Key position", "8/8/8/8/8/8/8/8 w - - 0 1", "e2e4")
    assert db.list_bookmarks()[0]["label"] == "Key position"
    db.add_recent_position("8/8/8/8/8/8/8/8 w - - 0 1", "test")
    assert db.recent_positions()[0]["label"] == "test"


def test_database_training_and_profiles(db):
    db.record_training("puzzle", "p001", True, 1200, 600, {"mistakes": 0})
    db.record_training("puzzle", "p002", False, 2400, 800)
    stats = db.training_stats()
    assert stats["total"] == 2 and stats["correct"] == 1
    assert stats["by_mode"]["puzzle"]["total"] == 2
    db.save_profile("Player", 1720, {"theme": "Classic Walnut"})
    profile = db.get_profile("Player")
    assert profile is not None and profile["rating"] == 1720
    db.set_setting("sound", False)
    assert db.get_setting("sound") is False


def test_database_aggregate_stats(db):
    db.save_game(
        white="Player",
        black="Engine",
        result="1-0",
        source="user",
        opening="Italian Game",
        accuracy_white=80.0,
        accuracy_black=70.0,
    )
    db.save_game(
        white="Player",
        black="Engine",
        result="0-1",
        source="user",
        opening="Italian Game",
    )
    db.save_game(
        white="Player",
        black="Engine",
        result="1/2-1/2",
        source="user",
        opening="London System",
    )
    agg = db.aggregate_stats()
    assert agg["games_played"] == 3
    assert agg["wins"] == 1 and agg["losses"] == 1 and agg["draws"] == 1
    assert agg["favorite_openings"][0][0] == "Italian Game"
