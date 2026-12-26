"""The desktop app (rivelo.desktop), driven offscreen.

The rules of each step are rivelo.wizard_model's, and tested through the
notebook wizard; these check the Qt front end applies them: the steps refuse to
move on until complete, clicks on the frame become picks, slow work runs off
the UI thread, and a run ends on the results.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from rivelo import cli  # noqa: E402
from rivelo.config import Config  # noqa: E402
from rivelo.synthetic import SyntheticRiver, make_config, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def tiny_river(**kw) -> SyntheticRiver:
    base = dict(width_px=320, height_px=200, duration_s=2.0, bank_top_px=50,
                bank_bottom_px=150, v_max_ms=0.8)
    base.update(kw)
    return SyntheticRiver(**base)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    d = tmp_path_factory.mktemp("clip")
    return render(tiny_river(), d / "river", progress=False)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    # Settings of its own, not the user's.
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path_factory.mktemp("settings")))
    app.setOrganizationName("rivelo-tests")
    return app


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    from rivelo.desktop.window import MainWindow

    monkeypatch.setattr(MainWindow, "_confirm_new", lambda self, what: True)
    w = MainWindow(tmp_path / "work", out_dir=str(tmp_path / "out"))
    yield w
    w.close()
    w.deleteLater()
    app.processEvents()


def wait(app, until, timeout_s: float = 120) -> None:
    end = time.monotonic() + timeout_s
    while not until():
        assert time.monotonic() < end, "timed out"
        app.processEvents()
        time.sleep(0.01)


def click(page, x, y, button=1):
    from matplotlib.backend_bases import MouseEvent

    X, Y = page.ax.transData.transform((x, y))
    page.canvas.callbacks.process("button_press_event",
                                  MouseEvent("button_press_event", page.canvas, X, Y, button=button))


def ready_to_pick(win, clip):
    win.load_video(str(clip))
    win.model.state.m_per_px = 0.02
    win.model.step = win.model._furthest = 2
    win.refresh()
    return win._scroll.widget()


# --------------------------------------------------------------------------- #
def test_each_step_waits_for_what_it_needs(win, clip):
    win.next()
    assert win.model.step == 0 and "Load a video" in win._error.texts()

    win.load_video(str(clip))
    assert "Loaded" in " ".join(h for _, h in win.status["own"])
    assert "river" in win._summary.text()
    win.next()
    assert win.model.step == 1 and win._error.texts() == ""
    win.next()
    assert win.model.step == 1 and "ground resolution" in win._error.texts()

    page = win._scroll.widget()
    page.fields["m_per_px"].setText("0.02")
    assert "2.00 cm / pixel" in win._summary.text()
    win.next()
    assert win.model.step == 2
    win.go_to(0)
    assert win.model.step == 0
    win.go_to(2)
    assert win.model.step == 2


def test_a_drone_preset_fills_the_field_of_view(win, clip):
    from rivelo.cameras import camera

    win.load_video(str(clip))
    win.next()
    f = win._scroll.widget().fields
    f["mode"].set_value("flight")
    f["altitude"].setText("60")
    assert "Choose your drone" in win.model._step_ready(1)[1]
    f["camera"].setCurrentIndex(f["camera"].findData("mini-4-pro"))
    assert win.model.state.hfov_deg == pytest.approx(camera("mini-4-pro").hfov_deg, abs=0.05)
    assert win.model._step_ready(1)[0]
    f["hfov"].setText("75")
    assert f["camera"].currentData() == "custom" and win.model.state.hfov_deg == 75.0


def test_clicks_on_the_frame_become_the_survey(win, clip, app):
    page = ready_to_pick(win, clip)
    assert not page.confirm.isHidden() and not page.confirm.isEnabled()
    click(page, 160, 50)
    click(page, 160, 150)
    page.confirm.click()
    click(page, 300, 100)
    page.confirm.click()                       # downstream point: the water stage opens...
    wait(app, lambda: not win._busy)           # ...and the water is looked for off the UI thread
    assert win.model._water_detection is not None
    if not page.skip.isHidden():
        page.skip.click()
    else:
        page.confirm.click()
    assert win.model._step_ready(2)[0]
    assert win.model.state.section_pts == [(160.0, 50.0), (160.0, 150.0)]

    # Zooming is not picking.
    page.add.click()
    page.toolbar.zoom()
    click(page, 100, 60)
    assert win.model._adding_pts == []
    page.toolbar.zoom()
    click(page, 100, 60)
    click(page, 100, 140)
    page.confirm.click()
    assert [sec["pts"] for sec in win.model.state.more_sections] == [[(100.0, 60.0), (100.0, 140.0)]]
    assert "2 marked" in win._summary.text()

    # Leaving the step and coming back keeps the picker as it was.
    win.next()
    win.back()
    assert win._scroll.widget() is page


def test_a_survey_runs_and_shows_its_results(win, clip, app, tmp_path):
    from PySide6.QtWidgets import QTabWidget

    s = win.model.state
    win.load_video(str(clip))
    s.m_per_px = 0.02
    s.section_pts, s.downstream_pts = [(160.0, 50.0), (160.0, 150.0)], [(300.0, 100.0)]
    s.n_stations, s.velocity_range = 7, (-0.5, 4.0)
    win.model._pick_stage = len(win.model._PICK_STAGES)
    win.model.step = win.model._furthest = 4
    win.refresh()
    win.next()                                  # "Run analysis"
    assert win._busy and not win._next.isEnabled()
    wait(app, lambda: win._analysis is None, 300)
    assert win.model.step == 5, win._error.texts()
    out = tmp_path / "out"
    for name in ("velocity.csv", "velocity_map.png", "report.pdf", "config_used.yaml"):
        assert (out / name).is_file(), name
    page = win._scroll.widget()
    tabs = page.findChild(QTabWidget)
    titles = [tabs.tabText(i) for i in range(tabs.count())]
    assert "Flow map" in titles and "Table" in titles and "Run report" in titles
    assert page.buttons["pdf"].text() == "Open the PDF report"

    page.buttons["rerun"].click()
    assert win.model.step == 3


def test_stopping_a_run_writes_nothing(win, clip, app, tmp_path):
    s = win.model.state
    win.load_video(str(clip))
    s.m_per_px = 0.02
    s.section_pts, s.downstream_pts = [(160.0, 50.0), (160.0, 150.0)], [(300.0, 100.0)]
    win.model._pick_stage = len(win.model._PICK_STAGES)
    win.model.step = win.model._furthest = 4
    win.refresh()
    win.run_analysis()
    win._stop_analysis()
    wait(app, lambda: win._analysis is None, 300)
    assert win.model.step == 4 and "stopped" in win._error.texts()
    assert not (tmp_path / "out" / "velocity.csv").exists()
    assert not win._busy and win._next.isEnabled()


def test_a_saved_survey_reopens_at_the_review(win, clip, tmp_path):
    raw = make_config(tiny_river(), clip, tmp_path / "results", n_stations=7)
    path = tmp_path / "survey.yaml"
    Config.from_dict(raw).dump_yaml(path)
    win.reopen(str(path))
    assert win.model.step == 4 and "reopened" in win._error.texts()
    assert "Reopened" in " ".join(h for _, h in win.status["reopen"])
    assert win.model.state.n_stations == 7 and win.model._step_ready(3)[0]


def test_the_demo_renders_off_the_ui_thread(win, app, monkeypatch):
    monkeypatch.setattr(cli, "make_demo_river", lambda: tiny_river())
    win.generate_demo()
    assert win._busy                             # the window waits, but is not frozen
    wait(app, lambda: not win._busy, 120)
    s = win.model.state
    assert s.is_demo and len(s.section_pts) == 2 and win.model._step_ready(2)[0]
    assert Path(s.video_path).is_relative_to(win.model.work_dir)
    assert "Demo video ready" in " ".join(h for _, h in win.status["demo"])


def test_settings_reach_the_config(win, clip, tmp_path):
    s = win.model.state
    win.load_video(str(clip))
    s.m_per_px = 0.02
    s.section_pts, s.downstream_pts = [(160.0, 50.0), (160.0, 150.0)], [(300.0, 100.0)]
    win.model._pick_stage = len(win.model._PICK_STAGES)
    win.model.step = win.model._furthest = 3
    win.refresh()
    f = win._scroll.widget().fields
    f["stations"].setValue(9)
    f["method"].setCurrentIndex(f["method"].findData("lspiv"))
    assert not f["compare"]["lspiv"].isEnabled()
    f["compare"]["stiv"].setChecked(True)
    f["window_px"].setValue(32)                  # even: made odd
    f["pdf"].setChecked(False)
    f["out_dir"].setText(str(tmp_path / "mine"))
    cfg = win.model._build_config()
    assert cfg.section.n_stations == 9 and cfg.stiv.window_px == 33
    assert cfg.velocimetry.method == "lspiv" and cfg.velocimetry.compare == ["stiv"]
    assert cfg.output.pdf_report is False and cfg.output.out_dir == str(tmp_path / "mine")


def test_self_test(tmp_path):
    """What the packaged app runs to check itself."""
    r = subprocess.run([sys.executable, "-m", "rivelo.desktop", "--self-test", "--work-dir", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True, timeout=600,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "self-test: OK" in r.stdout


def test_leaving_the_results_while_the_pdf_is_written(win, app, clip, tmp_path, monkeypatch):
    """The page's buttons are gone by the time the report is done."""
    from PySide6.QtCore import QEventLoop, QTimer

    from rivelo.desktop import results

    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *exc: errors.append(exc))
    monkeypatch.setattr(results.QDesktopServices, "openUrl", lambda url: True)
    s = win.model.state
    win.load_video(str(clip))
    s.m_per_px, s.pdf_report = 0.02, False
    s.section_pts, s.downstream_pts = [(160.0, 50.0), (160.0, 150.0)], [(300.0, 100.0)]
    win.model._pick_stage = len(win.model._PICK_STAGES)
    win.model.step = win.model._furthest = 4
    win.refresh()
    win.run_analysis()
    wait(app, lambda: win._analysis is None, 300)
    assert win.model.step == 5, win._error.texts()

    win._scroll.widget().buttons["pdf"].click()
    win.back()
    # Qt deletes the page's widgets only from an event loop of its own.
    loop, timer = QEventLoop(), QTimer()
    timer.timeout.connect(lambda: None if win._jobs else loop.quit())
    timer.start(20)
    QTimer.singleShot(120_000, loop.quit)
    loop.exec()
    timer.stop()
    assert not win._jobs and not errors
    assert (tmp_path / "out" / "report.pdf").is_file()
