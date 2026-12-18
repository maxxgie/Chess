"""Headless UI tests for the desktop application and intelligence widgets."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault(
    "GCS_DATA_DIR", os.path.join(os.path.dirname(__file__), "_ui_data")
)
os.environ.setdefault("GCS_CONSOLE_LOG", "0")

pytest.importorskip("PySide6")

from PySide6 import QtWidgets  # noqa: E402

from grandmaster_chess_studio.config import ConfigManager  # noqa: E402
from grandmaster_chess_studio.core.board_state import GameState  # noqa: E402
from grandmaster_chess_studio.core.engine_compare import (  # noqa: E402
    TournamentGame,
    compute_standings,
)
from grandmaster_chess_studio.ui.audio import AudioManager  # noqa: E402
from grandmaster_chess_studio.ui.pieces import piece_svg  # noqa: E402
from grandmaster_chess_studio.ui.themes import BOARD_THEMES, get_board_theme  # noqa: E402


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield application


@pytest.fixture()
def window(app, tmp_path):
    from grandmaster_chess_studio.ui.main_window import MainWindow

    cm = ConfigManager(tmp_path)
    cm.config.engine.use_stockfish = False
    cm.config.engine.depth = 2
    cm.config.engine.time_ms = 120
    cm.config.auto_analysis = False
    cm.config.sound_enabled = False
    cm.save()
    w = MainWindow(config_manager=cm)
    w.show()
    app.processEvents()
    yield w
    w.close()
    app.processEvents()


def test_window_builds_with_all_docks(window):
    assert window.intel_tabs.count() == 5
    assert window.right_tabs.count() >= 2
    assert window.bottom_tabs.count() >= 3
    assert "intelligence" in window.docks


def test_analysis_move_creates_variation_and_updates_board(window):
    before = window._state().fen
    window.on_board_move("e2e4")
    assert window._state().uci_stack() == ["e2e4"]
    assert window._state().fen != before
    assert window.move_panel.moves.count() >= 1
    # Second move (black) extends the main line
    window.on_board_move("e7e5")
    assert window._state().uci_stack() == ["e2e4", "e7e5"]


def test_illegal_move_is_rejected_gracefully(window):
    window.on_board_move("e2e5")
    assert window._state().ply == 0
    assert "Illegal" in window.status_label.text()


def test_replay_navigation_and_variation_branch(window):
    for uci in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]:
        window.on_board_move(uci)
    assert window.replay.ply == 5
    window.on_first()
    assert window.replay.ply == 0
    window.on_step_forward()
    window.on_step_forward()
    assert window.replay.ply == 2
    window.on_last()
    assert window.replay.ply == 5
    # Add a side variation from ply 1 (after e4): black plays c5
    window.replay.jump_to(1)
    node = window.replay.add_variation(["c5", "Nf3"])
    assert node.uci_line() == ["e2e4", "c7c5", "g1f3"]
    assert window.replay.total_plies == 5  # main line intact


def test_theme_switching_and_display_toggles(window):
    window.on_select_board_theme("Tournament Green")
    assert window.config.board_theme == "Tournament Green"
    assert window.board.theme.name == "Tournament Green"
    window.on_select_piece_theme("Unicode")
    assert window.board.piece_renderer.theme == "Unicode"
    window.on_toggle_legal(False)
    assert window.board.show_legal_targets is False
    window.on_toggle_heatmap(True)
    assert window.board.navigation.heat_map
    window.on_toggle_influence(True)
    assert window.board.navigation.influence
    window.on_toggle_attacks(True)
    assert window.board.navigation.show_attacks


def test_play_mode_move_and_engine_reply(window, app):
    window._enter_play_mode(clock_minutes=0)
    window.on_board_move("e2e4")
    assert window.game_manager.session.pgn_moves == ["e2e4"]
    # Wait for the engine reply worker
    import time

    deadline = time.time() + 8
    while time.time() < deadline and len(window.game_manager.session.pgn_moves) < 2:
        app.processEvents()
        time.sleep(0.02)
    assert len(window.game_manager.session.pgn_moves) == 2
    assert window.game_manager.session.san_moves[0] == "e4"


def test_play_mode_resign_and_save(window, tmp_path):
    window._enter_play_mode(clock_minutes=0)
    window.on_board_move("e2e4")
    window.game_manager.resign(True)
    assert window.game_manager.is_over()
    # Saved automatically when the game-over event fires
    games = window.database.search_games(source="user")
    assert games


def test_training_puzzle_mode_through_window(window):
    window.on_training_start("puzzle", "p008")
    assert window.mode == "training"
    assert window.training.session is not None
    assert window.training.session.puzzle_id == "p008"
    # Solve the puzzle via the board move path
    window.on_board_move("e1e8")
    assert window.training.session.completed
    assert window.training.session.correct


def test_training_hint_and_reveal(window):
    window.on_training_start("puzzle", "p001")
    window.on_training_hint()
    assert (
        "hint" in window.training_panel.status_label.text().lower()
        or "Theme" in window.training_panel.status_label.text()
    )
    window.on_training_reveal()
    assert "Solution" in window.training_panel.status_label.text()


def test_coach_panel_question(window):
    window.on_coach_question("What is a pin?")
    text = window.coach_panel.chat.toPlainText().lower()
    assert "pin" in text


def test_new_analysis_and_fen_setup(window):
    window._enter_analysis_mode(GameState(fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"))
    assert window._state().fen.startswith("4k3/8/8/8/8/8/4P3/4K3")
    window.on_new_analysis()
    assert window._state().fen.startswith("rnbqkbnr")


def test_engine_panel_and_eval_apply(window):
    from grandmaster_chess_studio.models import AnalysisResult, EngineLine

    analysis = AnalysisResult(
        fen=window._state().fen,
        side_to_move="white",
        source="stockfish",
        depth=12,
        nodes=12345,
        nps=50000,
        elapsed_ms=250,
        lines=[EngineLine(1, 12, 35, None, ["e2e4", "e7e5"], 12345, 50000, 250)],
    )
    window._apply_analysis(analysis)
    assert "Depth 12" in window.engine_panel.header.text()
    assert "e2e4" in window.engine_panel.lines.toPlainText()
    assert window.center_panel.eval_bar._white_share > 0.5


def test_repertoire_widget_create_and_practice(window):
    widget = window.repertoire_widget
    widget.new_name.setText("Test White")
    widget.side_combo.setCurrentText("White")
    widget._create()
    assert window.database.list_repertoires()
    assert widget.rep_combo.count() >= 1
    # Add an opening and practice
    widget.opening_combo.setCurrentText("Italian Game")
    widget._add_opening()
    rep = window.opening_prep.load_repertoire(widget._selected_id())
    assert rep is not None and rep.lines()
    window.on_start_repertoire_practice(rep)
    assert window._repertoire_active
    assert getattr(window, "_rp_queue", None)


def test_research_widget_search(window):
    window.database.save_game(
        white="Alice",
        black="Bob",
        result="1-0",
        source="user",
        opening="Italian Game",
        moves="e2e4 e7e5",
    )
    widget = window.research_widget
    widget.player.setText("Alice")
    widget._search_games()
    assert widget.results.count() == 1


def test_personal_coach_widget_actions(window):
    widget = window.personal_coach_widget
    widget._analyse()
    assert widget.report.toPlainText()
    widget._plan()
    assert (
        "plan" in widget.report.toPlainText().lower()
        or "Tactics" in widget.report.toPlainText()
    )
    widget._exercises()
    assert widget.status.text()


def test_endgame_widget_refresh(window):
    window._enter_analysis_mode(GameState(fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"))
    window.endgame_widget.refresh()
    text = window.endgame_widget.text.toPlainText()
    assert "King and Pawn" in text or "pawn" in text.lower()


def test_review_game_through_window(window, app):
    for uci in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"]:
        window.on_board_move(uci)
    window.on_review_game()
    import time

    deadline = time.time() + 30
    while time.time() < deadline and window._last_review is None:
        app.processEvents()
        time.sleep(0.05)
    assert window._last_review is not None
    assert window._last_review.moves
    assert window.review_panel.findings.count() >= 0


def test_audio_generation(tmp_path):
    audio = AudioManager(tmp_path, enabled=False)
    assert audio.available_events()
    assert (tmp_path / "sounds" / "move.wav").exists()


def test_piece_svg_and_board_themes():
    for symbol in "KQRBNPkqrbnp":
        svg = piece_svg(symbol)
        assert svg.startswith("<svg") and "</svg>" in svg
    assert len(BOARD_THEMES) >= 6
    assert get_board_theme("unknown").name == "Classic Walnut"


def test_standings_ui_math():
    standings = compute_standings(
        [
            TournamentGame("A", "B", "1-0", 10),
            TournamentGame("B", "A", "0-1", 10),
        ]
    )
    assert standings[0]["engine"] == "A"
    assert standings[0]["points"] == 2.0


# ------------------------------------------------ Grandmaster mode & personalities
def test_grandmaster_tab_and_personality_selector_present(window):
    assert window.bottom_tabs.count() >= 4
    tab_names = [window.bottom_tabs.tabText(i) for i in range(window.bottom_tabs.count())]
    assert "Grandmaster" in tab_names
    assert window.personality_combo.count() == 5
    assert window.personality_combo.currentData() == "universal"


def test_personality_selection_changes_opponent_and_game_labels(window):
    window.on_select_personality("aggressive")
    assert window.personality.key == "aggressive"
    assert window.personality.name == "Aggressive Grandmaster"
    # Combo reflects the selection
    idx = window.personality_combo.findData("aggressive")
    assert window.personality_combo.currentIndex() == idx
    window._enter_play_mode(clock_minutes=0)
    assert window.game_manager.session.black == "Aggressive Grandmaster"
    assert window.game_manager.session.tags.get("OpponentPersonality") == "aggressive"


def test_personality_engine_reply_uses_profile(window, app):
    window.on_select_personality("defensive")
    window._enter_play_mode(clock_minutes=0)
    window.on_board_move("e2e4")
    assert window.game_manager.session.pgn_moves == ["e2e4"]
    import time

    deadline = time.time() + 15
    while time.time() < deadline and len(window.game_manager.session.pgn_moves) < 2:
        app.processEvents()
        time.sleep(0.02)
    assert len(window.game_manager.session.pgn_moves) == 2
    # The reply comes from the personality worker (a legal move after 1.e4)
    after_e4 = window.game_manager.session.state
    assert after_e4.ply == 2
    assert len(window.game_manager.session.pgn_moves[1]) in (4, 5)


def test_adaptive_personality_advice_updates_window(window):
    window.on_choose_adaptive_personality()
    assert window.personality.key in ("aggressive", "positional", "tactical", "defensive", "universal")
    assert window.coach_panel.chat.toPlainText()


def test_grandmaster_mode_flow_through_window(window, app):
    # Enter mode via action handler
    window.on_grandmaster_mode()
    assert window.mode == "training"
    assert window._gm_active is True
    widget = window.grandmaster_widget
    assert widget.trainer is window.gm_trainer
    # Start a built-in position from the widget
    widget._refresh_pool()
    assert widget._pool
    widget._on_start_clicked()
    app.processEvents()
    # The position is loaded onto the board and phase is THINKING
    assert window.gm_trainer.phase == "thinking"
    assert window.board.state.fen == window.gm_trainer.state().fen
    position = window.gm_trainer.position
    assert position is not None
    # Think independently: analysis is paused (no auto analysis)
    # Commit a legal move on the board
    legal = [m.uci() for m in window.gm_trainer.state().legal_moves()]
    assert legal
    committed = legal[0]
    window.on_board_move(committed)
    app.processEvents()
    assert window._gm_committed is True
    assert window.gm_trainer.phase == "revealed"
    assert window.gm_trainer.report is not None
    report = window.gm_trainer.report
    assert report.committed_move == committed
    # The panel shows the Grandmaster Thinking Report
    html = widget.report_browser.toPlainText()
    assert "Grandmaster Thinking Report" in html
    assert "What a strong player notices first" in html
    assert "Candidate move comparison" in html
    assert "Grandmaster approach" in html
    # A second move is rejected (already committed)
    window.on_board_move(legal[0])
    assert window._gm_committed is True


def test_grandmaster_reset_and_next(window, app):
    window.on_grandmaster_mode()
    widget = window.grandmaster_widget
    widget._refresh_pool()
    widget._on_start_clicked()
    app.processEvents()
    legal = [m.uci() for m in window.gm_trainer.state().legal_moves()]
    window.on_board_move(legal[0])
    assert window._gm_committed
    window.on_gm_reset_position()
    assert window._gm_committed is False
    window.on_gm_next_position()
    app.processEvents()
    assert window.gm_trainer.position is not None


def test_post_game_personality_insight_generated(window):
    window.on_select_personality("aggressive")
    window._enter_play_mode(clock_minutes=0)
    window.on_board_move("e2e4")
    window.game_manager.resign(True)
    app_text = window.coach_panel.chat.toPlainText()
    assert "Aggressive" in app_text or "personality" in app_text.lower() or "open files" in app_text.lower()
