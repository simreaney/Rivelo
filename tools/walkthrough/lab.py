"""Start a throwaway JupyterLab for recording, and a Playwright page on it.

The server runs from ``notebooks/`` on the real notebook, the way the README
launches it, but with its own settings and workspace folders so nothing in
the user's own JupyterLab set-up is read or changed, and with autosave off so
the notebook file on disk is never rewritten with run outputs.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NOTEBOOK_DIR = REPO / "notebooks"
NOTEBOOK = "Rivelo_Interactive.ipynb"
TOKEN = "rivelo-walkthrough"

#: CSS viewport and device pixel ratio: screenshots come out 3840 x 2160, so
#: the edit can zoom in 2x and still be sharp at 1080p.
VIEWPORT = {"width": 1440, "height": 810}
SCALE = 8 / 3

_SETTINGS = {
    "@jupyterlab/docmanager-extension/plugin.jupyterlab-settings": {"autosave": False},
    "@jupyterlab/apputils-extension/notification.jupyterlab-settings": {
        "fetchNews": "false", "checkForUpdates": False, "doNotDisturbMode": True},
    "@jupyterlab/apputils-extension/themes.jupyterlab-settings": {"theme": "JupyterLab Light"},
    "@jupyterlab/notebook-extension/tracker.jupyterlab-settings": {"windowingMode": "none"},
    "@jupyterlab/statusbar-extension/plugin.jupyterlab-settings": {"visible": False},
    "@jupyterlab/application-extension/sidebar.jupyterlab-settings": {},
}


def chromium_executable(pw) -> str | None:
    """A Chromium Playwright can drive: its own if installed, else a cached older one."""
    if Path(pw.chromium.executable_path).exists():
        return None                         # Playwright's own build is installed
    cache = Path.home() / "Library/Caches/ms-playwright"
    for exe in sorted(cache.glob("chromium_headless_shell-*/*/chrome-headless-shell"), reverse=True):
        return str(exe)
    for exe in sorted(cache.glob("chromium-*/*/Google Chrome for Testing.app/Contents/MacOS/*"), reverse=True):
        return str(exe)
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def write_settings(root: Path) -> tuple[Path, Path]:
    settings = root / "lab-settings"
    workspaces = root / "lab-workspaces"
    for rel, body in _SETTINGS.items():
        p = settings / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(body))
    workspaces.mkdir(parents=True, exist_ok=True)
    for f in workspaces.glob("*"):
        f.unlink()
    return settings, workspaces


@contextmanager
def jupyter_lab(work: Path):
    """Yield the URL of the notebook in a fresh JupyterLab; stop it afterwards."""
    settings, workspaces = write_settings(work)
    port = _free_port()
    # The kernel imports Rivelo from this checkout, not whatever copy is
    # installed, so the video shows the code as it is now.
    env = dict(os.environ, JUPYTERLAB_SETTINGS_DIR=str(settings),
               JUPYTERLAB_WORKSPACES_DIR=str(workspaces),
               PYTHONPATH=os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])))
    log = open(work / "jupyter.log", "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "jupyter", "lab", "--no-browser", f"--port={port}",
         f"--IdentityProvider.token={TOKEN}", f"--ServerApp.root_dir={NOTEBOOK_DIR}",
         "--ServerApp.open_browser=False", "--LabApp.news_url=", "--ServerApp.disable_check_xsrf=False"],
        cwd=NOTEBOOK_DIR, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(f"{base}/api/status?token={TOKEN}", timeout=1)
                break
            except Exception:
                if proc.poll() is not None:
                    raise RuntimeError(f"jupyter lab exited; see {work / 'jupyter.log'}")
                time.sleep(0.5)
        else:
            raise RuntimeError("jupyter lab did not start")
        yield f"{base}/lab/tree/{NOTEBOOK}?token={TOKEN}&reset"
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
