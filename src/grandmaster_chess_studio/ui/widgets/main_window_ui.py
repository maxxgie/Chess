"""Main window layout (docks, menus, toolbars, action wiring)."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from ...config import ConfigManager
from ...core.board_state import GameState
from ...core.engine_service import EngineService
from ...core.openings import OpeningBook
from ...core.replay import ReplayEngine, VariationTree
from ...data.database import GameDatabase
from ...data.statistics import StatisticsEngine
from ...features.ai_coach import AICoach
from ...features.game_manager import GameManager
from ...features.navigation import NavigationController
from ...features.training import TrainingManager
from ..audio import AudioManager
from ..themes import APP_STYLESHEET, BOARD_THEMES, PIECE_THEMES
from .panels import EnginePanel, OpeningPanel, ReviewPanel
from .containers import (
    CenterBoardPanel,
    CoachPanel,
    MoveListPanel,
    StatisticsPanel,
    TrainingPanel,
)

log = logging.getLogger(__name__)


class MainWindowUI:
    """Mixin-style UI builder to keep MainWindow focused on orchestration."""

    def _setup_ui(self) -> None:  # noqa: C901
        self.setWindowTitle("Grandmaster Chess Studio")
        self.resize(1520, 940)
        self.setMinimumSize(1120, 720)
        self.setStyleSheet(APP_STYLESHEET)

        self._build_central()
        self._build_docks()
        self._build_status_bar()
        self._build_actions()
        self._build_menus()
        self._build_toolbars()

    def _build_central(self) -> None:
        self.center_panel = CenterBoardPanel()
        self.setCentralWidget(self.center_panel)
        self.board = self.center_panel.board

    def _build_docks(self) -> None:
        self.docks: dict[str, QtWidgets.QDockWidget] = {}

        # Left: move list
        self.move_panel = MoveListPanel()
        left = self._make_dock(
            "Moves", self.move_panel, QtCore.Qt.DockWidgetArea.LeftDockWidgetArea
        )
        self.docks["moves"] = left

        # Right, top: engine
        self.engine_panel = EnginePanel()
        self.docks["engine"] = self._make_dock(
            "Engine", self.engine_panel, QtCore.Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.docks["engine"].setMinimumHeight(260)

        # Right: opening explorer (tabbed with statistics)
        self.opening_panel = OpeningPanel(self.opening_book)
        self.stats_panel = StatisticsPanel()
        self.right_tabs = QtWidgets.QTabWidget()
        self.right_tabs.addTab(self.opening_panel, "Opening Explorer")
        self.right_tabs.addTab(self.stats_panel, "Statistics")
        self.right_tabs.addTab(self.engine_panel, "Engine")
        self.engine_panel.setParent(self.right_tabs)
        self.addDockWidget(
            QtCore.Qt.DockWidgetArea.RightDockWidgetArea, self.docks["engine"]
        )
        self.docks["engine"].hide()
        self.right_dock = QtWidgets.QDockWidget("Explorer & Engine", self)
        self.right_dock.setWidget(self.right_tabs)
        self.right_dock.setMinimumWidth(330)
        self.addDockWidget(
            QtCore.Qt.DockWidgetArea.RightDockWidgetArea, self.right_dock
        )
        self.docks["explorer"] = self.right_dock

        # Bottom: tabs (Review, Analysis board / Coach, Training, Grandmaster)
        self.review_panel = ReviewPanel()
        self.coach_panel = CoachPanel()
        self.training_panel = TrainingPanel(puzzles=self.puzzle_repo)
        from .grandmaster_panel import GrandmasterTrainingWidget

        self.grandmaster_widget = GrandmasterTrainingWidget(getattr(self, "gm_trainer", None))
        self.bottom_tabs = QtWidgets.QTabWidget()
        self.bottom_tabs.addTab(self.review_panel, "Game Review")
        self.bottom_tabs.addTab(self.coach_panel, "Coach")
        self.bottom_tabs.addTab(self.training_panel, "Training")
        self.bottom_tabs.addTab(self.grandmaster_widget, "Grandmaster")
        self.bottom_dock = QtWidgets.QDockWidget("Coach & Training", self)
        self.bottom_dock.setWidget(self.bottom_tabs)
        self.bottom_dock.setMinimumHeight(210)
        self.addDockWidget(
            QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, self.bottom_dock
        )
        self.docks["bottom"] = self.bottom_dock

        self.docks["moves"].setMinimumWidth(220)

        # Intelligence dock: repertoire prep, research, personal coach, endgame, compare
        from .intelligence import (
            EndgameCoachWidget,
            EngineCompareWidget,
            PersonalCoachWidget,
            PositionSearchWidget,
            RepertoirePrepWidget,
        )

        self.intel_tabs = QtWidgets.QTabWidget()
        self.repertoire_widget = RepertoirePrepWidget(self.opening_prep)
        self.research_widget = PositionSearchWidget(self.database)
        self.personal_coach_widget = PersonalCoachWidget(self.personal_coach)
        self.endgame_widget = EndgameCoachWidget()
        self.compare_widget = EngineCompareWidget()
        self.intel_tabs.addTab(self.repertoire_widget, "Repertoire")
        self.intel_tabs.addTab(self.research_widget, "Research")
        self.intel_tabs.addTab(self.personal_coach_widget, "Personal Coach")
        self.intel_tabs.addTab(self.endgame_widget, "Endgame")
        self.intel_tabs.addTab(self.compare_widget, "Engines")
        self.intel_dock = QtWidgets.QDockWidget("Chess Intelligence", self)
        self.intel_dock.setWidget(self.intel_tabs)
        self.intel_dock.setMinimumWidth(340)
        self.addDockWidget(
            QtCore.Qt.DockWidgetArea.LeftDockWidgetArea, self.intel_dock
        )
        self.docks["intelligence"] = self.intel_dock
        self.tabifyDockWidget(self.docks["moves"], self.intel_dock)
        self.docks["moves"].raise_()

    def _make_dock(
        self, title: str, widget: QtWidgets.QWidget, area: QtCore.Qt.DockWidgetArea
    ) -> QtWidgets.QDockWidget:
        dock = QtWidgets.QDockWidget(title, self)
        dock.setWidget(widget)
        dock.setAllowedAreas(QtCore.Qt.DockWidgetArea.AllDockWidgetAreas)
        dock.setFeatures(
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.addDockWidget(area, dock)
        return dock

    # ------------------------------------------------------------------ actions
    def _build_actions(self) -> None:
        self.actions: dict[str, QtGui.QAction] = {}

        def act(
            key: str,
            text: str,
            callback,
            shortcut: str | None = None,
            icon: str | None = None,
            checkable: bool = False,
        ) -> QtGui.QAction:
            action = QtGui.QAction(text, self)
            if shortcut:
                action.setShortcut(QtGui.QKeySequence(shortcut))
                action.setShortcutContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
            if icon:
                action.setIcon(QtGui.QIcon(icon))
            action.setCheckable(checkable)
            if checkable:
                action.toggled.connect(callback)
            else:
                action.triggered.connect(callback)
            self.actions[key] = action
            return action

        act("new_game", "New Game", self.on_new_game, "Ctrl+N")
        act("new_analysis", "New Analysis Board", self.on_new_analysis, "Ctrl+Shift+N")
        act("open_pgn", "Open PGN…", self.on_open_pgn, "Ctrl+O")
        act("save_pgn", "Save PGN…", self.on_save_pgn, "Ctrl+S")
        act("import_pgn", "Import PGN to Database…", self.on_import_pgn)
        act("export_pgn", "Export Current Game…", self.on_save_pgn, "Ctrl+Shift+S")
        act("copy_fen", "Copy FEN", self.on_copy_fen, "Ctrl+Shift+C")
        act("paste_fen", "Paste FEN…", self.on_setup_position, "Ctrl+Shift+V")
        act("snapshot", "Save Position Snapshot", self.on_snapshot, "Ctrl+Shift+P")
        act("quit", "Quit", self.close, "Ctrl+Q")
        act("undo", "Undo", self.on_undo, "Ctrl+Z")
        act("redo", "Redo", self.on_redo, "Ctrl+Y")
        act("flip", "Flip Board", self.center_panel.flip, "F")
        act("prev", "Previous Move", self.on_step_backward, "Left")
        act("next", "Next Move", self.on_step_forward, "Right")
        act("first", "First Move", self.on_first, "Home")
        act("last", "Last Move", self.on_last, "End")
        act("play_pause", "Play / Pause Replay", self.on_toggle_play, "Space")
        act("analyze", "Analyze Position", self.on_analyze, "Ctrl+A")
        act("engine_on", "Engine Play", self.on_toggle_engine_play, checkable=False)
        act("review", "Review Game", self.on_review_game, "Ctrl+R")
        act("game_review_bottom", "Review Game (Bottom)", self.on_review_game)
        act("hint", "Hint", self.on_hint, "H")
        act("coach", "Ask Coach", self.on_coach_focus, "Ctrl+K")
        act("train", "Training", self.on_training_focus, "Ctrl+T")
        act("puzzle", "Next Puzzle", self.on_next_puzzle, "Ctrl+P")
        act("set_clock", "Game Clocks…", self.on_set_clock)
        act("resign", "Resign", self.on_resign, "Ctrl+Shift+R")
        act("offer_draw", "Offer Draw", self.on_offer_draw)
        act("claim_draw", "Claim Draw", self.on_claim_draw)
        act("offer_hint", "Offer Hint Move", self.on_hint_move)
        act("show_legal", "Show Legal Targets", self.on_toggle_legal, checkable=True)
        self.actions["show_legal"].setChecked(self.config.show_legal_targets)
        act("show_threats", "Show Threats", self.on_toggle_threats, checkable=True)
        self.actions["show_threats"].setChecked(self.config.show_threats)
        act(
            "show_attacks",
            "Attack / Defense Overlay",
            self.on_toggle_attacks,
            checkable=True,
        )
        act("heatmap", "Heat Map", self.on_toggle_heatmap, checkable=True)
        act("influence", "Piece Influence", self.on_toggle_influence, checkable=True)
        act("sound", "Sound Effects", self.on_toggle_sound, checkable=True)
        self.actions["sound"].setChecked(self.config.sound_enabled)
        act("coach_mode", "Coaching Mode", self.on_toggle_coach_mode, checkable=True)
        self.actions["coach_mode"].setChecked(self.config.coach_enabled)
        act(
            "auto_analysis",
            "Auto Analysis",
            self.on_toggle_auto_analysis,
            checkable=True,
        )
        self.actions["auto_analysis"].setChecked(self.config.auto_analysis)

        # Recent engines and engine profiles
        self.engine_profiles = self._engine_profiles()
        for name, profile in self.engine_profiles.items():
            act(
                f"profile:{name}",
                f"Engine Profile: {name}",
                lambda checked=False, p=profile: self.on_apply_profile(p),
            )
        # Recent games submenu
        self.recent_menu = QtWidgets.QMenu("Recent Positions", self)
        # Openings submenu
        self.openings_menu = QtWidgets.QMenu("Openings", self)
        for info in self.opening_book.all_openings()[:60]:
            qa = self.openings_menu.addAction(f"{info.eco} — {info.name}")
            qa.triggered.connect(
                lambda checked=False, line=info: self.on_load_opening(info)
            )
        # Themes submenu
        self.board_theme_menu = QtWidgets.QMenu("Board Theme", self)
        for name in BOARD_THEMES:
            qa = self.board_theme_menu.addAction(name)
            qa.setCheckable(True)
            qa.setChecked(name == self.config.board_theme)
            qa.triggered.connect(
                lambda checked=False, n=name: self.on_select_board_theme(n)
            )
        self.piece_theme_menu = QtWidgets.QMenu("Piece Set", self)
        for name in PIECE_THEMES:
            qa = self.piece_theme_menu.addAction(name)
            qa.setCheckable(True)
            qa.setChecked(name == self.config.piece_theme)
            qa.triggered.connect(
                lambda checked=False, n=name: self.on_select_piece_theme(n)
            )

        act("new_puzzle", "New Puzzle", self.on_next_puzzle)
        act("train_again", "Restart Training Session", self.on_puzzle_restart)
        self.bottom_tabs_action = QtGui.QAction("Bottom Panel Tabs", self)
        self.bottom_tabs_action.setCheckable(True)
        self.bottom_tabs_action.setChecked(True)
        self.bottom_tabs_action.toggled.connect(self.bottom_dock.setVisible)
        self.right_tabs_action = QtGui.QAction("Right Panel Tabs", self)
        self.right_tabs_action.setCheckable(True)
        self.right_tabs_action.setChecked(True)
        self.right_tabs_action.toggled.connect(self.right_dock.setVisible)

    def _engine_profiles(self) -> dict[str, dict]:
        return {
            "Casual (1200)": {
                "depth": 4,
                "time_ms": 300,
                "elo_limit": 1200,
                "multipv": 1,
            },
            "Club (1600)": {
                "depth": 6,
                "time_ms": 600,
                "elo_limit": 1600,
                "multipv": 1,
            },
            "Expert (2000)": {
                "depth": 9,
                "time_ms": 1000,
                "elo_limit": 2000,
                "multipv": 1,
            },
            "Master (2400)": {
                "depth": 12,
                "time_ms": 1500,
                "elo_limit": 2400,
                "multipv": 1,
            },
            "Unlimited": {"depth": 18, "time_ms": 2500, "elo_limit": 0, "multipv": 3},
        }

    # ------------------------------------------------------------------ menus
    def _build_menus(self) -> None:
        mb = self.menuBar()
        a = self.actions

        file_menu = mb.addMenu("&File")
        file_menu.addAction(a["new_game"])
        file_menu.addAction(a["new_analysis"])
        file_menu.addSeparator()
        file_menu.addAction(a["open_pgn"])
        file_menu.addAction(a["save_pgn"])
        file_menu.addAction(a["import_pgn"])
        file_menu.addAction(a["export_pgn"])
        file_menu.addSeparator()
        file_menu.addAction(a["copy_fen"])
        file_menu.addAction(a["paste_fen"])
        file_menu.addAction(a["snapshot"])
        file_menu.addSeparator()
        file_menu.addAction(a["set_clock"])
        file_menu.addSeparator()
        file_menu.addAction(a["quit"])

        game_menu = mb.addMenu("&Game")
        game_menu.addAction(a["new_game"])
        game_menu.addAction(a["undo"])
        game_menu.addAction(a["redo"])
        game_menu.addSeparator()
        game_menu.addAction(a["resign"])
        game_menu.addAction(a["offer_draw"])
        game_menu.addAction(a["claim_draw"])
        game_menu.addSeparator()
        game_menu.addAction(a["engine_on"])
        for name in self.engine_profiles:
            game_menu.addAction(a[f"profile:{name}"])

        view_menu = mb.addMenu("&View")
        for name, dock in self.docks.items():
            view_menu.addAction(dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addMenu(self.board_theme_menu)
        view_menu.addMenu(self.piece_theme_menu)
        view_menu.addMenu(self.openings_menu)
        view_menu.addSeparator()
        view_menu.addAction(a["flip"])
        view_menu.addAction(a["show_legal"])
        view_menu.addAction(a["show_threats"])
        view_menu.addAction(a["show_attacks"])
        view_menu.addAction(a["heatmap"])
        view_menu.addAction(a["influence"])
        view_menu.addAction(a["sound"])
        view_menu.addSeparator()
        view_menu.addAction(self.bottom_tabs_action)
        view_menu.addAction(self.right_tabs_action)

        analysis_menu = mb.addMenu("&Analysis")
        analysis_menu.addAction(a["analyze"])
        analysis_menu.addAction(a["hint"])
        analysis_menu.addAction(a["review"])
        analysis_menu.addAction(a["coach"])
        analysis_menu.addAction(a["auto_analysis"])
        analysis_menu.addAction(a["coach_mode"])

        nav_menu = mb.addMenu("&Navigate")
        nav_menu.addAction(a["first"])
        nav_menu.addAction(a["prev"])
        nav_menu.addAction(a["play_pause"])
        nav_menu.addAction(a["next"])
        nav_menu.addAction(a["last"])
        nav_menu.addSeparator()
        nav_menu.addMenu(self.openings_menu)

        train_menu = mb.addMenu("&Training")
        train_menu.addAction(a["puzzle"])
        train_menu.addAction(a["train"])
        train_menu.addAction(a["new_puzzle"])
        train_menu.addAction(a["train_again"])

        help_menu = mb.addMenu("&Help")
        help_menu.addAction(
            QtGui.QAction("Keyboard Shortcuts", self, triggered=self.on_show_shortcuts)
        )
        help_menu.addAction(
            QtGui.QAction(
                "About Grandmaster Chess Studio", self, triggered=self.on_show_about
            )
        )

    # ------------------------------------------------------------------ toolbars
    def _build_toolbars(self) -> None:
        a = self.actions
        main_bar = self.addToolBar("Main")
        main_bar.setObjectName("mainToolbar")
        main_bar.setMovable(False)
        main_bar.addAction(a["new_game"])
        main_bar.addAction(a["new_analysis"])
        main_bar.addAction(a["open_pgn"])
        main_bar.addAction(a["save_pgn"])
        main_bar.addSeparator()
        main_bar.addAction(a["undo"])
        main_bar.addAction(a["redo"])
        main_bar.addSeparator()
        main_bar.addAction(a["analyze"])
        main_bar.addAction(a["hint"])
        main_bar.addAction(a["review"])
        main_bar.addSeparator()
        main_bar.addAction(a["train"])
        main_bar.addAction(a["coach"])
        main_bar.addSeparator()
        main_bar.addAction(a["flip"])

        play_bar = self.addToolBar("Play Mode")
        play_bar.setObjectName("playToolbar")
        play_bar.setMovable(False)
        play_bar.addAction(a["new_game"])
        play_bar.addAction(a["engine_on"])
        play_bar.addAction(a["offer_draw"])
        play_bar.addAction(a["resign"])

        # Opponent personality selector + Grandmaster mode
        from ...core.personalities import list_personalities

        play_bar.addSeparator()
        label = QtWidgets.QLabel("Opponent: ")
        label.setStyleSheet("color:#9fb0c7;padding-left:6px;")
        play_bar.addWidget(label)
        self.personality_combo = QtWidgets.QComboBox()
        self.personality_combo.setMinimumWidth(220)
        self.personality_combo.setToolTip(
            "Choose the Grandmaster opponent's playing style. "
            "Personalities influence opening choices, risk tolerance, exchanges "
            "and tactical decisions — not just strength."
        )
        for prof in list_personalities():
            self.personality_combo.addItem(prof.name, prof.key)
            self.personality_combo.setItemData(
                self.personality_combo.count() - 1, prof.description, QtCore.Qt.ItemDataRole.ToolTipRole
            )
        play_bar.addWidget(self.personality_combo)
        # Default to the Universal Grandmaster (matches MainWindow.personality).
        default_idx = self.personality_combo.findData("universal")
        if default_idx >= 0:
            self.personality_combo.blockSignals(True)
            self.personality_combo.setCurrentIndex(default_idx)
            self.personality_combo.blockSignals(False)
        self.personality_combo.currentIndexChanged.connect(self._on_personality_combo_changed)
        self.adaptive_action = QtGui.QAction("Adaptive Opponent", self)
        self.adaptive_action.setToolTip("Pick the personality that best challenges you, based on your games")
        play_bar.addAction(self.adaptive_action)
        self.gm_action = QtGui.QAction("Think Like a Grandmaster", self)
        self.gm_action.setToolTip("Advanced Grandmaster training mode")
        play_bar.addSeparator()
        play_bar.addAction(self.gm_action)

        # Add the Grandmaster action to the Training menu as well.
        # (kept here to avoid another pass over the menu builder)
        for menu in self.menuBar().actions():
            if menu.text().replace("&", "").strip().lower() == "training":
                if hasattr(menu, "menu") and menu.menu() is not None:
                    menu.menu().addSeparator()
                    menu.menu().addAction(self.gm_action)
                break

    def _on_personality_combo_changed(self, index: int) -> None:
        key = self.personality_combo.itemData(index)
        if key:
            self.on_select_personality(str(key))

    def _build_status_bar(self) -> None:
        self.status_label = QtWidgets.QLabel("Ready")
        self.engine_status_label = QtWidgets.QLabel("Engine: not initialized")
        self.engine_status_label.setStyleSheet("color:#9fb0c7;")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.engine_status_label)
