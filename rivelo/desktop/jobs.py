"""Work that would freeze the window, run on a thread of its own.

Rendering the demo, outlining the water and above all the analysis take from a
second to minutes.  Each runs in a :class:`QThread`; what it returns comes back
to the window through a signal, so the survey itself is only ever changed on
the UI thread.
"""

from __future__ import annotations

import logging
import time
import traceback
from typing import Callable

from PySide6.QtCore import QObject, QThread, Signal

from ..config import Config, ConfigError
from ..wizard_model import WizardModel, esc


class Job(QThread):
    """Run ``fn`` off the UI thread; ``succeeded(result)`` or ``errored(exception)``."""

    succeeded = Signal(object)
    errored = Signal(object)

    def __init__(self, fn: Callable[[], object], parent: QObject):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:  # handed to the UI thread, which says what went wrong
            self.errored.emit(exc)
        else:
            self.succeeded.emit(result)


class Cancelled(Exception):
    """Raised inside the analysis, from its progress callback, to stop it."""


class _LogRelay(logging.Handler):
    """The pipeline's log messages, passed on to the window as they come."""

    def __init__(self, emit: Callable[[str], None]):
        super().__init__(logging.INFO)
        self._emit = emit
        self.setFormatter(logging.Formatter("%(levelname)s  %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._emit(self.format(record))
        except Exception:  # a log line is never worth failing the run for
            pass


class AnalysisJob(QThread):
    """The analysis of one survey, with progress, its log, and a way to stop it."""

    #: Frames read so far, and the total.
    progress = Signal(int, int)
    log = Signal(str)
    #: The result and the results folder, as :meth:`WizardModel._analyse` returns them.
    finished_ok = Signal(object, object)
    #: What went wrong, as HTML.
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, cfg: Config, parent: QObject):
        super().__init__(parent)
        self._cfg = cfg
        self._stop = False
        self._last = 0.0

    def cancel(self) -> None:
        """Stop at the next frame.  Once every frame is read it is too late."""
        self._stop = True

    def _on_frame(self, done: int, total: int) -> None:
        if self._stop:
            raise Cancelled()
        now = time.monotonic()
        if now - self._last >= 0.1 or done >= total:     # a signal a frame floods the UI
            self._last = now
            self.progress.emit(done, total)

    def run(self) -> None:
        relay = _LogRelay(self.log.emit)
        logger = logging.getLogger("rivelo")
        logger.addHandler(relay)
        try:
            result, out_path = WizardModel._analyse(self._cfg, progress=self._on_frame)
        except Cancelled:
            self.cancelled.emit()
        except ConfigError as exc:
            self.failed.emit(f"Could not run: {esc(exc)}")
        except Exception as exc:  # a boundary between untrusted footage/settings and the pipeline
            self.log.emit(traceback.format_exc())
            self.failed.emit(f"Unexpected error: {esc(exc)}")
        else:
            self.finished_ok.emit(result, out_path)
        finally:
            logger.removeHandler(relay)
