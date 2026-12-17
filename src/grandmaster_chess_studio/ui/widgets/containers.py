"""Composite center/left/right panel widgets used by the main window."""

from __future__ import annotations

from typing import Any, Callable

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.board_state import GameState
from ...models import AnalysisResult, GameReview, MoveAnalysis
from ...features.navigation import NavigationController
from ..themes import CLASSIFICATION_COLORS, CLASSIFICATION_ICONS
from .chessboard import ChessBoardWidget
from .panels import (
    CapturedPiecesWidget,
    EnginePanel,
    EvaluationBar,
    EvaluationGraph,
    MoveListWidget,
    OpeningPanel,
    PlayerClockWidget,
    ReviewPanel,
    compute_captured,
)

TRAINING_MODE_DESCRIPTIONS = {
    "Puzzle": "Solve tactical puzzles. You play the winning side and must find the best continuation.",
    "Find the Tactic": "Sharper tactical puzzles: identify the motif and execute the combination.",
    "Opening Trainer": "Replay a chosen opening line accurately from the starting position.",
    "Endgame Trainer": "Practise endgame technique against the engine from a chosen position.",
    "Guess Best Move": "Pick the engine's strongest move; get instant feedback and a score.",
    "Time Challenge": "Solve a puzzle before the 30-second clock runs out.",
}


class TrainingPanel(QtWidgets.QWidget):
    """Controls for all training modes with live feedback and progress."""

    startRequested = QtCore.Signal(str, str)  # mode key, parameter (puzzle id/opening)
    hintRequested = QtCore.Signal()
    revealRequested = QtCore.Signal()
    nextRequested = QtCore.Signal()

    def __init__(self, puzzles=None, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._puzzles = puzzles
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)
        title = QtWidgets.QLabel("Training Studio")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        outer.addWidget(title)
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(list(TRAINING_MODE_DESCRIPTIONS))
        outer.addWidget(self.mode_combo)
        self.description = QtWidgets.QLabel(TRAINING_MODE_DESCRIPTIONS["Puzzle"])
        self.description.setWordWrap(True)
        self.description.setStyleSheet("color:#9fb0c7;")
        outer.addWidget(self.description)
        self.param_label = QtWidgets.QLabel("Puzzle:")
        self.param_combo = QtWidgets.QComboBox()
        outer.addWidget(self.param_label)
        outer.addWidget(self.param_combo)
        self.start_button = QtWidgets.QPushButton("Start Training")
        self.start_button.setProperty("accent", True)
        outer.addWidget(self.start_button)
        self.status_label = QtWidgets.QLabel("Choose a mode and press Start.")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "background:#0f141b;border:1px solid #2b3440;border-radius:6px;padding:8px;"
        )
        outer.addWidget(self.status_label)
        btn_row = QtWidgets.QHBoxLayout()
        self.hint_button = QtWidgets.QPushButton("Hint")
        self.reveal_button = QtWidgets.QPushButton("Reveal Solution")
        self.next_button = QtWidgets.QPushButton("Next Puzzle")
        btn_row.addWidget(self.hint_button)
        btn_row.addWidget(self.reveal_button)
        btn_row.addWidget(self.next_button)
        outer.addLayout(btn_row)
        self.progress_label = QtWidgets.QLabel("")
        self.progress_label.setStyleSheet("color:#9fb0c7;")
        outer.addWidget(self.progress_label)
        outer.addStretch(1)

        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        self.start_button.clicked.connect(self._on_start)
        self.hint_button.clicked.connect(self.hintRequested.emit)
        self.reveal_button.clicked.connect(self.revealRequested.emit)
        self.next_button.clicked.connect(self.nextRequested.emit)
        self._populate_params()

    def _mode_key(self) -> str:
        return {
            "Puzzle": "puzzle",
            "Find the Tactic": "tactic",
            "Opening Trainer": "opening",
            "Endgame Trainer": "endgame",
            "Guess Best Move": "guess",
            "Time Challenge": "time",
        }.get(self.mode_combo.currentText(), "puzzle")

    def _on_mode_changed(self, text: str) -> None:
        self.description.setText(TRAINING_MODE_DESCRIPTIONS.get(text, ""))
        self._populate_params()

    def _populate_params(self) -> None:
        self.param_combo.clear()
        mode = self._mode_key()
        if mode in ("puzzle", "tactic", "time"):
            self.param_label.setText("Puzzle:")
            for p in self._puzzles.all() if self._puzzles else []:
                self.param_combo.addItem(f"{p.id} — {p.theme} (≈{p.rating})", p.id)
        elif mode == "opening":
            self.param_label.setText("Opening:")
            names = [
                "Italian Game",
                "Ruy Lopez",
                "Sicilian Defence",
                "French Defence",
                "Caro-Kann Defence",
                "Queen's Gambit Declined",
                "London System",
                "King's Indian Defence",
                "Nimzo-Indian Defence",
                "English Opening",
                "Scandinavian Defence",
                "Pirc Defence",
            ]
            for name in names:
                self.param_combo.addItem(name, name)
        elif mode == "endgame":
            self.param_label.setText("Endgame position:")
            for label, fen in (
                ("King + pawn (opposition)", "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"),
                ("Rook + pawn vs king", "4k3/8/8/8/8/8/4P3/4K2R w K - 0 1"),
                ("Lucena-style rook ending", "3k4/4P3/3K4/8/8/8/8/7r w - - 0 1"),
                ("Bishop + knight mate", "8/8/8/8/8/8/4K3/4k1BN w - - 0 1"),
            ):
                self.param_combo.addItem(label, fen)
        elif mode == "guess":
            self.param_label.setText("Position:")
            for label, fen in (
                ("Starting position", chess.STARTING_FEN),
                (
                    "Italian Game",
                    "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1",
                ),
                (
                    "Sicilian Najdorf",
                    "rnbqkb1r/1p2pppp/p2p1n2/8/3NP3/2N5/PPP2PPP/R1BQKB1R w KQkq - 2 6",
                ),
                (
                    "Middlegame tactic",
                    "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 8",
                ),
            ):
                self.param_combo.addItem(label, fen)
        else:
            self.param_label.setText("")
            self.param_label.setVisible(False)
            self.param_combo.setVisible(False)
        self.param_label.setVisible(self.param_combo.count() > 0)
        self.param_combo.setVisible(self.param_combo.count() > 0)

    def _on_start(self) -> None:
        self.startRequested.emit(self._mode_key(), self.param_combo.currentData() or "")

    def set_session(self, session: Any) -> None:
        if session is None:
            return
        data = getattr(session, "data", {}) or {}
        text = f"<b>{session.mode.title()}</b>"
        if data.get("theme"):
            text += f" — {data['theme']}"
        if data.get("rating"):
            text += f" (rating {data['rating']})"
        if data.get("description"):
            text += f"<br>{data['description']}"
        if session.message:
            text += f"<br><span style='color:#7ee787'>{session.message}</span>"
        self.status_label.setText(text)
        total = max(1, len(session.solution))
        done = min(session.index, total)
        self.progress_label.setText(
            f"Progress: {done}/{total} moves   •   Mistakes: {session.mistakes}   •   Hints: {session.hints_used}"
        )

    def set_message(self, message: str, error: bool = False) -> None:
        color = "#f85149" if error else "#7ee787"
        self.status_label.setText(f"<span style='color:{color}'>{message}</span>")


class CoachPanel(QtWidgets.QWidget):
    """AI coach chat with quick prompts, plus singular hint controls."""

    questionAsked = QtCore.Signal(str)
    hintLevelRequested = QtCore.Signal(int)  # 1..5

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("AI Coach")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        layout.addWidget(title)
        self.quick = QtWidgets.QComboBox()
        self.quick.addItems(
            [
                "Explain the position",
                "Why is that the best move?",
                "What should I study?",
                "Explain the opening",
                "Teach me an endgame",
                "Detect my weaknesses",
                "What is a pin?",
                "What is a fork?",
                "Explain sacrifice",
            ]
        )
        layout.addWidget(self.quick)
        ask_row = QtWidgets.QHBoxLayout()
        self.input = QtWidgets.QLineEdit()
        self.input.setPlaceholderText("Ask the coach…")
        self.ask_button = QtWidgets.QPushButton("Ask")
        ask_row.addWidget(self.input, 1)
        ask_row.addWidget(self.ask_button)
        layout.addLayout(ask_row)
        hint_row = QtWidgets.QHBoxLayout()
        self.hint_level = QtWidgets.QSpinBox()
        self.hint_level.setRange(1, 5)
        self.hint_level.setPrefix("Hint level ")
        self.hint_button = QtWidgets.QPushButton("Get Hint")
        hint_row.addWidget(self.hint_level)
        hint_row.addWidget(self.hint_button)
        layout.addLayout(hint_row)
        self.chat = QtWidgets.QTextBrowser()
        self.chat.setOpenExternalLinks(False)
        layout.addWidget(self.chat, 1)

        self.ask_button.clicked.connect(self._ask)
        self.input.returnPressed.connect(self._ask)
        self.quick.activated.connect(self._ask_quick)
        self.hint_button.clicked.connect(
            lambda: self.hintLevelRequested.emit(self.hint_level.value())
        )

    def _ask(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.questionAsked.emit(text)

    def _ask_quick(self, index: int) -> None:
        if index >= 0:
            self.questionAsked.emit(self.quick.itemText(index))

    def add_message(self, role: str, text: str) -> None:
        if role == "user":
            html = (
                f"<p style='margin:6px 0'><b style='color:#58a6ff'>You:</b> "
                f"{_escape(text)}</p>"
            )
        else:
            body = _escape(text).replace("\n", "<br>")
            html = f"<p style='margin:6px 0'><b style='color:#7ee787'>Coach:</b> {body}</p>"
        self.chat.append(html)
        self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())

    def clear(self) -> None:
        self.chat.clear()


class StatisticsPanel(QtWidgets.QWidget):
    """Player statistics plus saved games browser and import controls."""

    importRequested = QtCore.Signal()
    exportRequested = QtCore.Signal()
    gameSelected = QtCore.Signal(int)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Statistics & Database")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        layout.addWidget(title)
        self.summary = QtWidgets.QTextBrowser()
        self.summary.setMaximumHeight(170)
        layout.addWidget(self.summary)
        btn_row = QtWidgets.QHBoxLayout()
        self.import_button = QtWidgets.QPushButton("Import PGN")
        self.export_button = QtWidgets.QPushButton("Export PGN")
        btn_row.addWidget(self.import_button)
        btn_row.addWidget(self.export_button)
        layout.addLayout(btn_row)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search games (player, event, opening)…")
        layout.addWidget(self.search)
        self.games = QtWidgets.QListWidget()
        layout.addWidget(self.games, 1)
        self.import_button.clicked.connect(self.importRequested.emit)
        self.export_button.clicked.connect(self.exportRequested.emit)
        self.search.textChanged.connect(lambda _: self._reload())
        self.games.itemDoubleClicked.connect(self._on_game)
        self._all_games: list[Any] = []

    def set_games(self, games: list[Any]) -> None:
        self._all_games = list(games)
        self._reload()

    def _reload(self) -> None:
        query = self.search.text().strip().lower()
        self.games.clear()
        for game in self._all_games:
            hay = f"{game.white} {game.black} {game.event} {game.opening} {game.eco}".lower()
            if query and query not in hay:
                continue
            result = {"1-0": "1-0", "0-1": "0-1", "1/2-1/2": "½-½"}.get(
                game.result, game.result
            )
            item = QtWidgets.QListWidgetItem(
                f"{game.white}  {result}  {game.black}  [{game.eco}]"
            )
            item.setData(QtCore.Qt.ItemDataRole.UserRole, game.id)
            item.setToolTip(f"{game.event} — {game.opening}")
            self.games.addItem(item)

    def _on_game(self, item: QtWidgets.QListWidgetItem) -> None:
        game_id = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if game_id:
            self.gameSelected.emit(int(game_id))

    def set_statistics(self, stats: Any) -> None:
        win_rate = (
            (stats.wins / stats.games_played * 100) if stats.games_played else 0.0
        )
        rows = [
            ("Games played", f"{stats.games_played}"),
            ("Record (W/D/L)", f"{stats.wins} / {stats.draws} / {stats.losses}"),
            ("Win rate", f"{win_rate:.1f}%"),
            (
                "Average accuracy",
                f"{sum(stats.accuracy_over_time) / len(stats.accuracy_over_time):.1f}%"
                if stats.accuracy_over_time
                else "—",
            ),
            ("Average CP loss", f"{stats.avg_cp_loss:.1f}"),
            ("Longest winning streak", f"{stats.longest_winning_streak}"),
            ("Performance rating", f"{stats.performance_rating:.0f}"),
            (
                "Avg time per move",
                f"{stats.avg_time_per_move_ms:.0f} ms"
                if stats.avg_time_per_move_ms
                else "—",
            ),
        ]
        html = (
            "<table cellspacing='3'>"
            + "".join(
                f"<tr><td style='color:#9fb0c7'>{k}</td><td style='padding-left:10px'><b>{v}</b></td></tr>"
                for k, v in rows
            )
            + "</table>"
        )
        if stats.favorite_openings:
            html += "<p style='color:#9fb0c7;margin:6px 0 2px'>Favorite openings</p><ul style='margin:0'>"
            html += (
                "".join(
                    f"<li>{name} ({count})</li>"
                    for name, count in stats.favorite_openings[:5]
                )
                + "</ul>"
            )
        self.summary.setHtml(html)


def _escape(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class CenterBoardPanel(QtWidgets.QWidget):
    """Center area: clocks, board with eval bar, replay controls and eval graph."""

    moveRequested = QtCore.Signal(str)  # from board
    firstRequested = QtCore.Signal()
    prevRequested = QtCore.Signal()
    nextRequested = QtCore.Signal()
    lastRequested = QtCore.Signal()
    playToggled = QtCore.Signal(bool)
    speedChanged = QtCore.Signal(int)
    flipRequested = QtCore.Signal()
    finishGameRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top player (Black at top by default)
        self.top_player = PlayerClockWidget()
        self.top_captured = CapturedPiecesWidget()
        root.addWidget(self.top_player)
        root.addWidget(self.top_captured)

        # Board + evaluation bar
        board_row = QtWidgets.QHBoxLayout()
        board_row.setSpacing(8)
        self.board = ChessBoardWidget()
        self.eval_bar = EvaluationBar()
        board_row.addWidget(self.board, 1)
        board_row.addWidget(self.eval_bar)
        root.addLayout(board_row, 1)

        self.bottom_captured = CapturedPiecesWidget()
        self.bottom_player = PlayerClockWidget()
        root.addWidget(self.bottom_captured)
        root.addWidget(self.bottom_player)

        # Replay controls
        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(4)
        self.btn_first = QtWidgets.QPushButton("⏮")
        self.btn_prev = QtWidgets.QPushButton("◀")
        self.btn_play = QtWidgets.QPushButton("▶")
        self.btn_next = QtWidgets.QPushButton("▶|")
        self.btn_last = QtWidgets.QPushButton("⏭")
        self.btn_flip = QtWidgets.QPushButton("⇅ Flip")
        for b in (
            self.btn_first,
            self.btn_prev,
            self.btn_play,
            self.btn_next,
            self.btn_last,
        ):
            b.setFixedWidth(42)
        self.speed_combo = QtWidgets.QComboBox()
        self.speed_combo.addItems(["0.5x", "1x", "2x", "4x", "8x"])
        self.speed_combo.setCurrentIndex(1)
        self.speed_combo.setFixedWidth(64)
        self.btn_flip.setFixedWidth(72)
        controls.addWidget(self.btn_first)
        controls.addWidget(self.btn_prev)
        controls.addWidget(self.btn_play)
        controls.addWidget(self.btn_next)
        controls.addWidget(self.btn_last)
        controls.addWidget(self.speed_combo)
        controls.addStretch(1)
        controls.addWidget(self.btn_flip)
        root.addLayout(controls)

        self.graph = EvaluationGraph()
        root.addWidget(self.graph)

        self.btn_first.clicked.connect(self.firstRequested.emit)
        self.btn_prev.clicked.connect(self.prevRequested.emit)
        self.btn_next.clicked.connect(self.nextRequested.emit)
        self.btn_last.clicked.connect(self.lastRequested.emit)
        self.btn_play.clicked.connect(
            lambda: self.playToggled.emit(not self._playing())
        )
        self.btn_flip.clicked.connect(self.flipRequested.emit)
        self.speed_combo.currentIndexChanged.connect(self._on_speed)
        self.board.moveRequested.connect(self.moveRequested.emit)
        self._is_playing = False

    def _playing(self) -> bool:
        return self._is_playing

    def flip(self) -> None:
        """Flip board orientation (also used by the View → Flip action)."""
        self.flipRequested.emit()

    def _on_speed(self, index: int) -> None:
        speeds = {0: 1400, 1: 700, 2: 350, 3: 175, 4: 90}
        self.speedChanged.emit(speeds.get(index, 700))

    def set_playing(self, playing: bool) -> None:
        self._is_playing = playing
        self.btn_play.setText("⏸" if playing else "▶")

    def set_clock(self, color: chess.Color, ms: int | None) -> None:
        widget = self.top_player if self._is_top(color) else self.bottom_player
        widget.set_clock_ms(ms)

    def set_active_clock(self, color: chess.Color | None) -> None:
        self.top_player.set_active(color is not None and self._is_top(color))
        self.bottom_player.set_active(color is not None and not self._is_top(color))

    def _is_top(self, color: chess.Color) -> bool:
        return color != self.board.orientation

    def set_players(self, white_name: str, black_name: str) -> None:
        bottom, top = self._bottom_top_names(white_name, black_name)
        self.bottom_player.set_player(bottom)
        self.top_player.set_player(top)

    def _bottom_top_names(self, white: str, black: str) -> tuple[str, str]:
        if self.board.orientation == chess.WHITE:
            return white, black
        return black, white

    def update_orientation_widgets(self, white_name: str, black_name: str) -> None:
        bottom, top = self._bottom_top_names(white_name, black_name)
        self.bottom_player.set_player(bottom)
        self.top_player.set_player(top)
        self.eval_bar.set_flipped(self.board.orientation == chess.BLACK)

    def set_state(self, state: GameState) -> None:
        self.board.set_state(state)
        captured_white, captured_black, adv = compute_captured(state.board)
        # bottom player captures the other side's pieces
        if self.board.orientation == chess.WHITE:
            self.bottom_captured.set_captured(captured_white, adv)
            self.top_captured.set_captured(captured_black, -adv)
        else:
            self.bottom_captured.set_captured(captured_black, -adv)
            self.top_captured.set_captured(captured_white, adv)

    def set_analysis(self, analysis: AnalysisResult | None) -> None:
        self.eval_bar.set_analysis(analysis)
        self.board.navigation.set_analysis(analysis)
        self.board.update()

    def set_last_move(self, uci: str | None) -> None:
        if uci and len(uci) >= 4:
            self.board.navigation.set_last_move(uci[:2], uci[2:4])
        else:
            self.board.navigation.set_last_move(None, None)
        self.board.update()


class MoveListPanel(QtWidgets.QWidget):
    """Left panel: move list, book/engine annotation toggle, variation info."""

    plySelected = QtCore.Signal(int)
    addVariationRequested = QtCore.Signal()
    annotateRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Moves & Variations")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        layout.addWidget(title)
        self.header = QtWidgets.QLabel("Main line")
        self.header.setStyleSheet("color:#9fb0c7;")
        layout.addWidget(self.header)
        self.moves = MoveListWidget()
        layout.addWidget(self.moves, 1)
        self.note_label = QtWidgets.QLabel("")
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet("color:#c9d1d9;")
        layout.addWidget(self.note_label)
        btn_row = QtWidgets.QHBoxLayout()
        self.variation_button = QtWidgets.QPushButton("New Variation")
        self.annotate_button = QtWidgets.QPushButton("Annotate")
        btn_row.addWidget(self.variation_button)
        btn_row.addWidget(self.annotate_button)
        layout.addLayout(btn_row)
        self.moves.plySelected.connect(self.plySelected.emit)
        self.variation_button.clicked.connect(self.addVariationRequested.emit)
        self.annotate_button.clicked.connect(self.annotateRequested.emit)

    def set_moves(
        self,
        moves_san: list[str],
        analyses: list[MoveAnalysis] | None = None,
        start_fullmove: int = 1,
        start_turn_white: bool = True,
    ) -> None:
        self.moves.set_moves(moves_san, analyses, start_fullmove, start_turn_white)

    def select_ply(self, ply: int) -> None:
        self.moves.select_ply(ply)

    def set_note(self, text: str) -> None:
        self.note_label.setText(text)
