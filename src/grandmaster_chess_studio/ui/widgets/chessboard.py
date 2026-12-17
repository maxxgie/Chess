"""Interactive chess board widget.

Supports drag & drop, click-to-move, legal target dots, last-move and check
highlights, engine arrows with multiple colors, square highlights, candidate
markers, attack/defense overlays, right-click arrows (with Shift = highlight),
and flip orientation. Rendering is cached as a static background pixmap and
composited per frame so animation stays smooth at Retina/High-DPI.
"""

from __future__ import annotations

from typing import Callable

import chess
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.board_state import GameState
from ...features.navigation import NavigationController
from ..pieces import PieceRenderer
from ..themes import BoardTheme, get_board_theme


class ChessBoardWidget(QtWidgets.QWidget):
    """Paints the board, responds to mouse interaction, emits move intent."""

    moveRequested = QtCore.Signal(str)  # UCI: "e2e4", "e7e8q"
    positionEdited = QtCore.Signal()
    rightClickMenuRequested = QtCore.Signal(QtCore.QPoint)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self.setMouseTracking(True)
        self.setAcceptDrops(False)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        self.state = GameState()
        self.orientation: chess.Color = chess.WHITE
        self.theme: BoardTheme = get_board_theme("Classic Walnut")
        self.piece_renderer = PieceRenderer()
        self.navigation = NavigationController()

        self.show_coordinates = True
        self.show_legal_targets = True
        self.interactive = True
        self.flipped = False

        self._selected_square: int | None = None
        self._hover_square: int | None = None
        self._legal_targets: dict[int, chess.Move] = {}
        self._dragging: chess.Move | None = None
        self._drag_pos: QtCore.QPointF | None = None
        self._drag_start_square: int | None = None
        self._press_square: int | None = None
        self._press_pos: QtCore.QPointF | None = None
        self._right_arrow_start: int | None = None
        self._promotion_move: chess.Move | None = None
        self._anim_move: tuple[chess.Move, float] | None = None
        self._board_rect = QtCore.QRectF()
        self._square_size = 60.0
        self._bg_pixmap: QtGui.QPixmap | None = None
        self._bg_key: tuple | None = None
        self._allowed_color: bool | None = None
        self._anim_timer = QtCore.QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._anim_duration_ms = 150
        self._anim_start: float = 0.0

        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Expanding,
        )

    # ------------------------------------------------------------- public API
    def set_state(self, state: GameState) -> None:
        self.state = state
        self._selected_square = None
        self._legal_targets = {}
        self._dragging = None
        self._promotion_move = None
        self._refresh_background()
        self.update()

    def set_orientation(self, color: chess.Color) -> None:
        self.orientation = color
        self.flipped = color == chess.BLACK
        self._refresh_background()
        self.update()

    def flip(self) -> None:
        self.set_orientation(not self.orientation)

    def set_board_theme(self, name: str) -> None:
        self.theme = get_board_theme(name)
        self._refresh_background()
        self.update()

    def set_piece_theme(self, name: str) -> None:
        self.piece_renderer.set_theme(name)
        self._refresh_background()
        self.update()

    def set_interactive(self, enabled: bool) -> None:
        self.interactive = enabled
        if not enabled:
            self._selected_square = None
            self._legal_targets = {}

    def set_allowed_color(self, color: chess.Color | None) -> None:
        self._allowed_color = color

    def set_animation_duration(self, ms: int) -> None:
        self._anim_duration_ms = max(0, ms)

    def animate_move(self, move: chess.Move) -> None:
        if self._anim_duration_ms <= 0:
            return
        self._anim_move = (move, 0.0)
        self._anim_start = QtCore.QDateTime.currentMSecsSinceEpoch()
        self._anim_timer.start()

    def _on_anim_tick(self) -> None:
        if self._anim_move is None:
            self._anim_timer.stop()
            return
        elapsed = QtCore.QDateTime.currentMSecsSinceEpoch() - self._anim_start
        progress = min(1.0, elapsed / max(1, self._anim_duration_ms))
        self._anim_move = (self._anim_move[0], progress)
        if progress >= 1.0:
            self._anim_move = None
            self._anim_timer.stop()
        self.update()

    # ------------------------------------------------------------- geometry
    def _compute_layout(self) -> None:
        w, h = self.width(), self.height()
        side = min(w, h)
        x = (w - side) / 2
        y = (h - side) / 2
        self._board_rect = QtCore.QRectF(x, y, side, side)
        self._square_size = side / 8.0

    def square_at(self, pos: QtCore.QPointF) -> int | None:
        self._compute_layout()
        if not self._board_rect.contains(pos):
            return None
        col = int((pos.x() - self._board_rect.x()) / self._square_size)
        row = int((pos.y() - self._board_rect.y()) / self._square_size)
        col = max(0, min(7, col))
        row = max(0, min(7, row))
        if self.orientation == chess.WHITE:
            file_idx = col
            rank_idx = 7 - row
        else:
            file_idx = 7 - col
            rank_idx = row
        return chess.square(file_idx, rank_idx)

    def square_rect(self, square: int) -> QtCore.QRectF:
        self._compute_layout()
        f = chess.square_file(square)
        r = chess.square_rank(square)
        if self.orientation == chess.WHITE:
            col = f
            row = 7 - r
        else:
            col = 7 - f
            row = r
        return QtCore.QRectF(
            self._board_rect.x() + col * self._square_size,
            self._board_rect.y() + row * self._square_size,
            self._square_size,
            self._square_size,
        )

    def square_center(self, square: int) -> QtCore.QPointF:
        return self.square_rect(square).center()

    # ------------------------------------------------------------- background
    def _refresh_background(self) -> None:
        self._bg_key = None

    def _get_background(self) -> QtGui.QPixmap:
        dpr = self.devicePixelRatioF()
        key = (
            self.width(),
            self.height(),
            self.orientation,
            self.theme.name,
            self.show_coordinates,
            dpr,
        )
        if self._bg_pixmap is not None and self._bg_key == key:
            return self._bg_pixmap
        self._compute_layout()
        pm = QtGui.QPixmap(
            max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr))
        )
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtGui.QColor("#101419"))
        painter = QtGui.QPainter(pm)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        outer = self._board_rect.adjusted(-6, -6, 6, 6)
        painter.setPen(QtGui.QPen(QtGui.QColor(self.theme.border), 2))
        painter.setBrush(QtGui.QColor("#0b0e12"))
        painter.drawRoundedRect(outer, 6, 6)
        light = QtGui.QColor(self.theme.light)
        dark = QtGui.QColor(self.theme.dark)
        for sq in chess.SQUARES:
            rect = self.square_rect(sq)
            is_light = (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 0
            painter.fillRect(rect, light if is_light else dark)
            # subtle inner border for a premium tile look
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 18), 1))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        if self.show_coordinates:
            font = QtGui.QFont("Segoe UI", max(8, int(self._square_size * 0.17)))
            font.setBold(True)
            painter.setFont(font)
            fm = QtGui.QFontMetricsF(font)
            for i in range(8):
                # Files along the bottom edge
                file_letter = (
                    "abcdefgh"[i]
                    if self.orientation == chess.WHITE
                    else "abcdefgh"[7 - i]
                )
                col_rect = QtCore.QRectF(
                    self._board_rect.x() + i * self._square_size,
                    self._board_rect.bottom() - self._square_size,
                    self._square_size,
                    self._square_size,
                )
                is_light = (
                    (i + 0) % 2 == 0
                    if self.orientation == chess.WHITE
                    else (i + 7) % 2 == 0
                )
                color = (
                    self.theme.coordinate_light
                    if is_light
                    else self.theme.coordinate_dark
                )
                painter.setPen(QtGui.QColor(color))
                painter.drawText(
                    QtCore.QRectF(
                        col_rect.right() - 14, col_rect.bottom() - 16, 12, 14
                    ),
                    QtCore.Qt.AlignmentFlag.AlignRight
                    | QtCore.Qt.AlignmentFlag.AlignBottom,
                    file_letter,
                )
                # Ranks along the left edge
                rank_number = (
                    str(8 - i) if self.orientation == chess.WHITE else str(i + 1)
                )
                row_rect = QtCore.QRectF(
                    self._board_rect.x(),
                    self._board_rect.y() + i * self._square_size,
                    self._square_size,
                    self._square_size,
                )
                is_light_rank = (
                    (0 + (7 - i)) % 2 == 0
                    if self.orientation == chess.WHITE
                    else i % 2 == 0
                )
                color_r = (
                    self.theme.coordinate_light
                    if is_light_rank
                    else self.theme.coordinate_dark
                )
                painter.setPen(QtGui.QColor(color_r))
                painter.drawText(
                    QtCore.QRectF(row_rect.left() + 3, row_rect.top() + 2, 12, 14),
                    QtCore.Qt.AlignmentFlag.AlignLeft
                    | QtCore.Qt.AlignmentFlag.AlignTop,
                    rank_number,
                )
        painter.end()
        self._bg_pixmap = pm
        self._bg_key = key
        return pm

    # ------------------------------------------------------------- painting
    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(0, 0, self._get_background())

        self._paint_highlights(painter)
        self._paint_candidates(painter)
        self._paint_pieces(painter)
        self._paint_legal_targets(painter)
        self._paint_arrows(painter)

        if self._dragging is not None and self._drag_pos is not None:
            piece = self.state.board.piece_at(self._dragging.from_square)
            if piece is not None:
                self._paint_piece_at(painter, piece.symbol(), self._drag_pos, 1.08)
        painter.end()

    def _paint_highlights(self, painter: QtGui.QPainter) -> None:
        # Last move
        if self.navigation.last_move:
            for name in self.navigation.last_move:
                sq = chess.parse_square(name)
                color = QtGui.QColor(self.theme.last_move)
                color.setAlpha(140)
                painter.fillRect(self.square_rect(sq), color)
        # User/engine highlights
        for hl in self.navigation.highlights:
            try:
                sq = chess.parse_square(hl.square)
            except ValueError:
                continue
            color = QtGui.QColor(hl.color)
            color.setAlpha(int(255 * max(0.0, min(1.0, hl.opacity))))
            painter.fillRect(self.square_rect(sq), color)
            if hl.kind == "user":
                pen = QtGui.QPen(
                    QtGui.QColor(hl.color), max(2.0, self._square_size * 0.05)
                )
                painter.setPen(pen)
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.drawRect(self.square_rect(sq).adjusted(2, 2, -2, -2))
        # Check
        if self.state.is_check:
            king_sq = self.state.board.king(self.state.turn_color)
            if king_sq is not None:
                color = QtGui.QColor(self.theme.check)
                color.setAlpha(190)
                rect = self.square_rect(king_sq)
                # radial glow
                gradient = QtGui.QRadialGradient(rect.center(), rect.width() * 0.7)
                gradient.setColorAt(0.0, QtGui.QColor(231, 76, 60, 230))
                gradient.setColorAt(0.7, QtGui.QColor(231, 76, 60, 140))
                gradient.setColorAt(1.0, QtGui.QColor(231, 76, 60, 0))
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QBrush(gradient))
                painter.drawEllipse(rect.adjusted(2, 2, -2, -2))
        # Selected square
        if self._selected_square is not None:
            color = QtGui.QColor(self.theme.select)
            color.setAlpha(160)
            painter.fillRect(self.square_rect(self._selected_square), color)
        if self._hover_square is not None and self._dragging is not None:
            color = QtGui.QColor(self.theme.select)
            color.setAlpha(90)
            painter.fillRect(self.square_rect(self._hover_square), color)
        # Heat map / influence overlays
        for table, palette in (
            (self.navigation.heat_map, (255, 80, 80)),
            (self.navigation.influence, (80, 180, 255)),
        ):
            for name, value in table.items():
                try:
                    sq = chess.parse_square(name)
                except ValueError:
                    continue
                alpha = int(max(0.0, min(1.0, abs(value))) * 120)
                if alpha:
                    color = QtGui.QColor(*palette)
                    color.setAlpha(alpha)
                    painter.fillRect(self.square_rect(sq), color)

    def _paint_candidates(self, painter: QtGui.QPainter) -> None:
        for cand in self.navigation.candidates:
            try:
                sq = chess.parse_square(cand.square)
            except ValueError:
                continue
            rect = self.square_rect(sq)
            radius = rect.width() * 0.17
            center = rect.center()
            color = QtGui.QColor(cand.color)
            color.setAlpha(230)
            painter.setBrush(QtGui.QColor(10, 12, 16, 200))
            painter.setPen(QtGui.QPen(color, 2.2))
            painter.drawEllipse(center, radius, radius)
            painter.setPen(QtGui.QColor("white"))
            font = QtGui.QFont("Segoe UI", max(8, int(rect.width() * 0.2)))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect, QtCore.Qt.AlignmentFlag.AlignCenter, str(cand.rank))

    def _paint_pieces(self, painter: QtGui.QPainter) -> None:
        dpr = self.devicePixelRatioF()
        anim = self._anim_move
        for sq, piece in self.state.board.piece_map().items():
            if self._dragging is not None and sq == self._dragging.from_square:
                continue
            if anim is not None and sq == anim[0].to_square:
                continue
            pm = self.piece_renderer.pixmap(piece.symbol(), int(self._square_size), dpr)
            rect = self.square_rect(sq)
            painter.drawPixmap(rect.topLeft(), pm)
        if anim is not None:
            move, t = anim
            piece = self.state.board.piece_at(move.to_square)
            if piece is None:
                piece = self.state.board.piece_at(move.from_square)
            if piece is not None:
                start = self.square_center(move.from_square)
                end = self.square_center(move.to_square)
                ease = t * t * (3 - 2 * t)
                pos = QtCore.QPointF(
                    start.x() + (end.x() - start.x()) * ease,
                    start.y() + (end.y() - start.y()) * ease,
                )
                self._paint_piece_at(painter, piece.symbol(), pos, 1.0)

    def _paint_piece_at(
        self,
        painter: QtGui.QPainter,
        symbol: str,
        center: QtCore.QPointF,
        scale: float = 1.0,
    ) -> None:
        dpr = self.devicePixelRatioF()
        size = int(self._square_size)
        pm = self.piece_renderer.pixmap(symbol, size, dpr)
        target = QtCore.QRectF(
            center.x() - self._square_size * scale / 2,
            center.y() - self._square_size * scale / 2,
            self._square_size * scale,
            self._square_size * scale,
        )
        painter.drawPixmap(target, pm, QtCore.QRectF(pm.rect()))

    def _paint_legal_targets(self, painter: QtGui.QPainter) -> None:
        if not self.show_legal_targets or not self._legal_targets:
            return
        for target in self._legal_targets:
            rect = self.square_rect(target)
            center = rect.center()
            if (
                self.state.board.is_capture(self._legal_targets[target])
                or self.state.board.piece_at(target) is not None
            ):
                radius = rect.width() * 0.44
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.setPen(
                    QtGui.QPen(QtGui.QColor(20, 26, 32, 170), rect.width() * 0.08)
                )
                painter.drawEllipse(center, radius, radius)
            else:
                radius = rect.width() * 0.16
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QColor(20, 26, 32, 150))
                painter.drawEllipse(center, radius, radius)

    def _paint_arrows(self, painter: QtGui.QPainter) -> None:
        if not self.navigation.arrows_enabled:
            return
        for arrow in self.navigation.arrows:
            try:
                start_sq = chess.parse_square(arrow.start)
                end_sq = chess.parse_square(arrow.end)
            except ValueError:
                continue
            if start_sq == end_sq:
                continue
            p1 = self.square_center(start_sq)
            p2 = self.square_center(end_sq)
            color = QtGui.QColor(arrow.color)
            color.setAlpha(int(255 * max(0.0, min(1.0, arrow.opacity))))
            width = max(4.0, self._square_size * 0.11)
            self._draw_arrow(painter, p1, p2, color, width)

    def _draw_arrow(
        self,
        painter: QtGui.QPainter,
        p1: QtCore.QPointF,
        p2: QtCore.QPointF,
        color: QtGui.QColor,
        width: float,
    ) -> None:
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        length = max(1e-6, (dx * dx + dy * dy) ** 0.5)
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        head_len = min(self._square_size * 0.42, length * 0.5)
        head_half = width * 1.55
        shaft_end = QtCore.QPointF(p2.x() - ux * head_len, p2.y() - uy * head_len)
        shaft_start = QtCore.QPointF(
            p1.x() + ux * width * 0.3, p1.y() + uy * width * 0.3
        )
        pen = QtGui.QPen(
            color,
            width,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.drawLine(shaft_start, shaft_end)
        head = QtGui.QPolygonF(
            [
                QtCore.QPointF(p2.x() - ux * 2, p2.y() - uy * 2),
                QtCore.QPointF(
                    shaft_end.x() + px * head_half, shaft_end.y() + py * head_half
                ),
                QtCore.QPointF(
                    shaft_end.x() - px * head_half, shaft_end.y() - py * head_half
                ),
            ]
        )
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(head)

    # ------------------------------------------------------------- mouse input
    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            sq = self.square_at(event.position())
            self._right_arrow_start = sq
            return
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        sq = self.square_at(event.position())
        if sq is None:
            return
        self._press_square = sq
        self._press_pos = event.position()

        if not self.interactive:
            return
        piece = self.state.board.piece_at(sq)
        if (
            self._allowed_color is not None
            and self.state.turn_color != self._allowed_color
        ):
            return
        if self._selected_square is not None and sq in self._legal_targets:
            self._attempt_move(self._legal_targets[sq])
            return
        if piece is not None and piece.color == self.state.turn_color:
            self._select_square(sq)
            self._dragging = None
            # Set up potential drag once mouse moves a few pixels.
        else:
            self._clear_selection()

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        self._hover_square = self.square_at(pos)
        if self._press_square is not None and self._press_pos is not None:
            delta = pos - self._press_pos
            if self._dragging is None and abs(delta.x()) + abs(delta.y()) > 5:
                piece = self.state.board.piece_at(self._press_square)
                if (
                    piece is not None
                    and piece.color == self.state.turn_color
                    and self.interactive
                ):
                    self._dragging = self._legal_targets.get(self._press_square)
                    # Build a Move even when there are multiple targets
                    self._dragging = self._move_from_piece(self._press_square)
            if self._dragging is not None:
                self._drag_pos = pos
                self.update()
        self.update()

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            if self._right_arrow_start is not None:
                end_sq = self.square_at(event.position())
                if end_sq is not None:
                    self._handle_right_click(
                        self._right_arrow_start, end_sq, event.modifiers()
                    )
            self._right_arrow_start = None
            return
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        if self._dragging is not None:
            target = self.square_at(pos)
            self._dragging = None
            self._drag_pos = None
            self._press_square = None
            if target is not None and target in self._legal_targets:
                self._attempt_move(self._legal_targets[target])
            elif target == self._selected_square:
                pass
            else:
                self.update()
            return
        self._press_square = None
        self._press_pos = None
        self.update()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        self.mousePressEvent(event)

    def _handle_right_click(
        self, start: int, end: int, modifiers: QtCore.Qt.KeyboardModifiers
    ) -> None:
        start_name = chess.square_name(start)
        end_name = chess.square_name(end)
        if start == end:
            self.navigation.toggle_highlight(start_name)
        elif modifiers & QtCore.Qt.KeyboardModifier.ShiftModifier:
            self.navigation.toggle_highlight(end_name)
        elif modifiers & QtCore.Qt.KeyboardModifier.ControlModifier:
            self.navigation.clear_user_arrows()
            self.navigation.clear_user_highlights()
        else:
            self.navigation.add_user_arrow(start_name, end_name)
        self.update()

    def _move_from_piece(self, from_sq: int) -> chess.Move | None:
        targets = self._legal_targets
        if not targets:
            return None
        first = next(iter(targets.values()))
        return chess.Move(from_sq, first.to_square)

    def _select_square(self, square: int) -> None:
        self._selected_square = square
        self._legal_targets = {}
        for move in self.state.legal_moves():
            if move.from_square == square:
                # Default to queen promotion for click-to-move; dialog is offered on drag.
                existing = self._legal_targets.get(move.to_square)
                if existing is None or (move.promotion == chess.QUEEN):
                    self._legal_targets[move.to_square] = move
        self.update()

    def _clear_selection(self) -> None:
        self._selected_square = None
        self._legal_targets = {}
        self.update()

    def _attempt_move(self, move: chess.Move) -> None:
        if move.promotion is not None and move.promotion != chess.QUEEN:
            pass
        # If the move is a pawn reaching the last rank, ask for promotion piece.
        piece = self.state.board.piece_at(move.from_square)
        if piece is not None and piece.piece_type == chess.PAWN:
            target_rank = chess.square_rank(move.to_square)
            if (piece.color == chess.WHITE and target_rank == 7) or (
                piece.color == chess.BLACK and target_rank == 0
            ):
                if move.promotion is None or move.promotion != chess.QUEEN or True:
                    self._promotion_move = move
                    self._clear_selection()
                    self._show_promotion_dialog(move)
                    return
        self._clear_selection()
        self.moveRequested.emit(move.uci())

    def _show_promotion_dialog(self, base_move: chess.Move) -> None:
        """Show a small inline promotion picker anchored over the board."""
        rect = self.square_rect(base_move.to_square)
        color = self.state.board.color_at(base_move.from_square)
        color = chess.WHITE if color else chess.BLACK
        self._promotion_overlay = PromotionPopup(
            self, base_move, color, self.square_rect(base_move.to_square)
        )
        self._promotion_overlay.selected.connect(self._on_promotion_selected)
        self._promotion_overlay.cancelled.connect(self._clear_selection)
        self._promotion_overlay.show()

    def _on_promotion_selected(self, uci: str) -> None:
        self.moveRequested.emit(uci)
        self._clear_selection()

    # ------------------------------------------------------------- keyboard
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:  # noqa: N802
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self._clear_selection()
            self.navigation.reset_user()
            self.update()
            return
        if event.key() == QtCore.Qt.Key.Key_F:
            self.flip()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:  # noqa: N802
        self._bg_key = None
        super().resizeEvent(event)


class PromotionPopup(QtWidgets.QWidget):
    """Popup with four promotion choices rendered as piece icons."""

    selected = QtCore.Signal(str)
    cancelled = QtCore.Signal()

    def __init__(
        self,
        parent: QtWidgets.QWidget,
        base_move: chess.Move,
        color: chess.Color,
        anchor: QtCore.QRectF,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.base_move = base_move
        self.color = color
        self.anchor = anchor
        self.setWindowFlags(
            QtCore.Qt.WindowType.Popup | QtCore.Qt.WindowType.FramelessWindowHint
        )
        self.setStyleSheet(
            "background:#1b222d;border:1px solid #3b82f6;border-radius:8px;"
        )
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.renderer = PieceRenderer()
        size = int(max(38, anchor.width() * 0.8))
        for piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
            symbol = chess.piece_symbol(piece_type)
            symbol = symbol.upper() if color == chess.WHITE else symbol.lower()
            btn = QtWidgets.QPushButton()
            btn.setFixedSize(size, size)
            btn.setIcon(QtGui.QIcon(self.renderer.pixmap(symbol, size - 6)))
            btn.setIconSize(QtCore.QSize(size - 6, size - 6))
            btn.clicked.connect(lambda _=False, pt=piece_type: self._choose(pt))
            layout.addWidget(btn)
        self.adjustSize()
        global_pos = parent.mapToGlobal(anchor.topLeft())
        # Place beside the promotion square, clamped to the board.
        x = global_pos.x()
        if anchor.center().x() > parent.width() / 2:
            x = parent.mapToGlobal(anchor.bottomRight()).x() + 4
        y = global_pos.y()
        self.move(x, y)

    def _choose(self, piece_type: chess.PieceType) -> None:
        move = chess.Move(
            self.base_move.from_square, self.base_move.to_square, promotion=piece_type
        )
        self.selected.emit(move.uci())
        self.close()

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:  # noqa: N802
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.cancelled.emit()
            self.close()
            return
        super().keyPressEvent(event)
