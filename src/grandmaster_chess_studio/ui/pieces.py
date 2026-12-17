"""Piece artwork: premium SVG cburnett-style vector pieces (plus Unicode fallback).

Vector pieces are drawn with fine strokes and gradients. Each piece is cached
as a QPixmap per size so rendering during drag/animation stays fast and crisp
on High-DPI displays.
"""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtSvg

# --------------------------------------------------------------------------
# SVG templates (100x100 viewBox). White pieces use light gold fill, black
# use charcoal fill; outlines are dark for both for a classic tournament look.
# --------------------------------------------------------------------------
_WHITE = "#f7f2e7"
_WHITE_SHADE = "#cfc6b0"
_BLACK = "#262a31"
_BLACK_SHADE = "#0d0f13"
_OUTLINE = "#16181d"
_HIGHLIGHT = "#ffffff"

SYMBOLS = {
    "K": "♔",
    "Q": "♕",
    "R": "♖",
    "B": "♗",
    "N": "♘",
    "P": "♙",
    "k": "♚",
    "q": "♛",
    "r": "♜",
    "b": "♝",
    "n": "♞",
    "p": "♟",
}


def _fill(piece: str) -> tuple[str, str, str]:
    if piece.isupper():
        return _WHITE, _WHITE_SHADE, _OUTLINE
    return _BLACK, _BLACK_SHADE, "#c9d1d9"


def piece_svg(piece: str) -> str:
    """Return an SVG document for a single piece (uppercase=white)."""
    kind = piece.upper()
    fill, shade, stroke = _fill(piece)
    if kind == "P":
        body = f"""
        <circle cx="50" cy="31" r="13" fill="{fill}" stroke="{stroke}" stroke-width="3.2"/>
        <path d="M35 78 C36 60 42 52 50 48 C58 52 64 60 65 78 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M28 78 H72 V86 H28 Z" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M36 70 C41 64 45 60 50 57" fill="none" stroke="{shade}" stroke-width="2.4" stroke-linecap="round"/>
        """
    elif kind == "R":
        body = f"""
        <path d="M26 22 H38 V32 H44 V22 H56 V32 H62 V22 H74 V38 L67 46 V66 L74 78 H26 L33 66 V46 L26 38 Z"
              fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M31 78 H69 V87 H31 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M36 48 V64 M64 48 V64" stroke="{shade}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M40 26 V35 M60 26 V35" stroke="{shade}" stroke-width="2.2"/>
        """
    elif kind == "N":
        body = f"""
        <path d="M34 80 C33 66 36 56 43 50 C37 48 32 43 33 35 C34 28 41 23 48 22 C53 15 61 15 68 19
                 C78 24 82 37 80 50 C78 63 72 70 70 80 Z"
              fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M62 25 C66 27 68 30 69 33" fill="none" stroke="{shade}" stroke-width="2.4" stroke-linecap="round"/>
        <circle cx="52" cy="38" r="3.2" fill="{stroke}"/>
        <path d="M66 38 C62 40 58 42 55 46" fill="none" stroke="{stroke}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M28 80 H74 V88 H28 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M44 55 C47 59 47 64 45 69" fill="none" stroke="{shade}" stroke-width="2.4" stroke-linecap="round"/>
        <path d="M38 25 C40 20 44 18 48 18" fill="none" stroke="{shade}" stroke-width="2.2" stroke-linecap="round"/>
        """
    elif kind == "B":
        body = f"""
        <circle cx="50" cy="19" r="5.5" fill="{fill}" stroke="{stroke}" stroke-width="3"/>
        <path d="M50 25 C62 30 70 43 68 56 C66 66 58 72 50 73 C42 72 34 66 32 56 C30 43 38 30 50 25 Z"
              fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M50 33 V64" stroke="{shade}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M42 46 H58" stroke="{shade}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M32 73 H68 V79 H32 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M28 79 H72 V88 H28 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        """
    elif kind == "Q":
        body = f"""
        <circle cx="20" cy="30" r="5" fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>
        <circle cx="36" cy="22" r="5" fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>
        <circle cx="50" cy="16" r="5.5" fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>
        <circle cx="64" cy="22" r="5" fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>
        <circle cx="80" cy="30" r="5" fill="{fill}" stroke="{stroke}" stroke-width="2.6"/>
        <path d="M22 34 L32 62 L50 42 L68 62 L78 34 L84 68 H16 Z"
              fill="{fill}" stroke="{stroke}" stroke-width="3" stroke-linejoin="round"/>
        <path d="M31 62 H69 L74 76 H26 Z" fill="{fill}" stroke="{stroke}" stroke-width="3" stroke-linejoin="round"/>
        <path d="M22 76 H78 V88 H22 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M36 52 L42 68 M64 52 L58 68" stroke="{shade}" stroke-width="2.2" stroke-linecap="round"/>
        """
    else:  # King
        body = f"""
        <path d="M50 10 V28 M42 17 H58" stroke="{stroke}" stroke-width="4" stroke-linecap="round"/>
        <path d="M50 30 C62 30 70 40 68 52 C77 58 83 68 82 80 H18 C17 68 23 58 32 52 C30 40 38 30 50 30 Z"
              fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M42 66 C46 60 54 60 58 66" fill="none" stroke="{shade}" stroke-width="2.6" stroke-linecap="round"/>
        <path d="M24 80 H76 V89 H24 Z" fill="{fill}" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>
        <path d="M31 54 C36 61 40 64 44 66" fill="none" stroke="{shade}" stroke-width="2.4" stroke-linecap="round"/>
        <path d="M69 54 C64 61 60 64 56 66" fill="none" stroke="{shade}" stroke-width="2.4" stroke-linecap="round"/>
        """
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">
      <g>{body}</g>
    </svg>"""


class PieceRenderer:
    """Caches rasterized piece pixmaps per (piece, size, devicePixelRatio, theme)."""

    def __init__(self, theme: str = "Cburnett") -> None:
        self.theme = theme
        self._pixmaps: dict[tuple[str, int, float, str], QtGui.QPixmap] = {}
        self._renderers: dict[str, QtSvg.QSvgRenderer] = {}

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self._pixmaps.clear()
        self._renderers.clear()

    def _renderer(self, piece: str) -> QtSvg.QSvgRenderer | None:
        renderer = self._renderers.get(piece)
        if renderer is None:
            data = piece_svg(piece).encode("utf-8")
            renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(data))
            self._renderers[piece] = renderer
        return renderer

    def pixmap(self, piece: str, size: int, dpr: float = 1.0) -> QtGui.QPixmap:
        key = (piece, size, round(dpr, 2), self.theme)
        cached = self._pixmaps.get(key)
        if cached is not None:
            return cached
        if self.theme == "Unicode":
            pm = self._unicode_pixmap(piece, size, dpr)
        else:
            pm = QtGui.QPixmap(int(size * dpr), int(size * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(QtCore.Qt.GlobalColor.transparent)
            painter = QtGui.QPainter(pm)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
            renderer = self._renderer(piece)
            if renderer is not None:
                renderer.render(painter, QtCore.QRectF(0, 0, size, size))
            painter.end()
        if len(self._pixmaps) > 2000:
            self._pixmaps.clear()
        self._pixmaps[key] = pm
        return pm

    def _unicode_pixmap(self, piece: str, size: int, dpr: float) -> QtGui.QPixmap:
        pm = QtGui.QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pm)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        font = QtGui.QFont("Segoe UI Symbol", max(8, int(size * 0.72)))
        painter.setFont(font)
        is_white = piece.isupper()
        glyph = SYMBOLS.get(piece, "?")
        # Draw outline first for contrast, then fill.
        path = QtGui.QPainterPath()
        path.addText(0, 0, font, glyph)
        font_metrics = QtGui.QFontMetricsF(font)
        width = font_metrics.horizontalAdvance(glyph)
        height = font_metrics.ascent()
        x = (size - width) / 2
        y = (size + height) / 2 - font_metrics.descent() / 2
        painter.translate(x, y)
        if is_white:
            painter.setPen(QtGui.QPen(QtGui.QColor("#3a3a3a"), max(1.0, size * 0.025)))
            painter.setBrush(QtGui.QColor("#f7f2e7"))
        else:
            painter.setPen(QtGui.QPen(QtGui.QColor("#0d0f13"), max(1.0, size * 0.025)))
            painter.setBrush(QtGui.QColor("#262a31"))
        painter.drawPath(path)
        painter.end()
        return pm
