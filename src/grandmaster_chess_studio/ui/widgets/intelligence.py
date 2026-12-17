"""Chess Intelligence UI widgets: repertoire prep, position research, personal
coach, engine comparison/tournament, and endgame intelligence."""

from __future__ import annotations

from typing import Any

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.endgame import assess_endgame, explain_position
from ...core.opening_prep import OpeningPreparation, Repertoire
from ...data.research import (
    find_similar_positions,
    head_to_head,
    search_games_advanced,
)


class RepertoirePrepWidget(QtWidgets.QWidget):
    """Build and practise personal opening repertoires."""

    startPractice = QtCore.Signal(object)  # Repertoire
    loadLine = QtCore.Signal(list)  # UCI moves

    def __init__(self, preparation: OpeningPreparation, parent=None) -> None:
        super().__init__(parent)
        self.prep = preparation
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Opening Preparation")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(title)
        self.rep_combo = QtWidgets.QComboBox()
        layout.addWidget(self.rep_combo)
        row = QtWidgets.QHBoxLayout()
        self.new_name = QtWidgets.QLineEdit()
        self.new_name.setPlaceholderText("New repertoire name…")
        self.side_combo = QtWidgets.QComboBox()
        self.side_combo.addItems(["White", "Black"])
        self.create_btn = QtWidgets.QPushButton("Create")
        row.addWidget(self.new_name, 1)
        row.addWidget(self.side_combo)
        row.addWidget(self.create_btn)
        layout.addLayout(row)
        row2 = QtWidgets.QHBoxLayout()
        self.opening_combo = QtWidgets.QComboBox()
        for info in self.prep.book.all_openings():
            self.opening_combo.addItem(f"{info.eco} — {info.name}", info.name)
        self.add_opening_btn = QtWidgets.QPushButton("Add to repertoire")
        row2.addWidget(self.opening_combo, 1)
        row2.addWidget(self.add_opening_btn)
        layout.addLayout(row2)
        self.lines_list = QtWidgets.QListWidget()
        layout.addWidget(self.lines_list, 1)
        row3 = QtWidgets.QHBoxLayout()
        self.practice_btn = QtWidgets.QPushButton("Practice repertoire")
        self.practice_btn.setProperty("accent", True)
        self.load_btn = QtWidgets.QPushButton("Load line on board")
        row3.addWidget(self.practice_btn)
        row3.addWidget(self.load_btn)
        layout.addLayout(row3)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color:#9fb0c7;")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.create_btn.clicked.connect(self._create)
        self.add_opening_btn.clicked.connect(self._add_opening)
        self.practice_btn.clicked.connect(self._practice)
        self.load_btn.clicked.connect(self._load_line)
        self.rep_combo.currentIndexChanged.connect(self._refresh)
        self._repertoires: list[dict[str, Any]] = []
        self.refresh()

    def refresh(self) -> None:
        self._repertoires = self.prep.list_repertoires()
        current = self.rep_combo.currentIndex()
        self.rep_combo.blockSignals(True)
        self.rep_combo.clear()
        for rep in self._repertoires:
            self.rep_combo.addItem(
                f"{rep['name']} ({rep['side']}, {rep['size']} moves)", rep["id"]
            )
        self.rep_combo.blockSignals(False)
        if self._repertoires:
            self.rep_combo.setCurrentIndex(
                min(max(0, current), len(self._repertoires) - 1)
            )
        self._refresh()

    def _selected_id(self) -> int | None:
        data = self.rep_combo.currentData()
        return int(data) if data is not None else None

    def _refresh(self) -> None:
        self.lines_list.clear()
        rep_id = self._selected_id()
        if rep_id is None:
            self.status.setText("Create a repertoire, then add openings to it.")
            return
        rep = self.prep.load_repertoire(rep_id)
        if rep is None:
            return
        for line in rep.lines():
            self.lines_list.addItem(" ".join(line))
        self.status.setText(f"{len(rep.lines())} line(s) in repertoire #{rep_id}.")

    def _create(self) -> None:
        name = self.new_name.text().strip()
        if not name:
            return
        side = self.side_combo.currentText().lower()
        rep = self.prep.create_repertoire(name, side)
        if self.prep.database is not None:
            rep.id = self.prep.database.create_repertoire(name, side)
        self.new_name.clear()
        self.refresh()

    def _add_opening(self) -> None:
        rep_id = self._selected_id()
        if rep_id is None:
            self.status.setText("Create a repertoire first.")
            return
        rep = self.prep.load_repertoire(rep_id)
        if rep is None:
            return
        opening_name = self.opening_combo.currentData()
        if self.prep.add_opening_to_repertoire(rep, opening_name):
            self.prep.save_repertoire(rep)
            self.refresh()
            self.status.setText(f"Added {opening_name} to the repertoire.")
        else:
            self.status.setText("Opening not found in the built-in book.")

    def _practice(self) -> None:
        rep_id = self._selected_id()
        if rep_id is None:
            return
        rep = self.prep.load_repertoire(rep_id)
        if rep is not None:
            self.startPractice.emit(rep)

    def _load_line(self) -> None:
        item = self.lines_list.currentItem()
        if item is None:
            return
        moves = item.text().split()
        if moves:
            self.loadLine.emit(moves)


class PositionSearchWidget(QtWidgets.QWidget):
    """Search the local database by position similarity, player, opening."""

    gameSelected = QtCore.Signal(int)

    def __init__(self, database, parent=None) -> None:
        super().__init__(parent)
        self.database = database
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Database Research")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(title)
        form = QtWidgets.QFormLayout()
        self.player = QtWidgets.QLineEdit()
        self.player.setPlaceholderText("Player or opponent…")
        self.opening = QtWidgets.QLineEdit()
        self.opening.setPlaceholderText("Opening name…")
        self.result = QtWidgets.QComboBox()
        self.result.addItems(["Any", "1-0", "0-1", "1/2-1/2"])
        form.addRow("Player:", self.player)
        form.addRow("Opening:", self.opening)
        form.addRow("Result:", self.result)
        layout.addLayout(form)
        row = QtWidgets.QHBoxLayout()
        self.search_btn = QtWidgets.QPushButton("Search games")
        self.similar_btn = QtWidgets.QPushButton("Similar positions")
        row.addWidget(self.search_btn)
        row.addWidget(self.similar_btn)
        layout.addLayout(row)
        self.h2h = QtWidgets.QLineEdit()
        self.h2h.setPlaceholderText(
            "Head-to-head: Player A vs Player B (comma separated)"
        )
        layout.addWidget(self.h2h)
        self.h2h_btn = QtWidgets.QPushButton("Compare players")
        layout.addWidget(self.h2h_btn)
        self.results = QtWidgets.QListWidget()
        layout.addWidget(self.results, 1)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color:#9fb0c7;")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.search_btn.clicked.connect(self._search_games)
        self.similar_btn.clicked.connect(self._search_similar)
        self.h2h_btn.clicked.connect(self._head_to_head)
        self.results.itemDoubleClicked.connect(self._open_game)
        self._pending_game_ids: list[int] = []

    def _search_games(self) -> None:
        result = self.result.currentText()
        games = search_games_advanced(
            self.database,
            player=self.player.text().strip(),
            opening=self.opening.text().strip(),
            result="" if result == "Any" else result,
            limit=200,
        )
        self.results.clear()
        self._pending_game_ids = []
        for g in games:
            self.results.addItem(
                f"#{g.id}  {g.white} {g.result} {g.black}  [{g.eco}] {g.opening}  {g.date}"
            )
            self._pending_game_ids.append(g.id)
        self.status.setText(f"{len(games)} game(s) found.")

    def _search_similar(self) -> None:
        fen = self._current_fen()
        if not fen:
            self.status.setText("No current position to compare against.")
            return
        matches = find_similar_positions(self.database, fen, limit=30, max_distance=20)
        self.results.clear()
        self._pending_game_ids = []
        for m in matches:
            self.results.addItem(
                f"#{m.game_id}  dist {m.distance}  ({m.similarity * 100:.0f}%)  "
                f"{m.white} {m.result} {m.black}  [{m.opening}]"
            )
            self._pending_game_ids.append(m.game_id)
        self.status.setText(f"{len(matches)} similar position(s) found.")

    def _head_to_head(self) -> None:
        text = self.h2h.text()
        if "," not in text:
            self.status.setText("Enter two player names separated by a comma.")
            return
        a, b = [p.strip() for p in text.split(",", 1)]
        stats = head_to_head(self.database, a, b)
        self.status.setText(
            f"{a} vs {b}: {stats['games']} games — {a} wins {stats['a_wins']}, "
            f"{b} wins {stats['b_wins']}, draws {stats['draws']}."
        )

    def _open_game(self, item: QtWidgets.QListWidgetItem) -> None:
        row = self.results.row(item)
        if 0 <= row < len(self._pending_game_ids):
            self.gameSelected.emit(self._pending_game_ids[row])

    def _current_fen(self) -> str:
        parent = self.window()
        board_getter = getattr(parent, "_state", None)
        if callable(board_getter):
            try:
                return board_getter().fen
            except Exception:
                return ""
        return ""


class PersonalCoachWidget(QtWidgets.QWidget):
    """Personal coach: weakness report, study plan and personalized exercises."""

    exerciseSelected = QtCore.Signal(object)

    def __init__(self, coach, parent=None) -> None:
        super().__init__(parent)
        self.coach = coach
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Personal Coach")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(title)
        btn_row = QtWidgets.QHBoxLayout()
        self.analyse_btn = QtWidgets.QPushButton("Analyse my games")
        self.plan_btn = QtWidgets.QPushButton("Build study plan")
        self.exercises_btn = QtWidgets.QPushButton("Generate exercises")
        btn_row.addWidget(self.analyse_btn)
        btn_row.addWidget(self.plan_btn)
        btn_row.addWidget(self.exercises_btn)
        layout.addLayout(btn_row)
        self.report = QtWidgets.QTextBrowser()
        self.report.setMinimumHeight(120)
        layout.addWidget(self.report, 1)
        self.exercises = QtWidgets.QListWidget()
        layout.addWidget(self.exercises, 1)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color:#9fb0c7;")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.analyse_btn.clicked.connect(self._analyse)
        self.plan_btn.clicked.connect(self._plan)
        self.exercises_btn.clicked.connect(self._exercises)
        self.exercises.itemDoubleClicked.connect(self._select_exercise)
        self._exercise_items: list[Any] = []

    def _analyse(self) -> None:
        report = self.coach.detect_weaknesses()
        self.report.setHtml(
            "<p><b>Weakness report</b></p><p>"
            + report.to_text().replace("\n", "<br>")
            + "</p>"
        )
        self.status.setText(
            "Analysis complete. Build a study plan to get recommendations."
        )

    def _plan(self) -> None:
        plan = self.coach.build_plan()
        text = plan.to_text().replace("\n", "<br>")
        self.report.setHtml(f"<p><b>Improvement Plan</b></p><p>{text}</p>")
        self.status.setText(plan.summary)

    def _exercises(self) -> None:
        exercises = self.coach.generate_exercises(limit=20)
        self._exercise_items = exercises
        self.exercises.clear()
        for ex in exercises:
            self.exercises.addItem(f"[{ex.source}] {ex.theme} — {ex.description}")
        self.status.setText(
            f"{len(exercises)} exercise(s) ready — double-click to practise."
        )

    def _select_exercise(self, item: QtWidgets.QListWidgetItem) -> None:
        row = self.exercises.row(item)
        if 0 <= row < len(self._exercise_items):
            self.exerciseSelected.emit(self._exercise_items[row])


class EndgameCoachWidget(QtWidgets.QWidget):
    """Endgame intelligence: family, themes, plans and theory for current position."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Endgame Intelligence")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(title)
        self.text = QtWidgets.QTextBrowser()
        layout.addWidget(self.text, 1)
        self.refresh_btn = QtWidgets.QPushButton("Analyse current position")
        layout.addWidget(self.refresh_btn)
        self.refresh_btn.clicked.connect(self.refresh)
        self._fen_provider = None

    def set_fen_provider(self, provider) -> None:
        self._fen_provider = provider

    def refresh(self) -> None:
        fen = None
        if self._fen_provider is not None:
            try:
                fen = self._fen_provider()
            except Exception:
                fen = None
        if not fen:
            return
        from ...core.board_state import GameState

        assessment = assess_endgame(GameState(fen=fen))
        html = [f"<h4>{assessment.family}</h4>"]
        html.append(f"<p><b>Material:</b> {assessment.material_key}</p>")
        if assessment.themes:
            html.append("<p><b>Themes:</b> " + ", ".join(assessment.themes) + "</p>")
        if assessment.plans:
            html.append(
                "<p><b>Plans:</b></p><ul>"
                + "".join(f"<li>{p}</li>" for p in assessment.plans)
                + "</ul>"
            )
        if assessment.tactics:
            html.append(
                "<p><b>Tactics:</b></p><ul>"
                + "".join(f"<li>{t}</li>" for t in assessment.tactics)
                + "</ul>"
            )
        html.append(f"<p><b>Theory:</b> {assessment.theory}</p>")
        html.append(
            f"<p style='color:#9fb0c7'>{explain_position(GameState(fen=fen))}</p>"
        )
        self.text.setHtml("".join(html))


class EngineCompareWidget(QtWidgets.QWidget):
    """Compare engines on the current position and run mini tournaments."""

    def __init__(self, engine_factory=None, parent=None) -> None:
        super().__init__(parent)
        self.engine_factory = engine_factory
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("Engine Compare & Tournament")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(title)
        self.depth_spin = QtWidgets.QSpinBox()
        self.depth_spin.setRange(2, 20)
        self.depth_spin.setValue(8)
        self.time_spin = QtWidgets.QSpinBox()
        self.time_spin.setRange(100, 10000)
        self.time_spin.setValue(400)
        self.time_spin.setSuffix(" ms")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Depth"))
        row.addWidget(self.depth_spin)
        row.addWidget(QtWidgets.QLabel("Time"))
        row.addWidget(self.time_spin)
        layout.addLayout(row)
        self.compare_btn = QtWidgets.QPushButton("Compare engines on current position")
        self.tournament_btn = QtWidgets.QPushButton("Run mini-tournament (4 plies)")
        layout.addWidget(self.compare_btn)
        layout.addWidget(self.tournament_btn)
        self.output = QtWidgets.QTextBrowser()
        layout.addWidget(self.output, 1)
        self.compare_btn.clicked.connect(self._compare)
        self.tournament_btn.clicked.connect(self._tournament)

    def _providers(self):
        from ...core.engine_compare import InternalEngineProvider, StockfishProvider

        providers = [
            InternalEngineProvider(
                depth=self.depth_spin.value(), time_ms=self.time_spin.value()
            )
        ]
        try:
            sf = StockfishProvider(
                depth=self.depth_spin.value(), time_ms=self.time_spin.value()
            )
            if sf.available:
                providers.insert(0, sf)
        except Exception:
            pass
        return providers

    def _compare(self) -> None:
        from ...core.engine_compare import compare_engines
        from ...core.board_state import GameState

        parent = self.window()
        state = None
        state_getter = getattr(parent, "_state", None)
        if callable(state_getter):
            try:
                state = state_getter()
            except Exception:
                state = None
        state = state or GameState()
        results = compare_engines(
            self._providers(),
            state,
            depth=self.depth_spin.value(),
            time_ms=self.time_spin.value(),
        )
        rows = "".join(
            f"<tr><td style='padding-right:10px'><b>{r.engine}</b></td>"
            f"<td>{r.best_move}</td><td>{r.score_text}</td><td>{r.elapsed_ms} ms</td></tr>"
            for r in results
        )
        self.output.setHtml("<table>" + rows + "</table>")

    def _tournament(self) -> None:
        from ...core.engine_compare import run_tournament

        providers = self._providers()
        if len(providers) < 2:
            self.output.setHtml(
                "<p>At least two engines are needed (Stockfish + internal).</p>"
            )
            return
        result = run_tournament(
            providers,
            rounds=1,
            max_plies=4,
            depth=min(3, self.depth_spin.value()),
            time_ms=min(150, self.time_spin.value()),
        )
        rows = "".join(
            f"<tr><td><b>{s['engine']}</b></td><td>{s['games']}</td><td>{s['wins']}</td>"
            f"<td>{s['draws']}</td><td>{s['losses']}</td><td>{s['points']}</td></tr>"
            for s in result.standings
        )
        self.output.setHtml("<p>Standings:</p><table>" + rows + "</table>")
