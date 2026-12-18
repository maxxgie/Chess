"""Main application window: orchestrates play mode, replay, analysis, training."""
from __future__ import annotations

import copy
import logging
import time
from pathlib import Path

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from ..config import AppConfig, ConfigManager, EngineConfig
from ..core.board_state import GameState
from ..core.engine_service import EngineService
from ..core.openings import OpeningBook
from ..core.replay import ReplayEngine, VariationTree
from ..data.database import GameDatabase
from ..data.pgn import export_pgn, parse_pgn_text
from ..data.puzzles import PuzzleRepository
from ..data.statistics import StatisticsEngine
from ..features.ai_coach import AICoach
from ..features.game_manager import GameManager
from ..features.training import TrainingManager
from ..models import AnalysisResult, GameResult, GameReview, MoveAnalysis
from .audio import AudioManager
from .themes import CLASSIFICATION_COLORS, CLASSIFICATION_ICONS, get_board_theme
from .widgets.containers import CenterBoardPanel, CoachPanel, MoveListPanel, StatisticsPanel, TrainingPanel
from .widgets.main_window_ui import MainWindowUI
from .widgets.panels import compute_captured
from .workers import AnalysisWorker, ImportWorker, MoveReplyWorker, ReviewWorker

log = logging.getLogger(__name__)


class MainWindow(MainWindowUI, QtWidgets.QMainWindow):
    """Top-level window and controller."""

    def __init__(self, config_manager: ConfigManager | None = None,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.config_manager = config_manager or ConfigManager()
        self.config: AppConfig = self.config_manager.config

        # Core services
        self.engine = EngineService(self.config.engine)
        self.opening_book = OpeningBook()
        self.database = GameDatabase(self.config_manager.db_path())
        self.statistics = StatisticsEngine(self.database)
        self.puzzle_repo = PuzzleRepository()
        self.coach = AICoach(self.engine, self.opening_book, self.database, self.statistics)
        self.game_manager = GameManager()
        self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
        self.training = TrainingManager(self.engine, self.puzzle_repo, self.opening_book, self.database)
        self.audio = AudioManager(self.config_manager.data_dir, self.config.sound_enabled)
        self.audio.preload()
        # Chess Intelligence services
        from ..core.opening_prep import OpeningPreparation
        from ..features.personal_coach import PersonalCoach
        from ..features.advanced_training import PersonalizedDrillTrainer

        self.opening_prep = OpeningPreparation(self.opening_book, self.engine, self.database)
        self.personal_coach = PersonalCoach(self.database, self.engine, self.opening_book,
                                            player_name=self.config.player_name)
        self.drill_trainer = PersonalizedDrillTrainer(self.personal_coach)

        # Grandmaster training + personalities
        from ..core.grandmaster_mode import GrandmasterTrainer
        from ..core.personalities import UNIVERSAL, AdaptiveOpponent

        self.gm_trainer = GrandmasterTrainer(self.engine, self.opening_book, self.database)
        self.personality = UNIVERSAL
        self.personality_key = "universal"
        self.adaptive_opponent = AdaptiveOpponent(self.database, self.config.player_name)
        self._gm_active = False
        self._gm_committed = False

        # State
        self.mode = "analysis"  # "play" | "analysis" | "replay" | "training"
        self.engine_playing = False
        self.engine_side: chess.Color = chess.BLACK
        self.human_color: chess.Color = chess.WHITE
        self._analysis_worker: AnalysisWorker | None = None
        self._reply_worker: MoveReplyWorker | None = None
        self._review_worker: ReviewWorker | None = None
        self._import_worker: ImportWorker | None = None
        self._analysis_result: AnalysisResult | None = None
        self._last_review: GameReview | None = None
        self._replay_timer = QtCore.QTimer(self)
        self._replay_timer.setInterval(700)
        self._replay_timer.timeout.connect(self._on_replay_tick)
        self._clock_timer = QtCore.QTimer(self)
        self._clock_timer.setInterval(200)
        self._clock_timer.timeout.connect(self._on_clock_tick)
        self._analysis_cache: dict[str, AnalysisResult] = {}
        self._training_active = False
        self._repertoire_active = False
        self._drill_active = False
        self._training_mode = ""
        self._training_parameter = ""
        self._game_loaded = False
        self._last_game_id: int | None = None
        self._awaiting_promotion = False
        self._pending_game_record: dict | None = None

        self._setup_ui()
        self._apply_initial_settings()
        self._connect_signals()
        self._enter_analysis_mode(GameState())
        self._refresh_statistics()
        self._refresh_recent()
        self._update_engine_status()
        self._set_status("Ready. New Game to play, or paste a FEN / open a PGN to analyze.")

    # ------------------------------------------------------------------ init
    def _apply_initial_settings(self) -> None:
        theme = get_board_theme(self.config.board_theme)
        self.board.set_board_theme(theme.name)
        self.board.set_piece_theme(self.config.piece_theme)
        self.board.show_coordinates = self.config.show_coordinates
        self.board.show_legal_targets = self.config.show_legal_targets
        self.board.set_animation_duration(self.config.animation_ms)
        self.board.navigation.show_attacks = False
        self.center_panel.eval_bar.set_flipped(False)
        self._update_player_labels("Player", "Grandmaster Engine")
        self._update_clock_display()

    def _connect_signals(self) -> None:
        cp = self.center_panel
        cp.moveRequested.connect(self.on_board_move)
        cp.firstRequested.connect(self.on_first)
        cp.prevRequested.connect(self.on_step_backward)
        cp.nextRequested.connect(self.on_step_forward)
        cp.lastRequested.connect(self.on_last)
        cp.playToggled.connect(self.on_play_toggled)
        cp.speedChanged.connect(self.on_speed_changed)
        cp.flipRequested.connect(self.on_flip)
        cp.graph.seekRequested.connect(self.on_graph_seek)

        self.move_panel.plySelected.connect(self.on_move_list_clicked)
        self.move_panel.addVariationRequested.connect(self.on_add_variation)
        self.move_panel.annotateRequested.connect(self.on_annotate_move)
        self.opening_panel.openingSelected.connect(self.on_book_move_selected)
        self.review_panel.moveClicked.connect(self.on_review_move_clicked)

        self.training_panel.startRequested.connect(self.on_training_start)
        self.training_panel.hintRequested.connect(self.on_training_hint)
        self.training_panel.revealRequested.connect(self.on_training_reveal)
        self.training_panel.nextRequested.connect(self.on_next_puzzle)

        self.coach_panel.questionAsked.connect(self.on_coach_question)
        self.coach_panel.hintLevelRequested.connect(self.on_coach_hint)

        self.stats_panel.importRequested.connect(self.on_import_pgn)
        self.stats_panel.exportRequested.connect(self.on_save_pgn)
        self.stats_panel.gameSelected.connect(self.on_open_game)

        # Chess Intelligence panel wiring
        self.research_widget.gameSelected.connect(self.on_open_game)
        self.endgame_widget.set_fen_provider(lambda: self._state().fen)
        self.repertoire_widget.loadLine.connect(self.on_load_repertoire_line)
        self.repertoire_widget.startPractice.connect(self.on_start_repertoire_practice)
        self.personal_coach_widget.exerciseSelected.connect(self.on_start_personal_exercise)
        self.intel_tabs.currentChanged.connect(self._on_intel_tab_changed)

        # Grandmaster training mode + personalities
        gm_widget = getattr(self, "grandmaster_widget", None)
        if gm_widget is not None:
            gm_widget.positionRequested.connect(self._enter_gm_position)
            gm_widget.nextRequested.connect(self.on_gm_next_position)
            gm_widget.resetRequested.connect(self.on_gm_reset_position)
            gm_widget.adaptiveRequested.connect(self.on_choose_adaptive_personality)
        gm_action = getattr(self, "gm_action", None)
        if gm_action is not None:
            gm_action.triggered.connect(self.on_grandmaster_mode)
        adaptive_action = getattr(self, "adaptive_action", None)
        if adaptive_action is not None:
            adaptive_action.triggered.connect(self.on_choose_adaptive_personality)

        self.game_manager.add_listener(self._on_game_event)
        self._clock_timer.start()

    # ---------------------------------------------------- intelligence panel
    def _on_intel_tab_changed(self, index: int) -> None:
        widget = self.intel_tabs.widget(index)
        if widget is self.endgame_widget:
            self.endgame_widget.refresh()

    def on_load_repertoire_line(self, moves: list[str]) -> None:
        if not moves:
            return
        self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
        self.replay.load_moves(list(moves))
        self.replay.jump_to_end()
        self.mode = "replay"
        self.engine_playing = False
        self._stop_replay_timer()
        self.center_panel.set_playing(False)
        self._refresh_board()
        self._update_move_list()
        self._set_status("Loaded repertoire line on the board.")
        if self.config.auto_analysis:
            self.on_analyze()

    def on_start_repertoire_practice(self, repertoire) -> None:
        positions = self.opening_prep.practice_positions(repertoire)
        if not positions:
            self._set_status("This repertoire has no practice positions.")
            return
        self._rp_queue = positions
        self._rp_index = 0
        self._repertoire_active = True
        self.mode = "training"
        self._education_rep = repertoire
        self._enter_repertoire_position()

    def _enter_repertoire_position(self) -> None:
        pos = self._rp_queue[self._rp_index]
        state = GameState(fen=pos["fen"])
        self._rp_state = state
        self.center_panel.set_state(state)
        self.board.set_allowed_color(state.turn_color)
        self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)
        self._set_status(
            f"Repertoire practice ({self._rp_index + 1}/{len(self._rp_queue)}): "
            f"play your repertoire move."
        )

    def _on_repertoire_move(self, uci: str) -> None:
        pos = self._rp_queue[self._rp_index]
        if uci not in pos["expected"]:
            self._emit_sound("illegal")
            self._set_status(
                f"Not your repertoire move. Expected one of {pos['expected']}."
            )
            return
        self._emit_sound("move")
        self._rp_index += 1
        if self._rp_index >= len(self._rp_queue):
            self._repertoire_active = False
            self._set_status("Repertoire practice complete! Well done.")
            self.audio.play("end")
            self.training_panel.set_message("Repertoire practice complete!")
            self.center_panel.set_state(self._rp_state.make_move(uci))
            return
        self._enter_repertoire_position()

    def on_start_personal_exercise(self, exercise) -> None:
        self._repertoire_active = False
        self._drill_active = True
        self._drill_exercise = exercise
        session = self.drill_trainer.start(exercise)
        self.mode = "training"
        self.engine_playing = False
        self._stop_replay_timer()
        state = self.drill_trainer.current_state()
        self.center_panel.set_state(state)
        self.board.set_allowed_color(state.turn_color)
        self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)
        self._set_status(f"Personal drill: {exercise.description}")
        self.training_panel.set_message(f"Drill: {exercise.description}")

    def _on_drill_move(self, uci: str) -> None:
        result = self.drill_trainer.play(uci)
        if result.get("message"):
            self._set_status(result["message"])
            self.training_panel.set_message(result["message"], error=not result.get("ok", False))
        if result.get("ok"):
            self._emit_sound("move")
        state = self.drill_trainer.current_state()
        self.center_panel.set_state(state)
        self.board.set_allowed_color(state.turn_color)
        if result.get("completed"):
            self._drill_active = False
            if result.get("correct"):
                self.audio.play("end")

    def _update_player_labels(self, white: str, black: str) -> None:
        self.center_panel.board.orientation  # keep orientation
        self.center_panel.update_orientation_widgets(white, black)

    # ------------------------------------------------------------------ helpers
    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _update_engine_status(self) -> None:
        name = self.engine.active_engine_name() if self.config.engine.use_stockfish else self.engine.internal.name
        suffix = " (UCI)" if name == "Stockfish" else " (built-in)"
        self.engine_status_label.setText(f"Engine: {name}{suffix}")

    def _state(self) -> GameState:
        """Current position the board/UI should show.

        In play mode the authoritative state is the GameManager session; the
        replay engine is only a viewing timeline and is synced from the session
        on every move. In analysis/replay/training modes the replay engine (or
        the training board) is authoritative.
        """
        if self.mode == "play":
            return self.game_manager.session.state
        if self.mode == "training":
            if getattr(self, "_gm_active", False):
                return self.gm_trainer.state()
            if getattr(self, "_repertoire_active", False):
                return getattr(self, "_rp_state", self.replay.current_state)
            if getattr(self, "_drill_active", False):
                return self.drill_trainer.current_state()
            return self.replay.current_state
        return self.replay.current_state

    def _sync_play_replay(self) -> None:
        """Mirror the play-mode game into the replay engine (timeline view)."""
        session = self.game_manager.session
        self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
        if session.pgn_moves:
            self.replay.load_moves(list(session.pgn_moves))
            self.replay.jump_to_end()

    def _emit_sound(self, event: str) -> None:
        self.audio.play(event)

    def _current_white_black_names(self) -> tuple[str, str]:
        if self.mode == "play":
            return self.game_manager.session.white, self.game_manager.session.black
        return "Player", "Grandmaster Engine"

    def _update_clock_display(self) -> None:
        session = self.game_manager.session
        cp = self.center_panel
        if self.mode == "play" and session.clock is not None:
            cp.set_clock(chess.WHITE, session.clock.white_ms)
            cp.set_clock(chess.BLACK, session.clock.black_ms)
            if session.clock.running:
                cp.set_active_clock(session.clock.active_color)
            else:
                cp.set_active_clock(None)
        else:
            cp.set_clock(chess.WHITE, None)
            cp.set_clock(chess.BLACK, None)
            cp.set_active_clock(None)

    def _refresh_board(self, last_move_uci: str | None = None) -> None:
        state = self._state()
        cp = self.center_panel
        cp.set_state(state)
        cp.set_last_move(last_move_uci)
        self.board.set_allowed_color(self._allowed_color())
        self.move_panel.select_ply(self.replay.ply)
        opening = self.opening_book.info_for_state(state)
        self.opening_panel.set_opening(opening.to_dict() if opening else None,
                                       self.opening_book.suggest_board(state.board))
        # Threats overlay
        if self.config.show_threats and self.board.navigation is not None:
            from ..core.tactics import detect_threats

            report = detect_threats(state)
            squares = [sq for sq in report.weak_squares[:4]]
            # Also highlight hanging pieces' squares by parsing "on e5" from text
            for text in report.hanging_pieces[:3]:
                if " on " in text:
                    sq = text.split(" on ")[-1].split(" ")[0].strip(".")
                    if sq:
                        squares.append(sq)
            self.board.navigation.set_threats(squares)
        if self.board.navigation.show_attacks:
            self.board.navigation.set_attack_overlay(state.board)
        self.board.update()

    def _allowed_color(self) -> chess.Color | None:
        if self.mode == "training":
            if self.training.session is not None and self.training.session.mode == "endgame":
                return self._state().turn_color
            return self._state().turn_color
        if self.mode != "play":
            return None
        if self.engine_playing:
            return self.human_color if self._state().turn_color == self.human_color else None
        return None

    # ------------------------------------------------------------ mode switching
    def _enter_analysis_mode(self, state: GameState | None = None) -> None:
        self.mode = "analysis"
        self.engine_playing = False
        self._stop_replay_timer()
        self._training_active = False
        if state is not None:
            self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)
        else:
            # Convert current state into a fresh analysis tree preserving moves
            tree = VariationTree(chess.STARTING_FEN)
            moves = self._state().uci_stack()
            tree.add_line(moves, is_main=True)
            self.replay = ReplayEngine(tree, self.engine, self.opening_book)
            self.replay.jump_to_end()
        self.center_panel.set_playing(False)
        self._update_player_labels("Player", "Grandmaster Engine")
        self._update_clock_display()
        self._refresh_board()
        self._clear_analysis_panel()
        self.move_panel.header.setText("Analysis board — branch freely; click moves to navigate.")
        self._set_status("Analysis board. Make moves, annotate, branch variations, or run analysis (Ctrl+A).")
        if self.config.auto_analysis:
            self.on_analyze()

    def _enter_play_mode(self, clock_minutes: int | None = None,
                         increment_seconds: int | None = None) -> None:
        self.mode = "play"
        self._stop_replay_timer()
        self._training_active = False
        minutes = self.config.clock_minutes if clock_minutes is None else clock_minutes
        increment = self.config.clock_increment if increment_seconds is None else increment_seconds
        session = self.game_manager.new_game(
            white=self.config.player_name, black=self.personality.name,
            clock_minutes=minutes, increment_seconds=increment, enable_clock=minutes > 0,
        )
        session.tags = {"OpponentPersonality": self.personality.key}
        session.tags["TimePerMoveMs"] = str(self.config.engine.time_ms)
        self.engine_playing = True
        self.engine_side = chess.BLACK
        self.human_color = chess.WHITE
        self._gm_active = False
        self._gm_committed = False
        self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
        self._last_review = None
        self._last_game_id = None
        self.center_panel.set_playing(False)
        self._update_player_labels(session.white, session.black)
        self._update_clock_display()
        self._refresh_board()
        self._clear_analysis_panel()
        self.move_panel.header.setText(
            f"Play mode — you are White vs the {self.personality.name}."
        )
        self.audio.play("start")
        self._set_status(
            f"New game vs {self.personality.name} ({self.personality.style_tag} style). "
            "You are White. Make a move to begin."
        )
        self.review_panel.set_review(None)
        self.coach_panel.clear()
        self.coach_panel.add_message(
            "coach",
            f"New game vs the {self.personality.name}. Style: {self.personality.description} "
            "Play your moves and I'll review them when you're ready. Press H for a hint.",
        )
        self._clock_timer.start()
        if self.config.auto_analysis:
            self.on_analyze()

    def _enter_replay_mode(self) -> None:
        self.mode = "replay"
        self.engine_playing = False
        self._training_active = False
        self._update_player_labels(*self._current_white_black_names())
        self._update_clock_display()
        self.center_panel.set_playing(False)
        self._refresh_board()
        self.move_panel.header.setText("Replay mode — use arrow keys, Home/End, Space to autoplay.")

    # ------------------------------------------------------------------ actions
    def on_new_game(self) -> None:
        self._enter_play_mode()

    def on_new_analysis(self) -> None:
        self._enter_analysis_mode(GameState())

    def on_load_opening(self, info) -> None:
        state = GameState()
        for san in info.plans[:0]:
            pass
        # Load the opening's move sequence from the book dataset
        from ..core.openings_data import BUILTIN_OPENINGS

        moves: list[str] = []
        for raw in BUILTIN_OPENINGS:
            if raw["eco"] == info.eco and raw["name"] == info.name:
                moves = list(raw["moves"])
                break
        self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
        self.replay.load_moves(moves)
        self.replay.jump_to_end()
        self.mode = "replay"
        self.engine_playing = False
        self._stop_replay_timer()
        self.center_panel.set_playing(False)
        self._refresh_board()
        self.move_panel.set_moves(self.replay.main_line_san())
        self._set_status(f"Loaded opening: {info.name} ({info.eco}).")
        if self.config.auto_analysis:
            self.on_analyze()

    def on_board_move(self, uci: str) -> None:
        if self.mode == "training" or self._training_active:
            if getattr(self, "_gm_active", False):
                self._on_gm_board_move(uci)
                return
            if getattr(self, "_repertoire_active", False):
                self._on_repertoire_move(uci)
                return
            if getattr(self, "_drill_active", False):
                self._on_drill_move(uci)
                return
            self._on_training_board_move(uci)
            return
        if self.mode == "play":
            self._on_play_move(uci)
            return
        # Analysis or replay: create a variation from current node and advance
        self._on_analysis_move(uci)

    def _on_analysis_move(self, uci: str) -> None:
        state = self._state()
        try:
            parsed = state.parse_move(uci)
        except ValueError:
            self._emit_sound("illegal")
            self._set_status(f"Illegal move: {uci}")
            return
        san = state.board.san(parsed)
        node = self.replay.current_node
        is_main = not node.children
        child = node.add_child(parsed.uci(), san, is_main=is_main)
        self.replay.set_current_node(child)
        self.audio.play("move")
        self._refresh_board(last_move_uci=parsed.uci())
        self._update_move_list()
        if self.config.auto_analysis:
            self.on_analyze()
        else:
            self._set_status(f"Played {san}.")

    def _on_play_move(self, uci: str) -> None:
        if self.game_manager.is_over():
            self._set_status("Game is over — start a new game.")
            return
        if self._state().turn_color != self.human_color:
            return
        try:
            state_before = self.game_manager.session.state
            analysis_before = self._analysis_result
            new_state = self.game_manager.make_move(uci, source="human")
        except ValueError as exc:
            self.audio.play("illegal")
            self._set_status(str(exc))
            return
        except RuntimeError as exc:
            self._set_status(str(exc))
            return
        san = self.game_manager.session.san_moves[-1]
        self._last_move_uci = uci
        self._emit_move_sound(state_before, uci, new_state)
        self._sync_play_replay()
        self._refresh_board(last_move_uci=uci)
        self._update_move_list()
        self._update_clock_display()
        self._classify_last_move(state_before, uci, san, analysis_before)
        if self.game_manager.is_over():
            self._handle_game_over()
            return
        # Engine reply
        if self.engine_playing and new_state.turn_color == self.engine_side:
            self._request_engine_reply(new_state)
        elif self.config.auto_analysis:
            self.on_analyze()

    def _emit_move_sound(self, before: GameState, uci: str, after: GameState) -> None:
        try:
            move = before.board.parse_uci(uci)
        except ValueError:
            return
        if after.is_checkmate:
            self.audio.play("checkmate")
        elif after.is_check:
            self.audio.play("check")
        elif move.promotion is not None:
            self.audio.play("promotion")
        elif before.board.is_capture(move):
            self.audio.play("capture")
        else:
            self.audio.play("move")

    def _classify_last_move(self, state_before: GameState, uci: str, san: str,
                            analysis_before: AnalysisResult | None) -> None:
        if analysis_before is None:
            return
        state_after = state_before.make_move(uci)
        analysis_after = self._analysis_cache.get(state_after.fen)
        if analysis_after is None:
            analysis_after = self.engine.quick_score(state_after, depth=7, time_ms=180)
            self._analysis_cache[state_after.fen] = analysis_after
        is_book = self.opening_book.is_book_move(state_before.board, uci)
        ma = self._classify_with(state_before, state_after, uci, san, analysis_before,
                                 analysis_after, is_book)
        self._annotate_move_cache(ma)
        if self.config.coach_enabled:
            text = self.coach.explain_move(state_before, san, analysis_before, analysis_after,
                                           ma.classification)
            self.coach_panel.add_message("coach", text)
            self.move_panel.set_note(f"{san}: {ma.classification.value} — {ma.comment}")
        self._set_status(f"{san} — {ma.classification.value} ({ma.comment})")

    def _classify_with(self, before, after, uci, san, analysis_before, analysis_after, is_book):
        from ..core.move_classifier import classify_move

        return classify_move(before, after, uci, san, analysis_before, analysis_after, is_book=is_book)

    def _annotate_move_cache(self, ma: MoveAnalysis) -> None:
        if not hasattr(self, "_move_analyses"):
            self._move_analyses: dict[int, MoveAnalysis] = {}
        self._move_analyses[ma.ply] = ma
        self._update_move_list()

    def _request_engine_reply(self, state: GameState) -> None:
        if self._reply_worker is not None and self._reply_worker.isRunning():
            return
        profile_depth = self.config.engine.depth
        profile_time = self.config.engine.time_ms
        # Strength-limited play
        elo = self.config.engine.elo_limit
        depth = min(profile_depth, 8) if elo and elo <= 1600 else profile_depth
        time_ms = min(profile_time, 500) if elo and elo <= 1600 else profile_time
        self._set_status(f"{self.personality.name} is thinking…")
        self._reply_worker = MoveReplyWorker(
            self.engine, state, depth=depth, time_ms=time_ms, parent=self,
            personality=self.personality,
        )
        self._reply_worker.moveReady.connect(self._on_engine_reply)
        self._reply_worker.failed.connect(lambda msg: self._set_status(f"Engine error: {msg}"))
        self._reply_worker.start()

    def _on_engine_reply(self, uci: str) -> None:
        if self.mode != "play" or self.game_manager.is_over():
            return
        if self.game_manager.session.state.turn_color != self.engine_side:
            return
        state_before = self.game_manager.session.state
        try:
            new_state = self.game_manager.make_move(uci, source="engine")
        except (ValueError, RuntimeError):
            return
        san = self.game_manager.session.san_moves[-1]
        self._emit_move_sound(state_before, uci, new_state)
        self._sync_play_replay()
        self._refresh_board(last_move_uci=uci)
        self._update_move_list()
        self._update_clock_display()
        if self.game_manager.is_over():
            self._handle_game_over()
            return
        self._set_status(f"{self.personality.name} played {san}. Your move.")
        if self.config.auto_analysis:
            self.on_analyze()

    def _handle_game_over(self) -> None:
        session = self.game_manager.session
        self._clock_timer.stop()
        self.center_panel.set_active_clock(None)
        self._stop_replay_timer()
        self.audio.play("end")
        result = session.result.value
        reason = session.stopped_reason or "Game over"
        self._set_status(f"Game over — {result} ({reason})")
        self.coach_panel.add_message(
            "coach",
            f"Game over: {session.white} vs {session.black}, result {result} ({reason}). "
            "Press Review Game to see accuracy and key moments.",
        )
        self._save_current_game(result=result)
        self._personality_postgame(result)
        self._refresh_statistics()

    def _personality_postgame(self, result: str) -> None:
        """Explain the game result in terms of the opponent's personality."""
        from ..core.personalities import analyse_game_vs_personality

        color = "white" if self.human_color == chess.WHITE else "black"
        insight = analyse_game_vs_personality(
            self.personality, color, result, self._last_review
        )
        self.coach_panel.add_message("coach", insight.to_text())
        self._last_personality_insight = insight

    def on_select_personality(self, key: str) -> None:
        """Choose the opponent personality (affects style, not just strength)."""
        from ..core.personalities import get_personality

        self.personality = get_personality(key)
        self.personality_key = self.personality.key
        self.config.player_name = self.config.player_name  # keep
        self._set_status(
            f"Opponent personality: {self.personality.name} — {self.personality.description}"
        )
        # Update the play-mode player label when a game is active
        if self.mode == "play" and self.game_manager.session.black == "Grandmaster Engine":
            self.game_manager.session.black = self.personality.name
            self._update_player_labels(self.game_manager.session.white,
                                       self.game_manager.session.black)
        if hasattr(self, "personality_combo"):
            idx = self.personality_combo.findData(key)
            if idx >= 0 and self.personality_combo.currentIndex() != idx:
                self.personality_combo.blockSignals(True)
                self.personality_combo.setCurrentIndex(idx)
                self.personality_combo.blockSignals(False)

    def on_choose_adaptive_personality(self) -> None:
        self.adaptive_opponent.learn()
        profile = self.adaptive_opponent.recommend_personality()
        self.on_select_personality(profile.key)
        self.coach_panel.add_message("coach", self.adaptive_opponent.explain())

    # ------------------------------------------------ Grandmaster training mode
    def on_grandmaster_mode(self) -> None:
        """Enter the 'Think Like a Grandmaster' training mode."""
        self._gm_active = True
        self._gm_committed = False
        self.mode = "training"
        self.engine_playing = False
        self._repertoire_active = False
        self._drill_active = False
        self._training_active = False
        self._stop_replay_timer()
        training_widget = getattr(self, "grandmaster_widget", None)
        if training_widget is not None:
            training_widget.start_session()
        self.bottom_dock.show()
        if training_widget is not None:
            self.bottom_tabs.setCurrentWidget(training_widget)
        self._set_status(
            "Think Like a Grandmaster: study the position, then commit to your move."
        )

    def _on_gm_board_move(self, uci: str) -> None:
        """Called when the player commits a move in Grandmaster mode."""
        if self._gm_committed:
            self._set_status("You already committed — press Next Position for another challenge.")
            return
        if not self.gm_trainer.state().is_legal(uci):
            self._emit_sound("illegal")
            return
        try:
            report = self.gm_trainer.commit_move(uci)
        except ValueError as exc:
            self._set_status(str(exc))
            return
        self._gm_committed = True
        self._emit_sound("move")
        if report is None:
            self._set_status("Could not analyse the position — try again after analysis.")
            return
        state = self.gm_trainer.state().make_move(uci)
        self.center_panel.set_state(state)
        widget = getattr(self, "grandmaster_widget", None)
        if widget is not None:
            widget.show_report(report)
        self.coach_panel.add_message("coach", report.assessment.summary)
        self.coach_panel.add_message("coach", "Your idea: " + report.your_idea)
        if report.stronger_idea:
            self.coach_panel.add_message("coach", "Stronger idea: " + report.stronger_idea)
        self.coach_panel.add_message("coach", "Grandmaster approach: " + report.gm_approach)
        self._set_status(
            f"{report.committed_san} — {report.classification.value} "
            f"(loss {report.cp_loss} cp). See the Grandmaster Thinking Report."
        )

    def on_gm_next_position(self) -> None:
        self._gm_committed = False
        widget = getattr(self, "grandmaster_widget", None)
        if widget is not None:
            widget.next_position()

    def on_gm_reset_position(self) -> None:
        self._gm_committed = False
        widget = getattr(self, "grandmaster_widget", None)
        if widget is not None:
            widget.reset_position()

    def _enter_gm_position(self, position) -> None:
        """Load a GM training position onto the board (thinking phase)."""
        self.gm_trainer.start_position(position)
        state = self.gm_trainer.state()
        self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)
        self.center_panel.set_state(state)
        self.center_panel.set_last_move(None)
        self.board.set_allowed_color(state.turn_color)
        self._clear_analysis_panel()
        piece_edge = "White" if state.turn_color == chess.WHITE else "Black"
        self._set_status(
            f"{position.theme} — {piece_edge} to move. Think independently, then play your move."
        )
        # Pre-compute the reference analysis in the background so the player can
        # think without interruption (does not change the board).
        if self.engine is not None:
            try:
                if self.engine.has_stockfish():
                    ref_depth = min(self.config.engine.depth, 12)
                    ref_time = min(self.config.engine.time_ms, 1500)
                else:
                    # The built-in Python search is much slower: keep the waiting
                    # time short so entering a GM position stays responsive.
                    ref_depth = min(self.config.engine.depth, 4)
                    ref_time = min(self.config.engine.time_ms, 250)
                self.gm_trainer.prepare_analysis(depth=ref_depth, time_ms=ref_time, multipv=4)
            except Exception:
                pass

    def _save_current_game(self, result: str | None = None) -> int | None:
        session = self.game_manager.session
        if not session.pgn_moves:
            return None
        if result is None:
            result = session.result.value
        opening = self.opening_book.info_for_state(session.state)
        headers = {
            "Event": "Grandmaster Chess Studio",
            "Site": "Local",
            "Date": time.strftime("%Y.%m.%d"),
            "Round": "-",
            "White": session.white,
            "Black": session.black,
            "Result": result,
        }
        if opening:
            headers["ECO"] = opening.eco
            headers["Opening"] = opening.name
        from ..data.pgn import build_pgn_from_moves

        pgn = build_pgn_from_moves(session.san_moves, headers)
        tags = {
            "TimePerMoveMs": str(int(sum(session.move_times_ms) / max(1, len(session.move_times_ms)))),
            "OpponentPersonality": self.personality.key,
        }
        game_id = self.database.save_game(
            pgn=pgn, white=session.white, black=session.black, result=result,
            date=headers["Date"], event=headers["Event"], site=headers["Site"], round_="-",
            eco=headers.get("ECO", ""), opening=headers.get("Opening", ""),
            moves=" ".join(session.pgn_moves), source="user", tags=tags,
        )
        self._last_game_id = game_id
        self._refresh_games_panel()
        return game_id

    # ------------------------------------------------------------ replay control
    def _stop_replay_timer(self) -> None:
        self._replay_timer.stop()
        self.center_panel.set_playing(False)

    def on_first(self) -> None:
        if self.mode == "play":
            return
        self._stop_replay_timer()
        self.replay.jump_to_start()
        self._refresh_board()
        self.move_panel.select_ply(0)
        self._set_status("At start position.")

    def on_last(self) -> None:
        if self.mode == "play":
            return
        self._stop_replay_timer()
        self.replay.jump_to_end()
        self._refresh_board()
        self.move_panel.select_ply(self.replay.ply)
        self._set_status("At final position.")

    def on_step_forward(self) -> None:
        if self.mode == "play":
            return
        if self.replay.step_forward():
            self._refresh_board(last_move_uci=self.replay.current_node.move_uci)
            self.move_panel.select_ply(self.replay.ply)
            if self.config.auto_analysis:
                self.on_analyze()
        else:
            self._stop_replay_timer()
            self._set_status("End of line reached.")

    def on_step_backward(self) -> None:
        if self.mode == "play":
            return
        if self.replay.step_backward():
            self._refresh_board(last_move_uci=self.replay.current_node.move_uci)
            self.move_panel.select_ply(self.replay.ply)
            if self.config.auto_analysis:
                self.on_analyze()
        else:
            self._set_status("Start of line reached.")

    def on_toggle_play(self) -> None:
        """Keyboard shortcut handler: toggle autoplay."""
        if self.mode == "play":
            return
        if self._replay_timer.isActive():
            self.on_play_toggled(False)
        else:
            self.on_play_toggled(True)

    def on_play_toggled(self, playing: bool) -> None:
        if self.mode == "play":
            self.center_panel.set_playing(False)
            return
        if playing:
            if self.replay.ply >= self.replay.total_plies:
                self.replay.jump_to_start()
                self._refresh_board()
            self._replay_timer.start()
            self.center_panel.set_playing(True)
            self._set_status("Replay playing…")
        else:
            self._stop_replay_timer()

    def _on_replay_tick(self) -> None:
        if self.mode == "play":
            self._stop_replay_timer()
            return
        if self.replay.step_forward():
            self._refresh_board(last_move_uci=self.replay.current_node.move_uci)
            self.move_panel.select_ply(self.replay.ply)
            if self.config.auto_analysis:
                self.on_analyze()
        else:
            self._stop_replay_timer()
            self._set_status("Replay finished.")

    def on_speed_changed(self, ms: int) -> None:
        self._replay_timer.setInterval(ms)

    def on_flip(self) -> None:
        self.board.flip()
        self.center_panel.update_orientation_widgets(*self._current_white_black_names())
        self.center_panel.eval_bar.set_flipped(self.board.orientation == chess.BLACK)
        self.center_panel.set_state(self._state())
        self._update_clock_display()

    def on_move_list_clicked(self, ply: int) -> None:
        if self.mode == "play":
            return
        if ply <= 0:
            self.replay.jump_to_start()
        else:
            self.replay.jump_to(ply)
        self._stop_replay_timer()
        self._refresh_board(last_move_uci=self.replay.current_node.move_uci)
        self.move_panel.select_ply(self.replay.ply)
        if self.config.auto_analysis:
            self.on_analyze()

    def on_graph_seek(self, ply: int) -> None:
        if self.mode == "play":
            return
        self.replay.jump_to(max(0, ply))
        self._refresh_board()
        self.move_panel.select_ply(self.replay.ply)
        self.center_panel.graph.set_current_ply(self.replay.ply)

    def on_review_move_clicked(self, ply: int) -> None:
        self.on_move_list_clicked(ply)

    def on_book_move_selected(self, uci: str) -> None:
        if self.mode == "training":
            return
        state = self._state()
        if state.is_legal(uci):
            self.on_board_move(uci)

    def on_add_variation(self) -> None:
        if self.mode == "play":
            self._set_status("Variations are available in analysis and replay modes.")
            return
        text, ok = QtWidgets.QInputDialog.getText(
            self, "New Variation", "Enter moves (SAN or UCI, space separated) from the current position:"
        )
        if not ok or not text.strip():
            return
        moves = text.replace(",", " ").split()
        node = self.replay.add_variation(moves)
        if node.ply > 0:
            self.replay.set_current_node(node)
            self._refresh_board(last_move_uci=node.move_uci)
            self._update_move_list()
            self._set_status(f"Added variation: {' '.join(node.san_line())}")
            if self.config.auto_analysis:
                self.on_analyze()

    def on_annotate_move(self) -> None:
        state = self._state()
        if self.replay.ply == 0:
            self._set_status("Play a move first to annotate it.")
            return
        existing = self.replay.current_node.comment
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, "Annotate Move", f"Comment for {self.replay.current_node.move_san}:", existing
        )
        if ok:
            self.replay.current_node.comment = text.strip()
            self._set_status("Annotation saved to the variation tree.")
            if self._last_game_id is not None:
                self.database.save_annotation(self._last_game_id, self.replay.ply, text.strip())

    def _update_move_list(self) -> None:
        moves_san = self.replay.main_line_san()
        analyses = list(getattr(self, "_move_analyses", {}).values())
        start_state = GameState(fen=self.replay.tree.start_fen)
        self.move_panel.set_moves(moves_san, analyses, start_state.fullmove_number,
                                  start_state.turn_color == chess.WHITE)
        self.move_panel.select_ply(self.replay.ply)

    # ------------------------------------------------------------------ analysis
    def _clear_analysis_panel(self) -> None:
        self._analysis_result = None
        self.engine_panel.set_result(None)
        self.center_panel.eval_bar.set_analysis(None)
        self.board.navigation.set_analysis(None)
        self.board.update()

    def on_analyze(self) -> None:
        state = self._state()
        cached = self._analysis_cache.get(state.fen)
        if cached is not None and cached.depth >= 10:
            self._apply_analysis(cached)
            return
        if self._analysis_worker is not None and self._analysis_worker.isRunning():
            self._analysis_worker.engine.cancel()
            self._analysis_worker.quit()
            self._analysis_worker.wait(300)
        depth = self.config.engine.depth
        time_ms = self.config.engine.time_ms
        multipv = self.config.engine.multipv
        if self.mode == "play":
            depth = min(depth, 10)
            time_ms = min(time_ms, 700)
            multipv = min(multipv, 3)
        worker = AnalysisWorker(self.engine, state, depth=depth, time_ms=time_ms,
                                multipv=multipv, opening_book=self.opening_book, parent=self)
        worker.progress.connect(self._on_analysis_progress)
        worker.finishedResult.connect(self._on_analysis_finished)
        worker.failed.connect(lambda msg: self._set_status(f"Analysis failed: {msg}"))
        self._analysis_worker = worker
        worker.start()
        self._set_status("Analyzing…")

    def _on_analysis_progress(self, partial: AnalysisResult) -> None:
        # Avoid UI flicker: only update if deeper than what we have.
        if self._analysis_result is not None and partial.depth < self._analysis_result.depth:
            return
        self._apply_analysis(partial, store=False)

    def _on_analysis_finished(self, result: AnalysisResult) -> None:
        self._analysis_cache[result.fen] = result
        self._apply_analysis(result)
        self._set_status(
            f"Analysis complete: {result.source.title()} depth {result.depth}, "
            f"{result.nodes:,} nodes, {result.elapsed_ms} ms."
        )

    def _apply_analysis(self, result: AnalysisResult, store: bool = True) -> None:
        if store:
            self._analysis_result = result
        self.engine_panel.set_result(result)
        self.center_panel.eval_bar.set_analysis(result)
        self.board.navigation.set_analysis(result)
        if self.mode != "training":
            opening = result.opening or (
                self.opening_book.info_for_state(self._state()).to_dict()
                if self.opening_book.info_for_state(self._state()) else None
            )
            self.opening_panel.set_opening(opening, self.opening_book.suggest_board(self._state().board))
        self.board.update()

    # ------------------------------------------------------------------ hints
    def on_hint(self) -> None:
        self._show_progressive_hint(1)

    def on_hint_move(self) -> None:
        self._show_progressive_hint(4)

    def _show_progressive_hint(self, level: int) -> None:
        result = self._analysis_result
        if result is None or not result.lines:
            self._set_status("Run analysis first so I can generate a hint.")
            return
        text = self.coach.coach.hints(self._state(), result.best_line, level=level)
        self.coach_panel.add_message("coach", f"Hint (level {level}/5): {text}")
        self._set_status(f"Hint: {text}")
        if level >= 3 and result.best_line and result.best_line.best_move:
            bm = result.best_line.best_move
            self.board.navigation.add_user_arrow(bm[:2], bm[2:4], color="#f2b134")
            self.board.update()

    def on_coach_hint(self, level: int) -> None:
        self._show_progressive_hint(level)

    def on_coach_focus(self) -> None:
        self.bottom_dock.show()
        self.bottom_tabs.setCurrentWidget(self.coach_panel)
        self.coach_panel.input.setFocus()

    def on_training_focus(self) -> None:
        self.bottom_dock.show()
        self.bottom_tabs.setCurrentWidget(self.training_panel)

    def on_coach_question(self, question: str) -> None:
        self.coach_panel.add_message("user", question)
        state = self._state()
        msg = self.coach.ask(question, state=state, analysis=self._analysis_result,
                             review=self._last_review)
        self.coach_panel.add_message("coach", msg.text)

    # ------------------------------------------------------------------ review
    def on_review_game(self) -> None:
        moves = self.replay.main_line_uci()
        if not moves:
            self._set_status("No moves to review.")
            return
        if self._review_worker is not None and self._review_worker.isRunning():
            self._set_status("A review is already running…")
            return
        self.bottom_dock.show()
        self.bottom_tabs.setCurrentWidget(self.review_panel)
        start_fen = self.replay.tree.start_fen
        if self.engine.has_stockfish():
            depth = min(self.config.engine.depth, 8)
            per_move = 180
        else:
            # The built-in Python search is much slower per node: keep the
            # review responsive by capping depth and time per move.
            depth = min(self.config.engine.depth, 4)
            per_move = 150
        worker = ReviewWorker(self.engine, start_fen, moves, self.opening_book,
                              depth=depth, per_move_time_ms=per_move, parent=self)
        worker.progress.connect(self._on_review_progress)
        worker.finishedReview.connect(self._on_review_finished)
        worker.failed.connect(lambda msg: self._set_status(f"Review failed: {msg}"))
        self._review_worker = worker
        worker.start()
        self._set_status("Reviewing game…")

    def _on_review_progress(self, done: int, total: int) -> None:
        self._set_status(f"Reviewing game: {done}/{total} positions…")

    def _on_review_finished(self, review: GameReview) -> None:
        self._last_review = review
        self._move_analyses = {m.ply: m for m in review.moves}
        self.review_panel.set_review(review)
        self._update_move_list()
        self.center_panel.graph.set_values(review.eval_graph, self.replay.ply)
        self._set_status(
            f"Review complete — White {review.accuracy_white:.1f}%, Black {review.accuracy_black:.1f}%."
        )
        if self._last_game_id is not None:
            self.database.update_game_accuracy(self._last_game_id, review.accuracy_white,
                                               review.accuracy_black)
        self._refresh_statistics()

    # ------------------------------------------------------------------ training
    def on_training_start(self, mode: str, parameter: str) -> None:
        self._training_active = True
        self.mode = "training"
        self.engine_playing = False
        self._stop_replay_timer()
        self._training_mode = mode
        self._training_parameter = parameter
        if mode in ("puzzle", "tactic", "time"):
            puzzle = self.puzzle_repo.get(parameter) if parameter else None
            if puzzle is None:
                puzzle = self.puzzle_repo.all()[0]
            if mode == "tactic":
                self.training.start_tactic_challenge(puzzle)
            elif mode == "time":
                self.training.start_time_challenge(puzzle)
            else:
                self.training.start_puzzle(puzzle)
        elif mode == "opening":
            self.training.start_opening_trainer(parameter or "Italian Game")
        elif mode == "endgame":
            fen = parameter or "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
            self.training.start_endgame_trainer(fen, solution=[], theme="Endgame")
        elif mode == "guess":
            fen = parameter or chess.STARTING_FEN
            self.training.start_guess_best_move(fen)
        self._sync_training_board()
        self.training_panel.set_session(self.training.session)
        self.bottom_dock.show()
        self.bottom_tabs.setCurrentWidget(self.training_panel)
        self._set_status(f"Training started: {mode}. Solve the position on the board.")
        self._enter_training_ui()

    def _enter_training_ui(self) -> None:
        state = self.training.current_state()
        self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)
        self.replay.set_current_node(self.replay.tree.root)
        self.center_panel.set_state(state)
        self.center_panel.set_last_move(None)
        self.move_panel.header.setText("Training — play the solution on the board.")
        self.move_panel.set_moves([])
        self._clear_analysis_panel()
        self.board.set_allowed_color(state.turn_color)
        self._update_player_labels("You", "Training Partner")

    def _sync_training_board(self) -> None:
        state = self.training.current_state()
        self.center_panel.set_state(state)
        self.board.set_allowed_color(state.turn_color)
        self.replay = ReplayEngine(VariationTree(state.fen), self.engine, self.opening_book)

    def _on_training_board_move(self, uci: str) -> None:
        if self.training.session is None:
            return
        session = self.training.session
        if session.mode == "endgame":
            # Endgame trainer: any legal player move accepted; engine replies.
            try:
                self.training.player_move(uci)
            except Exception:
                pass
            self._sync_training_board()
            self.training_panel.set_session(session)
            if session.completed:
                self._set_status(session.message)
                return
            # Engine response
            state = self.training.current_state()
            if self.engine is not None:
                self._set_status("Thinking of a reply…")
                self._reply_worker = MoveReplyWorker(self.engine, state, depth=6, time_ms=400, parent=self)
                self._reply_worker.moveReady.connect(self._on_training_engine_reply)
                self._reply_worker.start()
            return
        before = self.training.current_state()
        session = self.training.player_move(uci)
        after = self.training.current_state()
        if session.mistakes and session.message.startswith("Not the best"):
            self.audio.play("illegal")
        elif after.ply > before.ply:
            self.audio.play("move")
        self._sync_training_board()
        self.training_panel.set_session(session)
        self._set_status(session.message)
        if session.completed:
            self.audio.play("end")
            if session.correct:
                self.coach_panel.add_message("coach", f"Great job on {session.data.get('theme', 'this puzzle')}! Keep the streak going.")
            self._refresh_statistics()

    def _on_training_engine_reply(self, uci: str) -> None:
        if self.mode != "training" or self.training.session is None:
            return
        state = self.training.current_state()
        if state.is_legal(uci):
            self.training._board.push(state.board.parse_uci(uci))
            self._sync_training_board()
            self.training_panel.set_session(self.training.session)
            self.audio.play("move")
            self._set_status("Your move.")

    def on_training_hint(self) -> None:
        text = self.training.hint()
        self.training_panel.set_message(text)
        self._set_status(text)

    def on_training_reveal(self) -> None:
        solution = self.training.reveal_solution()
        self.training_panel.set_message(f"Solution: {solution}")
        self._set_status(f"Solution: {solution}")

    def on_next_puzzle(self) -> None:
        if self.training.session is not None:
            current = self.training.session.puzzle_id
            puzzles = self.puzzle_repo.all()
            ids = [p.id for p in puzzles]
            idx = ids.index(current) + 1 if current in ids else 0
            next_puzzle = puzzles[idx % len(puzzles)]
            self.training.start_puzzle(next_puzzle, mode=self.training.session.mode)
            self._enter_training_ui()
            self.training_panel.set_session(self.training.session)
            self._set_status(f"Puzzle {next_puzzle.id}: {next_puzzle.description}")
        else:
            self.on_training_start("puzzle", self.puzzle_repo.all()[0].id)

    def on_puzzle_restart(self) -> None:
        if self.training.session is None:
            return
        if self.training.session.mode == "opening":
            self.on_training_start("opening", self.training._opening_target or self._training_parameter)
        else:
            self.on_training_start(self._training_mode, self._training_parameter)

    # ------------------------------------------------------------------ file I/O
    def on_open_pgn(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Open PGN", str(self.config_manager.pgn_dir()), "PGN files (*.pgn);;All files (*)"
        )
        if not path:
            return
        games = parse_pgn_text(open(path, "r", encoding="utf-8", errors="replace").read(), max_games=1)
        if not games:
            self._set_status("No games found in that PGN file.")
            return
        self._load_pgn_game(games[0], source="file")
        self._set_status(f"Loaded PGN: {games[0].headers.get('White', '?')} vs {games[0].headers.get('Black', '?')}")

    def _load_pgn_game(self, game, source: str = "db") -> None:
        self.mode = "replay"
        self.engine_playing = False
        self._training_active = False
        self._stop_replay_timer()
        self.replay = ReplayEngine(VariationTree(game.start_fen), self.engine, self.opening_book)
        self.replay.load_moves(game.moves_uci, game.start_fen)
        self.replay.jump_to_start()
        self._move_analyses = {}
        self._last_review = None
        self._analysis_cache.clear()
        self.review_panel.set_review(None)
        self.center_panel.graph.set_values([])
        self._update_player_labels(game.headers.get("White", "White"), game.headers.get("Black", "Black"))
        self._update_clock_display()
        self.center_panel.set_playing(False)
        self._refresh_board()
        self.move_panel.header.setText(
            f"{game.headers.get('White', '?')} vs {game.headers.get('Black', '?')} — "
            f"{game.headers.get('Event', '')} {game.headers.get('Date', '')}"
        )
        self._update_move_list()
        self._set_status("Game loaded. Use arrows or the replay controls; Ctrl+R for a full review.")

    def on_save_pgn(self) -> None:
        default_name = "game.pgn"
        if self.mode == "play":
            default_name = f"{self.game_manager.session.white}_vs_{self.game_manager.session.black}.pgn".replace(" ", "_")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save PGN", str(self.config_manager.pgn_dir() / default_name), "PGN files (*.pgn)"
        )
        if not path:
            return
        try:
            if self.mode == "play":
                session = self.game_manager.session
                from ..data.pgn import build_pgn_from_moves

                headers = {
                    "Event": "Grandmaster Chess Studio", "Site": "Local",
                    "Date": time.strftime("%Y.%m.%d"), "Round": "-",
                    "White": session.white, "Black": session.black,
                    "Result": session.result.value,
                }
                opening = self.opening_book.info_for_state(session.state)
                if opening:
                    headers["ECO"] = opening.eco
                    headers["Opening"] = opening.name
                text = build_pgn_from_moves(session.san_moves, headers)
            else:
                text = self._build_annotated_pgn()
            Path(path).write_text(text, encoding="utf-8")
            self._set_status(f"Saved PGN: {path}")
        except OSError as exc:
            self._set_status(f"Could not save PGN: {exc}")

    def _build_annotated_pgn(self) -> str:
        moves = self.replay.main_line_uci()
        headers = {
            "Event": "Grandmaster Chess Studio",
            "Site": "Local",
            "Date": time.strftime("%Y.%m.%d"),
            "Round": "-",
            "White": self._current_white_black_names()[0],
            "Black": self._current_white_black_names()[1],
            "Result": "*",
        }
        opening = self.opening_book.lookup_fen(self._state().fen)
        if opening:
            headers["ECO"] = opening.eco
            headers["Opening"] = opening.name
        from ..data.pgn import build_pgn_from_moves

        board = chess.Board(self.replay.tree.start_fen)
        sans = []
        for uci in moves:
            try:
                mv = board.parse_uci(uci)
                sans.append(board.san(mv))
                board.push(mv)
            except ValueError:
                break
        text = build_pgn_from_moves(sans, headers, self.replay.tree.start_fen)
        # Append comments as PGN comment blocks after the movetext
        comments = []
        for node in self.replay.tree.main_line():
            if node.comment:
                comments.append(f"{{ Ply {node.ply} ({node.move_san}): {node.comment} }}")
        if comments:
            text = text.replace("\n\n", "\n" + " ".join(comments) + "\n\n", 1)
        return text

    def on_import_pgn(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Import PGN to Database", str(self.config_manager.pgn_dir()), "PGN files (*.pgn)"
        )
        if not path:
            return
        if self._import_worker is not None and self._import_worker.isRunning():
            self._set_status("An import is already in progress.")
            return
        self._import_worker = ImportWorker(self.database, path, source="import", parent=self)
        self._import_worker.finishedImport.connect(self._on_import_finished)
        self._import_worker.failed.connect(lambda msg: self._set_status(f"Import failed: {msg}"))
        self._import_worker.start()
        self._set_status("Importing PGN into database…")

    def _on_import_finished(self, count: int) -> None:
        self._set_status(f"Imported {count} games into the database.")
        self._refresh_games_panel()
        self._refresh_statistics()

    def on_copy_fen(self) -> None:
        fen = self._state().fen
        QtWidgets.QApplication.clipboard().setText(fen)
        self._set_status(f"FEN copied: {fen}")

    def on_setup_position(self) -> None:
        text = QtWidgets.QApplication.clipboard().text().strip()
        fen, ok = QtWidgets.QInputDialog.getText(self, "Set Up Position", "FEN:", text=text)
        if not ok or not fen.strip():
            return
        try:
            state = GameState(fen=fen.strip())
        except ValueError as exc:
            self._set_status(f"Invalid FEN: {exc}")
            return
        self._enter_analysis_mode(state)
        self._set_status("Position loaded from FEN.")

    def on_snapshot(self) -> None:
        state = self._state()
        label, ok = QtWidgets.QInputDialog.getText(self, "Save Snapshot", "Label:", text="Position")
        if not ok:
            return
        self.database.add_bookmark(label or "Position", state.fen, " ".join(state.uci_stack()))
        self._set_status("Position snapshot saved to bookmarks.")

    # ------------------------------------------------------------------ options
    def on_undo(self) -> None:
        if self.mode == "play":
            if self.engine_playing and len(self.game_manager.session.pgn_moves) >= 2:
                self.game_manager.undo(2)
            else:
                self.game_manager.undo(1)
            self.replay = ReplayEngine(VariationTree(), self.engine, self.opening_book)
            self.replay.load_moves(self.game_manager.session.pgn_moves)
            self.replay.jump_to_end()
            self.audio.play("undo")
            self._refresh_board()
            self._update_move_list()
            self._update_clock_display()
            self._set_status("Move undone.")
            return
        if self.replay.current_node.parent is not None:
            parent = self.replay.current_node.parent
            parent.children = [c for c in parent.children if c is not self.replay.current_node]
            self.replay.set_current_node(parent)
            self.audio.play("undo")
            self._refresh_board(last_move_uci=parent.move_uci)
            self._update_move_list()
            if self.config.auto_analysis:
                self.on_analyze()

    def on_redo(self) -> None:
        if self.mode == "play":
            return
        if self.replay.step_forward():
            self.audio.play("redo")
            self._refresh_board(last_move_uci=self.replay.current_node.move_uci)
            self.move_panel.select_ply(self.replay.ply)
            if self.config.auto_analysis:
                self.on_analyze()

    def on_set_clock(self) -> None:
        minutes, ok = QtWidgets.QInputDialog.getInt(self, "Game Clock", "Minutes per side:", self.config.clock_minutes, 1, 180)
        if not ok:
            return
        increment, ok2 = QtWidgets.QInputDialog.getInt(self, "Game Clock", "Increment (seconds):", self.config.clock_increment, 0, 60)
        if not ok2:
            return
        self.config.clock_minutes = minutes
        self.config.clock_increment = increment
        self.config_manager.save()
        self._enter_play_mode(minutes, increment)

    def on_resign(self) -> None:
        if self.mode != "play" or self.game_manager.is_over():
            self._set_status("No active game to resign.")
            return
        if self.game_manager.session.state.turn_color != self.human_color:
            self._set_status("It is not your turn to resign.")
            return
        reply = QtWidgets.QMessageBox.question(self, "Resign", "Are you sure you want to resign?")
        if reply == QtWidgets.QMessageBox.StandardButton.Yes:
            self.game_manager.resign(self.human_color)

    def on_offer_draw(self) -> None:
        if self.mode != "play" or self.game_manager.is_over():
            self._set_status("No active game for a draw offer.")
            return
        self.game_manager.offer_draw(self.human_color)
        # Engine evaluates position; accept if clearly worse for engine.
        state = self.game_manager.session.state
        result = self.engine.analyse(state, depth=6, time_ms=300, multipv=1)
        cp = result.best_line.score_cp if result.best_line else 0
        engine_advantage = cp if state.turn_color == chess.WHITE else -(cp or 0)
        # engine_side is Black; engine_advantage is from side-to-move perspective.
        from_engine_perspective = (cp or 0) if state.turn_color == self.engine_side else -(cp or 0)
        if from_engine_perspective < -150 or abs(cp or 0) < 30:
            self.game_manager.accept_draw()
            self._set_status("The engine accepted your draw offer.")
        else:
            self.game_manager.decline_draw()
            self._set_status("The engine declined your draw offer.")

    def on_claim_draw(self) -> None:
        if self.mode == "play" and self.game_manager.claim_draw():
            self._set_status("Draw claimed.")
        else:
            self._set_status("No draw can be claimed in this position.")

    def on_toggle_legal(self, checked: bool) -> None:
        self.board.show_legal_targets = checked
        self.config.show_legal_targets = checked
        self.board.update()

    def on_toggle_threats(self, checked: bool) -> None:
        self.config.show_threats = checked
        if not checked:
            self.board.navigation.highlights = [h for h in self.board.navigation.highlights if h.kind != "threat"]
            self.board.update()
        else:
            self._refresh_board()

    def on_toggle_attacks(self, checked: bool) -> None:
        self.board.navigation.show_attacks = checked
        self.board.navigation.show_defenses = checked
        self.board.navigation.set_attack_overlay(self._state().board)
        self.board.update()

    def on_toggle_heatmap(self, checked: bool) -> None:
        if not checked:
            self.board.navigation.set_heat_map({})
        else:
            board = self._state().board
            values: dict[str, float] = {}
            for sq in chess.SQUARES:
                name = chess.square_name(sq)
                white_att = len(list(board.attackers(chess.WHITE, sq)))
                black_att = len(list(board.attackers(chess.BLACK, sq)))
                values[name] = max(-1.0, min(1.0, (white_att - black_att) / 3.0))
            self.board.navigation.set_heat_map(values)
        self.board.update()

    def on_toggle_influence(self, checked: bool) -> None:
        if not checked:
            self.board.navigation.set_influence({})
        else:
            board = self._state().board
            values: dict[str, float] = {}
            for sq in chess.SQUARES:
                name = chess.square_name(sq)
                white = board.attackers(chess.WHITE, sq)
                black = board.attackers(chess.BLACK, sq)
                values[name] = max(-1.0, min(1.0, (len(white) - len(black)) / 2.0))
            self.board.navigation.set_influence(values)
        self.board.update()

    def on_toggle_sound(self, checked: bool) -> None:
        self.config.sound_enabled = checked
        self.audio.set_enabled(checked)

    def on_toggle_coach_mode(self, checked: bool) -> None:
        self.config.coach_enabled = checked
        self._set_status(f"Coaching mode {'enabled' if checked else 'disabled'}.")

    def on_toggle_auto_analysis(self, checked: bool) -> None:
        self.config.auto_analysis = checked
        self._set_status(f"Automatic analysis {'enabled' if checked else 'disabled'}.")

    def on_select_board_theme(self, name: str) -> None:
        self.config.board_theme = name
        self.board.set_board_theme(name)
        for action in self.board_theme_menu.actions():
            action.setChecked(action.text() == name)
        self._set_status(f"Board theme: {name}")

    def on_select_piece_theme(self, name: str) -> None:
        self.config.piece_theme = name
        self.board.set_piece_theme(name)
        for action in self.piece_theme_menu.actions():
            action.setChecked(action.text() == name)
        self._set_status(f"Piece set: {name}")

    def on_apply_profile(self, profile: dict) -> None:
        self.config.engine.depth = int(profile.get("depth", 10))
        self.config.engine.time_ms = int(profile.get("time_ms", 1000))
        self.config.engine.elo_limit = int(profile.get("elo_limit", 0))
        self.config.engine.multipv = int(profile.get("multipv", 3))
        if self.engine.stockfish is not None and self.engine.stockfish.available:
            self.engine.stockfish.configure(
                elo=self.config.engine.elo_limit if self.config.engine.elo_limit else None,
                limit_strength=False if not self.config.engine.elo_limit else None,
                multipv=self.config.engine.multipv,
            )
        self.config_manager.save()
        self._set_status(f"Engine profile applied: depth {self.config.engine.depth}, "
                         f"Elo limit {self.config.engine.elo_limit or 'unlimited'}.")

    def on_toggle_engine_play(self) -> None:
        if self.mode == "play":
            self.engine_playing = not self.engine_playing
            self._set_status(f"Engine opponent {'enabled' if self.engine_playing else 'disabled'}.")
            if self.engine_playing and self._state().turn_color == self.engine_side and not self.game_manager.is_over():
                self._request_engine_reply(self._state())
        else:
            self._enter_play_mode()

    # ------------------------------------------------------------------ panels
    def _on_game_event(self, event: str, payload) -> None:
        if event == "move":
            pass
        elif event == "game_over":
            self._handle_game_over()
        elif event == "draw_offer":
            self._set_status(f"Draw offered by {payload}.")

    def _on_clock_tick(self) -> None:
        if self.mode != "play":
            return
        session = self.game_manager.session
        if session.clock is None or not session.clock.running:
            return
        self.game_manager.tick_clock()
        self._update_clock_display()
        if self.game_manager.is_over():
            self._handle_game_over()

    def _refresh_games_panel(self) -> None:
        games = self.database.search_games(limit=500)
        self.stats_panel.set_games(games)

    def _refresh_statistics(self) -> None:
        stats = self.statistics.compute(player_name=self.config.player_name)
        self.stats_panel.set_statistics(stats)
        self._refresh_games_panel()

    def _refresh_recent(self) -> None:
        self.recent_menu.clear()
        for rec in self.database.recent_positions(limit=15):
            action = self.recent_menu.addAction(rec.get("label") or rec["fen"][:40])
            fen = rec["fen"]
            action.triggered.connect(lambda checked=False, f=fen: self._load_recent_fen(f))

    def _load_recent_fen(self, fen: str) -> None:
        try:
            state = GameState(fen=fen)
        except ValueError:
            return
        self._enter_analysis_mode(state)

    def on_open_game(self, game_id: int) -> None:
        record = self.database.get_game(game_id)
        if record is None:
            return
        games = parse_pgn_text(record.pgn or self._rebuild_pgn_from_record(record), max_games=1)
        if not games:
            self._set_status("Could not parse the stored game.")
            return
        self._load_pgn_game(games[0], source="db")
        self._last_game_id = game_id
        self._set_status(f"Opened game #{game_id}: {record.white} vs {record.black}.")

    def _rebuild_pgn_from_record(self, record) -> str:
        from ..data.pgn import build_pgn_from_moves

        headers = {
            "Event": record.event or "Grandmaster Chess Studio",
            "Site": record.site or "Local", "Date": record.date or "????.??.??",
            "Round": record.round or "-", "White": record.white, "Black": record.black,
            "Result": record.result, "ECO": record.eco, "Opening": record.opening,
        }
        return build_pgn_from_moves(record.moves.split(), headers)

    def on_show_shortcuts(self) -> None:
        text = (
            "Keyboard shortcuts:\n\n"
            "Ctrl+N  New game\nCtrl+Shift+N  New analysis board\nCtrl+O  Open PGN\n"
            "Ctrl+S  Save PGN\nCtrl+Z / Ctrl+Y  Undo / Redo\n"
            "Left / Right  Step backward / forward\nHome / End  First / last move\n"
            "Space  Play / pause replay\nF  Flip board\nCtrl+A  Analyze\n"
            "Ctrl+R  Review game\nH  Hint\nCtrl+K  Ask coach\nCtrl+T  Training\n"
            "Ctrl+P  Next puzzle\nCtrl+Shift+C  Copy FEN\nCtrl+Shift+V  Paste FEN\n\n"
            "Board gestures:\nRight-drag = arrow, right-click = highlight, "
            "Shift+right-click = highlight destination, Ctrl+right-click = clear."
        )
        QtWidgets.QMessageBox.information(self, "Keyboard Shortcuts", text)

    def on_show_about(self) -> None:
        QtWidgets.QMessageBox.about(
            self,
            "About Grandmaster Chess Studio",
            "<h3>Grandmaster Chess Studio</h3>"
            "<p>A professional, offline-first chess engine, analysis workstation, "
            "trainer and database.</p>"
            "<p>Stockfish UCI engine (when installed) with a built-in PVS engine fallback, "
            "ECO opening book with transpositions, AI coach, tactical motif recognition, "
            "game review, training modes and a local SQLite database.</p>",
        )

    # ------------------------------------------------------------------ shutdown
    def closeEvent(self, event: QtGui.QCloseEvent) -> None:  # noqa: N802
        try:
            self._clock_timer.stop()
            self._replay_timer.stop()
            self.config_manager.save(self.config)
            if self.mode == "play" and not self.game_manager.is_over() and self.game_manager.session.pgn_moves:
                self._save_current_game(result="*")
            for worker in (self._analysis_worker, self._reply_worker, self._review_worker, self._import_worker):
                if worker is not None and worker.isRunning():
                    worker.quit()
                    worker.wait(400)
            # Signal the internal search / UCI engine to stop so any worker
            # thread finishes quickly instead of lingering after close.
            try:
                self.engine.cancel()
            except Exception:
                pass
            for worker in (self._analysis_worker, self._reply_worker, self._review_worker, self._import_worker):
                if worker is not None and worker.isRunning():
                    worker.wait(1500)
            self.engine.close()
            self.database.close()
        except Exception:
            log.exception("Error during shutdown")
        super().closeEvent(event)
