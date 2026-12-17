"""Side-bar widgets: evaluation bar, move list, clocks, engine/opening/captured panels,
evaluation graph and review timeline."""

from __future__ import annotations

from typing import Any

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.board_state import GameState
from ...models import AnalysisResult, GameReview, MoveAnalysis
from ..themes import CLASSIFICATION_COLORS, CLASSIFICATION_ICONS
from ..pieces import PieceRenderer


def format_clock(ms: int) -> str:
    if ms < 0:
        ms = 0
    total_seconds = ms // 1000
    minutes = total_seconds // 60
    seconds = total_seconds % 60
    if minutes >= 60:
        hours = minutes // 60
        minutes = minutes % 60
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    if minutes == 0 and ms < 10_000:
        tenths = (ms % 1000) // 100
        return f"0:{seconds:02d}.{tenths}"
    return f"{minutes}:{seconds:02d}"


class EvaluationBar(QtWidgets.QWidget):
    """Vertical evaluation bar (white share grows from the bottom)."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(26)
        self.setMaximumWidth(34)
        self.setMinimumHeight(280)
        self._white_share = 0.5
        self._score_cp = 0
        self._mate: int | None = None
        self._flipped = False

    def set_flipped(self, flipped: bool) -> None:
        self._flipped = flipped
        self.update()

    def set_analysis(self, analysis: AnalysisResult | None) -> None:
        if analysis is None or analysis.best_line is None:
            self._white_share = 0.5
            self._score_cp = 0
            self._mate = None
            self.update()
            return
        line = analysis.best_line
        if line.mate is not None:
            self._mate = line.mate
            self._score_cp = 10000 if line.mate > 0 else -10000
            share = 1.0 if line.mate > 0 else 0.0
        else:
            cp = line.score_cp or 0
            self._score_cp = cp
            self._mate = None
            # Sigmoid mapping: 0cp -> 0.5, 300cp -> ~0.73, 600cp -> ~0.88
            import math

            share = 1.0 / (1.0 + math.exp(-cp / 320.0))
            share = max(0.04, min(0.96, share))
        if self._flipped:
            share = 1.0 - share
        self._white_share = share
        self.update()

    def set_cp(self, cp: int | None, mate: int | None = None) -> None:
        if mate is not None:
            self.set_analysis(
                AnalysisResult(
                    fen="", side_to_move="white", lines=[_make_line(cp, mate)]
                )
            )
        else:
            if cp is None:
                self._white_share = 0.5
            else:
                import math

                self._white_share = max(
                    0.04, min(0.96, 1.0 / (1.0 + math.exp(-cp / 320.0)))
                )
            self._score_cp = cp or 0
            self._mate = None
            self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(2, 2, -2, -2)
        painter.setPen(QtGui.QPen(QtGui.QColor("#334155"), 1))
        painter.setBrush(QtGui.QColor("#262a31"))
        painter.drawRoundedRect(rect, 5, 5)
        # White share (bottom)
        top_color = (
            QtGui.QColor("#e6edf3") if not self._flipped else QtGui.QColor("#0f141b")
        )
        bottom_color = (
            QtGui.QColor("#0f141b") if not self._flipped else QtGui.QColor("#e6edf3")
        )
        # Draw from top (white) down to share line
        split_y = rect.top() + rect.height() * (1.0 - self._white_share)
        painter.setClipRect(rect)
        painter.fillRect(
            QtCore.QRectF(
                rect.left(), rect.top(), rect.width(), max(0, split_y - rect.top())
            ),
            QtGui.QColor("#0f141b"),
        )
        painter.fillRect(
            QtCore.QRectF(
                rect.left(), split_y, rect.width(), max(0, rect.bottom() - split_y)
            ),
            QtGui.QColor("#e6edf3"),
        )
        painter.setClipping(False)
        # Score text rotated
        painter.save()
        painter.setPen(QtGui.QColor("#9fb0c7"))
        font = QtGui.QFont("Segoe UI", 8)
        font.setBold(True)
        painter.setFont(font)
        if self._mate is not None:
            text = f"M{abs(self._mate)}"
        else:
            text = f"{self._score_cp / 100:+.1f}"
        painter.translate(rect.center())
        painter.rotate(-90)
        painter.drawText(
            QtCore.QRectF(-40, -10, 80, 20), QtCore.Qt.AlignmentFlag.AlignCenter, text
        )
        painter.restore()
        painter.end()

    def _white_share_for(self, cp: int) -> float:
        return self._white_share


def _make_line(cp: int | None, mate: int | None):
    from ...models import EngineLine

    return EngineLine(multipv=1, depth=0, score_cp=cp, mate=mate, pv=[])


class PlayerClockWidget(QtWidgets.QFrame):
    """Player name + clock badge; highlights the active side."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("clockWidget")
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        self.name_label = QtWidgets.QLabel("Player")
        self.name_label.setStyleSheet("font-weight:600;font-size:13px;")
        self.rating_label = QtWidgets.QLabel("")
        self.rating_label.setStyleSheet("color:#9fb0c7;")
        self.clock_label = QtWidgets.QLabel("10:00")
        self.clock_label.setStyleSheet(
            "font-size:16px;font-weight:700;background:#0f141b;"
            "border-radius:5px;padding:2px 8px;"
        )
        self.captured_label = QtWidgets.QLabel("")
        self.captured_label.setStyleSheet("color:#9fb0c7;")
        layout.addWidget(self.name_label)
        layout.addWidget(self.rating_label)
        layout.addStretch(1)
        layout.addWidget(self.captured_label)
        layout.addWidget(self.clock_label)
        self._active = False
        self._low_time = False
        self._apply_style()

    def set_player(self, name: str, rating: str = "") -> None:
        self.name_label.setText(name)
        self.rating_label.setText(rating)

    def set_clock_ms(self, ms: int | None) -> None:
        if ms is None:
            self.clock_label.setText("∞")
            self.clock_label.setVisible(False)
            return
        self.clock_label.setVisible(True)
        self.clock_label.setText(format_clock(ms))
        low = 0 < ms <= 20_000
        if low != self._low_time:
            self._low_time = low
            self._apply_style()

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self._apply_style()

    def set_captured(self, text: str) -> None:
        self.captured_label.setText(text)

    def _apply_style(self) -> None:
        border = "1px solid #3b82f6" if self._active else "1px solid #2b3440"
        bg = "#1c2736" if self._active else "#151b23"
        self.setStyleSheet(
            f"#clockWidget {{ background:{bg}; border:{border}; border-radius:8px; }}"
        )
        if self._low_time:
            self.clock_label.setStyleSheet(
                "font-size:16px;font-weight:700;background:#e04b3a;color:white;border-radius:5px;padding:2px 8px;"
            )
        else:
            self.clock_label.setStyleSheet(
                "font-size:16px;font-weight:700;background:#0f141b;border-radius:5px;padding:2px 8px;"
            )


class EvaluationGraph(QtWidgets.QWidget):
    """White-perspective evaluation graph with click-to-seek."""

    seekRequested = QtCore.Signal(int)  # ply (1-based)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(90)
        self.setMaximumHeight(150)
        self._values: list[int | None] = []
        self._current_ply = 0
        self.setMouseTracking(True)

    def set_values(self, values: list[int | None], current_ply: int = 0) -> None:
        self._values = list(values)
        self._current_ply = current_ply
        self.update()

    def set_current_ply(self, ply: int) -> None:
        self._current_ply = ply
        self.update()

    def _clamp(self, cp: int | None) -> float:
        if cp is None:
            return 0.0
        # Compress using tanh to keep mates visible.
        import math

        return math.tanh(max(-1500, min(1500, cp)) / 700.0)

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.fillRect(rect, QtGui.QColor("#0f141b"))
        mid_y = rect.center().y()
        painter.setPen(
            QtGui.QPen(QtGui.QColor("#2b3440"), 1, QtCore.Qt.PenStyle.DashLine)
        )
        painter.drawLine(rect.left(), mid_y, rect.right(), mid_y)
        n = len(self._values)
        if n >= 2:
            step = rect.width() / max(1, n - 1)
            # Fill polygon split by the midline in a single tinted area.
            points: list[QtCore.QPointF] = [QtCore.QPointF(rect.left(), mid_y)]
            for i, v in enumerate(self._values):
                norm = self._clamp(v)
                x = rect.left() + i * step
                y = mid_y - norm * (rect.height() / 2 - 4)
                points.append(QtCore.QPointF(x, y))
            points.append(QtCore.QPointF(rect.right(), mid_y))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor("#e6edf3"))
            painter.setOpacity(0.85)
            painter.drawPolygon(QtGui.QPolygonF(points))
            painter.setOpacity(1.0)
            painter.setBrush(QtGui.QColor("#0f141b"))
            inverse = [QtCore.QPointF(rect.left(), mid_y)]
            for i, v in enumerate(self._values):
                norm = self._clamp(v)
                x = rect.left() + i * step
                y = mid_y - norm * (rect.height() / 2 - 4)
                inverse.append(QtCore.QPointF(x, y))
            inverse.append(QtCore.QPointF(rect.right(), mid_y))
            # Only cover the dark portion (most negative values) to simulate two-color graph
            dark_points = [
                QtCore.QPointF(rect.left(), rect.bottom()),
                QtCore.QPointF(rect.left(), mid_y),
            ]
            for i, v in enumerate(self._values):
                norm = self._clamp(v)
                x = rect.left() + i * step
                y = mid_y - norm * (rect.height() / 2 - 4)
                dark_points.append(QtCore.QPointF(x, y))
            dark_points += [
                QtCore.QPointF(rect.right(), mid_y),
                QtCore.QPointF(rect.right(), rect.bottom()),
            ]
            painter.setBrush(QtGui.QColor("#0f141b"))
            painter.drawPolygon(QtGui.QPolygonF(dark_points))
            painter.setPen(QtGui.QPen(QtGui.QColor("#58a6ff"), 1.4))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            line_points = [QtCore.QPointF(rect.left(), mid_y)]
            for i, v in enumerate(self._values):
                norm = self._clamp(v)
                x = rect.left() + i * step
                y = mid_y - norm * (rect.height() / 2 - 4)
                line_points.append(QtCore.QPointF(x, y))
            line_points.append(QtCore.QPointF(rect.right(), mid_y))
            painter.drawPolyline(QtGui.QPolygonF(line_points))
            # Current ply cursor
            if 1 <= self._current_ply <= n:
                cx = rect.left() + (self._current_ply - 1) * step
                painter.setPen(QtGui.QPen(QtGui.QColor("#f2b134"), 2))
                painter.drawLine(
                    QtCore.QPointF(cx, rect.top()), QtCore.QPointF(cx, rect.bottom())
                )
        else:
            painter.setPen(QtGui.QColor("#6b7280"))
            painter.drawText(
                rect,
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "Evaluation graph appears after analysis",
            )
        painter.end()

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        n = len(self._values)
        if n == 0:
            return
        rect = self.rect()
        x = event.position().x()
        ply = int(round((x - rect.left()) / max(1, (rect.width() - 2)) * (n - 1))) + 1
        self.seekRequested.emit(max(1, min(n, ply)))


class MoveListWidget(QtWidgets.QListWidget):
    """Move table with classification icons, clicks for jumping and variation support."""

    plySelected = QtCore.Signal(int)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlternatingRowColors(False)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.setFont(QtGui.QFont("Consolas", 10))
        self.setStyleSheet(
            "QListWidget::item { padding: 2px 4px; } "
            "QListWidget::item:selected { background:#1f6feb; color:white; }"
        )
        self._plies: list[int] = []
        self.itemClicked.connect(self._on_item_clicked)

    def set_moves(
        self,
        moves_san: list[str],
        analyses: list[MoveAnalysis] | None = None,
        start_fullmove: int = 1,
        start_turn_white: bool = True,
    ) -> None:
        self.clear()
        self._plies = []
        analyses_by_ply = {a.ply: a for a in (analyses or [])}
        # Build tokens: move number + white move + black move on one row.
        row: QtWidgets.QListWidgetItem | None = None
        ply = 0
        move_no = start_fullmove
        turn_white = start_turn_white
        for san in moves_san:
            ply += 1
            if turn_white:
                row = QtWidgets.QListWidgetItem()
                row.setData(QtCore.Qt.ItemDataRole.UserRole, ("row", ply))
                self.addItem(row)
                self._plies.append(ply)
                text = f"{move_no:>3}. {san}"
            else:
                if row is None:
                    row = QtWidgets.QListWidgetItem()
                    row.setData(QtCore.Qt.ItemDataRole.UserRole, ("row", ply))
                    self.addItem(row)
                    self._plies.append(ply)
                    text = f"     ... {san}"
                else:
                    text = row.text() + f"   {san}"
            analysis = analyses_by_ply.get(ply)
            if analysis is not None and analysis.classification.value:
                cls = analysis.classification.value
                icon = CLASSIFICATION_ICONS.get(cls, "")
                color = CLASSIFICATION_COLORS.get(cls, "#e6edf3")
                rich = self._render_html(text, san, icon, color)
            else:
                rich = self._render_plain(text, san)
            if turn_white:
                row.setText(rich)
            else:
                row.setText(rich)
            if turn_white:
                move_no += 1
            turn_white = not turn_white

    def _render_plain(self, text: str, san: str) -> str:
        return f"<span style='color:#c9d1d9'>{text}</span>"

    def _render_html(self, text: str, san: str, icon: str, color: str) -> str:
        idx = text.rfind(san)
        if idx < 0:
            return f"<span style='color:#c9d1d9'>{text}</span>"
        prefix = text[:idx]
        return (
            f"<span style='color:#8b98a5'>{prefix}</span>"
            f"<span style='color:#e6edf3;font-weight:600'>{san}</span>"
            f" <span style='color:{color};font-weight:700'>{icon}</span>"
        )

    def _on_item_clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        data = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if data:
            self.plySelected.emit(int(data[1]))

    def select_ply(self, ply: int) -> None:
        for row in range(self.count()):
            item = self.item(row)
            data = item.data(QtCore.Qt.ItemDataRole.UserRole)
            if not data:
                continue
            row_ply = int(data[1])
            next_ply = row_ply + (1 if self.count() > row + 1 else 0)
            item.setBackground(QtGui.QBrush(QtCore.Qt.BrushStyle.NoBrush))
        # Highlight the row containing the ply.
        target_row = None
        for row in range(self.count()):
            item = self.item(row)
            data = item.data(QtCore.Qt.ItemDataRole.UserRole)
            if data and int(data[1]) == ply:
                target_row = row
                break
        if target_row is None and ply > 0:
            # Try row containing ply-1 (when ply is the black move of a row)
            for row in range(self.count()):
                item = self.item(row)
                data = item.data(QtCore.Qt.ItemDataRole.UserRole)
                if data and int(data[1]) == ply - 1:
                    target_row = row
                    break
        if target_row is not None:
            self.setCurrentRow(target_row)
            self.scrollToItem(self.item(target_row))
        else:
            self.clearSelection()


class EnginePanel(QtWidgets.QWidget):
    """MultiPV engine output: depth, score, nodes, NPS and PV lines."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.header = QtWidgets.QLabel("Waiting for analysis…")
        self.header.setStyleSheet("color:#9fb0c7;font-weight:600;")
        self.header.setWordWrap(True)
        layout.addWidget(self.header)
        self.lines = QtWidgets.QTextBrowser()
        self.lines.setOpenExternalLinks(False)
        self.lines.setStyleSheet("font-family:'Consolas','Segoe UI';font-size:11px;")
        layout.addWidget(self.lines, 1)
        self.source_label = QtWidgets.QLabel("Engine: —")
        self.source_label.setStyleSheet("color:#6b7280;")
        layout.addWidget(self.source_label)
        self._last_result: AnalysisResult | None = None

    def set_result(self, result: AnalysisResult | None) -> None:
        self._last_result = result
        if result is None:
            self.header.setText("Waiting for analysis…")
            self.lines.setHtml("")
            return
        depth = result.depth
        nodes = result.nodes
        nps = result.nps
        source = result.source.title()
        self.header.setText(
            f"Depth {depth}   •   {nodes:,} nodes   •   {nps:,} nps   •   {result.elapsed_ms} ms"
        )
        rows: list[str] = []
        for line in result.lines:
            ln = line.multipv
            score = line.white_score_text()
            pv = " ".join(line.pv[:12]) if line.pv else "—"
            rows.append(
                f"<tr><td style='color:#9fb0c7;padding-right:6px;'>#{ln}</td>"
                f"<td style='color:#7ee787;font-weight:600;padding-right:8px;'>{score}</td>"
                f"<td style='color:#c9d1d9;'>{pv}</td></tr>"
            )
        if not rows:
            html = "<span style='color:#6b7280'>No engine lines yet — set a position and press Analyze.</span>"
        else:
            html = (
                "<table cellspacing='0' cellpadding='2'>" + "".join(rows) + "</table>"
            )
        if result.evaluation is not None and result.evaluation.explanations:
            notes = "<br>".join(
                f"• {line}" for line in result.evaluation.explanations[:5]
            )
            html += f"<hr style='border-color:#2b3440;'><span style='color:#9fb0c7'>{notes}</span>"
        self.lines.setHtml(html)
        self.source_label.setText(f"Engine: {source}")

    def set_progress(self, result: AnalysisResult) -> None:
        self.set_result(result)


class OpeningPanel(QtWidgets.QWidget):
    """Shows current opening name, ECO, plans, ideas, stats and book moves."""

    openingSelected = QtCore.Signal(str)  # SAN move suggestion clicked

    def __init__(
        self, opening_book=None, parent: QtWidgets.QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.opening_book = opening_book
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.title = QtWidgets.QLabel("Out of book")
        self.title.setStyleSheet("font-size:15px;font-weight:700;")
        self.title.setWordWrap(True)
        self.eco = QtWidgets.QLabel("")
        self.eco.setStyleSheet("color:#7ee787;font-weight:600;")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.title, 1)
        top.addWidget(self.eco)
        layout.addLayout(top)
        self.variation = QtWidgets.QLabel("")
        self.variation.setStyleSheet("color:#9fb0c7;")
        self.variation.setWordWrap(True)
        layout.addWidget(self.variation)
        self.stats_text = QtWidgets.QLabel("")
        self.stats_text.setStyleSheet("color:#c9d1d9;")
        self.stats_text.setWordWrap(True)
        layout.addWidget(self.stats_text)
        self.stats_bar = QtWidgets.QProgressBar()
        self.stats_bar.setRange(0, 100)
        self.stats_bar.setTextVisible(False)
        layout.addWidget(self.stats_bar)
        self.browser = QtWidgets.QTextBrowser()
        self.browser.setOpenLinks(False)
        layout.addWidget(self.browser, 1)
        self.book_moves_label = QtWidgets.QLabel("Popular continuations")
        self.book_moves_label.setStyleSheet(
            "color:#9fb0c7;font-weight:600;margin-top:4px;"
        )
        layout.addWidget(self.book_moves_label)
        self.book_moves = QtWidgets.QListWidget()
        self.book_moves.setMaximumHeight(110)
        self.book_moves.itemClicked.connect(self._on_move_clicked)
        layout.addWidget(self.book_moves)

    def set_opening(
        self,
        opening: dict[str, Any] | None,
        book_moves: list[dict[str, Any]] | None = None,
    ) -> None:
        if opening is None:
            self.title.setText("Out of book")
            self.eco.setText("")
            self.variation.setText(
                "Play or load a known opening line to see plans and statistics."
            )
            self.stats_text.setText("")
            self.stats_bar.setValue(0)
            self.browser.setHtml("")
        else:
            self.title.setText(str(opening.get("name", "Opening")))
            self.eco.setText(str(opening.get("eco", "")))
            variation = opening.get("variation", "")
            family = opening.get("family", "")
            self.variation.setText(f"{family} — {variation}" if family else variation)
            stats = opening.get("stats", {}) or {}
            if isinstance(stats, dict):
                ww = float(stats.get("white_win", 50.0))
                dr = float(stats.get("draw", 30.0))
                bw = float(stats.get("black_win", 20.0))
                games = int(stats.get("games", 0))
                self.stats_text.setText(
                    f"Master practice: White {ww:.0f}% · Draw {dr:.0f}% · Black {bw:.0f}%  ({games:,} games)"
                )
                self.stats_bar.setValue(int(ww))
            parts: list[str] = []
            for label, key in (
                ("Plans", "plans"),
                ("Ideas", "ideas"),
                ("Tactical themes", "tactical_themes"),
                ("Common mistakes", "common_mistakes"),
                ("Example games", "example_games"),
            ):
                items = opening.get(key) or []
                if items:
                    parts.append(
                        f"<p style='margin:4px 0'><b style='color:#9fb0c7'>{label}</b><br>"
                        + "<br>".join(f"• {i}" for i in items[:5])
                        + "</p>"
                    )
            self.browser.setHtml(
                "".join(parts) or "<span style='color:#6b7280'>No notes</span>"
            )
        self.book_moves.clear()
        for move in book_moves or []:
            label = f"{move['san']}    ({move['games']:,} games)"
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, move["uci"])
            self.book_moves.addItem(item)

    def _on_move_clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        uci = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if uci:
            self.openingSelected.emit(str(uci))


class ReviewPanel(QtWidgets.QWidget):
    """Game review summary: accuracies, ACPL, counts, phase accuracy, findings."""

    moveClicked = QtCore.Signal(int)  # ply

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.summary = QtWidgets.QLabel(
            "Run Game Review to see accuracy, mistakes and turning points."
        )
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.stats_box = QtWidgets.QTextBrowser()
        self.stats_box.setMaximumHeight(150)
        layout.addWidget(self.stats_box)
        self.findings = QtWidgets.QListWidget()
        layout.addWidget(self.findings, 1)
        self.findings.itemClicked.connect(self._on_item_clicked)

    def set_review(self, review: GameReview | None) -> None:
        self.findings.clear()
        if review is None:
            self.summary.setText(
                "Run Game Review to see accuracy, mistakes and turning points."
            )
            self.stats_box.setHtml("")
            return
        self.summary.setText(review.summary)
        phase_rows = []
        for phase, acc in review.phase_accuracy.items():
            phase_rows.append(
                f"<tr><td style='color:#9fb0c7'>{phase}</td>"
                f"<td style='padding-left:10px'>White {acc['white']:.1f}%</td>"
                f"<td style='padding-left:10px'>Black {acc['black']:.1f}%</td></tr>"
            )
        html = (
            "<table cellspacing='2'>"
            f"<tr><td style='color:#9fb0c7'>Accuracy</td><td style='padding-left:10px'>"
            f"White <b>{review.accuracy_white:.1f}%</b></td><td style='padding-left:10px'>"
            f"Black <b>{review.accuracy_black:.1f}%</b></td></tr>"
            f"<tr><td style='color:#9fb0c7'>Avg CP loss</td><td style='padding-left:10px'>{review.avg_cp_loss_white:.0f}</td>"
            f"<td style='padding-left:10px'>{review.avg_cp_loss_black:.0f}</td></tr>"
            + "".join(phase_rows)
            + "</table>"
        )
        self.stats_box.setHtml(html)
        for move in review.moves:
            if move.classification.value in (
                "Brilliant",
                "Great",
                "Best",
                "Inaccuracy",
                "Mistake",
                "Blunder",
                "Missed Win",
                "Missed Mate",
            ):
                color = CLASSIFICATION_COLORS.get(move.classification.value, "#e6edf3")
                icon = CLASSIFICATION_ICONS.get(move.classification.value, "")
                item = QtWidgets.QListWidgetItem(
                    f"{move.ply:>3}. {move.move_san}  {icon} {move.classification.value}  "
                    f"({move.cp_loss} cp)"
                )
                item.setForeground(QtGui.QColor(color))
                item.setData(QtCore.Qt.ItemDataRole.UserRole, move.ply)
                item.setToolTip(move.comment)
                self.findings.addItem(item)

    def _on_item_clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        ply = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if ply:
            self.moveClicked.emit(int(ply))


class CapturedPiecesWidget(QtWidgets.QWidget):
    """Displays captured pieces and the material advantage for a side."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.renderer = PieceRenderer()
        self._captured: list[str] = []
        self._advantage = 0
        self.setMinimumHeight(26)
        self.setMaximumHeight(30)

    def set_captured(self, captured_symbols: list[str], advantage: int = 0) -> None:
        self._captured = sorted(
            captured_symbols, key=lambda s: "PNBRQK".find(s.upper())
        )
        self._advantage = advantage
        self.update()

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        x = 2
        size = max(16, self.height() - 4)
        for symbol in self._captured:
            pm = self.renderer.pixmap(symbol, size)
            painter.drawPixmap(x, 2, pm)
            x += int(size * 0.72)
        if self._advantage > 0:
            painter.setPen(QtGui.QColor("#7ee787"))
            font = QtGui.QFont("Segoe UI", 10, QtGui.QFont.Weight.Bold)
            painter.setFont(font)
            painter.drawText(x + 4, self.height() - 7, f"+{self._advantage}")
        painter.end()


def compute_captured(board: chess.Board) -> tuple[list[str], list[str], int]:
    """Return ``(captured_by_white, captured_by_black, white_advantage)``."""
    starting = {
        chess.PAWN: 8,
        chess.KNIGHT: 2,
        chess.BISHOP: 2,
        chess.ROOK: 2,
        chess.QUEEN: 1,
    }
    values = {
        chess.PAWN: 1,
        chess.KNIGHT: 3,
        chess.BISHOP: 3,
        chess.ROOK: 5,
        chess.QUEEN: 9,
    }
    counts = {"white": {}, "black": {}}
    for piece in board.piece_map().values():
        color = "white" if piece.color == chess.WHITE else "black"
        counts[color][piece.piece_type] = counts[color].get(piece.piece_type, 0) + 1
    captured_by_white: list[str] = []
    captured_by_black: list[str] = []
    white_adv = 0
    for piece_type, total in starting.items():
        missing_white = max(0, total - counts["white"].get(piece_type, 0))
        missing_black = max(0, total - counts["black"].get(piece_type, 0))
        symbol_white = chess.piece_symbol(piece_type).upper()
        symbol_black = chess.piece_symbol(piece_type)
        captured_by_black.extend([symbol_white] * missing_white)
        captured_by_white.extend([symbol_black] * missing_black)
        white_adv += (missing_black - missing_white) * values[piece_type]
    return captured_by_white, captured_by_black, white_adv
