"""PySide6 desktop GUI for pyscope-rtl (Linux).

One IR, many views: every tab renders the same :class:`~.ir.Design`
produced by :func:`~.frontend.load_design`, and every analysis result
comes from :mod:`.analysis`.  This module contains presentation code
only.  ``wave`` and ``sim`` are imported lazily so the GUI still starts
when those optional modules are unavailable.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPen,
    QPolygonF,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollBar,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import analysis
from .frontend import load_design
from .ir import Design, Instance, SourceLoc

# ---------------------------------------------------------------- palette
# Design tokens: see DESIGN.md. Light is the default (Primer-style:
# white canvas, #f6f8fa panels, 1px borders, blue only for interactive
# elements); dark remains available from the View menu. Chrome and
# canvas always share one theme.
THEMES = {
    "light": {
        "canvas": "#ffffff", "surface": "#ffffff", "panel": "#f6f8fa",
        "raised": "#ffffff", "hover": "#eef1f4", "alt": "#f6f8fa",
        "border": "#d1d9e0", "text": "#1f2328", "muted": "#59636e",
        "accent": "#0969da", "selection": "#ddf4ff",
        "selection_text": "#1f2328", "disabled": "#8b949e",
        "scroll": "#c3ccd4", "scroll_hover": "#a8b3bd",
        "box": "#f6f8fa", "child": "#ddf4ff", "ff": "#f3e8fd",
        "comb": "#dafbe1", "port": "#fff8c5", "latch": "#ffebe9",
        "edge": "#59636e", "warn": "#9a6700", "bad": "#cf222e",
        "good": "#1a7f37", "feedback": "#bc4c00", "grid": "#eaeef2",
        "fsm_current": "#dafbe1", "fsm_normal": "#f6f8fa",
        "fsm_dead": "#ffebe9",
    },
    "dark": {
        "canvas": "#1e2126", "surface": "#23262d", "panel": "#262a31",
        "raised": "#2b3038", "hover": "#333945", "alt": "#2a2f37",
        "border": "#3a4049", "text": "#e6e9ee", "muted": "#9aa3b2",
        "accent": "#4da3ff", "selection": "#2f4a6b",
        "selection_text": "#ffffff", "disabled": "#6b7280",
        "scroll": "#3a4049", "scroll_hover": "#4a515e",
        "box": "#2b3038", "child": "#243447", "ff": "#3a2f47",
        "comb": "#274033", "port": "#3d3a26", "latch": "#4a2b2b",
        "edge": "#8a93a3", "warn": "#ffb454", "bad": "#ff6b6b",
        "good": "#51cf66", "feedback": "#d08a4a", "grid": "#2e333c",
        "fsm_current": "#2f5d3a", "fsm_normal": "#33373f",
        "fsm_dead": "#5d3a2f",
    },
}
THEME = dict(THEMES["light"])


def _col(key: str) -> QColor:
    return QColor(THEME[key])


COL_BG = _col("canvas")
COL_BOX = _col("box")
COL_CHILD = _col("child")
COL_FF = _col("ff")
COL_COMB = _col("comb")
COL_PORT = _col("port")
COL_EDGE = _col("edge")
COL_TEXT = _col("text")
COL_MUTED = _col("muted")
COL_ACCENT = _col("accent")
COL_WARN = _col("warn")
COL_BAD = _col("bad")
COL_GOOD = _col("good")
MONO = QFont("monospace", 9)


def apply_theme(name: str) -> None:
    """Switch the module-level palette; callers redraw their views."""
    global COL_BG, COL_BOX, COL_CHILD, COL_FF, COL_COMB, COL_PORT
    global COL_EDGE, COL_TEXT, COL_MUTED, COL_ACCENT, COL_WARN
    global COL_BAD, COL_GOOD
    THEME.clear()
    THEME.update(THEMES[name])
    COL_BG, COL_BOX = _col("canvas"), _col("box")
    COL_CHILD, COL_FF = _col("child"), _col("ff")
    COL_COMB, COL_PORT = _col("comb"), _col("port")
    COL_EDGE, COL_TEXT = _col("edge"), _col("text")
    COL_MUTED, COL_ACCENT = _col("muted"), _col("accent")
    COL_WARN, COL_BAD, COL_GOOD = _col("warn"), _col("bad"), _col("good")


def stylesheet() -> str:
    t = THEME
    return f"""
QWidget {{ background: {t["surface"]}; color: {t["text"]}; font-size: 10pt; }}
QMainWindow, QDialog {{ background: {t["surface"]}; }}
QMenuBar {{ background: {t["panel"]}; border-bottom: 1px solid {t["border"]};
            padding: 2px 4px; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background: {t["hover"]}; }}
QMenu {{ background: {t["raised"]}; border: 1px solid {t["border"]}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t["selection"]}; color: {t["selection_text"]}; }}
QToolBar {{ background: {t["panel"]}; border: none;
            border-bottom: 1px solid {t["border"]}; spacing: 6px; padding: 6px 8px; }}
QToolBar QToolButton {{ padding: 5px 12px; border: 1px solid {t["border"]};
                        border-radius: 6px; background: {t["raised"]}; }}
QToolBar QToolButton:hover {{ background: {t["hover"]}; border-color: {t["accent"]}; }}
QStatusBar {{ background: {t["panel"]}; color: {t["muted"]};
              border-top: 1px solid {t["border"]}; }}
QStatusBar::item {{ border: none; }}
QTabWidget::pane {{ border: 1px solid {t["border"]}; border-radius: 6px;
                    background: {t["surface"]}; top: -1px; }}
QTabBar::tab {{ background: {t["panel"]}; color: {t["muted"]}; padding: 7px 14px;
                border: 1px solid {t["border"]}; border-bottom: none;
                border-top-left-radius: 6px; border-top-right-radius: 6px;
                margin-right: 2px; }}
QTabBar::tab:selected {{ background: {t["surface"]}; color: {t["text"]};
                         border-top: 2px solid {t["accent"]}; padding-top: 6px; }}
QTabBar::tab:hover:!selected {{ color: {t["text"]}; background: {t["hover"]}; }}
QPushButton {{ background: {t["raised"]}; border: 1px solid {t["border"]};
               border-radius: 6px; padding: 5px 14px; }}
QPushButton:hover {{ background: {t["hover"]}; border-color: {t["accent"]}; }}
QPushButton:pressed {{ background: {t["selection"]}; }}
QPushButton:disabled {{ color: {t["disabled"]}; background: {t["panel"]}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {t["canvas"]}; border: 1px solid {t["border"]};
    border-radius: 6px; padding: 5px 8px;
    selection-background-color: {t["selection"]}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t["accent"]}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {t["raised"]};
    border: 1px solid {t["border"]};
    selection-background-color: {t["selection"]}; }}
QTreeWidget, QListWidget, QTableWidget {{
    background: {t["surface"]}; alternate-background-color: {t["alt"]};
    border: 1px solid {t["border"]}; border-radius: 6px; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 3px 6px; border-radius: 4px; }}
QTreeWidget::item:selected, QListWidget::item:selected,
QTableWidget::item:selected {{ background: {t["selection"]};
                               color: {t["selection_text"]}; }}
QTreeWidget::item:hover:!selected, QListWidget::item:hover:!selected {{
    background: {t["hover"]}; }}
QHeaderView::section {{ background: {t["panel"]}; color: {t["muted"]};
    padding: 6px 8px; border: none; border-right: 1px solid {t["border"]};
    border-bottom: 1px solid {t["border"]}; font-weight: 600; }}
QTableWidget {{ gridline-color: {t["border"]}; }}
QTableWidget::item {{ padding: 3px 8px; }}
QPlainTextEdit, QTextEdit {{ background: {t["canvas"]}; color: {t["text"]};
    border: 1px solid {t["border"]}; border-radius: 6px;
    selection-background-color: {t["selection"]}; }}
QSplitter::handle {{ background: {t["surface"]}; width: 6px; height: 6px; }}
QSplitter::handle:hover {{ background: {t["border"]}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {t["scroll"]};
    border-radius: 5px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {t["scroll_hover"]}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {t["scroll"]};
    border-radius: 5px; min-width: 32px; }}
QScrollBar::handle:horizontal:hover {{ background: {t["scroll_hover"]}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLabel {{ background: transparent; }}
QCheckBox {{ spacing: 6px; }}
"""


def _loc_tuple(loc: Optional[SourceLoc]) -> tuple[str, int]:
    if loc is None:
        return ("", 0)
    return (loc.file or "", int(loc.line or 0))


# ---------------------------------------------------------------- widgets


class ZoomGraphicsView(QGraphicsView):
    """Graphics view with Ctrl+wheel zoom and drag panning."""

    def __init__(self, scene: QGraphicsScene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(COL_BG))

    def wheelEvent(self, event):  # noqa: N802 (Qt name)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
            event.accept()
        else:
            super().wheelEvent(event)

    def zoom_by(self, factor: float) -> None:
        self.scale(factor, factor)

    _fit_pending = True

    def request_fit(self) -> None:
        """Fit the whole scene next time the view is shown (or now)."""
        self._fit_pending = True
        if self.isVisible() and self.width() > 50:
            self.zoom_fit()

    def showEvent(self, event):  # noqa: N802 (Qt name)
        super().showEvent(event)
        if self._fit_pending:
            self.zoom_fit()

    def zoom_fit(self) -> None:
        rect = self.scene().itemsBoundingRect()
        if not rect.isEmpty() and self.width() > 50:
            self.fitInView(rect.adjusted(-20, -20, 20, 20),
                           Qt.AspectRatioMode.KeepAspectRatio)
            self._fit_pending = False


class BoxItem(QGraphicsRectItem):
    """A labelled diagram box; click -> source, double-click -> drill."""

    def __init__(self, x, y, w, h, title, subtitle, fill,
                 on_click: Optional[Callable] = None,
                 on_double: Optional[Callable] = None,
                 rounded: bool = False):
        super().__init__(x, y, w, h)
        self._on_click = on_click
        self._on_double = on_double
        self.setBrush(QBrush(fill))
        self.setPen(QPen(COL_EDGE, 1))
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable)
        lines = [title] + ([subtitle] if subtitle else [])
        for i, line in enumerate(lines):
            text = QGraphicsSimpleTextItem(line, self)
            text.setBrush(QBrush(COL_TEXT if i == 0 else COL_MUTED))
            font = QFont("sans", 9 if i == 0 else 8)
            font.setBold(i == 0)
            text.setFont(font)
            tw = text.boundingRect().width()
            text.setPos(x + max(4.0, (w - tw) / 2), y + 4 + i * 15)
        self._rounded = rounded
        self._fill = fill

    def paint(self, painter, option, widget=None):
        # Rounded corners + accent border when selected; the default
        # rect paint (square, dashed selection) looked unfinished.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(COL_ACCENT if self.isSelected() else COL_EDGE,
                   1.6 if self.isSelected() else 1.0)
        painter.setPen(pen)
        painter.setBrush(QBrush(self._fill))
        painter.drawRoundedRect(self.rect(), 6, 6)

    def mousePressEvent(self, event):  # noqa: N802
        if self._on_click:
            self._on_click()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if self._on_double:
            self._on_double()
        super().mouseDoubleClickEvent(event)


def _edge_item(scene, x1, y1, x2, y2, label="", color=None,
               arrow=False, dashed=False):
    color = color if color is not None else COL_EDGE
    pen = QPen(color, 1)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    line = QGraphicsLineItem(x1, y1, x2, y2)
    line.setPen(pen)
    line.setZValue(-1)
    scene.addItem(line)
    if arrow:
        ang = math.atan2(y2 - y1, x2 - x1)
        size = 8.0
        pts = [QPointF(x2, y2),
               QPointF(x2 - size * math.cos(ang - 0.45),
                       y2 - size * math.sin(ang - 0.45)),
               QPointF(x2 - size * math.cos(ang + 0.45),
                       y2 - size * math.sin(ang + 0.45))]
        head = QGraphicsPolygonItem(QPolygonF(pts))
        head.setBrush(QBrush(color))
        head.setPen(QPen(color))
        scene.addItem(head)
    if label:
        text = QGraphicsSimpleTextItem(label)
        text.setBrush(QBrush(COL_MUTED))
        text.setFont(QFont("sans", 7))
        tx, ty = (x1 + x2) / 2 + 2, (y1 + y2) / 2 - 12
        # Canvas-coloured backing so the label stays readable over lines.
        br = text.boundingRect()
        backing = QGraphicsRectItem(tx - 2, ty - 1,
                                    br.width() + 4, br.height() + 2)
        backing.setBrush(QBrush(COL_BG))
        backing.setPen(QPen(Qt.PenStyle.NoPen))
        backing.setZValue(-0.5)
        scene.addItem(backing)
        text.setPos(tx, ty)
        scene.addItem(text)
    return line


class _LineNumberArea(QWidget):
    def __init__(self, editor: "SourceView"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):  # noqa: N802
        return QSize(self._editor.line_number_width(), 0)

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)


class SourceView(QPlainTextEdit):
    """Read-only source view with a line-number gutter."""

    word_double_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFont(MONO)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._area = _LineNumberArea(self)
        self.blockCountChanged.connect(lambda _n: self._update_gutter())
        self.updateRequest.connect(self._on_update_request)
        self._update_gutter()
        self.current_file = ""

    def line_number_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter(self):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _on_update_request(self, rect, dy):
        if dy:
            self._area.scroll(0, dy)
        else:
            self._area.update(0, rect.y(), self._area.width(), rect.height())

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._area.setGeometry(QRect(cr.left(), cr.top(),
                                     self.line_number_width(), cr.height()))

    def paint_line_numbers(self, event):
        painter = QPainter(self._area)
        painter.fillRect(event.rect(), _col("panel"))
        painter.setFont(MONO)
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block)
                  .translated(self.contentOffset()).top())
        height = int(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and top + height >= event.rect().top():
                painter.setPen(COL_MUTED)
                painter.drawText(0, top, self._area.width() - 4, height,
                                 Qt.AlignmentFlag.AlignRight, str(number + 1))
            block = block.next()
            top += height
            number += 1

    def open_at(self, path: str, line: int = 0) -> bool:
        if not path or not os.path.isfile(path):
            return False
        if os.path.abspath(path) != os.path.abspath(self.current_file or ""):
            try:
                text = Path(path).read_text(errors="replace")
            except OSError:
                return False
            self.setPlainText(text)
            self.current_file = path
        if line and line > 0:
            block = self.document().findBlockByLineNumber(line - 1)
            if block.isValid():
                cursor = QTextCursor(block)
                self.setTextCursor(cursor)
                self.centerCursor()
                selection = QTextEdit.ExtraSelection()
                selection.cursor = cursor
                fmt = selection.format
                fmt.setBackground(_col("selection"))
                fmt.setProperty(QTextFormat.Property.FullWidthSelection, True)
                selection.format = fmt
                self.setExtraSelections([selection])
        return True

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        super().mouseDoubleClickEvent(event)
        word = self.textCursor().selectedText().strip()
        if word:
            self.word_double_clicked.emit(word)


class WaveCanvas(QWidget):
    """Waveform painter; only the visible time range is drawn."""

    cursor_moved = Signal(float)

    LABEL_W = 190
    ROW_H = 30
    RULER_H = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.waveform = None
        self.enum_map: dict = {}
        self.widths: dict[str, int] = {}
        self.signals: list[str] = []
        self.cursor_time: float = 0.0
        self.markers: list[Optional[float]] = [None, None]
        self.offset_time: float = 0.0  # time at left edge of plot area
        self.px_per_unit: float = 4.0
        self.setMinimumHeight(200)
        self.setMouseTracking(True)
        self._dragging = False

    # -- geometry helpers -------------------------------------------------
    def _plot_w(self) -> int:
        return max(50, self.width() - self.LABEL_W)

    def time_to_x(self, t: float) -> float:
        return self.LABEL_W + (t - self.offset_time) * self.px_per_unit

    def x_to_time(self, x: float) -> float:
        return self.offset_time + (x - self.LABEL_W) / self.px_per_unit

    def visible_range(self) -> tuple[float, float]:
        return self.offset_time, self.x_to_time(self.width())

    def end_time(self) -> float:
        return float(getattr(self.waveform, "end_time", 0) or 0)

    def fit(self):
        end = self.end_time()
        if end > 0:
            self.px_per_unit = max(1e-9, self._plot_w() / end)
            self.offset_time = 0.0
        self.update()

    def zoom(self, factor: float):
        centre = self.x_to_time(self.LABEL_W + self._plot_w() / 2)
        self.px_per_unit = min(1e6, max(1e-9, self.px_per_unit * factor))
        self.offset_time = centre - (self._plot_w() / 2) / self.px_per_unit
        self.update()

    def set_cursor(self, t: float, emit: bool = True):
        self.cursor_time = max(0.0, float(t))
        if emit:
            self.cursor_moved.emit(self.cursor_time)
        self.update()

    # -- mouse -------------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        if event.position().x() < self.LABEL_W:
            return
        t = max(0.0, self.x_to_time(event.position().x()))
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.markers[0] = t
        elif event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.markers[1] = t
        else:
            self._dragging = True
            self.set_cursor(t)
        self.update()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._dragging:
            self.set_cursor(max(0.0, self.x_to_time(event.position().x())))

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._dragging = False

    def wheelEvent(self, event):  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)
        else:
            step = (event.angleDelta().y() / 120.0) * self._plot_w() * 0.1
            self.offset_time = max(0.0, self.offset_time - step / self.px_per_unit)
            self.update()
        event.accept()

    # -- painting ------------------------------------------------------------
    def _format(self, name, value) -> str:
        fmt = getattr(self.waveform, "format_value", None)
        if fmt is not None:
            try:
                return str(fmt(name, value, self.enum_map))
            except Exception:
                pass
        return "" if value is None else str(value)

    def _changes(self, name, t0, t1):
        fn = getattr(self.waveform, "changes_in_range", None)
        if fn is None:
            return []
        try:
            return list(fn(name, t0, t1))
        except Exception:
            return []

    def _value_at(self, name, t):
        fn = getattr(self.waveform, "value_at", None)
        if fn is None:
            return None
        try:
            return fn(name, t)
        except Exception:
            return None

    @staticmethod
    def _is_one(value) -> Optional[bool]:
        if isinstance(value, bool):
            return value
        if isinstance(value, int):
            return value != 0
        text = str(value).strip().lower()
        if text in ("1", "1'b1", "true"):
            return True
        if text in ("0", "1'b0", "false"):
            return False
        return None

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), COL_BG)
        painter.setFont(QFont("sans", 8))
        if self.waveform is None:
            painter.setPen(COL_MUTED)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "No waveform loaded — open a VCD file")
            return
        t0, t1 = self.visible_range()
        # ruler
        painter.setPen(COL_MUTED)
        span = max(t1 - t0, 1e-9)
        step = 10 ** math.floor(math.log10(span / 8)) if span > 0 else 1
        if span / step > 16:
            step *= 2
        t = math.floor(t0 / step) * step
        while t <= t1:
            x = self.time_to_x(t)
            if x >= self.LABEL_W:
                painter.drawLine(int(x), self.RULER_H - 5, int(x), self.RULER_H)
                painter.drawText(int(x) + 2, 2, 90, self.RULER_H - 4,
                                 Qt.AlignmentFlag.AlignLeft, f"{t:g}")
            t += step
        painter.drawLine(self.LABEL_W, self.RULER_H, self.width(), self.RULER_H)

        for row, name in enumerate(self.signals):
            y = self.RULER_H + row * self.ROW_H
            if y > self.height():
                break
            painter.setPen(COL_TEXT)
            label = name if len(name) <= 34 else "…" + name[-33:]
            painter.drawText(4, y, self.LABEL_W - 8, self.ROW_H,
                             Qt.AlignmentFlag.AlignVCenter, label)
            painter.setPen(_col("grid"))
            painter.drawLine(0, y + self.ROW_H, self.width(), y + self.ROW_H)
            width = self.widths.get(name, 1)
            changes = self._changes(name, t0, t1)
            # normalise to (time, value) pairs
            points: list[tuple[float, object]] = []
            initial = self._value_at(name, t0)
            points.append((t0, initial))
            for item in changes:
                try:
                    ct, cv = item[0], item[1]
                except Exception:
                    continue
                if ct > t0:
                    points.append((float(ct), cv))
            points.append((t1, points[-1][1] if points else None))
            if width <= 1:
                self._paint_bit(painter, y, points)
            else:
                self._paint_bus(painter, y, name, points)

        # markers + cursor
        for marker, colour in zip(self.markers, (COL_GOOD, COL_WARN)):
            if marker is not None:
                x = self.time_to_x(marker)
                if self.LABEL_W <= x <= self.width():
                    painter.setPen(QPen(colour, 1, Qt.PenStyle.DashLine))
                    painter.drawLine(int(x), self.RULER_H, int(x), self.height())
        x = self.time_to_x(self.cursor_time)
        if self.LABEL_W <= x <= self.width():
            painter.setPen(QPen(COL_ACCENT, 1))
            painter.drawLine(int(x), 0, int(x), self.height())
            painter.setPen(COL_ACCENT)
            painter.drawText(int(x) + 3, 2, 120, self.RULER_H,
                             Qt.AlignmentFlag.AlignLeft, f"{self.cursor_time:g}")

    def _paint_bit(self, painter, y, points):
        hi, lo = y + 5, y + self.ROW_H - 6
        painter.setPen(QPen(COL_GOOD, 1))
        prev_x = prev_y = None
        for i in range(len(points) - 1):
            t, value = points[i]
            t_next = points[i + 1][0]
            x1 = max(self.LABEL_W, self.time_to_x(t))
            x2 = min(self.width(), self.time_to_x(t_next))
            one = self._is_one(value)
            yy = hi if one else lo
            if one is None:  # x/z
                painter.setPen(QPen(COL_BAD, 1))
                painter.drawLine(int(x1), (hi + lo) // 2, int(x2), (hi + lo) // 2)
                painter.setPen(QPen(COL_GOOD, 1))
            else:
                if prev_y is not None and prev_y != yy:
                    painter.drawLine(int(x1), prev_y, int(x1), yy)
                painter.drawLine(int(x1), yy, int(x2), yy)
            prev_x, prev_y = x2, yy

    def _paint_bus(self, painter, y, name, points):
        top, bottom = y + 5, y + self.ROW_H - 6
        mid = (top + bottom) // 2
        for i in range(len(points) - 1):
            t, value = points[i]
            t_next = points[i + 1][0]
            x1 = max(self.LABEL_W, self.time_to_x(t))
            x2 = min(self.width(), self.time_to_x(t_next))
            if x2 - x1 < 2:
                continue
            painter.setPen(QPen(COL_ACCENT, 1))
            painter.drawLine(int(x1), top, int(x2), top)
            painter.drawLine(int(x1), bottom, int(x2), bottom)
            painter.drawLine(int(x1), top, int(x1), bottom)
            text = self._format(name, value)
            if text and x2 - x1 > 24:
                painter.setPen(COL_TEXT)
                painter.drawText(int(x1) + 3, top, int(x2 - x1) - 6,
                                 bottom - top, Qt.AlignmentFlag.AlignCenter,
                                 text)


class _SimWorker(QThread):
    finished_result = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):  # noqa: D102
        try:
            self.finished_result.emit(self._fn())
        except Exception as exc:  # surfaced in the Stim log
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.horizontalHeader().setSectionResizeMode(
        QHeaderView.ResizeMode.Stretch)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(26)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    return table


def _fill_table(table: QTableWidget, rows: list[list[str]],
                locs: Optional[list[tuple[str, int]]] = None):
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            if c == 0 and locs is not None:
                item.setData(Qt.ItemDataRole.UserRole, locs[r])
            table.setItem(r, c, item)


class MainWindow(QMainWindow):
    """Main window: hierarchy on the left, tabbed views in the centre."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("pyscope-rtl")
        self.theme_name = "light"
        apply_theme(self.theme_name)
        self.setStyleSheet(stylesheet())
        self.resize(1280, 800)
        self.design: Optional[Design] = None
        self.inputs: list[str] = []
        self.selected: Optional[Instance] = None
        self.fsms: list = []
        self.waveform = None
        self._sim_worker: Optional[_SimWorker] = None
        self._stim_cycles = 16

        self._build_actions()
        self._build_layout()
        self.statusBar().showMessage("Open SystemVerilog files or a folder")

    # ------------------------------------------------------------ layout
    def _build_actions(self):
        menu = self.menuBar().addMenu("&File")
        toolbar = QToolBar("Main", self)
        self.addToolBar(toolbar)
        for label, slot in (("Open &Files…", self._open_files_dialog),
                            ("Open F&older…", self._open_folder_dialog)):
            action = QAction(label, self)
            action.triggered.connect(slot)
            menu.addAction(action)
            toolbar.addAction(action)
        menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" Top: "))
        self.top_combo = QComboBox()
        self.top_combo.setMinimumWidth(160)
        self.top_combo.currentIndexChanged.connect(self._on_top_changed)
        toolbar.addWidget(self.top_combo)
        view_menu = self.menuBar().addMenu("&View")
        self._theme_actions = {}
        for name, label in (("light", "&Light theme"), ("dark", "&Dark theme")):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(name == self.theme_name)
            action.triggered.connect(
                lambda _checked=False, n=name: self.set_theme(n))
            view_menu.addAction(action)
            self._theme_actions[name] = action

    def set_theme(self, name: str):
        """Switch light/dark and redraw the canvas views."""
        if name not in THEMES:
            return
        self.theme_name = name
        apply_theme(name)
        self.setStyleSheet(stylesheet())
        for theme_name, action in self._theme_actions.items():
            action.setChecked(theme_name == name)
        for view in (getattr(self, "overview_view", None),
                     getattr(self, "diagram_view", None),
                     getattr(self, "fsm_view", None)):
            if view is not None:
                view.setBackgroundBrush(QBrush(COL_BG))
        if getattr(self, "overview_scene", None) is not None:
            self._render_overview()
        if self.selected is not None:
            self._render_diagram(self.selected)
        if getattr(self, "fsm_combo", None) is not None:
            self._render_fsm()
        if getattr(self, "wave_canvas", None) is not None:
            self.wave_canvas.update()
        if getattr(self, "source_view", None) is not None:
            self.source_view.viewport().update()
            self.source_view._area.update()

    def _build_layout(self):
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(8, 8, 4, 8)
        left_layout.setSpacing(8)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText(
            "Search signal / instance / state, Enter to jump")
        self.search_box.returnPressed.connect(self._on_search)
        left_layout.addWidget(self.search_box)
        self.search_results = QListWidget()
        self.search_results.setMaximumHeight(160)
        self.search_results.hide()  # only takes space once there are hits
        self.search_results.itemDoubleClicked.connect(self._on_search_result)
        left_layout.addWidget(self.search_results)
        self.hierarchy = QTreeWidget()
        self.hierarchy.setHeaderLabels(["Hierarchy"])
        self.hierarchy.itemClicked.connect(
            lambda item, _c: self._on_hierarchy_item(item, drill=False))
        self.hierarchy.itemDoubleClicked.connect(
            lambda item, _c: self._on_hierarchy_item(item, drill=True))
        left_layout.addWidget(self.hierarchy)
        splitter.addWidget(left)

        self.tabs = QTabWidget()
        self._build_overview_tab()
        self._build_diagram_tab()
        self._build_fsm_tab()
        self._build_source_tab()
        self._build_wave_tab()
        self._build_trace_tab()
        self._build_pipeline_tab()
        self.cdc_table = _table(["Signal", "From clock", "To clock",
                                 "Destination register", "Width", "Note"])
        self.tabs.addTab(self.cdc_table, "CDC")
        self.lint_table = _table(["Kind", "Signal", "Message", "Location"])
        self.tabs.addTab(self.lint_table, "Lint")
        self.diag_table = _table(["Severity", "Code", "Message", "Location"])
        self.tabs.addTab(self.diag_table, "Diagnostics")
        for table in (self.cdc_table, self.lint_table, self.diag_table):
            table.itemDoubleClicked.connect(self._on_table_double_click)
        self._build_stim_tab()
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([240, 960])
        self.hierarchy.setMinimumWidth(180)
        self.setCentralWidget(splitter)

    # ------------------------------------------------------------ public
    def open_paths(self, paths: Iterable[str], top: str = "") -> Design:
        """Load a design from files/folders and refresh every view."""
        self.inputs = [str(p) for p in paths]
        self.design = load_design(self.inputs, top=top)
        self.fsms = analysis.extract_fsms(self.design)
        self.top_combo.blockSignals(True)
        self.top_combo.clear()
        for inst in self.design.tops:
            self.top_combo.addItem(f"{inst.name} ({inst.module})", inst.path)
        self.top_combo.blockSignals(False)
        self._refresh_hierarchy()
        self._render_overview()
        self._refresh_tables()
        self._refresh_fsm_combo()
        self._refresh_stim()
        self._refresh_wave_signal_choices()
        if self.design.tops:
            self.select_instance(self.design.tops[0])
        errors = sum(1 for d in self.design.diagnostics
                     if d.severity == "error")
        self.statusBar().showMessage(
            f"Loaded {len(self.design.files)} file(s), "
            f"{sum(1 for _ in self.design.all_instances())} instance(s), "
            f"{len(self.fsms)} FSM(s), {errors} error(s)")
        return self.design

    def open_waveform(self, path: str):
        """Load a waveform into the Wave tab.

        FSDB / SHM / FST inputs are converted to VCD first via the
        vendor tool (see wave_import.py); the conversion log is shown
        in the status bar, failures raise RuntimeError with the log.
        """
        from .wave_import import convert_waveform

        result = convert_waveform(path)
        if not result.ok:
            raise RuntimeError(result.log)
        if result.format != "vcd":
            self.statusBar().showMessage(
                f"Converted {result.format.upper()} -> {result.vcd_path}")
            path = str(result.vcd_path)
        from . import wave as wave_mod  # lazy: optional module

        self.waveform = wave_mod.Waveform(path)
        self.wave_canvas.waveform = self.waveform
        self.wave_canvas.enum_map = (
            self.design.enum_map() if self.design else {})
        self.wave_canvas.widths = self._signal_widths()
        width_fn = getattr(self.waveform, "width", None)
        if width_fn is not None:
            for name in self.waveform.signals():
                try:
                    self.wave_canvas.widths[name] = int(width_fn(name))
                except Exception:
                    pass
        self._refresh_wave_signal_choices()
        if not self.wave_canvas.signals:
            for name in list(self.waveform.signals())[:12]:
                self.add_wave_signal(name)
        self.wave_canvas.fit()
        self._sync_wave_scroll()
        self.statusBar().showMessage(f"Waveform: {path}")
        return self.waveform

    def add_wave_signal(self, name: str):
        if name and name not in self.wave_canvas.signals:
            self.wave_canvas.signals.append(name)
            self.wave_list.addItem(QListWidgetItem(name))
            self.wave_canvas.update()

    def select_instance(self, inst: Instance, drill: bool = False):
        self.selected = inst
        self._render_diagram(inst)
        self._refresh_fsm_combo()
        self.statusBar().showMessage(f"{inst.path}  ({inst.module})")
        if drill:
            self.tabs.setCurrentWidget(self.diagram_tab)

    def show_source(self, loc: Optional[SourceLoc], switch: bool = True):
        path, line = _loc_tuple(loc)
        if path and self.source_view.open_at(path, line):
            self.source_label.setText(f"{path}:{line}" if line else path)
            if switch:
                self.tabs.setCurrentWidget(self.source_tab)
            return True
        return False

    # ------------------------------------------------------------ dialogs
    def _open_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open SystemVerilog files", "",
            "SystemVerilog (*.sv *.svh *.v *.vh *.f);;All files (*)")
        if files:
            self._guarded_open(files)

    def _open_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Open folder")
        if folder:
            self._guarded_open([folder])

    def _guarded_open(self, paths):
        try:
            self.open_paths(paths)
        except Exception as exc:
            QMessageBox.warning(self, "pyscope-rtl",
                                f"Could not load design:\n{exc}")

    def _on_top_changed(self, index: int):
        if self.design is None or index < 0:
            return
        path = self.top_combo.itemData(index)
        inst = self.design.find_instance(path) if path else None
        if inst is not None:
            self.select_instance(inst, drill=True)

    # ------------------------------------------------------------ hierarchy
    def _refresh_hierarchy(self):
        self.hierarchy.clear()
        if self.design is None:
            return

        def add(parent_item, inst: Instance):
            item = QTreeWidgetItem([f"{inst.name} : {inst.module}"])
            item.setData(0, Qt.ItemDataRole.UserRole, inst.path)
            if parent_item is None:
                self.hierarchy.addTopLevelItem(item)
            else:
                parent_item.addChild(item)
            for child in inst.children:
                add(item, child)
            item.setExpanded(True)

        for top in self.design.tops:
            add(None, top)

    def _on_hierarchy_item(self, item, drill: bool):
        if self.design is None:
            return
        inst = self.design.find_instance(item.data(0, Qt.ItemDataRole.UserRole))
        if inst is not None:
            self.select_instance(inst, drill=drill)

    # ------------------------------------------------------------ diagram
    def _on_search(self):
        self.search_results.clear()
        if self.design is None:
            return
        query = self.search_box.text().strip()
        hits = analysis.search_design(self.design, query)
        for hit in hits[:50]:
            item = QListWidgetItem(f"{hit.kind}: {hit.name}  {hit.detail}")
            item.setData(Qt.ItemDataRole.UserRole, hit)
            self.search_results.addItem(item)
        self.search_results.setVisible(bool(hits))
        self.statusBar().showMessage(f"Search '{query}': {len(hits)} hit(s)")

    def _on_search_result(self, item):
        hit = item.data(Qt.ItemDataRole.UserRole)
        if hit is None or self.design is None:
            return
        inst_path = hit.name if hit.kind == "instance" else hit.name.rpartition(".")[0]
        inst = self.design.find_instance(inst_path)
        if inst is not None:
            self.select_instance(inst, drill=True)
        if hit.loc and hit.loc.file:
            self.show_source(hit.loc)
        if hit.kind in ("signal", "port", "fsm_state"):
            self.add_wave_signal(hit.name)

    def _build_overview_tab(self):
        # Architecture map: the whole design on one screen, grouped by
        # top-level child, box size ~ subtree size, share bars below.
        # Reading a reused design starts here, then drills into Diagram.
        self.overview_tab = QWidget()
        layout = QVBoxLayout(self.overview_tab)
        self.overview_label = QLabel("(no design)")
        layout.addWidget(self.overview_label)
        self.overview_scene = QGraphicsScene(self)
        self.overview_view = ZoomGraphicsView(self.overview_scene)
        layout.addWidget(self.overview_view)
        self.tabs.addTab(self.overview_tab, "Overview")

    def _render_overview(self):
        scene = self.overview_scene
        scene.clear()
        if self.design is None or not self.design.tops:
            return
        top = self.design.tops[0]
        groups = top.children or [top]

        def stats(inst):
            nodes = list(inst.walk())
            return (len(nodes),
                    sum(len(n.signals) for n in nodes),
                    sum(len(n.processes) for n in nodes))

        rows = [(g, *stats(g)) for g in groups]
        total_signals = max(1, sum(r[2] for r in rows))
        self.overview_label.setText(
            f"{top.path} ({top.module}) — {len(groups)} group(s), "
            f"{sum(r[1] for r in rows)} instance(s), "
            f"{total_signals} signal(s). Click a box to drill in.")
        cols = max(1, math.ceil(math.sqrt(len(rows))))
        cell_w, cell_h = 230, 110
        for i, (inst, n_inst, n_sig, n_proc) in enumerate(rows):
            x, y = (i % cols) * cell_w, (i // cols) * cell_h
            scale = 0.55 + 0.45 * math.sqrt(n_sig / total_signals)
            w, h = cell_w * scale - 16, cell_h * scale - 16
            box = BoxItem(
                x + (cell_w - w) / 2, y + (cell_h - h) / 2, w, h,
                inst.name, f"{inst.module} · {n_inst} inst · {n_sig} sig",
                COL_CHILD,
                on_click=lambda inst=inst: self.select_instance(
                    inst, drill=True))
            box.setToolTip(
                f"{inst.path} ({inst.module})\n"
                f"instances: {n_inst}\nsignals: {n_sig} "
                f"({n_sig / total_signals:.0%} of design)\n"
                f"processes: {n_proc}")
            scene.addItem(box)
        bar_y = math.ceil(len(rows) / cols) * cell_h + 24
        title = QGraphicsSimpleTextItem("GROUPS — share of signals")
        title.setBrush(QBrush(COL_MUTED))
        title.setFont(QFont("sans", 9))
        title.setPos(0, bar_y)
        scene.addItem(title)
        for i, (inst, _n, n_sig, _p) in enumerate(
                sorted(rows, key=lambda r: -r[2])):
            y = bar_y + 28 + i * 24
            label = QGraphicsSimpleTextItem(inst.name)
            label.setBrush(QBrush(COL_TEXT))
            label.setFont(QFont("sans", 9))
            label.setPos(0, y)
            scene.addItem(label)
            width = 420 * n_sig / total_signals
            bar = QGraphicsRectItem(160, y + 2, max(2.0, width), 12)
            bar.setBrush(QBrush(COL_ACCENT))
            bar.setPen(QPen(Qt.PenStyle.NoPen))
            scene.addItem(bar)
            pct = QGraphicsSimpleTextItem(f"{n_sig / total_signals:.0%}")
            pct.setBrush(QBrush(COL_MUTED))
            pct.setFont(QFont("sans", 9))
            pct.setPos(168 + width, y)
            scene.addItem(pct)
        self.overview_view.request_fit()

    def _build_diagram_tab(self):
        self.diagram_tab = QWidget()
        layout = QVBoxLayout(self.diagram_tab)
        bar = QHBoxLayout()
        self.breadcrumb = QLabel("(no design)")
        up = QPushButton("Up")
        up.clicked.connect(self._diagram_up)
        zoom_in = QPushButton("+")
        zoom_in.clicked.connect(lambda: self.diagram_view.zoom_by(1.2))
        zoom_out = QPushButton("−")
        zoom_out.clicked.connect(lambda: self.diagram_view.zoom_by(1 / 1.2))
        zoom_fit = QPushButton("Fit")
        zoom_fit.clicked.connect(lambda: self.diagram_view.zoom_fit())
        bar.addWidget(self.breadcrumb, 1)
        for btn in (up, zoom_out, zoom_in, zoom_fit):
            bar.addWidget(btn)
        layout.addLayout(bar)
        self.diagram_scene = QGraphicsScene(self)
        self.diagram_view = ZoomGraphicsView(self.diagram_scene)
        layout.addWidget(self.diagram_view)
        self.tabs.addTab(self.diagram_tab, "Diagram")

    def _diagram_up(self):
        if self.design is None or self.selected is None:
            return
        parent_path = self.selected.path.rpartition(".")[0]
        parent = self.design.find_instance(parent_path) if parent_path else None
        if parent is not None:
            self.select_instance(parent, drill=True)

    def _render_diagram(self, inst: Instance):
        """Draw the block diagram using diagram.py layout + routing."""
        from . import diagram as diagram_mod
        from PySide6.QtGui import QPainterPath
        from PySide6.QtWidgets import QGraphicsPathItem

        scene = self.diagram_scene
        scene.clear()
        self.breadcrumb.setText(
            f"{inst.path}  ({inst.module})   — click: source, "
            "double-click child: drill in")
        model = diagram_mod.build_diagram(inst)
        diagram_mod.layout(model)
        fills = {
            "port_in": COL_PORT, "port_out": COL_PORT,
            "instance": COL_CHILD, "ff": COL_FF, "comb": COL_COMB,
            "latch": _col("latch"), "assign": COL_COMB,
        }
        children = {c.path: c for c in inst.children}
        for box in model.boxes:
            child = children.get(box.path)
            item = BoxItem(
                box.x, box.y, diagram_mod.BOX_W, diagram_mod.BOX_H,
                box.label[:26], box.sublabel, fills.get(box.kind, COL_CHILD),
                on_click=lambda loc=box.loc: self.show_source(loc),
                on_double=(lambda c=child: self.select_instance(c, drill=True))
                if child is not None else None,
                rounded=box.kind.startswith("port"))
            scene.addItem(item)
        for edge in model.edges:
            if len(edge.points) < 2:
                continue
            path = QPainterPath()
            path.moveTo(*edge.points[0])
            for point in edge.points[1:]:
                path.lineTo(*point)
            item = QGraphicsPathItem(path)
            color = _col("feedback") if edge.feedback else COL_EDGE
            pen = QPen(color, 1)
            if edge.control:
                pen.setStyle(Qt.PenStyle.DashLine)
            item.setPen(pen)
            item.setZValue(-1)
            scene.addItem(item)
            # arrowhead at the destination, pointing along last segment
            (x1, y1), (x2, y2) = edge.points[-2], edge.points[-1]
            ang = math.atan2(y2 - y1, x2 - x1)
            size = 8.0
            pts = [QPointF(x2, y2),
                   QPointF(x2 - size * math.cos(ang - 0.45),
                           y2 - size * math.sin(ang - 0.45)),
                   QPointF(x2 - size * math.cos(ang + 0.45),
                           y2 - size * math.sin(ang + 0.45))]
            head = QGraphicsPolygonItem(QPolygonF(pts))
            head.setBrush(QBrush(color))
            head.setPen(QPen(color))
            scene.addItem(head)
            lx, ly = edge.label_pos
            text = QGraphicsSimpleTextItem(edge.signal)
            text.setBrush(QBrush(COL_MUTED))
            text.setFont(QFont("sans", 7))
            text.setPos(lx - text.boundingRect().width() / 2, ly - 10)
            scene.addItem(text)

    def _build_fsm_tab(self):
        self.fsm_tab = QWidget()
        layout = QVBoxLayout(self.fsm_tab)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("State machine:"))
        self.fsm_combo = QComboBox()
        self.fsm_combo.currentIndexChanged.connect(
            lambda _i: self._render_fsm())
        bar.addWidget(self.fsm_combo, 1)
        fit = QPushButton("Fit")
        fit.clicked.connect(lambda: self.fsm_view.zoom_fit())
        bar.addWidget(fit)
        layout.addLayout(bar)
        self.fsm_scene = QGraphicsScene(self)
        self.fsm_view = ZoomGraphicsView(self.fsm_scene)
        layout.addWidget(self.fsm_view, 3)
        self.fsm_table = _table(["From", "To", "Condition", "Outputs"])
        self.fsm_table.itemDoubleClicked.connect(self._on_table_double_click)
        layout.addWidget(self.fsm_table, 2)
        self.tabs.addTab(self.fsm_tab, "FSM")

    def _refresh_fsm_combo(self):
        self.fsm_combo.blockSignals(True)
        self.fsm_combo.clear()
        preferred = 0
        for i, fsm in enumerate(self.fsms):
            self.fsm_combo.addItem(
                f"{fsm.instance_path}.{fsm.state_signal}", i)
            if self.selected is not None and \
                    fsm.instance_path == self.selected.path:
                preferred = i
        if self.fsms:
            self.fsm_combo.setCurrentIndex(preferred)
        self.fsm_combo.blockSignals(False)
        self._render_fsm()

    def _current_fsm(self):
        idx = self.fsm_combo.currentData()
        if idx is None or not (0 <= idx < len(self.fsms)):
            return None
        return self.fsms[idx]

    def _fsm_current_state(self, fsm) -> str:
        if self.waveform is None or fsm is None:
            return ""
        name = f"{fsm.instance_path}.{fsm.state_signal}"
        try:
            names = list(self.waveform.signals())
        except Exception:
            names = []
        match = name if name in names else next(
            (n for n in names if n.endswith("." + fsm.state_signal)), "")
        if not match:
            return ""
        try:
            value = self.waveform.value_at(match, self.wave_canvas.cursor_time)
            return str(self.waveform.format_value(
                match, value,
                self.design.enum_map() if self.design else {}))
        except Exception:
            return ""

    def _render_fsm(self):
        scene = self.fsm_scene
        scene.clear()
        fsm = self._current_fsm()
        if fsm is None:
            text = QGraphicsSimpleTextItem(
                "No state machine found in this design")
            text.setBrush(QBrush(COL_MUTED))
            scene.addItem(text)
            _fill_table(self.fsm_table, [])
            return
        current = self._fsm_current_state(fsm)
        states = list(fsm.states)
        radius = max(150.0, 55.0 * len(states))
        centres: dict[str, tuple[float, float]] = {}
        box_w, box_h = 130, 40
        for i, state in enumerate(states):
            ang = 2 * math.pi * i / max(1, len(states)) - math.pi / 2
            cx, cy = radius * math.cos(ang), radius * math.sin(ang)
            centres[state] = (cx, cy)
            if state == current:
                fill = _col("fsm_current")
            elif state in fsm.unreachable:
                fill = _col("fsm_normal")
            elif state in fsm.dead_end:
                fill = _col("fsm_dead")
            else:
                fill = COL_CHILD
            notes = []
            if state == fsm.reset_state:
                notes.append("reset")
            if state in fsm.unreachable:
                notes.append("unreachable")
            if state in fsm.dead_end:
                notes.append("dead end")
            item = BoxItem(cx - box_w / 2, cy - box_h / 2, box_w, box_h,
                           state, ", ".join(notes), fill,
                           on_click=lambda loc=fsm.loc: self.show_source(loc))
            if state == current:
                item.setPen(QPen(COL_GOOD, 2))
            scene.addItem(item)
        for tr in fsm.transitions:
            src = tr.src if tr.src in centres else fsm.reset_state
            if src not in centres or tr.dst not in centres:
                continue
            x1, y1 = centres[src]
            x2, y2 = centres[tr.dst]
            label = tr.cond or ("(default)" if tr.src == "*" else "")
            if src == tr.dst:  # self loop
                loop = QGraphicsEllipseItem(x1 - 26, y1 - box_h / 2 - 44, 52, 44)
                loop.setPen(QPen(COL_EDGE, 1))
                loop.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                scene.addItem(loop)
                if label:
                    text = QGraphicsSimpleTextItem(label)
                    text.setBrush(QBrush(COL_MUTED))
                    text.setFont(QFont("sans", 7))
                    text.setPos(x1 + 28, y1 - box_h / 2 - 40)
                    scene.addItem(text)
            else:
                # shorten to box edges approximately
                dx, dy = x2 - x1, y2 - y1
                dist = max(1.0, math.hypot(dx, dy))
                ux, uy = dx / dist, dy / dist
                _edge_item(scene, x1 + ux * box_w / 2, y1 + uy * box_h / 2,
                           x2 - ux * box_w / 2, y2 - uy * box_h / 2,
                           label, arrow=True,
                           dashed=(tr.src == "*"))
        scene.setSceneRect(scene.itemsBoundingRect().adjusted(-40, -40, 40, 40))
        self.fsm_view.request_fit()
        rows, locs = [], []
        for tr in fsm.transitions:
            rows.append([tr.src, tr.dst, tr.cond,
                         "; ".join(fsm.state_outputs.get(tr.src, []))])
            locs.append(_loc_tuple(tr.loc))
        _fill_table(self.fsm_table, rows, locs)

    # ------------------------------------------------------------ source
    def _build_source_tab(self):
        self.source_tab = QWidget()
        layout = QVBoxLayout(self.source_tab)
        self.source_label = QLabel("(no file)")
        layout.addWidget(self.source_label)
        self.source_view = SourceView()
        self.source_view.word_double_clicked.connect(self._on_source_word)
        layout.addWidget(self.source_view)
        self.tabs.addTab(self.source_tab, "Source")

    def _on_source_word(self, word: str):
        if self.waveform is None:
            return
        try:
            names = list(self.waveform.signals())
        except Exception:
            return
        match = next((n for n in names
                      if n == word or n.endswith("." + word)), "")
        if match:
            self.add_wave_signal(match)
            self.statusBar().showMessage(f"Added {match} to Wave")

    # ------------------------------------------------------------ wave
    def _build_wave_tab(self):
        self.wave_tab = QWidget()
        layout = QVBoxLayout(self.wave_tab)
        bar = QHBoxLayout()
        open_btn = QPushButton("Open Waveform (VCD/FSDB/SHM)…")
        open_btn.clicked.connect(self._open_wave_dialog)
        self.wave_signal_combo = QComboBox()
        self.wave_signal_combo.setEditable(True)
        self.wave_signal_combo.setMinimumWidth(260)
        add_btn = QPushButton("Add signal")
        add_btn.clicked.connect(
            lambda: self.add_wave_signal(self.wave_signal_combo.currentText()))
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self._remove_wave_signal)
        why_btn = QPushButton("Why?")
        why_btn.setToolTip("Explain the selected signal at the cursor time")
        why_btn.clicked.connect(self._explain_wave_signal)
        for widget in (open_btn, self.wave_signal_combo, add_btn, remove_btn,
                       why_btn):
            bar.addWidget(widget)
        bar.addStretch(1)
        layout.addLayout(bar)

        bar2 = QHBoxLayout()
        for label, slot in (("Zoom +", lambda: self._wave_zoom(1.4)),
                            ("Zoom −", lambda: self._wave_zoom(1 / 1.4)),
                            ("Fit", self._wave_fit),
                            ("Marker 1", lambda: self._set_marker(0)),
                            ("Marker 2", lambda: self._set_marker(1))):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            bar2.addWidget(btn)
        self.wave_cursor_label = QLabel("cursor: 0")
        self.wave_delta_label = QLabel("Δ: –")
        bar2.addWidget(self.wave_cursor_label)
        bar2.addWidget(self.wave_delta_label)
        bar2.addStretch(1)
        layout.addLayout(bar2)

        body = QHBoxLayout()
        self.wave_list = QListWidget()
        self.wave_list.setMaximumWidth(240)
        self.wave_canvas = WaveCanvas()
        self.wave_canvas.cursor_moved.connect(self._on_wave_cursor)
        body.addWidget(self.wave_list)
        body.addWidget(self.wave_canvas, 1)
        layout.addLayout(body, 1)
        self.wave_scroll = QScrollBar(Qt.Orientation.Horizontal)
        self.wave_scroll.valueChanged.connect(self._on_wave_scroll)
        layout.addWidget(self.wave_scroll)
        hint = QLabel("Click/drag: cursor · Shift+click: marker 1 · "
                      "Alt+click: marker 2 · Ctrl+wheel: zoom")
        hint.setStyleSheet("color: #9aa3b2")
        layout.addWidget(hint)
        self.tabs.addTab(self.wave_tab, "Wave")

    def _signal_widths(self) -> dict[str, int]:
        widths: dict[str, int] = {}
        if self.design is not None:
            for inst in self.design.all_instances():
                for sig in inst.signals:
                    widths[f"{inst.path}.{sig.name}"] = sig.width
                for port in inst.ports:
                    widths[f"{inst.path}.{port.name}"] = port.width
        return widths

    def _refresh_wave_signal_choices(self):
        current = self.wave_signal_combo.currentText()
        self.wave_signal_combo.clear()
        names: list[str] = []
        if self.waveform is not None:
            try:
                names = list(self.waveform.signals())
            except Exception:
                names = []
        if not names and self.design is not None:
            names = sorted(self._signal_widths())
        self.wave_signal_combo.addItems(names)
        if current:
            self.wave_signal_combo.setCurrentText(current)

    def _open_wave_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open waveform", "",
            "Waveforms (*.vcd *.fsdb *.shm *.trn *.fst);;All (*)")
        if path:
            try:
                self.open_waveform(path)
            except Exception as exc:
                QMessageBox.warning(self, "pyscope-rtl",
                                    f"Could not open waveform:\n{exc}")

    def _explain_wave_signal(self):
        item = self.wave_list.currentItem()
        name = item.text() if item else self.wave_signal_combo.currentText()
        if self.design is None or self.waveform is None or not name:
            QMessageBox.information(
                self, "pyscope-rtl",
                "Open a design and a waveform, then select a signal.")
            return
        from .why import explain, format_text

        node = explain(self.design, self.waveform, name,
                       int(self.wave_canvas.cursor_time))
        # Pull every driver in the tree into the wave view.
        stack = [node]
        while stack:
            cur = stack.pop()
            self.add_wave_signal(cur.signal)
            stack.extend(cur.drivers)
        QMessageBox.information(
            self, f"Why {name}?",
            format_text(node, unit=self.waveform.timescale_unit))

    def _remove_wave_signal(self):
        item = self.wave_list.currentItem()
        if item is None:
            return
        name = item.text()
        self.wave_list.takeItem(self.wave_list.row(item))
        if name in self.wave_canvas.signals:
            self.wave_canvas.signals.remove(name)
        self.wave_canvas.update()

    def _wave_zoom(self, factor):
        self.wave_canvas.zoom(factor)
        self._sync_wave_scroll()

    def _wave_fit(self):
        self.wave_canvas.fit()
        self._sync_wave_scroll()

    def _set_marker(self, index):
        self.wave_canvas.markers[index] = self.wave_canvas.cursor_time
        self._update_delta()
        self.wave_canvas.update()

    def _update_delta(self):
        m1, m2 = self.wave_canvas.markers
        if m1 is not None and m2 is not None:
            self.wave_delta_label.setText(f"Δ: {abs(m2 - m1):g}")
        else:
            self.wave_delta_label.setText("Δ: –")

    def _on_wave_cursor(self, t: float):
        self.wave_cursor_label.setText(f"cursor: {t:g}")
        self._render_fsm()  # keep FSM current-state highlight in sync

    def _sync_wave_scroll(self):
        end = int(self.wave_canvas.end_time())
        self.wave_scroll.blockSignals(True)
        self.wave_scroll.setRange(0, max(0, end))
        self.wave_scroll.setValue(int(self.wave_canvas.offset_time))
        self.wave_scroll.blockSignals(False)

    def _on_wave_scroll(self, value: int):
        self.wave_canvas.offset_time = float(value)
        self.wave_canvas.update()

    # ------------------------------------------------------------ trace
    def _build_trace_tab(self):
        self.trace_tab = QWidget()
        layout = QVBoxLayout(self.trace_tab)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Signal:"))
        self.trace_input = QComboBox()
        self.trace_input.setEditable(True)
        self.trace_input.setMinimumWidth(320)
        bar.addWidget(self.trace_input, 1)
        self.trace_direction = QComboBox()
        self.trace_direction.addItems(["drivers", "loads"])
        bar.addWidget(self.trace_direction)
        bar.addWidget(QLabel("Depth:"))
        self.trace_depth = QSpinBox()
        self.trace_depth.setRange(1, 32)
        self.trace_depth.setValue(6)
        bar.addWidget(self.trace_depth)
        run = QPushButton("Trace")
        run.clicked.connect(self._run_trace)
        bar.addWidget(run)
        layout.addLayout(bar)
        self.trace_table = _table(["Level", "Signal", "Via register"])
        layout.addWidget(self.trace_table)
        self.tabs.addTab(self.trace_tab, "Trace")

    def _run_trace(self):
        if self.design is None:
            return
        signal = self.trace_input.currentText().strip()
        if not signal:
            return
        result = analysis.cone(
            self.design, signal,
            direction=self.trace_direction.currentText(),
            depth=self.trace_depth.value())
        rows = [[str(n.level), n.signal, "yes" if n.across_register else ""]
                for n in result.nodes]
        _fill_table(self.trace_table, rows)
        self.statusBar().showMessage(
            f"Trace {signal}: {len(result.nodes)} signal(s)")

    # ------------------------------------------------------------ pipeline
    def _build_pipeline_tab(self):
        self.pipeline_tab = QWidget()
        layout = QVBoxLayout(self.pipeline_tab)
        layout.addWidget(QLabel("Pipeline stages per clock"))
        self.pipeline_table = _table(["Clock", "Stage", "Registers"])
        layout.addWidget(self.pipeline_table)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Latency from"))
        self.latency_src = QComboBox()
        self.latency_src.setEditable(True)
        self.latency_src.setMinimumWidth(240)
        bar.addWidget(self.latency_src)
        bar.addWidget(QLabel("to"))
        self.latency_dst = QComboBox()
        self.latency_dst.setEditable(True)
        self.latency_dst.setMinimumWidth(240)
        bar.addWidget(self.latency_dst)
        query = QPushButton("Count clocks")
        query.clicked.connect(self._run_latency)
        bar.addWidget(query)
        layout.addLayout(bar)
        self.latency_result = QLabel("")
        layout.addWidget(self.latency_result)
        self.tabs.addTab(self.pipeline_tab, "Pipeline")

    def _run_latency(self):
        if self.design is None:
            return
        src = self.latency_src.currentText().strip()
        dst = self.latency_dst.currentText().strip()
        result = analysis.pipeline_latency(self.design, src, dst)
        if result["min"] is None:
            self.latency_result.setText(f"No path from {src} to {dst}")
        elif result["min"] == result["max"]:
            self.latency_result.setText(
                f"{src} → {dst}: {result['min']} clock(s)")
        else:
            self.latency_result.setText(
                f"{src} → {dst}: {result['min']} or {result['max']} clocks "
                "(data and qualifier travel different depths!)")

    # ------------------------------------------------------------ tables
    def _refresh_tables(self):
        if self.design is None:
            return
        crossings = analysis.cdc_crossings(self.design)
        _fill_table(
            self.cdc_table,
            [[c.signal, c.src_clock, c.dst_clock, c.dst_register,
              str(c.width), c.note] for c in crossings],
            [_loc_tuple(c.loc) for c in crossings])
        issues = analysis.lint(self.design)
        _fill_table(
            self.lint_table,
            [[i.kind, i.signal, i.message, str(i.loc)] for i in issues],
            [_loc_tuple(i.loc) for i in issues])
        _fill_table(
            self.diag_table,
            [[d.severity, d.code, d.message, str(d.loc)]
             for d in self.design.diagnostics],
            [_loc_tuple(d.loc) for d in self.design.diagnostics])
        stages = analysis.pipeline_stages(self.design)
        rows = []
        for clock, stage_list in sorted(stages.items()):
            for i, regs in enumerate(stage_list):
                rows.append([clock, str(i), ", ".join(regs)])
        _fill_table(self.pipeline_table, rows)
        signals = sorted(self._signal_widths())
        for combo in (self.trace_input, self.latency_src, self.latency_dst):
            current = combo.currentText()
            combo.clear()
            combo.addItems(signals)
            if current:
                combo.setCurrentText(current)

    def _on_table_double_click(self, item):
        first = item.tableWidget().item(item.row(), 0)
        loc = first.data(Qt.ItemDataRole.UserRole) if first else None
        if loc and loc[0]:
            self.show_source(SourceLoc(file=loc[0], line=loc[1]))

    # ------------------------------------------------------------ stim
    def _build_stim_tab(self):
        self.stim_tab = QWidget()
        layout = QVBoxLayout(self.stim_tab)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Clock:"))
        self.stim_clock = QComboBox()
        self.stim_clock.setEditable(True)
        bar.addWidget(self.stim_clock)
        bar.addWidget(QLabel("Reset:"))
        self.stim_reset = QComboBox()
        self.stim_reset.setEditable(True)
        bar.addWidget(self.stim_reset)
        add_cycle = QPushButton("Add cycle")
        add_cycle.clicked.connect(self._stim_add_cycle)
        bar.addWidget(add_cycle)
        self.stim_run_btn = QPushButton("Run simulation")
        self.stim_run_btn.clicked.connect(self._run_stim)
        bar.addWidget(self.stim_run_btn)
        bar.addStretch(1)
        layout.addLayout(bar)
        layout.addWidget(QLabel(
            "Per-cycle input values (decimal or 0x…); clock/reset are "
            "generated automatically when named above."))
        self.stim_table = QTableWidget(0, self._stim_cycles)
        self.stim_table.setHorizontalHeaderLabels(
            [str(i) for i in range(self._stim_cycles)])
        layout.addWidget(self.stim_table)
        self.stim_log = QPlainTextEdit()
        self.stim_log.setReadOnly(True)
        self.stim_log.setFont(MONO)
        layout.addWidget(self.stim_log)
        self.tabs.addTab(self.stim_tab, "Stim")

    def _top(self) -> Optional[Instance]:
        if self.design is None:
            return None
        if self.selected is not None and self.selected in self.design.tops:
            return self.selected
        return self.design.top

    def _refresh_stim(self):
        top = self._top()
        inputs = [p for p in (top.ports if top else [])
                  if p.direction in ("in", "inout")]
        self.stim_table.setRowCount(len(inputs))
        self.stim_table.setVerticalHeaderLabels(
            [f"{p.name} [{p.width}]" for p in inputs])
        for r in range(len(inputs)):
            for c in range(self.stim_table.columnCount()):
                if self.stim_table.item(r, c) is None:
                    self.stim_table.setItem(r, c, QTableWidgetItem("0"))
        names = [p.name for p in inputs]
        for combo, guesses in ((self.stim_clock, ("clk", "clock")),
                               (self.stim_reset, ("rst", "reset", "rst_n"))):
            combo.clear()
            combo.addItems([""] + names)
            for guess in guesses:
                if guess in names:
                    combo.setCurrentText(guess)
                    break

    def _stim_add_cycle(self):
        col = self.stim_table.columnCount()
        self.stim_table.setColumnCount(col + 1)
        self.stim_table.setHorizontalHeaderItem(
            col, QTableWidgetItem(str(col)))
        for r in range(self.stim_table.rowCount()):
            self.stim_table.setItem(r, col, QTableWidgetItem("0"))

    @staticmethod
    def _parse_value(text: str) -> int:
        text = (text or "0").strip().replace("_", "")
        try:
            return int(text, 0)
        except ValueError:
            return 0

    def _run_stim(self):
        top = self._top()
        if top is None or self.design is None:
            self.stim_log.setPlainText("Load a design first.")
            return
        try:
            from . import sim as sim_mod  # lazy: optional module
        except Exception as exc:
            self.stim_log.setPlainText(
                f"Simulation module unavailable: {exc}")
            return
        inputs = []
        ports = [p for p in top.ports if p.direction in ("in", "inout")]
        for r, port in enumerate(ports):
            values = [self._parse_value(
                self.stim_table.item(r, c).text()
                if self.stim_table.item(r, c) else "0")
                for c in range(self.stim_table.columnCount())]
            inputs.append(sim_mod.StimSignal(port.name, port.width, values))
        outputs = [p.name for p in top.ports if p.direction == "out"]
        sources = list(self.design.files)
        workdir = tempfile.mkdtemp(prefix="pyscope-stim-")
        clock = self.stim_clock.currentText().strip() or "clk"
        reset = self.stim_reset.currentText().strip()
        self.stim_run_btn.setEnabled(False)
        self.stim_log.setPlainText("Running simulation…")

        def job():
            return sim_mod.run_stim(sources, top.module, inputs, outputs,
                                    workdir, clock=clock, reset=reset)

        worker = _SimWorker(job, self)
        self._sim_worker = worker
        worker.finished_result.connect(self._on_stim_done)
        worker.failed.connect(
            lambda msg: self._on_stim_done(None, error=msg))
        worker.start()

    def _on_stim_done(self, result, error: str = ""):
        self.stim_run_btn.setEnabled(True)
        if error or result is None:
            self.stim_log.setPlainText(f"Simulation failed: {error}")
            return
        log = getattr(result, "log", "") or ""
        command = getattr(result, "command", "")
        self.stim_log.setPlainText(
            (f"$ {command}\n" if command else "") + log)
        if getattr(result, "ok", False) and \
                getattr(result, "waveform_path", ""):
            try:
                self.open_waveform(result.waveform_path)
                self.tabs.setCurrentWidget(self.wave_tab)
            except Exception as exc:
                self.stim_log.appendPlainText(
                    f"Could not load resulting waveform: {exc}")
        elif not getattr(result, "ok", False):
            self.stim_log.appendPlainText("Simulation did not succeed.")


def main(argv: Optional[list[str]] = None) -> int:
    """Entry point: ``pyscope-rtl-gui [files-or-folders…]``."""
    args = list(sys.argv[1:] if argv is None else argv)
    app = QApplication.instance() or QApplication([sys.argv[0]])
    window = MainWindow()
    window.show()
    paths = [a for a in args if not a.startswith("-")]
    if paths:
        try:
            window.open_paths(paths)
        except Exception as exc:
            QMessageBox.warning(window, "pyscope-rtl",
                                f"Could not load design:\n{exc}")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
