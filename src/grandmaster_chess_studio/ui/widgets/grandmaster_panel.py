"""UI widget for the Advanced 'Think Like a Grandmaster' training mode."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.grandmaster_mode import (
    GrandmasterTrainer,
    ThinkingReport,
    TrainingPosition,
)


class GrandmasterTrainingWidget(QtWidgets.QWidget):
    """The 'Think Like a Grandmaster' workspace.

    Flow: choose a critical position -> think independently (board is live; the
    panel does not interrupt) -> commit a move on the board -> receive the
    Grandmaster Thinking Report (assessment, critical factors, candidate
    comparison, calculation report, practical advice, reveal).
    """

    positionRequested = QtCore.Signal(object)  # TrainingPosition
    nextRequested = QtCore.Signal()
    resetRequested = QtCore.Signal()
    adaptiveRequested = QtCore.Signal()

    def __init__(
        self,
        trainer: GrandmasterTrainer | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.trainer = trainer
        self._pool: list[TrainingPosition] = []
        self._index = 0
        self._build()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        header_row = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Think Like a Grandmaster")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        header_row.addWidget(title)
        self.phase_badge = QtWidgets.QLabel("IDLE")
        self.phase_badge.setStyleSheet(
            "background:#1f2630;color:#9fb0c7;border-radius:6px;padding:2px 8px;font-weight:600;"
        )
        header_row.addStretch(1)
        header_row.addWidget(self.phase_badge)
        layout.addLayout(header_row)

        self.intro = QtWidgets.QLabel(
            "A professional training workflow: study the position and think independently. "
            "No basic questions are forced — when you are ready, play your move on the board "
            "to receive a deep Grandmaster Thinking Report."
        )
        self.intro.setWordWrap(True)
        self.intro.setStyleSheet("color:#9fb0c7;")
        layout.addWidget(self.intro)

        row1 = QtWidgets.QHBoxLayout()
        self.source_combo = QtWidgets.QComboBox()
        self.source_combo.addItems(
            [
                "Grandmaster & tactical library",
                "Personal games (mistakes)",
            ]
        )
        self.position_combo = QtWidgets.QComboBox()
        row1.addWidget(QtWidgets.QLabel("Positions:"))
        row1.addWidget(self.source_combo, 1)
        layout.addLayout(row1)
        row2 = QtWidgets.QHBoxLayout()
        row2.addWidget(self.position_combo, 1)
        self.start_btn = QtWidgets.QPushButton("Start Position")
        self.start_btn.setProperty("accent", True)
        row2.addWidget(self.start_btn)
        layout.addLayout(row2)

        self.position_info = QtWidgets.QLabel("")
        self.position_info.setWordWrap(True)
        self.position_info.setStyleSheet("color:#7ee787;font-weight:600;")
        layout.addWidget(self.position_info)

        buttons = QtWidgets.QHBoxLayout()
        self.next_btn = QtWidgets.QPushButton("Next Position")
        self.reset_btn = QtWidgets.QPushButton("Reset (Think Again)")
        self.adaptive_btn = QtWidgets.QPushButton("Adaptive Opponent Advice")
        buttons.addWidget(self.next_btn)
        buttons.addWidget(self.reset_btn)
        buttons.addWidget(self.adaptive_btn)
        layout.addLayout(buttons)

        self.report_browser = QtWidgets.QTextBrowser()
        self.report_browser.setOpenExternalLinks(False)
        layout.addWidget(self.report_browser, 1)

        self.start_btn.clicked.connect(self._on_start_clicked)
        self.next_btn.clicked.connect(self._on_next)
        self.reset_btn.clicked.connect(self._on_reset)
        self.adaptive_btn.clicked.connect(self.adaptiveRequested.emit)
        self.source_combo.currentIndexChanged.connect(self._refresh_pool)
        self._refresh_pool()

    # ------------------------------------------------------------------ helpers
    def _refresh_pool(self) -> None:
        self.position_combo.clear()
        self._pool = []
        if self.trainer is None:
            return
        try:
            if self.source_combo.currentIndex() == 1:
                self._pool = self.trainer.positions_from_personal_games(limit=8)
            else:
                self._pool = self.trainer.builtin_positions()
        except Exception:
            self._pool = self.trainer.builtin_positions()
        if not self._pool and self.source_combo.currentIndex() == 1:
            # Fall back to the built-in library when there are no personal games yet.
            self._pool = self.trainer.builtin_positions()
        for i, pos in enumerate(self._pool):
            self.position_combo.addItem(f"{pos.theme}  [{pos.source}]", i)
        self._index = 0

    def _on_start_clicked(self) -> None:
        if not self._pool:
            return
        idx = self.position_combo.currentData()
        self._index = idx if isinstance(idx, int) else 0
        self._request_current()

    def _request_current(self) -> None:
        if not self._pool:
            return
        position = self._pool[self._index % len(self._pool)]
        self._set_phase("THINKING")
        self.position_info.setText(
            f"{position.theme} — {position.description} "
            f"({position.side_to_move.title()} to move)"
        )
        self.report_browser.setHtml(self._thinking_html(position))
        self.positionRequested.emit(position)

    def start_session(self) -> None:
        """Called by the main window when entering the mode."""
        self._refresh_pool()
        if self._pool:
            self._request_current()

    def _on_next(self) -> None:
        if not self._pool:
            self._refresh_pool()
        self._index = (self._index + 1) % max(1, len(self._pool))
        self.nextRequested.emit()

    def _on_reset(self) -> None:
        self._set_phase("THINKING")
        self.resetRequested.emit()

    def reset_position(self) -> None:
        """Re-enter the thinking phase for the current position (think again)."""
        self._set_phase("THINKING")
        if self._pool:
            position = self._pool[self._index % len(self._pool)]
            self.report_browser.setHtml(self._thinking_html(position))
        self.positionRequested.emit(self._pool[self._index % len(self._pool)]) if self._pool else None

    def next_position(self) -> None:
        """Advance to the next position in the pool and load it."""
        if not self._pool:
            self._refresh_pool()
        if not self._pool:
            return
        self._index = (self._index + 1) % len(self._pool)
        self.position_combo.setCurrentIndex(self._index)
        self._request_current()

    def _set_phase(self, text: str) -> None:
        self.phase_badge.setText(text)
        color = {"IDLE": "#9fb0c7", "THINKING": "#f2b134", "REVEALED": "#7ee787"}.get(
            text, "#9fb0c7"
        )
        self.phase_badge.setStyleSheet(
            f"background:#1f2630;color:{color};border-radius:6px;padding:2px 8px;font-weight:600;"
        )

    # ------------------------------------------------------------------ HTML
    def _thinking_html(self, position: TrainingPosition) -> str:
        return (
            "<div style='background:#111820;border:1px solid #2b3440;border-radius:8px;padding:10px'>"
            "<p><b>You are thinking independently.</b></p>"
            "<p>Use the board and analysis tools freely: try candidate moves, calculate lines, "
            "compare plans. Nothing is revealed until you commit a move.</p>"
            f"<p style='color:#9fb0c7'>Theme: {position.theme}<br>"
            f"Prompt: {position.description}</p>"
            "<p style='color:#7ee787'>When ready, play your move on the board — "
            "the Grandmaster Thinking Report appears after you commit.</p>"
            "</div>"
        )

    def show_report(self, report: ThinkingReport) -> None:
        """Render the full Grandmaster Thinking Report."""
        self._set_phase("REVEALED")
        self.position_info.setText(
            f"Committed {report.committed_san} — {report.classification.value} "
            f"(CP loss {report.cp_loss})."
        )
        a = report.assessment
        html: list[str] = []
        html.append(
            "<div style='background:#111820;border:1px solid #2b3440;border-radius:8px;padding:10px'>"
        )
        html.append(
            f"<h3 style='margin:0 0 6px 0'>Grandmaster Thinking Report — {report.committed_san}</h3>"
        )

        # What a strong player notices first
        html.append(
            "<h4 style='color:#7ee787;margin:8px 0 2px'>What a strong player notices first</h4>"
        )
        html.append(f"<p>{a.first_notice}</p>")

        # Critical factors
        if report.critical_factors:
            html.append(
                "<h4 style='color:#7ee787;margin:8px 0 2px'>Critical factors</h4><ul>"
            )
            for f in report.critical_factors:
                label = f.category.capitalize()
                html.append(f"<li><b>{label}:</b> {f.text}</li>")
            html.append("</ul>")

        # Position assessment
        html.append(
            "<h4 style='color:#7ee787;margin:8px 0 2px'>Position assessment</h4>"
        )
        html.append(
            f"<p><b>{a.position_type}.</b> {a.advantage}<br>"
            f"<b>What the position demands:</b> {a.demands}</p>"
        )

        # Candidate move comparison
        html.append(
            "<h4 style='color:#7ee787;margin:8px 0 2px'>Candidate move comparison</h4>"
        )
        comp = report.comparison
        html.append(self._candidate_compare_html(comp))
        # Full candidate list
        if report.candidates:
            html.append(
                "<p><b>Candidate moves a strong player would consider:</b></p><ul>"
            )
            for c in report.candidates:
                star = " ★" if c.is_best else ""
                html.append(
                    f"<li><b>{c.move_san}</b> <span style='color:#7ee787'>({c.evaluation_text})</span>{star}<br>"
                    f"<span style='color:#c9d1d9'>Idea: {c.idea}</span><br>"
                    f"<span style='color:#9fb0c7'>Strengths: {' '.join(c.strengths[:3])} "
                    f"Weaknesses: {' '.join(c.weaknesses[:2])}</span></li>"
                )
            html.append("</ul>")

        # Calculation report
        if report.calculation:
            html.append(
                "<h4 style='color:#7ee787;margin:8px 0 2px'>Calculation report</h4><ul>"
            )
            for note in report.calculation:
                badge = {
                    "works": "✓ works",
                    "fails": "✗ fails",
                    "unclear": "~ unclear",
                }.get(note.verdict, note.verdict)
                html.append(
                    f"<li><b>{note.line}</b> — <span style='color:#9fb0c7'>{badge}</span><br>{note.explanation}</li>"
                )
            html.append("</ul>")

        # Mistake analysis
        if report.mistake_analysis:
            html.append(
                "<h4 style='color:#f2b134;margin:8px 0 2px'>Mistake analysis</h4>"
            )
            html.append(f"<p>{report.mistake_analysis}</p>")

        # Reveal: your idea / stronger idea / gm approach
        html.append("<h4 style='color:#7ee787;margin:8px 0 2px'>Reveal</h4>")
        html.append(f"<p><b>Your idea:</b> {report.your_idea}</p>")
        if report.stronger_idea:
            html.append(f"<p><b>Stronger idea:</b> {report.stronger_idea}</p>")
        html.append(f"<p><b>Grandmaster approach:</b> {report.gm_approach}</p>")

        # Practical advice
        if report.practical_advice:
            html.append(
                "<h4 style='color:#7ee787;margin:8px 0 2px'>Practical advice</h4>"
            )
            html.append(f"<p>{report.practical_advice}</p>")
        html.append("</div>")
        self.report_browser.setHtml("".join(html))

    def _candidate_compare_html(self, comp) -> str:
        parts: list[str] = []
        if comp.player is not None:
            p = comp.player
            parts.append(
                "<div style='border:1px solid #334155;border-radius:6px;padding:8px;margin:4px 0'>"
                f"<p style='margin:0'><b>Your move: {p.move_san}</b> "
                f"<span style='color:#9fb0c7'>Evaluation {p.evaluation_text}</span></p>"
                f"<p style='margin:4px 0 0'>Why it works: {p.idea}<br>"
                f"<span style='color:#c9d1d9'>Strengths: {' '.join(p.strengths[:3])}</span><br>"
                f"<span style='color:#f85149'>Weaknesses: {' '.join(p.weaknesses[:2])}</span></p></div>"
            )
        gm = comp.grandmaster
        if gm is not None:
            parts.append(
                "<div style='border:1px solid #2f81f7;border-radius:6px;padding:8px;margin:4px 0'>"
                f"<p style='margin:0'><b>Grandmaster candidate: {gm.move_san}!</b> "
                f"<span style='color:#7ee787'>Evaluation {gm.evaluation_text}</span></p>"
                f"<p style='margin:4px 0 0'>Why stronger: {gm.idea}<br>"
                f"<span style='color:#c9d1d9'>Strengths: {' '.join(gm.strengths[:3])}</span><br>"
                f"<span style='color:#9fb0c7'>Resulting: {gm.resulting}</span></p></div>"
            )
        if comp.delta_text:
            parts.append(
                f"<p style='color:#9fb0c7'>Evaluation difference: <b>{comp.delta_text}</b>. "
                f"{comp.verdict}</p>"
            )
        elif comp.verdict:
            parts.append(f"<p>{comp.verdict}</p>")
        return "".join(parts)
