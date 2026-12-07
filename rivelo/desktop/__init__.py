"""Rivelo as a desktop app: the survey wizard in a window of its own.

The same six steps as the notebook wizard (:mod:`rivelo.notebook_ui`) -- the
video, the scale, the cross-section, the settings, the run, the results --
with the same rules and messages, which both take from
:mod:`rivelo.wizard_model`; only the widgets are Qt's.  It needs the
``desktop`` extra::

    pip install "rivelo[desktop] @ git+https://github.com/simreaney/Rivelo.git"
    rivelo-desktop

or ``python -m rivelo.desktop``.  The packaged app for Windows, macOS and
Linux is built from ``packaging/desktop``.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Optional

APP_NAME = "Rivelo"
HOME_URL = "https://github.com/simreaney/Rivelo"
#: How to install what this needs, from GitHub.
INSTALL_COMMAND = 'pip install "rivelo[desktop] @ git+https://github.com/simreaney/Rivelo.git"'
_ICON = Path(__file__).with_name("resources") / "icon.png"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="rivelo-desktop",
        description="The Rivelo survey wizard as a desktop app: river surface velocity from drone video.")
    p.add_argument("path", nargs="?", help="a video to start a survey on, or a survey (.yaml) to reopen")
    p.add_argument("--out", metavar="DIR",
                   help="results folder (default: one per video, inside the work folder)")
    p.add_argument("--work-dir", metavar="DIR",
                   help="where the demo river and results go when no folder is chosen "
                        f"(default: Documents/{APP_NAME})")
    p.add_argument("--self-test", action="store_true",
                   help="render the demo river and analyse it without showing a window, then exit: "
                        "0 if everything worked.  Checks an installation, or a packaged build.")
    return p


def _default_work_dir() -> Path:
    from PySide6.QtCore import QStandardPaths

    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or str(Path.home())
    return Path(docs) / APP_NAME


def main(argv: Optional[list[str]] = None) -> int:
    # A windowed build (Windows) starts with no console: anything written to
    # stdout or stderr would raise.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))
    args = _parser().parse_args(argv)
    if args.self_test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:  # pragma: no cover - exercised by missing-deps installs
        print(f"the desktop app needs PySide6. Install it with `{INSTALL_COMMAND}`.", file=sys.stderr)
        raise SystemExit(1) from exc

    if sys.platform == "win32":
        # Its own taskbar entry and icon, rather than Python's.
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("org.rivelo.desktop")
        except Exception:
            pass

    class App(QApplication):
        """Opens what macOS hands it: a video or survey dropped on the Dock icon, or "Open With"."""

        window = None

        def event(self, e) -> bool:
            if e.type() == QEvent.FileOpen and self.window is not None:
                _open(self.window, e.file())
                return True
            return super().event(e)

    app = App.instance() or App(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    if _ICON.is_file():
        app.setWindowIcon(QIcon(str(_ICON)))
    logging.getLogger("rivelo").setLevel(logging.INFO)

    from .window import MainWindow

    work = Path(args.work_dir) if args.work_dir else (
        Path(tempfile.mkdtemp(prefix="rivelo-self-test-")) if args.self_test else _default_work_dir())
    win = MainWindow(work, out_dir=args.out)
    App.window = win
    if args.self_test:
        return _self_test(app, win)
    win.show()
    if args.path:
        _open(win, args.path)
    return app.exec()


def _open(win, path: str) -> None:
    if Path(path).suffix.lower() in (".yaml", ".yml"):
        win.reopen(path)
    else:
        win.load_video(path)


def _wait(app, until, timeout_s: float) -> bool:
    import time

    end = time.monotonic() + timeout_s
    while not until():
        if time.monotonic() > end:
            return False
        app.processEvents()
        time.sleep(0.02)
    return True


def _self_test(app, win) -> int:
    """Drive the window through a whole survey of a short demo river."""
    import rivelo
    from rivelo import cli

    log = Path(win.model.work_dir) / "self-test.log"
    log.parent.mkdir(parents=True, exist_ok=True)

    def say(msg: str) -> None:
        print(f"self-test: {msg}", flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(f"self-test: {msg}\n")

    say(f"{APP_NAME} {rivelo.__version__}, Python {sys.version.split()[0]}, work folder {win.model.work_dir}")
    full = cli.make_demo_river
    cli.make_demo_river = lambda: full(duration_s=4.0)
    try:
        win.generate_demo()
        if not _wait(app, lambda: not win._busy, 300) or win.model.state.video_path is None:
            say(f"FAILED to render the demo: {win.status.get('demo')}")
            return 1
        say(f"demo rendered: {win.model.state.video_path}")
        for _ in range(4):
            win.next()
        if win.model.step != 4:
            say(f"FAILED: stopped at step {win.model.step + 1}: {win._error.texts()}")
            return 1
        win.run_analysis()
        if not _wait(app, lambda: win._analysis is None, 900):
            say("FAILED: the analysis did not finish in 15 minutes")
            return 1
        s = win.model.state
        if s.result is None:
            say(f"FAILED: {win._error.texts()}\n{win.last_log}")
            return 1
        v = s.result.velocities
        out = Path(s.out_path)
        missing = [n for n in ("velocity.csv", "velocity_map.png", "report.pdf", "config_used.yaml")
                   if not (out / n).is_file()]
        if missing:
            say(f"FAILED: not written: {', '.join(missing)}")
            return 1
        say(f"analysed {len(v)} stations, mean {float(v[v == v].mean()):.2f} m/s; results in {out}")
        say("OK")
        return 0
    finally:
        cli.make_demo_river = full
        win.close()
