"""Step 6: the results, as the notebook shows them, plus the folder they are in."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHeaderView,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ..wizard_model import (
    RESULT_FIGURES,
    SURVEY_FIGURES,
    esc,
    figures,
    make_pdf_report,
    methods_table,
    result_tiles,
    result_warnings,
    station_table,
    survey_table,
    survey_tiles,
    zip_results,
)
from .pages import hrow, page_layout, wrap
from .widgets import Callout, Card, FitImage, NotesView, Tiles, heading, help_label, rich_label

if TYPE_CHECKING:  # pragma: no cover
    from .window import MainWindow


def _table(headers, rows) -> str:
    return ("<table class='rivelo-table'><tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
            + "</table>")


def _warnings(warnings: list[str], title: str):
    if not warnings:
        return None
    items = "".join(f"<li>{esc(w)}</li>" for w in warnings)
    return Callout("warn", f"<b>{title}</b><ul style='margin:4px 0 0 0'>{items}</ul>")


def _report(text: str) -> QPlainTextEdit:
    box = QPlainTextEdit(text)
    box.setReadOnly(True)
    box.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    box.setMinimumHeight(420)
    return box


def _frame_table(df) -> QTableWidget:
    table = QTableWidget(len(df), len(df.columns))
    table.setHorizontalHeaderLabels([str(c) for c in df.columns])
    for i, row in enumerate(df.itertuples(index=False)):
        for j, value in enumerate(row):
            text = "" if value is None or (isinstance(value, float) and value != value) else str(value)
            table.setItem(i, j, QTableWidgetItem(text))
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.setMinimumHeight(420)
    return table


class Tabs(QTabWidget):
    """Tabs as tall as the one showing, not the tallest of them."""

    def __init__(self):
        super().__init__()
        self.currentChanged.connect(self._fit)

    def _fit(self, index: int) -> None:
        for i in range(self.count()):
            policy = QSizePolicy.Preferred if i == index else QSizePolicy.Ignored
            self.widget(i).setSizePolicy(policy, policy)
        self.updateGeometry()

    def add(self, widget: QWidget, title: str) -> None:
        self.addTab(widget, title)
        self._fit(self.currentIndex())


def _figure_tabs(tabs: Tabs, out: Path, which) -> None:
    for path, title in figures(out, which):
        holder = QWidget()
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(FitImage.from_file(path))
        lay.addStretch(1)
        tabs.add(holder, title)


def result_view(result, out: Path, survey=None) -> QWidget:
    """Headline numbers, figures, table and report of one cross-section."""
    view = QWidget()
    lay = QVBoxLayout(view)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    if survey is not None:
        lay.addWidget(help_label(f"{esc(result.config.section.name)} &middot; "
                                 f"{result.geometry.width_m:.1f} m wide"))
    lay.addWidget(Tiles(result_tiles(result)))
    warn = _warnings(result_warnings(result, survey),
                     "Warnings for this cross-section" if survey is not None else "Warnings")
    if warn is not None:
        lay.addWidget(warn)
    compared = methods_table(result)
    if compared is not None:
        lay.addWidget(Card("Methods compared", rich_label(_table(*compared))))
    tabs = Tabs()
    _figure_tabs(tabs, out, RESULT_FIGURES)
    tabs.add(_frame_table(station_table(result)), "Table")
    omit = survey.shared_warnings if survey is not None else []
    tabs.add(_report(result.summary(omit_warnings=omit)), "Run report")
    lay.addWidget(tabs)
    view.tabs = tabs
    return view


def survey_view(survey, out: Path) -> QWidget:
    """Every cross-section side by side: the table, and the figures with all of them."""
    view = QWidget()
    lay = QVBoxLayout(view)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    lay.addWidget(Tiles(survey_tiles(survey)))
    warn = _warnings(survey.shared_warnings, "Warnings for the whole survey")
    if warn is not None:
        lay.addWidget(warn)
    lay.addWidget(Card("Cross-sections", rich_label(_table(*survey_table(survey)))))
    tabs = Tabs()
    _figure_tabs(tabs, out, SURVEY_FIGURES)
    tabs.add(_report(survey.summary()), "Run report")
    lay.addWidget(tabs)
    view.tabs = tabs
    return view


def results_page(win: "MainWindow") -> QWidget:
    model = win.model
    s = model.state
    page, lay = page_layout()
    if s.result is None:
        lay.addWidget(help_label("No results yet."))
        return page
    out = Path(s.out_path)
    multi = model._results_multi()
    lay.addWidget(heading("6. Results", model._results_lead()))

    if multi:
        survey = s.result
        views = {"All cross-sections": lambda: survey_view(survey, out)}
        for name, r, folder in model._section_results():
            views[name] = lambda r=r, folder=folder: result_view(r, folder, survey)
        picker = QComboBox()
        picker.addItems(list(views))
        stack = QStackedWidget()
        built: dict = {}

        def _show(index: int) -> None:
            name = picker.itemText(index)
            if name not in built:
                built[name] = views[name]()
                stack.addWidget(built[name])
            stack.setCurrentWidget(built[name])
            for w in built.values():
                ignore = QSizePolicy.Ignored if w is not built[name] else QSizePolicy.Preferred
                w.setSizePolicy(ignore, ignore)

        picker.currentIndexChanged.connect(_show)
        _show(0)
        pick_form = QFormLayout()
        pick_form.addRow("Show", picker)
        lay.addWidget(wrap(pick_form))
        lay.addWidget(help_label("Choose a cross-section to see its own figures, table and report."))
        lay.addWidget(stack)
        page.views = (picker, stack, built)
    else:
        lay.addWidget(result_view(s.result, out))

    cfg = model._results_config()
    pdf_path = out / "report.pdf"
    open_btn = QPushButton("Open the results folder")
    open_btn.setObjectName("primary")
    pdf_btn = QPushButton()
    zip_btn = QPushButton("Zip the results")
    rerun_btn = QPushButton("Change settings and re-run")
    note = NotesView()

    def _pdf_label() -> None:
        pdf_btn.setText("Open the PDF report" if pdf_path.is_file() else "Make a PDF report")

    def _open(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _on_pdf() -> None:
        if pdf_path.is_file():
            _open(pdf_path)
            return
        pdf_btn.setEnabled(False)
        note.set_notes([("info", "Writing the PDF report&hellip;")])

        # The page may have been left, and its widgets deleted, by the time the
        # report is written; coming back then offers to open it.
        def done(path) -> None:
            if not isValid(page):
                return
            pdf_btn.setEnabled(True)
            _pdf_label()
            note.set_notes([("ok", f"The PDF report is <code>{esc(Path(path).resolve())}</code>.")])
            _open(Path(path))

        def failed(exc) -> None:
            if not isValid(page):
                return
            pdf_btn.setEnabled(True)
            note.set_notes([("error", f"Could not write the PDF report: {esc(exc)}")])

        win.run_job(lambda: make_pdf_report(s.result, cfg, out), done, failed)

    def _on_zip() -> None:
        try:
            archive = zip_results(out)
        except Exception as exc:
            note.set_notes([("error", f"Could not zip the results: {esc(exc)}")])
            return
        note.set_notes([("ok", f"Saved <code>{esc(archive)}</code>.")])

    def _on_rerun() -> None:
        win.show_error("")
        model.step = 3
        win.refresh()

    _pdf_label()
    open_btn.clicked.connect(lambda: _open(out))
    pdf_btn.clicked.connect(_on_pdf)
    zip_btn.clicked.connect(_on_zip)
    rerun_btn.clicked.connect(_on_rerun)
    where = (" Each cross-section's own tables, figures and report are in a sub-folder named after it; "
             "<code>sections.csv</code> compares them." if multi else "")
    lay.addWidget(Card(
        "Files",
        help_label(f"Tables, figures, the run report{', report.pdf' if pdf_path.is_file() else ''} and "
                   f"<code>config_used.yaml</code> were written to <code>{esc(out.resolve())}</code>.{where} "
                   f"Reopen that YAML in step 1 to come back to this survey later."),
        wrap(hrow(open_btn, pdf_btn, zip_btn, rerun_btn)), note))
    lay.addStretch(1)
    page.buttons = {"open": open_btn, "pdf": pdf_btn, "zip": zip_btn, "rerun": rerun_btn}
    return page
