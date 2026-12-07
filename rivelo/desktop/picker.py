"""Step 3: mark the cross-section on the frame the analysis starts from.

The picking itself -- the stages, what a click does, what to say -- is
:class:`rivelo.wizard_model.WizardModel`'s, and the drawing is the shared
:class:`~rivelo.wizard_model.PickerOverlay`, on matplotlib's own Qt canvas.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..wizard_model import PickerOverlay, PickerStatus
from .widgets import NotesView, heading, help_label, muted

if TYPE_CHECKING:  # pragma: no cover
    from .window import MainWindow

#: Toolbar buttons kept: the ones that move the view.  Saving and subplot
#: layout mean nothing here.
_TOOLS = {"Home", "Back", "Forward", "Pan", "Zoom"}


class PickerPage(QWidget):
    def __init__(self, win: "MainWindow"):
        super().__init__()
        self.win = win
        model = win.model
        model._open_picker()
        self.key = model._picker_key()

        self.fig = Figure(figsize=PickerOverlay.figsize(model.state.frame_bgr), layout=None)
        self.fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
        self.ax = self.fig.add_subplot()
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.canvas.setMinimumHeight(240)
        self.canvas.setFocusPolicy(Qt.StrongFocus)
        self.overlay = PickerOverlay(model, self.ax)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        for action in self.toolbar.actions():
            if action.text() and action.text() not in _TOOLS:
                self.toolbar.removeAction(action)
        self.canvas.mpl_connect("button_press_event", self._on_click)

        self.stages = QLabel()
        self.stages.setTextFormat(Qt.RichText)
        self.stage_notes = NotesView()
        self.water_notes = NotesView()

        def button(text: str, action=None, primary: bool = False) -> QPushButton:
            b = QPushButton(text)
            if primary:
                b.setObjectName("primary")
            if action is not None:
                b.clicked.connect(lambda: self._do(action))
            return b

        self.confirm = button("Confirm", model._pick_confirm, primary=True)
        self.cancel = button("Cancel", model._pick_cancel)
        self.skip = button("Skip", model._pick_confirm)
        self.detect = button("Detect water")
        self.detect.clicked.connect(self._redetect)
        self.undo = button("Undo point", model._pick_undo)
        self.clear = button("Clear stage", model._pick_clear)
        self.restart = button("Restart", model._pick_restart)
        self.flip = button("Move downstream point across", model._pick_flip)
        self.add = button("Add another cross-section", model._pick_add)
        self.remove = button("Remove the last one", model._pick_remove)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(8)
        lay.addWidget(heading("3. Mark the cross-section",
                              "Click directly on the frame the analysis starts from."))
        lay.addWidget(self.stages)
        lay.addWidget(self.stage_notes)
        lay.addWidget(self.water_notes)
        # The buttons above the frame, with what they act on: the frame takes
        # whatever height is left, and they stay in view however small that is.
        row = QHBoxLayout()
        for b in (self.confirm, self.cancel, self.skip, self.detect, self.undo, self.clear, self.restart):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        for b in (self.flip, self.add, self.remove):
            row2.addWidget(b)
        row2.addStretch(1)
        lay.addLayout(row2)
        tools = QHBoxLayout()
        tools.addWidget(self.toolbar)
        tools.addWidget(help_label(
            "Left click = add a point &middot; right click or Backspace = undo &middot; Enter = Confirm. "
            "To place points precisely, zoom in with the magnifier first, then turn it off to click."), 1)
        lay.addLayout(tools)
        lay.addWidget(self.canvas, 1)

        for keys, slot in ((("Return", "Enter"), self._key_confirm),
                           (("Backspace", "Delete", QKeySequence.Undo), lambda: self._do(model._pick_undo)),
                           (("Escape",), self._key_cancel)):
            for k in keys:
                sc = QShortcut(QKeySequence(k), self)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(slot)
        self._finding = False
        self.sync()

    # ------------------------------------------------------------------ #
    def _on_click(self, event) -> None:
        if event.inaxes is not self.ax or event.xdata is None or self._finding:
            return
        if self.toolbar.mode:            # zooming or panning, not picking
            return
        if self.win.model._pick_click(event.xdata, event.ydata, int(event.button)):
            self.sync()

    def _do(self, action) -> None:
        if self._finding:
            return
        action()
        self.sync()

    def _key_confirm(self) -> None:
        if self.confirm.isEnabled() and not self.confirm.isHidden():
            self._do(self.win.model._pick_confirm)

    def _key_cancel(self) -> None:
        if not self.cancel.isHidden():
            self._do(self.win.model._pick_cancel)

    def _redetect(self) -> None:
        if self._finding:
            return
        self.win.model._pick_drop_water()
        self._find_water()

    def _find_water(self) -> None:
        """Outline the water on a thread of its own; the picker waits for it."""
        model = self.win.model
        self._finding = True
        key = model._water_inputs()
        self.stage_notes.set_notes([("info", "Looking for the water&hellip;")])
        self.water_notes.set_notes([])
        self._enable(False)
        self.overlay.redraw()

        def done(det) -> None:
            self._finding = False
            self._enable(True)
            model._use_water(key, det)
            self.sync()

        self.win.run_job(model._find_water, done, lambda exc: done(_failed(exc)))

    def _enable(self, on: bool) -> None:
        for b in (self.confirm, self.cancel, self.skip, self.detect, self.undo, self.clear,
                  self.restart, self.flip, self.add, self.remove):
            b.setEnabled(on)
        self.win.set_busy(not on)

    # ------------------------------------------------------------------ #
    def sync(self) -> None:
        """Redraw the points and show what the model says now."""
        model = self.win.model
        if self._finding:
            return
        if model._pick_wants_water():
            self._find_water()
            return
        self.overlay.redraw()
        st: PickerStatus = model._pick_status()
        chips = []
        for label, colour, kind in model._stage_chips():
            style = {"now": "font-weight:600", "done": f"color:{muted()}"}.get(kind, f"color:{muted()}")
            chips.append(f"<span style='{style}'><span style='color:{colour}'>&#9679;</span> {label}</span>")
        self.stages.setText("&nbsp;&nbsp;&nbsp;".join(chips))
        self.stage_notes.set_notes(st.stage_notes)
        self.water_notes.set_notes(st.water_notes)
        self.confirm.setEnabled(st.can_confirm)
        for b, shown in ((self.skip, st.show_skip), (self.detect, st.show_detect), (self.flip, st.show_flip),
                         (self.add, st.show_add), (self.remove, st.show_remove), (self.cancel, st.show_cancel)):
            b.setVisible(shown)
        self.win.refresh_summary()

    def close_figure(self) -> None:
        self.fig.clear()


def _failed(exc: Exception):
    from ..watermask import WaterDetection

    return WaterDetection([], "failed", f"the detector stopped: {exc}")
