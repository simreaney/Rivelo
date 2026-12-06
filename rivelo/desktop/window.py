"""The desktop wizard's window: header, stepper, the step in hand, and the survey so far."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QSettings, Qt, QUrl, Slot
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import ConfigError
from ..wizard_model import VIDEO_SUFFIXES, WizardModel, esc
from . import APP_NAME, HOME_URL
from .jobs import AnalysisJob, Job
from .pages import RunningPage, review_page, scale_page, settings_page, video_page
from .picker import PickerPage
from .results import results_page
from .widgets import Callout, NotesView, adapt, green_text, muted, stylesheet

_VIDEO_FILTER = ("Videos (" + " ".join(f"*.{x} *.{x.upper()}" for x in sorted(VIDEO_SUFFIXES)) + ");;"
                 "All files (*)")


class _Model(WizardModel):
    """The wizard model, telling the window when the survey in hand is dropped."""

    def __init__(self, on_forget: Callable[[], None], out_dir: Optional[str] = None):
        super().__init__(out_dir=out_dir)
        self._on_forget = on_forget

    def _forget_survey(self) -> None:
        super()._forget_survey()
        self._on_forget()


class MainWindow(QMainWindow):
    def __init__(self, work_dir: Path, out_dir: Optional[str] = None):
        super().__init__()
        self.model = _Model(self._drop_picker, out_dir=out_dir)
        self.model.work_dir = Path(work_dir)
        #: What step 1 last said about each way of choosing a video.
        self.status: dict[str, list] = {}
        self.video_mode = "own"
        #: The log of the last analysis that did not finish, shown on the review step.
        self.last_log = ""
        self._picker: Optional[PickerPage] = None
        self._jobs: set = set()
        self._analysis: Optional[AnalysisJob] = None
        self._busy = False
        self._settings = QSettings()

        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.setStyleSheet(stylesheet())
        self._build()
        self._build_menus()
        geometry = self._settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1220, 860)
        self.refresh()

    # ------------------------------------------------------------------ #
    # layout
    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        header = QFrame()
        header.setObjectName("header")
        hl = QVBoxLayout(header)
        hl.setContentsMargins(22, 14, 22, 12)
        hl.setSpacing(2)
        title = QLabel(f"{APP_NAME} · river surface velocity")
        title.setObjectName("headerTitle")
        lead = QLabel("Measure the surface speed of a river from a drone video, one step at a time.")
        lead.setObjectName("headerLead")
        hl.addWidget(title)
        hl.addWidget(lead)

        stepper = QFrame()
        stepper.setObjectName("stepper")
        sl = QHBoxLayout(stepper)
        sl.setContentsMargins(14, 8, 14, 8)
        sl.setSpacing(2)
        self._step_btns = []
        for i in range(len(WizardModel._TITLES)):
            b = QPushButton()
            b.setObjectName("step")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.go_to(i))
            sl.addWidget(b)
            self._step_btns.append(b)
        sl.addStretch(1)

        self._error = NotesView()
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._back = QPushButton("Back")
        self._next = QPushButton()
        self._next.setObjectName("primary")
        self._next.setMinimumWidth(180)
        self._counter = QLabel()
        self._counter.setStyleSheet(f"color: {muted()}")
        self._back.clicked.connect(self.back)
        self._next.clicked.connect(self.next)
        nav = QHBoxLayout()
        nav.addWidget(self._back)
        nav.addStretch(1)
        nav.addWidget(self._counter)
        nav.addStretch(1)
        nav.addWidget(self._next)

        content = QVBoxLayout()
        content.setSpacing(10)
        content.addWidget(self._error)
        content.addWidget(self._scroll, 1)
        content.addLayout(nav)

        aside = QFrame()
        aside.setObjectName("aside")
        aside.setFixedWidth(290)
        al = QVBoxLayout(aside)
        al.setContentsMargins(14, 12, 14, 12)
        self._summary = QLabel()
        self._summary.setTextFormat(Qt.RichText)
        self._summary.setWordWrap(True)
        self._summary.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        al.addWidget(self._summary)
        al.addStretch(1)

        main = QHBoxLayout()
        main.setContentsMargins(20, 14, 20, 16)
        main.setSpacing(18)
        main.addLayout(content, 1)
        main.addWidget(aside, 0, Qt.AlignTop)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(header)
        root.addWidget(stepper)
        root.addLayout(main, 1)
        self.setCentralWidget(central)

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&File")

        def action(menu, text, slot, shortcut=None) -> QAction:
            a = QAction(text, self)
            if shortcut is not None:
                a.setShortcut(QKeySequence(shortcut))
            a.triggered.connect(slot)
            menu.addAction(a)
            return a

        self._actions = [
            action(file_menu, "Open a video…", self.choose_video, QKeySequence.Open),
            action(file_menu, "Reopen a saved survey…", self.choose_survey, "Ctrl+Shift+O"),
            action(file_menu, "Try the demo river", self.generate_demo),
            action(file_menu, "Start a new survey", self.new_survey, QKeySequence.New),
        ]
        file_menu.addSeparator()
        action(file_menu, "Quit", self.close, QKeySequence.Quit).setMenuRole(QAction.QuitRole)
        help_menu = self.menuBar().addMenu("&Help")
        action(help_menu, f"{APP_NAME} on GitHub", lambda: QDesktopServices.openUrl(QUrl(HOME_URL)))
        action(help_menu, f"About {APP_NAME}", self._about).setMenuRole(QAction.AboutRole)

    def _about(self) -> None:
        QMessageBox.about(
            self, f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>River surface velocity and discharge from drone video: space-time image velocimetry "
            "(STIV), with LS-PIV and particle tracking to compare.</p>"
            f"<p><a href='{HOME_URL}'>{HOME_URL}</a></p><p>MIT licence.</p>")

    # ------------------------------------------------------------------ #
    # showing the step in hand
    # ------------------------------------------------------------------ #
    def _drop_picker(self) -> None:
        if self._picker is not None:
            if self._scroll.widget() is self._picker:
                self._scroll.takeWidget()
            self._picker.close_figure()
            self._picker.deleteLater()
            self._picker = None

    def _set_page(self, page: QWidget) -> None:
        old = self._scroll.takeWidget()
        if old is not None and old is not self._picker:
            old.deleteLater()
        self._scroll.setWidget(page)

    def _page(self) -> QWidget:
        step = self.model.step
        if step == 2:
            if self._picker is None or self._picker.key != self.model._picker_key():
                self._drop_picker()
                self._picker = PickerPage(self)
            else:
                self._picker.sync()
            return self._picker
        return (video_page, scale_page, None, settings_page, review_page, results_page)[step](self)

    def refresh(self) -> None:
        try:
            page = self._page()
        except Exception as exc:  # keeps a bad page from taking the window with it
            page = QWidget()
            QVBoxLayout(page).addWidget(Callout("error", f"Could not show this step: {esc(exc)}"))
        self._set_page(page)
        self._scroll.verticalScrollBar().setValue(0)
        step = self.model.step
        self._back.setEnabled(step > 0 and not self._busy)
        self._next.setText(WizardModel._NEXT_LABELS[step])
        self._next.setEnabled(not self._busy)
        self._counter.setText(f"Step {step + 1} of {len(WizardModel._TITLES)}")
        self._refresh_stepper()
        self.refresh_summary()

    def _refresh_stepper(self) -> None:
        for b, (label, kind, enabled) in zip(self._step_btns, self.model._stepper()):
            b.setText(label)
            b.setProperty("kind", kind)
            b.setEnabled(enabled and not self._busy)
            b.style().unpolish(b)
            b.style().polish(b)

    def refresh_summary(self) -> None:
        m, g = muted(), green_text()
        rows = []
        for done, label, value, sub in self.model._summary_rows():
            mark = "✓" if done else ("·" if done is None else "–")
            colour = g if done else m
            sub_html = f"<br><span style='color:{m}; font-size:small'>{sub}</span>" if sub else ""
            rows.append(f"<tr><td width='16' valign='top' style='color:{colour}; font-weight:bold'>{mark}</td>"
                        f"<td style='padding-bottom:6px'><span style='color:{m}'>{label}</span><br>"
                        f"<b>{value}</b>{sub_html}</td></tr>")
        self._summary.setText("<p style='font-weight:650; margin:0 0 6px 0'>Your survey</p>"
                              "<table cellspacing='0' cellpadding='2' width='100%'>" + "".join(rows)
                              + "</table>")

    def show_error(self, html: str, kind: str = "error") -> None:
        self._error.set_notes([(kind, html)] if html else [])

    def set_busy(self, busy: bool) -> None:
        """Hold the navigation still while something runs."""
        self._busy = busy
        step = self.model.step
        self._back.setEnabled(step > 0 and not busy)
        self._next.setEnabled(not busy)
        for a in self._actions:
            a.setEnabled(not busy)
        self._refresh_stepper()
        if busy:
            QGuiApplication.setOverrideCursor(Qt.BusyCursor)
        else:
            while QGuiApplication.overrideCursor() is not None:
                QGuiApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------ #
    # navigation
    # ------------------------------------------------------------------ #
    def next(self) -> None:
        if self._busy:
            return
        step = self.model.step
        if step == 4:
            self.run_analysis()
            return
        if step == 5:
            self.new_survey()
            return
        msg = self.model._advance()
        self.show_error(msg)
        if not msg:
            self.refresh()

    def back(self) -> None:
        if self.model.step > 0 and not self._busy:
            self.show_error("")
            self.model.step -= 1
            self.refresh()

    def go_to(self, target: int) -> None:
        if self._busy:
            return
        msg = self.model._jump(target)
        if msg is None:
            return
        self.show_error(msg)
        self.refresh()

    def new_survey(self) -> None:
        if self._busy:
            return
        self.model._forget_survey()
        self.model.step = 0
        self.status.clear()
        self.last_log = ""
        self.show_error("")
        self.refresh()

    # ------------------------------------------------------------------ #
    # files
    # ------------------------------------------------------------------ #
    def last_dir(self) -> str:
        d = self._settings.value("paths/last_dir", "")
        return d if d and Path(d).is_dir() else str(Path.home())

    def remember_dir(self, path: str) -> None:
        self._settings.setValue("paths/last_dir", str(Path(path).parent))

    def _confirm_new(self, what: str) -> bool:
        """Before something that starts a new survey, when one is under way."""
        if self.model.state.video_path is None or self.model.step == 0:
            return True
        answer = QMessageBox.question(
            self, APP_NAME, f"{what} starts a new survey, and the one in hand is not kept. Go ahead?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Yes)
        return answer == QMessageBox.Yes

    def choose_video(self) -> None:
        if self._busy or not self._confirm_new("Opening another video"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Choose a drone video", self.last_dir(), _VIDEO_FILTER)
        if path:
            self.load_video(path)

    def choose_survey(self) -> None:
        if self._busy or not self._confirm_new("Reopening a survey"):
            return
        path, _ = QFileDialog.getOpenFileName(self, "Choose a survey file", self.last_dir(),
                                              "Survey files (*.yaml *.yml);;All files (*)")
        if path:
            self.reopen(path)

    def load_video(self, path: str) -> None:
        self.remember_dir(path)
        self.video_mode = "own"
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.status["own"] = self.model._open_video(path, is_demo=False)
        except ConfigError as exc:
            self.status["own"] = [("error", esc(exc))]
        except Exception as exc:  # footage OpenCV cannot read in some other way
            self.status["own"] = [("error", f"Could not read that video: {esc(exc)}")]
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.model.step = 0
        self.show_error("")
        self.refresh()

    def reopen(self, path: str) -> None:
        self.remember_dir(path)
        self.video_mode = "reopen"
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            problem = self.model._reopen(path)
        finally:
            QGuiApplication.restoreOverrideCursor()
        name = esc(Path(path).name)
        if problem is not None:
            self.status["reopen"] = [("error", problem)]
            self.model.step = 0
            self.show_error("")
        else:
            self.status["reopen"] = [("ok", f"Reopened <b>{name}</b>.")]
            self.show_error(
                f"Survey <b>{name}</b> reopened. Review it and run, or use the steps above to change "
                "anything first." if self.model.step == 4 else
                f"Survey <b>{name}</b> reopened. It still needs this step filled in.", kind="ok")
        self.refresh()

    def generate_demo(self) -> None:
        if self._busy or not self._confirm_new("The demo river"):
            return
        self.video_mode = "demo"
        self.model.step = 0
        self.status["demo"] = [("info", "Rendering a synthetic river with a known velocity profile…")]
        self.show_error("")
        self.refresh()
        self.set_busy(True)

        def done(rendered) -> None:
            self.set_busy(False)
            try:
                self.model._use_demo(*rendered)
            except Exception as exc:
                self.status["demo"] = [("error", f"Could not open the demo: {esc(exc)}")]
            else:
                self.status["demo"] = [("ok", "Demo video ready. The scale and cross-section are filled in "
                                              "for you; press <b>Next</b>.")]
            self.refresh()

        def failed(exc) -> None:
            self.set_busy(False)
            self.status["demo"] = [("error", f"Could not render the demo: {esc(exc)}")]
            self.refresh()

        self.run_job(self.model._render_demo, done, failed)

    # -- drag and drop ------------------------------------------------- #
    @staticmethod
    def _dropped(event) -> Optional[str]:
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        paths = [u.toLocalFile() for u in urls if u.isLocalFile()]
        for p in paths:
            suffix = Path(p).suffix.lower().lstrip(".")
            if suffix in VIDEO_SUFFIXES or suffix in ("yaml", "yml"):
                return p
        return None

    def dragEnterEvent(self, event) -> None:
        if not self._busy and self._dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        path = self._dropped(event)
        if path is None or self._busy:
            return
        event.acceptProposedAction()
        if Path(path).suffix.lower() in (".yaml", ".yml"):
            if self._confirm_new("Reopening a survey"):
                self.reopen(path)
        elif self._confirm_new("Opening another video"):
            self.load_video(path)

    # ------------------------------------------------------------------ #
    # work off the UI thread
    # ------------------------------------------------------------------ #
    def run_job(self, fn: Callable[[], object], done: Callable, failed: Callable) -> Job:
        job = Job(fn, self)
        job.on_done, job.on_failed = done, failed
        job.succeeded.connect(self._job_succeeded)
        job.errored.connect(self._job_errored)
        job.finished.connect(self._job_finished)
        self._jobs.add(job)
        job.start()
        return job

    @Slot(object)
    def _job_succeeded(self, result) -> None:
        self.sender().on_done(result)

    @Slot(object)
    def _job_errored(self, exc) -> None:
        self.sender().on_failed(exc)

    @Slot()
    def _job_finished(self) -> None:
        job = self.sender()
        self._jobs.discard(job)
        job.deleteLater()

    def run_analysis(self) -> None:
        self.show_error("")
        try:
            cfg = self.model._build_config()
        except ConfigError as exc:
            self.show_error(f"Configuration problem: {esc(exc)}")
            return
        page = RunningPage(adapt(self.model._running_note(cfg)))
        self._set_page(page)
        self._running = page
        self.set_busy(True)
        QGuiApplication.restoreOverrideCursor()          # the page shows progress itself
        job = AnalysisJob(cfg, self)
        job.progress.connect(page.on_progress)
        job.log.connect(page.on_log)
        job.finished_ok.connect(self._analysis_done)
        job.failed.connect(self._analysis_failed)
        job.cancelled.connect(self._analysis_cancelled)
        job.finished.connect(job.deleteLater)
        page.stop.clicked.connect(self._stop_analysis)
        self._analysis = job
        job.start()

    def _stop_analysis(self) -> None:
        if self._analysis is not None:
            self._analysis.cancel()
            self._running.stopping()

    @Slot(object, object)
    def _analysis_done(self, result, out_path) -> None:
        self._analysis = None
        self.last_log = ""
        self.model._finish_run(result, out_path)
        self.set_busy(False)
        self.refresh()
        QApplication.alert(self)

    @Slot(str)
    def _analysis_failed(self, html: str) -> None:
        self._analysis = None
        self.last_log = self._running.log.toPlainText()
        self.set_busy(False)
        self.show_error(html)
        self.refresh()
        QApplication.alert(self)

    @Slot()
    def _analysis_cancelled(self) -> None:
        self._analysis = None
        self.set_busy(False)
        self.show_error("The analysis was stopped; nothing was written.", kind="info")
        self.refresh()

    def closeEvent(self, event) -> None:
        if self._analysis is not None:
            answer = QMessageBox.question(self, APP_NAME, "An analysis is running. Stop it and quit?",
                                          QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self._analysis.cancel()
            self._analysis.wait(120_000)
        for job in list(self._jobs):
            job.wait(30_000)
        if QGuiApplication.platformName() != "offscreen":     # not from a self-test
            self._settings.setValue("window/geometry", self.saveGeometry())
        super().closeEvent(event)
