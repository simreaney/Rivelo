"""A guided, step-by-step Jupyter interface for building and running a Rivelo survey.

Aimed at students setting up their first survey: one decision per screen, the
running choices always visible in a side panel, sensible defaults pre-filled --
except the scale, which has no sensible default and must be typed in or taken
from a drone preset -- and nothing is analysed until "Run analysis" is pressed.
It is a thin widget layer: what each step needs, the picking, the config and
the messages are :mod:`rivelo.wizard_model`'s, shared with the desktop app
(:mod:`rivelo.desktop`), over the same public API used by the CLI
(:mod:`rivelo.config`, :mod:`rivelo.analysis`, :mod:`rivelo.report`) -- it does
not duplicate any pipeline logic.

Needs the ``widgets`` extra.  Straight from GitHub, in a notebook cell::

    %pip install "rivelo[widgets] @ git+https://github.com/simreaney/Rivelo.git"

or, in a clone of the repository, ``pip install -e '.[notebook]'``.

Usage, in a notebook cell::

    from rivelo.notebook_ui import launch
    wizard = launch()

It runs in JupyterLab, VS Code and Google Colab (Colab needs
``google.colab.output.enable_custom_widget_manager()`` first; the bundled
notebook's setup cell does that).  The interactive cross-section picker
(step 3) needs the ``ipympl`` backend; this module switches to it automatically
the first time that step is built.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .config import METHOD_LABELS, METHODS, ConfigError
from .wizard_model import (
    BLUE,
    CRITICAL,
    ESTIMATOR_OPTIONS,
    GREEN,
    METHOD_NOTES,
    METHOD_OPTIONS,
    MUTED,
    ORANGE,
    RESULT_FIGURES,
    SURVEY_FIGURES,
    VIDEO_PATTERNS,
    VIDEO_SUFFIXES,
    WARNING,
    PickerOverlay,
    PickerStatus,
    SurveyState,
    WizardModel,
    drive_dir,
    esc,
    figures,
    fmt_opt,
    in_colab,
    make_pdf_report,
    merge_survey,
    methods_table,
    parse_float,
    parse_positive,
    read_survey,
    result_tiles,
    result_warnings,
    station_table,
    survey_table,
    survey_tiles,
    zip_results,
)

#: How to install what this module needs, from GitHub.
INSTALL_COMMAND = 'pip install "rivelo[widgets] @ git+https://github.com/simreaney/Rivelo.git"'

try:
    import ipywidgets as W
    from IPython.display import display
    from ipyfilechooser import FileChooser
except ImportError as exc:  # pragma: no cover - exercised by missing-deps installs
    raise ImportError(
        "the interactive notebook UI needs ipywidgets, ipympl and ipyfilechooser. "
        f"Install them with `{INSTALL_COMMAND}` (or `pip install -e '.[notebook]'` in a "
        "clone of the repository), then restart the kernel."
    ) from exc

# The names this module had before the wizard's logic moved to wizard_model.
_State = SurveyState
_read_survey, _merge_survey = read_survey, merge_survey
_esc, _parse_positive, _parse_float, _fmt_opt = esc, parse_positive, parse_float, fmt_opt
_in_colab, _drive_dir = in_colab, drive_dir
_VIDEO_PATTERNS, _VIDEO_SUFFIXES = VIDEO_PATTERNS, VIDEO_SUFFIXES

#: What the upload button lets the browser offer: the videos and their flight
#: logs.  ``video/*`` as well as the suffixes, since some browsers filter by
#: type rather than by name.
_UPLOAD_ACCEPT = ",".join(["video/*"] + sorted("." + x for x in _VIDEO_SUFFIXES) + [".srt"])
#: Label width shared by every form field, so the boxes line up.
_DESC = {"description_width": "190px"}


def _field(width: str = "440px") -> W.Layout:
    """A fresh layout for one form field.  Never shared: a Layout is a single
    model, and hiding one widget through it would hide every widget using it."""
    return W.Layout(width=width)


# Two colours come from the host -- the text and the background, from
# JupyterLab's theme or VS Code's, else plain light ones for Colab -- and every
# other shade is mixed from that pair.  So the panel follows a light or dark
# theme, and its quieter text stays readable in both: JupyterLab's own
# secondary text colours are 54% and 38% black, too faint for instructions, and
# a tile or panel shaded independently of the text can end up light-on-light.
_CSS = """<style>
.rivelo-wiz {
  --rivelo-bg: var(--jp-layout-color1, var(--vscode-editor-background, #ffffff));
  --rivelo-fg: var(--jp-ui-font-color1, var(--vscode-editor-foreground, #1d1d1b));
  --rivelo-fg2: color-mix(in srgb, var(--rivelo-fg) 88%, var(--rivelo-bg));
  --rivelo-fg3: color-mix(in srgb, var(--rivelo-fg) 74%, var(--rivelo-bg));
  --rivelo-bg2: color-mix(in srgb, var(--rivelo-fg) 5%, var(--rivelo-bg));
  --rivelo-line: color-mix(in srgb, var(--rivelo-fg) 18%, var(--rivelo-bg));
  /* The palette's green, as text: darkened on a light page, lightened on a dark. */
  --rivelo-green-text: color-mix(in srgb, #1baf7a 62%, var(--rivelo-fg));
  background: var(--rivelo-bg); color: var(--rivelo-fg);
  border: 1px solid var(--rivelo-line); border-radius: 12px; overflow: hidden;
  max-width: 1180px;
}
.rivelo-wiz .rivelo-header { padding: 16px 22px 14px;
  background: linear-gradient(100deg, #0d366b 0%, #2a78d6 100%); }
.rivelo-wiz .rivelo-header h2 { margin: 0; font-size: 1.3em; font-weight: 650; color: #fff; }
.rivelo-wiz .rivelo-header p { margin: 3px 0 0; font-size: .92em; color: rgba(255,255,255,.85); }
.rivelo-wiz .rivelo-stepper { padding: 10px 16px 8px; gap: 2px; flex-wrap: wrap;
  border-bottom: 1px solid var(--rivelo-line); }
.rivelo-wiz button.rivelo-step { background: transparent !important; box-shadow: none !important;
  color: var(--rivelo-fg3) !important; border-radius: 999px !important; padding: 0 14px;
  height: 30px; font-weight: 500; }
.rivelo-wiz button.rivelo-step.rivelo-current { background: #eb6834 !important; color: #fff !important;
  font-weight: 650; opacity: 1 !important; }
.rivelo-wiz button.rivelo-step.rivelo-done { color: var(--rivelo-green-text) !important; font-weight: 600; }
.rivelo-wiz button.rivelo-step.rivelo-done:hover { background: var(--rivelo-bg2) !important; }
.rivelo-wiz button.rivelo-step:disabled { cursor: default; opacity: 1; }
.rivelo-wiz .rivelo-main { gap: 18px; padding: 16px 20px 18px; flex-flow: row wrap;
  align-items: flex-start; }
.rivelo-wiz .rivelo-content { flex: 1 1 560px; min-width: 0; }
.rivelo-wiz .rivelo-aside { flex: 0 1 270px; background: var(--rivelo-bg2); border-radius: 10px;
  border: 1px solid var(--rivelo-line); padding: 12px 14px; }
.rivelo-wiz h3.rivelo-title { margin: 0 0 2px; font-size: 1.15em; font-weight: 650; color: var(--rivelo-fg); }
.rivelo-wiz p.rivelo-lead { margin: 0 0 12px; color: var(--rivelo-fg2); }
.rivelo-wiz .rivelo-card { border: 1px solid var(--rivelo-line); border-radius: 10px;
  padding: 10px 14px 12px; margin: 0 0 12px; }
.rivelo-wiz .rivelo-card-title { font-weight: 650; margin: 0 0 4px; color: var(--rivelo-fg); }
.rivelo-wiz .rivelo-help { color: var(--rivelo-fg2); font-size: .92em; margin: 4px 0; line-height: 1.45; }
.rivelo-wiz .rivelo-callout { border-radius: 8px; padding: 8px 12px; margin: 4px 0 10px;
  line-height: 1.45; border: 1px solid; border-left-width: 4px; color: var(--rivelo-fg); }
.rivelo-wiz .rivelo-info { background: rgba(42,120,214,.08); border-color: rgba(42,120,214,.5); }
.rivelo-wiz .rivelo-ok { background: rgba(27,175,122,.09); border-color: rgba(27,175,122,.55); }
.rivelo-wiz .rivelo-warn { background: rgba(250,178,25,.13); border-color: rgba(214,150,0,.7); }
.rivelo-wiz .rivelo-error { background: rgba(208,59,59,.09); border-color: rgba(208,59,59,.65); }
.rivelo-wiz .rivelo-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px; margin: 8px 0 10px; }
.rivelo-wiz .rivelo-tile { background: var(--rivelo-bg2); border: 1px solid var(--rivelo-line);
  border-radius: 8px; padding: 8px 10px; }
.rivelo-wiz .rivelo-tile .k { font-size: .75em; color: var(--rivelo-fg2); text-transform: uppercase;
  letter-spacing: .05em; }
.rivelo-wiz .rivelo-tile .v { font-size: 1.35em; font-weight: 650; color: var(--rivelo-fg); margin-top: 2px; }
.rivelo-wiz .rivelo-tile .s { font-size: .8em; color: var(--rivelo-fg3); }
.rivelo-wiz .rivelo-summary h4 { margin: 0 0 6px; font-size: .95em; color: var(--rivelo-fg); }
.rivelo-wiz .rivelo-summary .row { display: flex; gap: 8px; padding: 5px 0;
  border-top: 1px solid var(--rivelo-line); font-size: .87em; line-height: 1.35; }
.rivelo-wiz .rivelo-summary .mark { width: 14px; flex: none; text-align: center; color: var(--rivelo-fg3); }
.rivelo-wiz .rivelo-summary .mark.ok { color: var(--rivelo-green-text); font-weight: 700; }
.rivelo-wiz .rivelo-summary .lbl { color: var(--rivelo-fg2); }
.rivelo-wiz .rivelo-summary .val { color: var(--rivelo-fg); font-weight: 600; word-break: break-word; }
.rivelo-wiz .rivelo-summary .sub { color: var(--rivelo-fg3); font-size: .92em; }
.rivelo-wiz .rivelo-nav { border-top: 1px solid var(--rivelo-line); padding-top: 12px; margin-top: 4px;
  align-items: center; }
.rivelo-wiz .rivelo-counter { color: var(--rivelo-fg3); font-size: .9em; }
.rivelo-wiz .rivelo-chips span { display: inline-block; background: var(--rivelo-bg2);
  border: 1px solid var(--rivelo-line); border-radius: 999px; padding: 1px 10px;
  margin: 0 4px 4px 0; font-size: .85em; color: var(--rivelo-fg2); }
.rivelo-wiz .rivelo-chips span.now { border-color: #eb6834; color: var(--rivelo-fg); font-weight: 600; }
.rivelo-wiz .rivelo-chips span.done { color: var(--rivelo-green-text); }
.rivelo-wiz table.rivelo-table { border-collapse: collapse; font-size: .92em; margin: 4px 0; }
.rivelo-wiz table.rivelo-table td, .rivelo-wiz table.rivelo-table th { padding: 3px 14px 3px 0;
  text-align: left; vertical-align: top; }
.rivelo-wiz table.rivelo-table th { color: var(--rivelo-fg2); font-weight: 600; }
.rivelo-wiz table.rivelo-table td.k { color: var(--rivelo-fg2); }
.rivelo-wiz pre.rivelo-report { background: var(--rivelo-bg2); padding: 10px 12px; border-radius: 8px;
  font-size: .84em; white-space: pre-wrap; color: var(--rivelo-fg); }
.rivelo-wiz .rivelo-frame img, .rivelo-wiz img.rivelo-frame { border-radius: 8px; }
/* ipywidgets sets HTML text to the 28px height of an input box; prose and
   tables read better at a normal line height. */
.rivelo-wiz .widget-html-content { line-height: 1.45; }
</style>"""


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _callout(kind: str, body: str) -> str:
    """A coloured note; ``kind`` is info, ok, warn or error.  ``body`` is HTML."""
    return f"<div class='rivelo-callout rivelo-{kind}'>{body}</div>"


def _notes_html(notes) -> str:
    """The wizard model's ``(kind, html)`` notes: help text, or coloured callouts."""
    return "".join(f"<div class='rivelo-help'>{body}</div>" if kind == "help" else _callout(kind, body)
                   for kind, body in notes)


def _tiles(items) -> str:
    """A row of headline numbers: ``(label, value, sub-label or None)``."""
    out = []
    for k, v, sub in items:
        sub_html = f"<div class='s'>{sub}</div>" if sub else ""
        out.append(f"<div class='rivelo-tile'><div class='k'>{k}</div><div class='v'>{v}</div>{sub_html}</div>")
    return "<div class='rivelo-tiles'>" + "".join(out) + "</div>"


def _table_html(headers, rows) -> str:
    return ("<table class='rivelo-table'><tr>" + "".join(f"<th>{h}</th>" for h in headers) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
            + "</table>")


def _heading(title: str, lead: str) -> W.HTML:
    return W.HTML(f"<h3 class='rivelo-title'>{title}</h3><p class='rivelo-lead'>{lead}</p>")


def _help(text: str) -> W.HTML:
    return W.HTML(f"<div class='rivelo-help'>{text}</div>")


def _card(title: Optional[str], *children) -> W.VBox:
    head = [W.HTML(f"<div class='rivelo-card-title'>{title}</div>")] if title else []
    box = W.VBox(head + list(children))
    box.add_class("rivelo-card")
    return box


def _show(widget, visible: bool) -> None:
    widget.layout.display = None if visible else "none"


def _jpeg(frame_bgr: np.ndarray, max_width: int = 960) -> bytes:
    """A reduced JPEG of a frame, small enough to keep in the notebook."""
    h, w = frame_bgr.shape[:2]
    if w > max_width:
        frame_bgr = cv2.resize(frame_bgr, (max_width, max(1, round(h * max_width / w))),
                               interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes() if ok else b""


def _browse_root() -> str:
    d = _drive_dir()
    return str(d) if d else str(Path.cwd())


def _refresh_matplotlib_backends() -> None:
    """Let matplotlib see the ipympl backend when it was installed after start-up.

    Matplotlib 3.9 and later read the list of installed backends once per
    session.  In Colab the notebook's setup cell installs ipympl after that --
    Colab starts matplotlib before any cell runs -- and from then on ipympl is
    refused ("not a valid value for backend"), even as it is imported, until
    the session restarts.  Clearing the list makes matplotlib read it afresh.
    ``_clear`` is matplotlib's own reset, private; if it ever goes, the picker
    says to restart the session instead.
    """
    try:
        from matplotlib.backends import backend_registry
    except ImportError:              # matplotlib < 3.9 keeps no such list
        return
    try:
        if backend_registry.is_valid_backend("module://ipympl.backend_nbagg"):
            return
        reset = getattr(backend_registry, "_clear", None)
        if callable(reset):
            reset()
    except Exception:                # a refresh is a courtesy; never the failure itself
        pass


# --------------------------------------------------------------------------- #
class Wizard(WizardModel):
    """A linear, six-step survey builder rendered as one ipywidgets panel."""

    _NEXT_ICONS = ("arrow-right",) * 4 + ("play", "refresh")

    def __init__(self, out_dir: Optional[str] = None):
        super().__init__(out_dir=out_dir)
        self._step2_box = None
        self._step2_key = None
        self._step2_sync = None
        self._fig = None
        self._ax = None
        self._video_mode = "own"
        self._preview = W.VBox([])

        header = W.HTML(
            "<div class='rivelo-header'><h2>Rivelo &middot; river surface velocity</h2>"
            "<p>Measure the surface speed of a river from a drone video, one step at a time.</p></div>"
        )
        self._step_btns = []
        for i, title in enumerate(self._TITLES):
            btn = W.Button(description=f"{i + 1}  {title}", layout=W.Layout(width="auto"))
            btn.add_class("rivelo-step")
            btn.on_click(lambda _b, i=i: self._go_to(i))
            self._step_btns.append(btn)
        stepper = W.HBox(self._step_btns)
        stepper.add_class("rivelo-stepper")

        self._error = W.HTML()
        self._body = W.VBox([])
        self._back_btn = W.Button(description="Back", icon="arrow-left", layout=W.Layout(width="110px"))
        self._next_btn = W.Button(description=self._NEXT_LABELS[0], icon=self._NEXT_ICONS[0],
                                  button_style="primary", layout=W.Layout(width="200px"))
        self._back_btn.on_click(self._on_back)
        self._next_btn.on_click(self._on_next)
        self._counter = W.HTML()
        nav = W.HBox([self._back_btn, self._counter, self._next_btn],
                     layout=W.Layout(justify_content="space-between"))
        nav.add_class("rivelo-nav")
        content = W.VBox([self._error, self._body, nav])
        content.add_class("rivelo-content")

        self._summary = W.HTML()
        aside = W.VBox([self._summary])
        aside.add_class("rivelo-aside")
        main = W.HBox([content, aside])
        main.add_class("rivelo-main")

        self.root = W.VBox([W.HTML(_CSS), header, stepper, main])
        self.root.add_class("rivelo-wiz")
        self._refresh()

    def display(self) -> "Wizard":
        display(self.root)
        return self

    def reset(self) -> None:
        self._forget_survey()
        self.step = 0
        self._refresh()

    def _forget_survey(self) -> None:
        """Drop everything tied to the current video: picks, scale, settings."""
        if self._fig is not None:
            import matplotlib.pyplot as plt

            plt.close(self._fig)
        super()._forget_survey()
        self._step2_box = None
        self._step2_key = None
        self._step2_sync = None
        self._fig = self._ax = None

    # ------------------------------------------------------------------ #
    # navigation
    # ------------------------------------------------------------------ #
    def _on_next(self, _btn) -> None:
        if self.step == 4:
            self._run_analysis()
            return
        if self.step == 5:
            self.reset()
            return
        msg = self._advance()
        self._show_error(msg)
        if not msg:
            self._refresh()

    def _on_back(self, _btn) -> None:
        if self.step > 0:
            self._show_error("")
            self.step -= 1
            self._refresh()

    def _go_to(self, target: int) -> None:
        """Jump to a step from the stepper; forward only over completed steps."""
        msg = self._jump(target)
        if msg is None:
            return
        self._show_error(msg)
        self._refresh()

    def _show_error(self, msg: str) -> None:
        self._error.value = _callout("error", msg) if msg else ""

    def _refresh(self) -> None:
        try:
            body = self._current_body()
        except Exception as exc:  # keeps a bad widget build from taking down the kernel
            body = W.HTML(_callout("error", f"Could not build this step: {_esc(exc)}"))
        self._body.children = [body]
        self._back_btn.disabled = self.step == 0
        self._next_btn.description = self._NEXT_LABELS[self.step]
        self._next_btn.icon = self._NEXT_ICONS[self.step]
        self._counter.value = f"<span class='rivelo-counter'>Step {self.step + 1} of {len(self._TITLES)}</span>"
        self._refresh_stepper()
        self._refresh_summary()

    def _refresh_stepper(self) -> None:
        for btn, (label, kind, enabled) in zip(self._step_btns, self._stepper()):
            for cls in ("rivelo-current", "rivelo-done"):
                btn.remove_class(cls)
            if kind != "todo":
                btn.add_class(f"rivelo-{kind}")
            btn.description = label
            btn.disabled = not enabled

    def _current_body(self):
        return (
            self._build_step0, self._build_step1, self._build_step2,
            self._build_step3, self._build_step4, self._build_step5,
        )[self.step]()

    # ------------------------------------------------------------------ #
    # the side panel
    # ------------------------------------------------------------------ #
    def _refresh_summary(self) -> None:
        self._summary.value = self._summary_html()

    def _summary_html(self) -> str:
        rows = []
        for done, label, value, sub in self._summary_rows():
            mark = "✓" if done else ("·" if done is None else "–")
            cls = "mark ok" if done else "mark"
            sub_html = f"<div class='sub'>{sub}</div>" if sub else ""
            rows.append(f"<div class='row'><div class='{cls}'>{mark}</div><div>"
                        f"<div class='lbl'>{label}</div><div class='val'>{value}</div>{sub_html}</div></div>")
        return "<div class='rivelo-summary'><h4>Your survey</h4>" + "".join(rows) + "</div>"

    # ------------------------------------------------------------------ #
    # step 0 -- video
    # ------------------------------------------------------------------ #
    def _build_step0(self):
        mode = W.ToggleButtons(
            options=[("Use my own video", "own"), ("Reopen a saved survey", "reopen"),
                     ("Try the demo river", "demo")],
            value=self._video_mode, style={"button_width": "auto"},
        )

        # -- own video: browse, or upload -------------------------------- #
        own_status = W.HTML()
        fc = FileChooser(_browse_root())
        fc.filter_pattern = _VIDEO_PATTERNS
        fc.title = "<b>Browse to a drone video</b>"
        fc.register_callback(lambda chooser: self._load_video(chooser.selected, is_demo=False,
                                                              status=own_status))
        upload = W.FileUpload(accept=_UPLOAD_ACCEPT,
                              multiple=True, description="Upload files", icon="upload")
        upload.observe(lambda _c: self._on_upload(upload, own_status), names="value")
        where = (
            "In Colab, the easiest place for a big video is Google Drive (the setup cell mounts it "
            "under <code>drive/MyDrive</code>)." if _in_colab() else
            "Video files are big: if the notebook runs on your own computer, browsing to the file "
            "is quicker than uploading it."
        )
        own_box = W.VBox([
            _card("Choose a video file", fc,
                  _help("If the drone saved a flight log next to the video (<code>.SRT</code>, same "
                        "name), it is picked up automatically and can fill in the altitude.")),
            _card("…or upload from this computer", upload,
                  _help("Upload the video, and its <code>.SRT</code> flight log if you have one. "
                        f"Uploads go to <code>rivelo_uploads/</code>. {where}")),
            own_status,
        ])

        # -- reopen a saved survey --------------------------------------- #
        reopen_status = W.HTML()
        rc = FileChooser(_browse_root())
        rc.filter_pattern = ["*.yaml", "*.yml"]
        rc.title = "<b>Choose a survey file</b>"
        rc.register_callback(lambda chooser: self._reopen_survey(chooser.selected, reopen_status))
        reopen_box = W.VBox([
            _card("Reopen a saved survey", rc,
                  _help("Every run saves <code>config_used.yaml</code> in its results folder; "
                        "a survey from <code>rivelo init</code> or <code>rivelo pick</code> works too. "
                        "Everything is filled in from the file -- the scale, the clicked points and "
                        "the settings -- so you can change what you need and run again.")),
            reopen_status,
        ])

        # -- demo -------------------------------------------------------- #
        demo_status = W.HTML()
        demo_btn = W.Button(description="Generate demo river", icon="tint", button_style="primary",
                            layout=W.Layout(width="220px"))

        def _on_demo(_btn):
            demo_btn.disabled = True
            demo_status.value = _callout("info", "Rendering a synthetic river with a known velocity profile…")
            try:
                self._generate_demo_video()
                demo_status.value = _callout("ok", "Demo video ready. The scale and cross-section are "
                                                   "filled in for you; press <b>Next</b>.")
            except Exception as exc:
                demo_status.value = _callout("error", f"Could not render the demo: {_esc(exc)}")
            self._refresh_preview()
            self._refresh_summary()
            demo_btn.disabled = False

        demo_btn.on_click(_on_demo)
        demo_box = W.VBox([
            _card("Try the demo river",
                  _help("Renders a short synthetic river with a <b>known</b> velocity profile and mild "
                        "simulated drone drift &mdash; a safe way to learn the workflow, and to check "
                        "Rivelo is installed correctly, before using real footage. The scale and "
                        "cross-section are filled in for you in the next steps, but you can still "
                        "edit them."),
                  demo_btn),
            demo_status,
        ])

        panes = {"own": own_box, "reopen": reopen_box, "demo": demo_box}

        def _on_mode(change=None):
            self._video_mode = mode.value
            for key, pane in panes.items():
                _show(pane, key == mode.value)

        mode.observe(_on_mode, names="value")
        _on_mode()
        self._refresh_preview()

        return W.VBox([
            _heading("1. Choose a video",
                     "A steady, straight-down (nadir) drone hover over the river works best."),
            mode, W.HTML("<div style='height:8px'></div>"),
            own_box, reopen_box, demo_box, self._preview,
        ])

    def _refresh_preview(self) -> None:
        s = self.state
        if s.info is None:
            self._preview.children = []
            return
        info = s.info
        chips = [f"{info.width} × {info.height}",
                 f"{info.fps:.3f} fps" if info.fps > 0 else "frame rate not recorded",
                 f"{info.duration_s:.1f} s"]
        if info.n_frames_total > 0:
            chips.append(f"{info.n_frames_total} frames")
        if s.srt_records:
            chips.append(f"flight log: {_esc(Path(s.srt_path).name)}")
        children = [W.HTML(f"<div class='rivelo-card-title'>{_esc(Path(s.video_path).name)}</div>"
                           "<div class='rivelo-chips'>" + "".join(f"<span>{c}</span>" for c in chips)
                           + "</div>")]
        if s.frame_bgr is not None:
            img = W.Image(value=_jpeg(s.frame_bgr), format="jpeg",
                          layout=W.Layout(width="100%", max_width="720px"))
            img.add_class("rivelo-frame")
            children.append(img)
        self._preview.children = [_card(None, *children)]

    def _on_upload(self, upload, status) -> None:
        files = upload.value
        if not files:
            return
        if isinstance(files, dict):          # ipywidgets 7 shape
            files = [{"name": k, "content": v["content"]} for k, v in files.items()]
        dest = Path.cwd() / "rivelo_uploads"
        dest.mkdir(exist_ok=True)
        videos, saved = [], []
        for f in files:
            path = dest / Path(f["name"]).name
            path.write_bytes(bytes(f["content"]))
            saved.append(path.name)
            if path.suffix.lower().lstrip(".") in _VIDEO_SUFFIXES:
                videos.append(path)
        try:
            upload.value = ()               # let the browser copy go
        except Exception:
            pass
        if not videos:
            status.value = _callout("info", f"Uploaded {_esc(', '.join(saved))}. Now upload or choose "
                                            "the video itself.")
            return
        self._load_video(str(videos[0]), is_demo=False, status=status)

    def _load_video(self, path: str, is_demo: bool, status) -> None:
        try:
            notes = self._open_video(path, is_demo)
        except ConfigError as exc:
            status.value = _callout("error", _esc(exc))
            return
        status.value = _notes_html(notes)
        self._refresh_preview()
        self._refresh_summary()

    def _reopen_survey(self, path: str, status) -> None:
        """Fill the wizard from a saved survey and go to the review step."""
        problem = self._reopen(path)
        if problem is not None:
            status.value = _callout("error", problem)
            return
        self._show_error("")
        status.value = _callout("ok", f"Reopened <b>{_esc(Path(path).name)}</b>.")
        self._refresh()
        if self.step == 4:
            self._error.value = _callout(
                "ok", f"Survey <b>{_esc(Path(path).name)}</b> reopened. Review it and run, or use the "
                      "steps above to change anything first.")

    # ------------------------------------------------------------------ #
    # step 1 -- scale
    # ------------------------------------------------------------------ #
    def _build_step1(self):
        s = self.state
        info = s.info

        mode = W.ToggleButtons(
            options=[("I know the ground resolution", "manual"), ("Calculate from flight altitude", "flight")],
            value=s.scale_mode, style={"button_width": "auto"},
        )
        # Text boxes rather than number boxes, so they can start out blank:
        # the scale has no safe default and must be entered, not accepted.
        m_per_px_box = W.Text(value=_fmt_opt(s.m_per_px), placeholder="e.g. 0.02",
                              description="Ground resolution (m/pixel)", style=_DESC, layout=_field())
        altitude_box = W.Text(value=_fmt_opt(s.altitude_m), placeholder="e.g. 60",
                              description="Altitude above water (m)", style=_DESC, layout=_field())
        cam_dd = W.Dropdown(options=self._camera_options(), value=self._camera_choice(),
                            description="Drone / camera", style=_DESC, layout=W.Layout(width="560px"))
        hfov_box = W.Text(value=_fmt_opt(s.hfov_deg), placeholder="e.g. 71.5",
                          description="Horizontal FOV (degrees)", style=_DESC, layout=_field())
        cam_note = W.HTML()
        resolved = W.HTML()

        fov_help = _help(
            "DJI spec sheets quote the <b>diagonal</b> field of view (e.g. 84&deg;); the scale needs "
            "the <b>horizontal</b> one, which is narrower, so the presets convert it for you. They "
            "assume the normal landscape video mode, which uses the full width of the sensor; digital "
            "zoom and cropped high-frame-rate modes narrow the view. If in doubt, check the scale "
            "against a distance you have measured on the ground."
        )
        portrait_note = W.HTML(_callout(
            "warn", "This video is taller than it is wide (vertical shooting mode). The drone presets "
                    "describe the normal landscape view and do not apply: enter the ground resolution "
                    "directly, or the horizontal field of view of this mode.") if self._portrait() else "")

        # -- the flight log, when there is one ------------------------- #
        srt_widgets = []
        srt_note = W.HTML()
        srt_msg = W.HTML()
        takeoff_box = W.Text(value=_fmt_opt(s.takeoff_height_m), placeholder="e.g. 1.5 (0 if at water level)",
                             description="Take-off height above water (m)", style=_DESC, layout=_field())
        use_btn = W.Button(description="Use flight-log altitude", icon="download",
                           layout=W.Layout(width="220px"))
        if s.srt_records:
            srt_widgets = [srt_note, takeoff_box, use_btn, srt_msg]

        def _update_srt_note():
            notes, usable = self._srt_notes()
            srt_note.value = _notes_html(notes)
            _show(takeoff_box, usable)
            _show(use_btn, usable)

        def _use_srt(_btn):
            altitude, note = self._altitude_from_log(_parse_float(takeoff_box.value))
            if note is None:
                return
            if altitude is not None:
                altitude_box.value = f"{altitude:.2f}"
            srt_msg.value = _notes_html([note])

        use_btn.on_click(_use_srt)

        def _on_takeoff(change):
            s.takeoff_height_m = _parse_float(change["new"])

        takeoff_box.observe(_on_takeoff, names="value")

        manual_box = W.VBox([m_per_px_box,
                             _help("The ground distance one pixel covers, e.g. from a measured "
                                   "distance between two marks visible in the frame.")])
        flight_box = W.VBox([portrait_note, *srt_widgets, altitude_box,
                             _help("Height above the <b>water surface</b>, not the take-off point."),
                             cam_dd, hfov_box, cam_note, fov_help])

        def _cam_note():
            cam_note.value = _notes_html(self._camera_notes(cam_dd.value))

        def _on_cam(change):
            from .cameras import camera

            s.camera_key = change["new"] or None
            preset = camera(change["new"])
            if preset:
                hfov_box.value = f"{preset.hfov_deg:.1f}"
            _cam_note()
            if s.srt_records:
                _update_srt_note()

        def _on_hfov(change):
            if not self._fov_matches_preset(cam_dd.value, _parse_positive(change["new"])):
                cam_dd.value = "custom"

        def _update_resolved(*_):
            s.scale_mode = mode.value
            s.m_per_px = _parse_positive(m_per_px_box.value)
            s.altitude_m = _parse_positive(altitude_box.value)
            s.hfov_deg = _parse_positive(hfov_box.value)
            _show(manual_box, mode.value == "manual")
            _show(flight_box, mode.value == "flight")
            tiles = self._scale_tiles()
            if tiles:
                resolved.value = _tiles(tiles) + self._frame_step_table(self._resolved_m_per_px())
            else:
                resolved.value = _callout("info", self._scale_missing())
            self._refresh_summary()

        cam_dd.observe(_on_cam, names="value")
        hfov_box.observe(_on_hfov, names="value")
        mode.observe(_update_resolved, names="value")
        m_per_px_box.observe(_update_resolved, names="value")
        altitude_box.observe(_update_resolved, names="value")
        hfov_box.observe(_update_resolved, names="value")
        _cam_note()
        if s.srt_records:
            _update_srt_note()
        _update_resolved()

        max_dur = info.duration_s if info.duration_s and info.duration_s > 0 else 3600.0
        start_s_box = W.BoundedFloatText(value=min(s.start_s, max_dur), min=0.0, max=max_dur, step=0.5,
                                         description="Start (s)", style=_DESC, layout=_field())
        duration_box = W.BoundedFloatText(value=min(s.duration_s, max_dur), min=1.0, max=max_dur, step=1.0,
                                          description="Duration (s)", style=_DESC, layout=_field())

        def _update_time(*_):
            s.start_s = start_s_box.value
            s.duration_s = duration_box.value
            if s.srt_records:
                _update_srt_note()
            self._refresh_summary()

        start_s_box.observe(_update_time, names="value")
        duration_box.observe(_update_time, names="value")

        # Every velocity is proportional to the frame rate.  A file that does
        # not record one (a raw .h264 stream, say) cannot be analysed without
        # it, and one whose container reports the wrong rate needs correcting.
        known = info.fps > 0
        fps_box = W.Text(value=_fmt_opt(s.fps_override),
                         placeholder=f"{info.fps:.3f} (from the file)" if known else "e.g. 30",
                         description="Frame rate (fps)", style=_DESC, layout=_field())
        fps_note = W.HTML(
            _help("Leave blank to use the frame rate the file reports; set it only if the run warns "
                  "that the rate is wrong.").value if known else
            _callout("error", "<b>This video does not record its frame rate.</b> Enter the rate it was "
                              "recorded at -- every velocity is proportional to it.")
        )

        def _update_fps(*_):
            s.fps_override = _parse_positive(fps_box.value)
            _update_resolved()            # the frame_step suggestions depend on it

        fps_box.observe(_update_fps, names="value")

        return W.VBox([
            _heading("2. Set the scale",
                     "How many metres one pixel covers on the water. Every velocity is proportional to "
                     "it, so it is never filled in for you."),
            _card("Scale", mode, W.HTML("<div style='height:6px'></div>"), manual_box, flight_box, resolved),
            _card("Part of the video to analyse",
                  _help("20&ndash;40 s of steady hover is usually plenty. The cross-section is marked "
                        "on the frame at the start time in the next step."),
                  start_s_box, duration_box),
            _card("Frame rate", fps_note, fps_box),
        ])

    # ------------------------------------------------------------------ #
    # step 2 -- cross-section picker
    # ------------------------------------------------------------------ #
    def _ensure_interactive_backend(self) -> None:
        try:
            from IPython import get_ipython

            ip = get_ipython()
            if ip is None:
                raise RuntimeError("not running inside an IPython/Jupyter kernel")
            _refresh_matplotlib_backends()
            ip.run_line_magic("matplotlib", "widget")
        except Exception as exc:
            if _in_colab():
                fix = ("Run the notebook's setup cell first (it turns on the widget support ipympl "
                       "needs). If it has run, use Runtime > Restart session, then run the cells "
                       "again: the setup cell installed ipympl after matplotlib had started.")
            else:
                fix = (f"Install it with `{INSTALL_COMMAND}`, then restart the kernel and re-run "
                       f"this cell.")
            raise RuntimeError(
                f"the interactive picker needs the ipympl backend and a running Jupyter kernel "
                f"({exc}). {fix}"
            ) from exc

    def _water_note_html(self) -> str:
        return _notes_html(self._water_notes())

    def _stage_list_html(self) -> str:
        chips = []
        for label, colour, kind in self._stage_chips():
            dot = f"<b style='color:{colour}'>&#9679;</b>"
            cls = {"done": " class='done'", "now": " class='now'"}.get(kind, "")
            chips.append(f"<span{cls}>{dot} {label}</span>")
        return "<div class='rivelo-chips'>" + "".join(chips) + "</div>"

    def _build_step2(self):
        key = self._picker_key()
        if self._step2_box is not None and self._step2_key == key:
            if self._step2_sync is not None:
                self._step2_sync()
            return self._step2_box

        self._open_picker()
        self._ensure_interactive_backend()
        import matplotlib.pyplot as plt

        if self._fig is not None:
            plt.close(self._fig)

        # Made with interactive mode off: ipympl would otherwise queue the new
        # figure and display its canvas again under whichever cell runs next,
        # a second picker outside the wizard.  The canvas is shown in the
        # wizard's own panel below.
        with plt.ioff():
            fig, ax = plt.subplots(figsize=PickerOverlay.figsize(self.state.frame_bgr))
        fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
        fig.canvas.header_visible = False
        overlay = PickerOverlay(self, ax)
        self._fig, self._ax = fig, ax

        stages_html = W.HTML()
        stage_label = W.HTML()
        water_note = W.HTML()
        confirm_btn = W.Button(description="Confirm", icon="check", button_style="success")
        skip_btn = W.Button(description="Skip", icon="forward", layout=W.Layout(display="none"))
        detect_btn = W.Button(description="Detect water", icon="magic", layout=W.Layout(display="none"))
        flip_btn = W.Button(description="Move downstream point across", icon="exchange",
                            button_style="warning", layout=W.Layout(display="none", width="auto"))
        undo_btn = W.Button(description="Undo point", icon="undo")
        clear_btn = W.Button(description="Clear stage", icon="eraser")
        restart_btn = W.Button(description="Restart", icon="refresh")
        # Further cross-sections, once the stages are done: all are analysed
        # together, in one pass over the video.
        add_sec_btn = W.Button(description="Add another cross-section", icon="plus",
                               layout=W.Layout(display="none", width="auto"))
        remove_sec_btn = W.Button(description="Remove the last one", icon="minus",
                                  layout=W.Layout(display="none", width="auto"))
        cancel_add_btn = W.Button(description="Cancel", icon="times", layout=W.Layout(display="none"))

        def _show_status(st: PickerStatus) -> None:
            stages_html.value = self._stage_list_html()
            stage_label.value = _notes_html(st.stage_notes)
            water_note.value = _notes_html(st.water_notes)
            confirm_btn.disabled = not st.can_confirm
            for btn, shown in ((skip_btn, st.show_skip), (detect_btn, st.show_detect),
                               (flip_btn, st.show_flip), (add_sec_btn, st.show_add),
                               (remove_sec_btn, st.show_remove), (cancel_add_btn, st.show_cancel)):
                _show(btn, shown)

        def _sync(*_):
            if self._pick_wants_water():
                stage_label.value = _callout("info", "Looking for the water&hellip;")
                self._detect_water()
            overlay.redraw()
            _show_status(self._pick_status())
            self._refresh_summary()

        def _on_click(event):
            if event.inaxes is not ax or event.xdata is None:
                return
            if self._pick_click(event.xdata, event.ydata, event.button):
                _sync()

        def _do(action):
            def handler(_btn):
                action()
                _sync()
            return handler

        def _on_detect(_btn):
            detect_btn.disabled = True
            stage_label.value = _callout("info", "Looking for the water&hellip;")
            self._pick_redetect()
            detect_btn.disabled = False
            _sync()

        fig.canvas.mpl_connect("button_press_event", _on_click)
        confirm_btn.on_click(_do(self._pick_confirm))
        skip_btn.on_click(_do(self._pick_confirm))
        undo_btn.on_click(_do(self._pick_undo))
        clear_btn.on_click(_do(self._pick_clear))
        restart_btn.on_click(_do(self._pick_restart))
        detect_btn.on_click(_on_detect)
        flip_btn.on_click(_do(self._pick_flip))
        add_sec_btn.on_click(_do(self._pick_add))
        remove_sec_btn.on_click(_do(self._pick_remove))
        cancel_add_btn.on_click(_do(self._pick_cancel))
        _sync()

        box = W.VBox([
            _heading("3. Mark the cross-section",
                     "Click directly on the frame the analysis starts from."),
            stages_html,
            stage_label,
            water_note,
            fig.canvas,
            W.HBox([confirm_btn, cancel_add_btn, skip_btn, detect_btn, undo_btn, clear_btn, restart_btn],
                   layout=W.Layout(flex_flow="row wrap")),
            flip_btn,
            W.HBox([add_sec_btn, remove_sec_btn], layout=W.Layout(flex_flow="row wrap")),
            _help("Left click = add a point &middot; right click = undo &middot; use the toolbar beside "
                  "the image to zoom in first if you need precision."),
        ])
        self._step2_box = box
        self._step2_key = key
        self._step2_sync = _sync
        return box

    # ------------------------------------------------------------------ #
    # step 3 -- settings
    # ------------------------------------------------------------------ #
    def _build_step3(self):
        s = self.state
        n_stations = W.IntSlider(value=s.n_stations, min=5, max=100, step=1, description="Stations",
                                 style=_DESC, layout=_field("520px"))
        vrange = W.FloatRangeSlider(value=list(s.velocity_range), min=-2.0, max=10.0, step=0.1,
                                    description="Expected velocity (m/s)", style=_DESC, layout=_field("520px"))
        stabilise = W.Checkbox(value=s.stabilise, indent=False,
                               description="Compensate for drone motion (leave on unless the camera "
                                           "was on a fixed mount)",
                               layout=W.Layout(width="auto"))

        frame_step_box = W.Text(value=str(s.frame_step) if s.frame_step else "", placeholder="auto (1)",
                                description="Frame step", style=_DESC, layout=_field())
        window_px = W.IntSlider(value=s.window_px, min=11, max=81, step=2, description="Window size (px)",
                                style=_DESC, layout=_field("520px"))
        edge_trim = W.FloatSlider(value=s.edge_trim, min=0.0, max=0.4, step=0.01, description="Edge trim",
                                  style=_DESC, layout=_field("520px"))
        estimator_dd = W.Dropdown(options=list(ESTIMATOR_OPTIONS),
                                  value=s.estimator, description="STIV angle from", style=_DESC,
                                  layout=_field("520px"))
        ia_box = W.Text(value=f"{s.ia_size_m:g}" if s.ia_size_m else "",
                        placeholder="auto (the station spacing)",
                        description="LS-PIV area (m)", style=_DESC, layout=_field())
        advanced = W.Accordion(children=[W.VBox([
            _help("Frame step: analyse every n-th frame (step 2 suggested values for your scale). "
                  "Window size: the patch the streak angle is measured over. Edge trim: the fraction of "
                  "the section skipped at each bank. STIV angle: how the streak angle is read from each "
                  "space-time image; the Fourier spectrum copes better with noisy images. LS-PIV area: "
                  "the side of the square of water each LS-PIV station correlates."),
            frame_step_box, window_px, edge_trim, estimator_dd, ia_box,
        ])])
        advanced.set_title(0, "Advanced (optional)")
        advanced.selected_index = None

        # The velocity method: one reported, the others optionally run beside
        # it.  The reported one cannot also be compared, so its box is off.
        method_dd = W.Dropdown(options=list(METHOD_OPTIONS), value=s.method, description="Report",
                               style=_DESC, layout=_field("520px"))
        compare_boxes = {m: W.Checkbox(value=m in s.compare, indent=False,
                                       description=METHOD_LABELS[m], layout=W.Layout(width="auto"))
                         for m in METHODS}
        method_note = W.HTML()

        def _sync_methods(change=None):
            for m, box in compare_boxes.items():
                box.disabled = m == method_dd.value
                if box.disabled and box.value:
                    box.value = False
            self._set_methods(method_dd.value, [m for m, box in compare_boxes.items() if box.value])
            method_note.value = f"<div class='rivelo-help'>{METHOD_NOTES[s.method]}</div>"
            if change is not None:          # not while the step is still being built
                self._refresh_summary()

        _sync_methods()
        method_dd.observe(_sync_methods, names="value")
        for box in compare_boxes.values():
            box.observe(_sync_methods, names="value")
        method_card = _card(
            "Velocity method",
            method_dd, method_note,
            W.HBox([W.HTML("<span class='rivelo-help'>Also run, to compare:&nbsp;</span>"),
                    *compare_boxes.values()], layout=W.Layout(flex_flow="row wrap",
                                                              align_items="center")),
            _help("Methods run to compare are measured in the same pass over the video and shown "
                  "beside the reported one, each with its own discharge; only the reported one is "
                  "in the headline numbers."))

        discharge_chk = W.Checkbox(value=s.discharge_enabled, indent=False,
                                   description="Also compute discharge (needs a depth / bathymetry file)",
                                   layout=W.Layout(width="auto"))
        bathy_fc = FileChooser(_browse_root())
        bathy_fc.filter_pattern = ["*.csv"]
        bathy_fc.title = "<b>Bathymetry CSV</b> (columns: distance_m, depth_m)"
        bathy_upload = W.FileUpload(accept=".csv", multiple=False, description="Upload CSV", icon="upload")
        alpha = W.FloatSlider(value=s.alpha, min=0.5, max=1.2, step=0.01, description="Velocity index (alpha)",
                              style=_DESC, layout=_field("520px"))
        bank_coeff = W.FloatSlider(value=s.bank_coefficient, min=0.0, max=1.0, step=0.05,
                                   description="Bank coefficient", style=_DESC, layout=_field("520px"))
        bathy_note = W.HTML()
        multi = bool(s.more_sections)

        # With several cross-sections each has its own depths, chosen one
        # section at a time; a section with none reports velocities only.
        def _target_options():
            return [(label, k) for k, (label, _) in enumerate(self._bathymetry_rows())]

        bathy_target = W.Dropdown(options=_target_options(), value=0, description="Depths for",
                                  style=_DESC, layout=_field())
        bathy_clear = W.Button(description="No depths for this section", icon="times",
                               layout=W.Layout(width="auto"))

        def _set_bathy(path: Optional[str]) -> None:
            self._set_bathymetry(bathy_target.value if multi else 0, path)

        def _bathy_note():
            if not multi:
                using = s.bathymetry_csv or self._bathymetry_rows()[0][1]
                bathy_note.value = (f"<div class='rivelo-help'>Using <code>{_esc(using)}</code></div>"
                                    if using else "")
                return
            rows = "".join(
                f"<tr><td>{_esc(label)}</td><td>"
                + (f"<code>{_esc(name)}</code>" if name
                   else "<span class='rivelo-help'>none: velocities only</span>")
                + "</td></tr>"
                for label, name in self._bathymetry_rows())
            bathy_note.value = f"<table class='rivelo-table'>{rows}</table>"

        _bathy_note()
        bathy_clear.on_click(lambda _b: (_set_bathy(None), _bathy_note(), self._refresh_summary()))
        discharge_box = W.VBox(
            ([_help("Each cross-section has its own depths. Pick the section, then choose or upload "
                    "its CSV; sections without depths report velocities only."),
              bathy_target] if multi else [])
            + [bathy_fc, bathy_upload]
            + ([bathy_clear] if multi else [])
            + [bathy_note, alpha, bank_coeff,
               _help("alpha converts surface to depth-averaged velocity (0.85 is the "
                     "usual value for natural channels).")])
        _show(discharge_box, s.discharge_enabled)

        def _on_discharge_toggle(change):
            s.discharge_enabled = change["new"]
            _show(discharge_box, change["new"])
            self._refresh_summary()

        discharge_chk.observe(_on_discharge_toggle, names="value")

        def _on_bathy(chooser):
            _set_bathy(chooser.selected)
            _bathy_note()
            self._refresh_summary()

        bathy_fc.register_callback(_on_bathy)

        def _on_bathy_upload(_change):
            files = bathy_upload.value
            if not files:
                return
            if isinstance(files, dict):
                files = [{"name": k, "content": v["content"]} for k, v in files.items()]
            dest = Path.cwd() / "rivelo_uploads"
            dest.mkdir(exist_ok=True)
            path = dest / Path(files[0]["name"]).name
            path.write_bytes(bytes(files[0]["content"]))
            _set_bathy(str(path))
            _bathy_note()
            self._refresh_summary()

        bathy_upload.observe(_on_bathy_upload, names="value")

        out_dir_box = W.Text(value=self._out_dir(), description="Save results to", style=_DESC,
                             layout=W.Layout(width="620px"))

        def _on_out_dir(change):
            # Only an edit here is a choice that outlives this survey; the name
            # shown until then follows the video, and an emptied box returns
            # to it.
            s.out_dir = change["new"].strip() or None
            self._refresh_summary()

        out_dir_box.observe(_on_out_dir, names="value")

        pdf_chk = W.Checkbox(value=s.pdf_report, indent=False,
                             description="Also write a PDF report (report.pdf)",
                             layout=W.Layout(width="auto"))

        def _on_pdf(change):
            s.pdf_report = change["new"]

        pdf_chk.observe(_on_pdf, names="value")

        def _sync(*_):
            s.n_stations = n_stations.value
            s.velocity_range = tuple(vrange.value)
            s.stabilise = stabilise.value
            s.frame_step = int(frame_step_box.value) if frame_step_box.value.strip().isdigit() else None
            s.window_px = window_px.value
            s.edge_trim = edge_trim.value
            s.estimator = estimator_dd.value
            s.ia_size_m = _parse_positive(ia_box.value)
            s.alpha = alpha.value
            s.bank_coefficient = bank_coeff.value
            self._refresh_summary()

        for w_ in (n_stations, vrange, stabilise, frame_step_box, window_px, edge_trim, estimator_dd,
                   ia_box, alpha, bank_coeff):
            w_.observe(_sync, names="value")

        names_card = []
        if multi:
            name_boxes = []
            for k, sec in enumerate(self._sections()):
                box = W.Text(value=sec["name"], description=f"Cross-section {k + 1}", style=_DESC,
                             layout=_field())

                def _on_name(change, k=k):
                    self._set_section_name(k, change["new"])
                    keep = bathy_target.value
                    bathy_target.options = _target_options()
                    bathy_target.value = keep
                    _bathy_note()
                    self._refresh_summary()

                box.observe(_on_name, names="value")
                name_boxes.append(box)
            names_card = [_card("Cross-sections",
                                _help("All are analysed together, in one pass over the video. Each "
                                      "name also names the folder its results go in."),
                                *name_boxes)]

        return W.VBox([
            _heading("4. Analysis settings", "The defaults suit most surveys; adjust them if you know the river."),
            *names_card,
            _card("Measurement",
                  _help("Stations are the points across the section where velocity is measured"
                        + (" (the same number at every section)" if multi else "")
                        + ". The expected velocity range bounds the search: make it generous, but "
                          "not absurd."),
                  n_stations, vrange, advanced),
            method_card,
            _card("Camera motion", stabilise),
            _card("Discharge", discharge_chk, discharge_box),
            _card("Output", out_dir_box, pdf_chk,
                  _help("The PDF holds the summary, every figure, the station table and these "
                        "settings in one document, to keep or hand in. Running again into the same "
                        "folder replaces the results already there.")),
        ])

    # ------------------------------------------------------------------ #
    # step 4 -- run
    # ------------------------------------------------------------------ #
    def _recap_html(self, cfg) -> str:
        body = "".join(f"<tr><td class='k'>{k}</td><td><b>{v}</b></td></tr>"
                       for k, v in self._recap_rows(cfg))
        return f"<table class='rivelo-table'>{body}</table>"

    def _build_step4(self):
        notes = ""
        try:
            cfg = self._build_config()
            recap = self._recap_html(cfg)
            notes += _notes_html(self._run_notes(cfg))
        except ConfigError as exc:
            recap = _callout("error", f"Configuration problem: {_esc(exc)}")
        return W.VBox([
            _heading("5. Review and run", "Check the survey, then press <b>Run analysis</b>."),
            _card("Survey", W.HTML(recap)),
            W.HTML(notes + _callout("info", "A full-length clip can take a minute or two; progress appears "
                                            "here. Nothing is written until the analysis finishes.")),
        ])

    def _run_analysis(self) -> None:
        self._show_error("")
        try:
            cfg = self._build_config()
        except ConfigError as exc:
            self._show_error(f"Configuration problem: {_esc(exc)}")
            return

        self._next_btn.disabled = True
        self._back_btn.disabled = True
        for btn in self._step_btns:
            btn.disabled = True
        status = W.HTML(_callout("info", self._running_note(cfg)))
        progress_out = W.Output(layout=W.Layout(padding="4px", max_height="200px", overflow="auto"))
        self._body.children = [W.VBox([
            _heading("5. Review and run", "Analysing&hellip;"), status, _card(None, progress_out),
        ])]

        try:
            with progress_out:
                result, out_path = self._analyse(cfg, progress=True)
        except ConfigError as exc:
            self._next_btn.disabled = False
            self._back_btn.disabled = False
            self._show_error(f"Could not run: {_esc(exc)}")
            self._refresh()
            return
        except Exception as exc:  # a boundary between untrusted footage/settings and the pipeline
            self._next_btn.disabled = False
            self._back_btn.disabled = False
            self._show_error(f"Unexpected error: {_esc(exc)}")
            self._refresh()
            return

        self._finish_run(result, out_path)
        self._next_btn.disabled = False
        self._back_btn.disabled = False
        self._refresh()

    # ------------------------------------------------------------------ #
    # step 5 -- results
    # ------------------------------------------------------------------ #
    def _build_step5(self):
        s = self.state
        if s.result is None:
            return W.HTML("<p>No results yet.</p>")
        result = s.result
        out = s.out_path
        multi = self._results_multi()

        if multi:
            survey = result
            views = {"All cross-sections": lambda: self._survey_view(survey, Path(out))}
            for name, r, folder in self._section_results():
                views[name] = lambda r=r, folder=folder: self._result_view(r, folder, survey)
            picker = W.ToggleButtons(options=list(views), value="All cross-sections",
                                     style={"button_width": "auto"})
            built: dict = {}
            holder = W.VBox([])

            def _show_view(change=None):
                name = picker.value
                if name not in built:
                    built[name] = views[name]()
                holder.children = [built[name]]

            picker.observe(_show_view, names="value")
            _show_view()
            body = [_help("Choose a cross-section to see its own figures, table and report."),
                    picker, holder]
        else:
            body = [self._result_view(result, Path(out))]
        cfg = self._results_config()

        zip_btn = W.Button(description="Download results (.zip)" if _in_colab() else "Zip the results",
                           icon="download", layout=W.Layout(width="auto"))
        rerun_btn = W.Button(description="Change settings and re-run", icon="sliders",
                             layout=W.Layout(width="auto"))
        pdf_path = Path(out) / "report.pdf"
        pdf_btn = W.Button(icon="file-pdf-o", layout=W.Layout(width="auto"))
        files_note = W.HTML()

        def _pdf_label():
            if pdf_path.is_file():
                pdf_btn.description = "Download PDF report" if _in_colab() else "PDF report"
            else:
                pdf_btn.description = "Make a PDF report"

        def _on_pdf(_btn):
            pdf_btn.disabled = True
            try:
                if not pdf_path.is_file():
                    files_note.value = _callout("info", "Writing the PDF report&hellip;")
                make_pdf_report(result, cfg, out)
                if _in_colab():
                    from google.colab import files

                    files.download(str(pdf_path))
                    files_note.value = _callout("ok", "Downloading <code>report.pdf</code>.")
                else:
                    files_note.value = _callout(
                        "ok", f"The PDF report is <code>{_esc(pdf_path.resolve())}</code>.")
            except Exception as exc:
                files_note.value = _callout("error", f"Could not write the PDF report: {_esc(exc)}")
            _pdf_label()
            pdf_btn.disabled = False

        _pdf_label()
        pdf_btn.on_click(_on_pdf)

        def _on_zip(_btn):
            zip_btn.disabled = True
            try:
                archive = zip_results(out)
                if _in_colab():
                    from google.colab import files

                    files.download(archive)
                    files_note.value = _callout("ok", f"Downloading <code>{_esc(Path(archive).name)}</code>.")
                else:
                    files_note.value = _callout("ok", f"Saved <code>{_esc(archive)}</code>.")
            except Exception as exc:
                files_note.value = _callout("error", f"Could not zip the results: {_esc(exc)}")
            zip_btn.disabled = False

        def _on_rerun(_btn):
            self._show_error("")
            self.step = 3
            self._refresh()

        zip_btn.on_click(_on_zip)
        rerun_btn.on_click(_on_rerun)

        colab_note = (" Colab deletes its own disk when the session ends, so download them or keep them "
                      "on Google Drive." if _in_colab() and not str(Path(out).resolve()).startswith("/content/drive")
                      else "")
        where = (" Each cross-section's own tables, figures and report are in a sub-folder named after it; "
                 "<code>sections.csv</code> compares them." if multi else "")
        return W.VBox([
            _heading("6. Results", self._results_lead()),
            *body,
            _card("Files",
                  _help(f"Tables, figures, the run report{', report.pdf' if pdf_path.is_file() else ''} "
                        f"and <code>config_used.yaml</code> were written to "
                        f"<code>{_esc(Path(out).resolve())}</code>.{where} Reopen that YAML in step 1 to "
                        f"come back to this survey later.{colab_note}"),
                  W.HBox([pdf_btn, zip_btn, rerun_btn], layout=W.Layout(flex_flow="row wrap")),
                  files_note),
        ])

    @staticmethod
    def _tabs(panes: list, titles: list) -> W.Tab:
        tabs = W.Tab(children=panes)
        if "titles" in tabs.trait_names():          # ipywidgets 8
            tabs.titles = tuple(titles)
        else:                                       # ipywidgets 7, which Colab may still ship
            for i, t in enumerate(titles):
                tabs.set_title(i, t)
        return tabs

    @staticmethod
    def _image(path: Path):
        if not path.is_file():
            return None
        return W.Image(value=path.read_bytes(), format="png",
                       layout=W.Layout(width="100%", max_width="900px"))

    @staticmethod
    def _warnings_html(warnings: list[str], title: str = "Warnings") -> str:
        if not warnings:
            return ""
        items = "".join(f"<li>{_esc(w)}</li>" for w in warnings)
        return _callout("warn", f"<b>{title}</b><ul style='margin:4px 0 0 18px;padding:0'>{items}</ul>")

    def _result_view(self, result, out: Path, survey=None) -> W.VBox:
        """Headline numbers, figures, table and report of one cross-section.

        ``out`` is the folder its figures were written to.  Within a
        ``survey``, the warnings it lists once for all its sections are left
        out here.
        """
        omit_warnings = survey.shared_warnings if survey is not None else []
        warn_html = self._warnings_html(
            result_warnings(result, survey),
            "Warnings for this cross-section" if survey is not None else "Warnings")

        panes, titles = [], []
        for path, title in figures(out, RESULT_FIGURES):
            panes.append(self._image(path))
            titles.append(title)
        table_out = W.Output()
        with table_out:
            display(station_table(result))
        panes.append(table_out)
        titles.append("Table")
        panes.append(W.HTML(f"<pre class='rivelo-report'>{_esc(result.summary(omit_warnings=omit_warnings))}</pre>"))
        titles.append("Run report")
        head = ([W.HTML(f"<div class='rivelo-help'>{_esc(result.config.section.name)} &middot; "
                        f"{result.geometry.width_m:.1f} m wide</div>")] if survey is not None else [])
        compared = []
        table = methods_table(result)
        if table is not None:
            compared = [_card("Methods compared", W.HTML(_table_html(*table)))]
        return W.VBox(head + [W.HTML(_tiles(result_tiles(result)) + warn_html), *compared,
                              self._tabs(panes, titles)])

    def _survey_view(self, survey, out: Path) -> W.VBox:
        """Every cross-section side by side: the table, and the figures with all of them."""
        panes, titles = [], []
        for path, title in figures(out, SURVEY_FIGURES):
            panes.append(self._image(path))
            titles.append(title)
        panes.append(W.HTML(f"<pre class='rivelo-report'>{_esc(survey.summary())}</pre>"))
        titles.append("Run report")
        return W.VBox([
            W.HTML(_tiles(survey_tiles(survey)) + self._warnings_html(survey.shared_warnings,
                                                                      "Warnings for the whole survey")),
            _card("Cross-sections", W.HTML(_table_html(*survey_table(survey)))),
            self._tabs(panes, titles),
        ])


def launch(out_dir: Optional[str] = None) -> Wizard:
    """Build and display the interactive survey wizard.

    Results go to ``out_dir`` if given, else to ``<video name>_output`` in the
    working directory (on Google Drive, when running in Colab with Drive
    mounted), one folder per video.  Returns the :class:`Wizard` so its state
    (e.g. ``wizard.state.result``) can be inspected from later cells.
    """
    return Wizard(out_dir=out_dir).display()
