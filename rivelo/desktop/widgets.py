"""Small Qt building blocks for the desktop wizard: notes, cards, tiles, images."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..wizard_model import BLUE, GREEN, ORANGE

#: Callout colours, as (r, g, b): the same as the notebook's.
KIND_RGB = {"info": (42, 120, 214), "ok": (27, 175, 122), "warn": (214, 150, 0), "error": (208, 59, 59)}


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """``a`` blended toward ``b`` by ``t``: 0 is ``a``, 1 is ``b``."""
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


def muted() -> str:
    """Secondary text: the window's text colour, a quarter of the way to its background.

    Mixed from the palette, so it stays readable in a light and a dark theme.
    """
    pal = QApplication.palette()
    return _mix(pal.color(QPalette.WindowText), pal.color(QPalette.Window), 0.3).name()


def line_colour() -> str:
    pal = QApplication.palette()
    return _mix(pal.color(QPalette.WindowText), pal.color(QPalette.Window), 0.8).name()


def tint() -> str:
    """A faint panel shade: 5% text colour over the background."""
    pal = QApplication.palette()
    return _mix(pal.color(QPalette.Window), pal.color(QPalette.WindowText), 0.05).name()


def is_dark() -> bool:
    return QApplication.palette().color(QPalette.Window).lightness() < 128


def green_text() -> str:
    """The palette's green as text: darker on a light window, lighter on a dark one."""
    pal = QApplication.palette()
    return _mix(QColor(GREEN), pal.color(QPalette.WindowText), 0.38).name()


def adapt(html: str) -> str:
    """The wizard model's HTML, with its CSS classes as the inline styles Qt understands."""
    m = muted()
    html = re.sub(r"<(span|div) class='rivelo-help'>", rf"<\1 style='color:{m}'>", html)
    html = html.replace("<table class='rivelo-table'>", "<table cellspacing='0' cellpadding='3'>")
    html = html.replace("<td class='k'>", f"<td style='color:{m}; padding-right:14px'>")
    html = html.replace("<th>", f"<th align='left' style='color:{m}; padding-right:14px'>")
    return html.replace("<td>", "<td style='padding-right:14px'>")


def clear_layout(layout) -> None:
    """Empty a layout, taking its widgets off screen now rather than when Qt deletes them."""
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


def rich_label(html: str = "", selectable: bool = False) -> QLabel:
    label = QLabel(adapt(html))
    label.setTextFormat(Qt.RichText)
    label.setWordWrap(True)
    label.setOpenExternalLinks(True)
    if selectable:
        label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return label


def help_label(html: str) -> QLabel:
    label = rich_label(f"<span style='color:{muted()}'>{html}</span>")
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 0.93)
    label.setFont(font)
    return label


def heading(title: str, lead: str) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    lay.addWidget(t)
    lay.addWidget(rich_label(f"<span style='color:{muted()}'>{lead}</span>"))
    return box


class Callout(QFrame):
    """A coloured note: info, ok, warn or error."""

    def __init__(self, kind: str, html: str):
        super().__init__()
        self.setObjectName("callout")
        r, g, b = KIND_RGB.get(kind, KIND_RGB["info"])
        alpha = 0.16 if is_dark() else 0.09
        self.setStyleSheet(
            f"QFrame#callout {{ background: rgba({r},{g},{b},{alpha}); border: 1px solid rgba({r},{g},{b},0.55);"
            f" border-left: 4px solid rgb({r},{g},{b}); border-radius: 6px; }}"
            "QFrame#callout QLabel { background: transparent; border: none; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        self.label = rich_label(html, selectable=True)
        lay.addWidget(self.label)


class NotesView(QWidget):
    """The wizard model's ``(kind, html)`` notes, one under another."""

    def __init__(self, notes: Sequence = ()):
        super().__init__()
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)
        self.set_notes(notes)

    def set_notes(self, notes: Sequence) -> None:
        clear_layout(self._lay)
        for kind, html in notes:
            self._lay.addWidget(help_label(html) if kind == "help" else Callout(kind, html))
        self.setVisible(bool(notes))

    def texts(self) -> str:
        """Every note's text, for tests."""
        out = []
        for i in range(self._lay.count()):
            w = self._lay.itemAt(i).widget()
            label = w.label if isinstance(w, Callout) else w
            out.append(label.text())
        return " ".join(out)


class Card(QFrame):
    """A bordered group with an optional title; add widgets with :meth:`add`."""

    def __init__(self, title: Optional[str] = None, *children: QWidget):
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(14, 10, 14, 12)
        self.body.setSpacing(8)
        if title:
            t = QLabel(title)
            t.setObjectName("cardTitle")
            self.body.addWidget(t)
        for c in children:
            self.add(c)

    def add(self, widget) -> None:
        if isinstance(widget, QWidget):
            self.body.addWidget(widget)
        else:
            self.body.addLayout(widget)


class Tiles(QWidget):
    """A row of headline numbers: ``(label, value, sub-label or None)``."""

    def __init__(self, items: Sequence):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for k, v, sub in items:
            tile = QFrame()
            tile.setObjectName("tile")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(10, 8, 10, 8)
            tl.setSpacing(1)
            key = QLabel(k.upper())
            key.setObjectName("tileKey")
            key.setWordWrap(True)
            value = QLabel(v)
            value.setObjectName("tileValue")
            tl.addWidget(key)
            tl.addWidget(value)
            if sub:
                s = QLabel(sub)
                s.setObjectName("tileSub")
                s.setWordWrap(True)
                tl.addWidget(s)
            tl.addStretch(1)
            lay.addWidget(tile, 1)


class Segmented(QWidget):
    """Mutually exclusive choices as a row of toggle buttons."""

    changed = Signal(str)

    def __init__(self, options: Sequence[tuple[str, str]], value: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._group = QButtonGroup(self)
        self._buttons: dict[str, QPushButton] = {}
        for i, (label, key) in enumerate(options):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setObjectName("segment")
            b.setProperty("pos", "first" if i == 0 else "last" if i == len(options) - 1 else "mid")
            b.setChecked(key == value)
            self._group.addButton(b)
            self._buttons[key] = b
            b.toggled.connect(lambda on, key=key: on and self.changed.emit(key))
            lay.addWidget(b)
        lay.addStretch(1)

    def value(self) -> str:
        return next(k for k, b in self._buttons.items() if b.isChecked())

    def set_value(self, key: str) -> None:
        self._buttons[key].setChecked(True)

    def button(self, key: str) -> QPushButton:
        return self._buttons[key]


def bgr_to_pixmap(frame_bgr: np.ndarray) -> QPixmap:
    rgb = np.ascontiguousarray(frame_bgr[:, :, ::-1])
    h, w = rgb.shape[:2]
    return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())


class FitImage(QWidget):
    """An image scaled to the width it is given, never past its own size.

    Double-click opens the file, if it came from one, in the system viewer.
    """

    def __init__(self, pixmap: QPixmap, path: Optional[Path] = None, max_width: Optional[int] = None):
        super().__init__()
        self._pix = pixmap
        self._path = path
        self._max_w = max_width
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(120)
        if path is not None:
            self.setToolTip("Double-click to open it full size")
            self.setCursor(Qt.PointingHandCursor)

    @classmethod
    def from_file(cls, path: Path, max_width: Optional[int] = None) -> "FitImage":
        return cls(QPixmap(str(path)), Path(path), max_width)

    def _target(self, width: int) -> QSize:
        pw, ph = max(1, self._pix.width()), max(1, self._pix.height())
        # The pixmap's size is in device pixels; a 2x screen shows it at half.
        dpr = self.devicePixelRatioF() or 1.0
        w = min(width, round(pw / dpr) if self._max_w is None else min(self._max_w, round(pw / dpr)))
        return QSize(w, round(w * ph / pw))

    def sizeHint(self) -> QSize:
        return self._target(self._max_w or 900)

    def resizeEvent(self, event) -> None:
        self.setFixedHeight(max(1, self._target(event.size().width()).height()))
        super().resizeEvent(event)

    def paintEvent(self, _event) -> None:
        size = self._target(self.width())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(QRectF(0, 0, size.width(), size.height()), self._pix,
                           QRectF(self._pix.rect()))

    def mouseDoubleClickEvent(self, _event) -> None:
        if self._path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path)))


def stylesheet() -> str:
    """The app's own look, over the platform's: header, stepper, cards, tiles, buttons."""
    line, panel, m, g = line_colour(), tint(), muted(), green_text()
    return f"""
#header {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d366b, stop:1 {BLUE}); }}
#header QLabel {{ color: white; background: transparent; }}
#headerTitle {{ font-size: 17px; font-weight: 650; }}
#headerLead {{ color: rgba(255,255,255,0.85); }}
#stepper {{ border-bottom: 1px solid {line}; }}
QPushButton#step {{ border: none; border-radius: 14px; padding: 4px 14px; background: transparent;
                    color: {m}; font-weight: 500; }}
QPushButton#step[kind="current"] {{ background: {ORANGE}; color: white; font-weight: 650; }}
QPushButton#step[kind="done"] {{ color: {g}; font-weight: 600; }}
QPushButton#step[kind="done"]:hover {{ background: {panel}; }}
#pageTitle {{ font-size: 16px; font-weight: 650; }}
QFrame#card {{ border: 1px solid {line}; border-radius: 10px; }}
QFrame#card QLabel {{ border: none; }}
#cardTitle {{ font-weight: 650; }}
QFrame#aside {{ background: {panel}; border: 1px solid {line}; border-radius: 10px; }}
QFrame#tile {{ background: {panel}; border: 1px solid {line}; border-radius: 8px; }}
#tileKey {{ color: {m}; font-size: 10px; letter-spacing: 0.5px; }}
#tileValue {{ font-size: 19px; font-weight: 650; }}
#tileSub {{ color: {m}; font-size: 11px; }}
QPushButton#primary {{ background: {BLUE}; color: white; border: none; border-radius: 6px;
                       padding: 7px 18px; font-weight: 600; }}
QPushButton#primary:hover {{ background: #1f69c2; }}
QPushButton#primary:disabled {{ background: {line}; color: {m}; }}
QPushButton#segment {{ border: 1px solid {line}; padding: 6px 14px; background: transparent; }}
QPushButton#segment[pos="first"] {{ border-top-left-radius: 6px; border-bottom-left-radius: 6px; }}
QPushButton#segment[pos="last"] {{ border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
QPushButton#segment:checked {{ background: {BLUE}; color: white; border-color: {BLUE}; }}
#chips {{ color: {m}; }}
"""
