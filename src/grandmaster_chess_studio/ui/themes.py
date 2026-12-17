"""Board themes and application palette definitions."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class BoardTheme:
    name: str
    light: str
    dark: str
    highlight: str = "#f6f669"
    last_move: str = "#baca44"
    check: str = "#e74c3c"
    select: str = "#8fd16a"
    coordinate_light: str = "#555555"
    coordinate_dark: str = "#eeeeee"
    border: str = "#1e1e1e"
    accent: str = "#2f81f7"


BOARD_THEMES: dict[str, BoardTheme] = {
    "Classic Walnut": BoardTheme(
        name="Classic Walnut", light="#f0d9b5", dark="#b58863",
        highlight="#f6f669", last_move="#cdd26a", check="#e74c3c", select="#7fb556",
    ),
    "Tournament Green": BoardTheme(
        name="Tournament Green", light="#eeeed2", dark="#769656",
        highlight="#f6f669", last_move="#b9ca43", check="#d64541", select="#8fbf5a",
    ),
    "Midnight Blue": BoardTheme(
        name="Midnight Blue", light="#dee3e6", dark="#4a6b8a",
        highlight="#ffea7a", last_move="#7f9ec1", check="#ff5e57", select="#74b9ff",
    ),
    "Marble": BoardTheme(
        name="Marble", light="#e8e8e8", dark="#8a8a8a",
        highlight="#ffd166", last_move="#a3c4dc", check="#ef476f", select="#95d5b2",
    ),
    "Coral Reef": BoardTheme(
        name="Coral Reef", light="#ffe3c4", dark="#d97b66",
        highlight="#fff07c", last_move="#f5a26e", check="#e63946", select="#90be6d",
    ),
    "Slate": BoardTheme(
        name="Slate", light="#d7dde5", dark="#48566a",
        highlight="#ffe066", last_move="#6b85a8", check="#ff4d6d", select="#8bd3a3",
    ),
    "Royal Purple": BoardTheme(
        name="Royal Purple", light="#e6d9f2", dark="#6a4c93",
        highlight="#ffe066", last_move="#9b7bd0", check="#ff477e", select="#a0e7a0",
    ),
    "Neon Dark": BoardTheme(
        name="Neon Dark", light="#2a2f3a", dark="#151922",
        highlight="#00f5d4", last_move="#3a86ff", check="#ff006e", select="#06d6a0",
        coordinate_light="#a0aec0", coordinate_dark="#e2e8f0",
    ),
}

PIECE_THEMES = {
    "Cburnett": "Classic vector pieces (default)",
    "Unicode": "Text symbols with outline",
    "Neo": "High-contrast modern glyphs",
}


def get_board_theme(name: str) -> BoardTheme:
    return BOARD_THEMES.get(name, BOARD_THEMES["Classic Walnut"])


APP_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #161b22;
    color: #e6edf3;
    font-family: 'Segoe UI', 'Noto Sans', sans-serif;
    font-size: 12px;
}
QDockWidget::title {
    background: #1f2630;
    padding: 6px 8px;
    color: #9fb0c7;
    font-weight: 600;
    border-bottom: 1px solid #2b3440;
}
QMenuBar, QMenu {
    background-color: #1b212b;
    color: #e6edf3;
}
QMenu::item:selected { background-color: #2f81f7; }
QToolBar {
    background: #1b212b;
    border: none;
    spacing: 4px;
    padding: 4px;
}
QToolButton {
    background: transparent;
    color: #e6edf3;
    border-radius: 6px;
    padding: 5px 8px;
}
QToolButton:hover { background: #2d3748; }
QToolButton:pressed { background: #2f81f7; }
QPushButton {
    background: #222b38;
    color: #e6edf3;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 10px;
}
QPushButton:hover { background: #2d3a4d; border-color: #3b82f6; }
QPushButton:pressed { background: #1d4ed8; }
QPushButton:disabled { color: #6b7280; background: #1b222d; }
QPushButton[accent="true"] { background: #1f6feb; border-color: #1f6feb; color: white; font-weight: 600; }
QPushButton[accent="true"]:hover { background: #2f81f7; }
QListWidget, QTreeWidget, QTableWidget, QTextBrowser, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
    background: #0f141b;
    color: #e6edf3;
    border: 1px solid #2b3440;
    border-radius: 6px;
    selection-background-color: #1f6feb;
    selection-color: white;
    padding: 3px;
}
QListWidget::item:hover, QTreeWidget::item:hover { background: #1f2937; }
QHeaderView::section {
    background: #1b222d;
    color: #9fb0c7;
    padding: 4px;
    border: none;
}
QTabWidget::pane { border: 1px solid #2b3440; border-radius: 6px; }
QTabBar::tab {
    background: #1b222d;
    color: #9fb0c7;
    padding: 6px 10px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}
QTabBar::tab:selected { background: #2f81f7; color: white; }
QProgressBar {
    border: 1px solid #334155;
    border-radius: 6px;
    text-align: center;
    background: #0f141b;
    color: white;
}
QProgressBar::chunk { background: #3fb950; border-radius: 5px; }
QSlider::groove:horizontal { height: 4px; background: #334155; border-radius: 2px; }
QSlider::handle:horizontal { background: #3b82f6; width: 14px; margin: -5px 0; border-radius: 7px; }
QScrollBar:vertical { background: #0f141b; width: 10px; }
QScrollBar::handle:vertical { background: #334155; border-radius: 5px; min-height: 24px; }
QStatusBar { background: #0f141b; color: #9fb0c7; }
QGroupBox { border: 1px solid #2b3440; border-radius: 6px; margin-top: 12px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #9fb0c7; }
"""


CLASSIFICATION_COLORS = {
    "Brilliant": "#1abcfe",
    "Great": "#5b8bb0",
    "Best": "#81b64c",
    "Excellent": "#9bc46b",
    "Good": "#8fbf5a",
    "Book": "#c0a16b",
    "Interesting": "#b9a36b",
    "Inaccuracy": "#f7c631",
    "Mistake": "#e58f2a",
    "Blunder": "#e04b3a",
    "Missed Win": "#e04b3a",
    "Missed Mate": "#e04b3a",
    "Forced": "#9aa5b1",
    "Only Move": "#7dc4e4",
}

CLASSIFICATION_ICONS = {
    "Brilliant": "!!",
    "Great": "!",
    "Best": "★",
    "Excellent": "✓✓",
    "Good": "✓",
    "Book": "📖",
    "Interesting": "?",
    "Inaccuracy": "?!",
    "Mistake": "?",
    "Blunder": "??",
    "Missed Win": "✗",
    "Missed Mate": "✗",
    "Forced": "→",
    "Only Move": "!",
}
