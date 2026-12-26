"""The survey wizard's logic, shared by its two front ends.

The Jupyter wizard (:mod:`rivelo.notebook_ui`) and the desktop app
(:mod:`rivelo.desktop`) walk a user through the same six steps.  What they know
about the survey being built, what each step needs before the next, the picking
on the frame, the config handed to the analysis, and what they say along the
way all live here, so the two cannot drift apart; only widgets live in the
front ends.  Like them it is a thin layer over the public API the CLI uses
(:mod:`rivelo.config`, :mod:`rivelo.analysis`, :mod:`rivelo.report`) and duplicates
no pipeline logic.

Messages are ``(kind, html)`` pairs -- ``kind`` is ``info``, ``ok``, ``warn``,
``error`` or ``help`` -- in the small subset of HTML that a browser and Qt's
rich text both render: ``<b>``, ``<i>``, ``<code>``, ``<br>``, tables and
entities.
"""

from __future__ import annotations

import copy
import html
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .cameras import DJI_CAMERAS, camera, preset_for_focal_length
from .config import (
    FRAME_STEP_SPEEDS_MS,
    METHOD_LABELS,
    METHODS,
    Config,
    ConfigError,
    DischargeConfig,
    LspivConfig,
    OutputConfig,
    RectifyConfig,
    SectionConfig,
    StabiliseConfig,
    StiConfig,
    WATER_MASK_AUTO,
    VideoConfig,
    default_duration_s,
    is_auto_water_mask,
    section_folder,
    suggest_frame_step,
    survey_dict,
)
from .srt import shortest_focal_len
from .video import VideoInfo, probe, read_frame_at

# Palette matches rivelo.plotting, so the wizard and the report figures agree.
ORANGE = "#eb6834"
BLUE = "#2a78d6"
GREEN = "#1baf7a"
CRITICAL = "#d03b3b"
WARNING = "#fab219"
MUTED = "#898781"

VIDEO_PATTERNS = ["*.mp4", "*.MP4", "*.mov", "*.MOV", "*.avi", "*.AVI", "*.mkv", "*.m4v"]
#: The same, as bare suffixes: "mp4", "mov", ...
VIDEO_SUFFIXES = {p.split(".")[-1].lower() for p in VIDEO_PATTERNS}

#: A message for the user: (kind, html), kind one of info, ok, warn, error, help.
Note = tuple[str, str]

#: The velocity methods, as offered.
METHOD_OPTIONS = (("STIV: space-time images (default)", "stiv"),
                  ("LS-PIV: patch correlation", "lspiv"),
                  ("Particle tracking (PTV)", "ptv"))
#: How STIV reads the streak angle, as offered.
ESTIMATOR_OPTIONS = (("Eq. 14 weighted mean (the paper)", "eq14"),
                     ("Histogram peak", "peak"),
                     ("Fourier spectrum (FFT)", "fft"))
METHOD_NOTES = {
    "stiv": "Reads the slope of streaks in a space-time image along a line down the flow at "
            "each station: streamwise velocity only. Robust to sparse or patchy texture.",
    "lspiv": "Correlates a small square of water at each station between frames: a 2-D "
             "velocity, so the arrows show where the water went. Needs dense, lasting texture "
             "(ripples, boils).",
    "ptv": "Follows corners on the water (foam, leaves, debris) from frame to frame: a 2-D "
           "velocity. Best with distinct floating tracers; weak on smooth water.",
}
#: The figures a cross-section's results can have, with their tab titles.
RESULT_FIGURES = (("velocity_map.png", "Flow map"), ("velocity_profile.png", "Velocity profile"),
                  ("overview.png", "Section check"), ("sti_panel.png", "Space-time"),
                  ("correlation_panel.png", "LS-PIV correlation"), ("tracks.png", "Tracks"),
                  ("discharge.png", "Discharge"))
#: The figures of a survey of several cross-sections, with every section on them.
SURVEY_FIGURES = (("velocity_map.png", "Flow map"), ("overview.png", "Section check"))


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def esc(x: Any) -> str:
    return html.escape(str(x), quote=True)


def parse_positive(text: str) -> Optional[float]:
    """A strictly positive number typed into a text box, or None."""
    try:
        x = float(str(text).strip())
    except ValueError:
        return None
    return x if np.isfinite(x) and x > 0 else None


def parse_float(text: str) -> Optional[float]:
    """Any finite number typed into a text box, or None."""
    try:
        x = float(str(text).strip())
    except ValueError:
        return None
    return x if np.isfinite(x) else None


def fmt_opt(x: Optional[float]) -> str:
    return "" if x is None else f"{x:g}"


def in_colab() -> bool:
    return "google.colab" in sys.modules


def drive_dir() -> Optional[Path]:
    """Google Drive, when this is Colab and the setup cell mounted it."""
    p = Path("/content/drive/MyDrive")
    return p if in_colab() and p.is_dir() else None


def read_survey(path: str | Path) -> Config:
    """A survey YAML, validated if it is complete, else read as far as it goes.

    ``rivelo init`` writes surveys with ``null`` placeholders that
    :meth:`Config.validate` refuses; the wizard can fill those in, so they are
    read without the validation rather than turned away.
    """
    path = Path(path).expanduser()
    try:
        return Config.from_yaml(path)
    except ConfigError as strict:
        import yaml

        from .config import _build, _build_sections, _ConfigLoader

        try:
            raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_ConfigLoader) or {}
        except Exception:
            raise strict from None
        if not isinstance(raw, dict) or set(raw) - {f.name for f in fields(Config)}:
            raise strict from None
        cfg = Config()
        for f in fields(Config):
            section = raw.get(f.name)
            if f.name == "sections":
                try:
                    cfg.sections = _build_sections(section)
                except ConfigError:
                    raise strict from None
            elif isinstance(section, dict):
                setattr(cfg, f.name, _build(type(getattr(cfg, f.name)), section, f.name))
        cfg.normalise_types()
        cfg.resolve_paths(path.parent)
        return cfg


def merge_survey(base: dict, new: dict) -> dict:
    """``new`` (what the wizard manages) laid over a reopened survey ``base``.

    Settings the wizard has no control for -- ``static_mask_px``, the quality
    thresholds, the output options -- come through from the file unchanged.
    """
    out = copy.deepcopy(base)
    for section, values in new.items():
        if section == "rectify" or not isinstance(values, dict):
            # The scale is one choice: altitude + FOV, or m/px, never a mixture.
            # And `sections` arrives complete, with what the file gave each
            # section and the wizard does not manage already folded in.
            out[section] = copy.deepcopy(values)
        else:
            out.setdefault(section, {}).update(copy.deepcopy(values))
    # One cross-section or several: whichever the wizard has now, not the file.
    if "sections" in new:
        out["section"] = {k: v for k, v in out.get("section", {}).items()
                          if k not in ("start_px", "end_px", "name")}
    else:
        out.pop("sections", None)
    # survey_dict leaves these out when unset; the file's must not fill in.
    out["video"]["fps_override"] = new["video"].get("fps_override")
    water = new["stabilise"].get("water_mask_px")
    if water is None and is_auto_water_mask(base.get("stabilise", {}).get("water_mask_px")):
        # The file asked for the automatic outline at run time, and the wizard
        # has no outline of its own to replace it with.
        water = WATER_MASK_AUTO
    out["stabilise"]["water_mask_px"] = water
    return out


def make_pdf_report(result, cfg: Config, out: Path) -> Path:
    """``report.pdf`` in ``out``, written now if the run did not write it."""
    path = Path(out) / "report.pdf"
    if not path.is_file():
        from .report import add_pdf_report

        add_pdf_report(result, cfg)
    return path


def zip_results(out: Path) -> str:
    """The results folder as a .zip beside it; returns the archive's path."""
    import shutil

    folder = Path(out).resolve()
    return shutil.make_archive(str(folder), "zip", root_dir=str(folder))


# --------------------------------------------------------------------------- #
# what the results say, for either front end to lay out
# --------------------------------------------------------------------------- #
def _stabilisation_text(stab) -> str:
    if not stab.enabled:
        return "off" if not stab.auto_disabled else "switched off"
    return "check warnings" if stab.warnings() else "OK"


def result_tiles(result) -> list[tuple[str, str, Optional[str]]]:
    """The headline numbers of one cross-section: (label, value, sub-label)."""
    v = result.velocities
    finite = v[np.isfinite(v)]
    n = len(result.stations)
    n_ok = sum(1 for st in result.stations if not st.failed)
    tiles = []
    if finite.size:
        tiles += [("Mean surface velocity", f"{finite.mean():.2f} m/s", f"over {finite.size} stations"),
                  ("Max surface velocity", f"{finite.max():.2f} m/s", None)]
    if result.discharge is not None:
        tiles.append(("Discharge", f"{result.discharge.discharge_m3s:.3f} m³/s",
                      f"area {result.discharge.area_m2:.2f} m²"))
    tiles.append(("Stations passing QC", f"{n_ok} / {n}", None))
    tiles.append(("Camera motion", _stabilisation_text(result.stabilisation), "drift correction"))
    return tiles


def result_warnings(result, survey=None) -> list[str]:
    """One cross-section's warnings, less those its ``survey`` lists once for all."""
    omit = set(survey.shared_warnings) if survey is not None else set()
    return [w for w in result.warnings if w not in omit]


def methods_table(result) -> Optional[tuple[list[str], list[list[str]]]]:
    """Each method run, side by side: (headers, rows of HTML cells), or None.

    The headline numbers are the reported method's alone; this is the
    comparison, when methods were run beside it.
    """
    if not result.comparisons:
        return None
    has_q = any(result.discharge_for(m) is not None for m in result.methods)
    rows = []
    for m in result.methods:
        st = result.stations_for(m)
        vm = np.array([x.velocity_ms for x in st], dtype=float)
        fin = vm[np.isfinite(vm)]
        q = result.discharge_for(m)
        row = [f"<b>{METHOD_LABELS[m]}</b>{' (reported)' if m == result.method else ''}",
               f"{sum(1 for x in st if not x.failed)} / {len(st)}",
               f"{fin.mean():.2f}" if fin.size else "–",
               f"{fin.max():.2f}" if fin.size else "–"]
        if has_q:
            row.append(f"{q.discharge_m3s:.3f}" if q is not None else "–")
        rows.append(row)
    headers = ["method", "passing QC", "mean U (m/s)", "max U (m/s)"] + (["Q (m³/s)"] if has_q else [])
    return headers, rows


def station_table(result):
    """The station table the results show: a :class:`pandas.DataFrame`."""
    df = result.to_frame()
    quality = {"stiv": ["coherency"], "lspiv": ["velocity_cross_ms", "peak_ratio"],
               "ptv": ["velocity_cross_ms", "n_measurements"]}[result.method]
    cols = (["station_m", "velocity_ms", "velocity_std_ms"] + quality
            + [f"velocity_{m}_ms" for m in result.comparisons] + ["flags"])
    return df[cols].round(3)


def survey_tiles(survey) -> list[tuple[str, str, Optional[str]]]:
    """The headline numbers of a survey of several cross-sections."""
    results = survey.results
    n = sum(len(r.stations) for r in results)
    n_ok = sum(1 for r in results for st in r.stations if not st.failed)
    tiles = [("Cross-sections", str(len(results)), "analysed together"),
             ("Stations passing QC", f"{n_ok} / {n}", "over every section")]
    q = [r for r in results if r.discharge is not None]
    if q:
        tiles.append(("Discharge", f"{len(q)} of {len(results)}", "sections with depths"))
    tiles.append(("Camera motion", _stabilisation_text(results[0].stabilisation),
                  "one correction for every section"))
    return tiles


def survey_table(survey) -> tuple[list[str], list[list[str]]]:
    """Every cross-section of a survey, side by side: (headers, rows of HTML cells)."""
    results = survey.results
    has_q = any(r.discharge is not None for r in results)
    rows = []
    for r in results:
        v = r.velocities
        finite = v[np.isfinite(v)]
        ok = sum(1 for st in r.stations if not st.failed)
        row = [f"<b>{esc(r.config.section.name)}</b>", f"{r.geometry.width_m:.1f} m",
               f"{ok} / {len(r.stations)}",
               f"{finite.mean():.2f}" if finite.size else "–",
               f"{finite.max():.2f}" if finite.size else "–"]
        if has_q:
            row.append(f"{r.discharge.discharge_m3s:.3f}" if r.discharge is not None else "–")
        rows.append(row)
    headers = (["section", "width", "passing QC", "mean U (m/s)", "max U (m/s)"]
               + (["Q (m³/s)"] if has_q else []))
    return headers, rows


def figures(out: Path, which=RESULT_FIGURES) -> list[tuple[Path, str]]:
    """The figures of ``which`` that were written to ``out``: (path, tab title)."""
    return [(Path(out) / name, title) for name, title in which if (Path(out) / name).is_file()]


# --------------------------------------------------------------------------- #
@dataclass
class SurveyState:
    """Everything the wizard knows about the survey being built.

    Defaults come from the config schema, so a survey built here analyses the
    same way as one started with ``rivelo init`` or ``rivelo pick``.
    """

    #: The results folder the user chose, or None for one named after the
    #: video (see :meth:`WizardModel._out_dir`).
    out_dir: Optional[str] = None
    #: The results folder of a reopened survey; forgotten along with it.
    loaded_out_dir: Optional[str] = None

    video_path: Optional[str] = None
    is_demo: bool = False
    info: Optional[VideoInfo] = None
    frame_bgr: Optional[np.ndarray] = None
    #: Time in the video of ``frame_bgr``, s.  The picker must show the frame
    #: the analysis starts on: the stabiliser measures drift from there.
    frame_t_s: float = 0.0
    #: The DJI flight log (.SRT) beside the video, and what it recorded.
    srt_path: Optional[str] = None
    srt_records: list = field(default_factory=list)

    start_s: float = VideoConfig.start_s
    duration_s: float = 20.0
    #: The recording frame rate, when the file does not say (or says wrongly).
    fps_override: Optional[float] = None

    scale_mode: str = "manual"  # "manual" | "flight"
    # No pre-filled scale: every velocity is proportional to it, and a
    # plausible-looking default that nobody checked is worse than a blank.
    m_per_px: Optional[float] = None
    altitude_m: Optional[float] = None
    hfov_deg: Optional[float] = None
    #: A key of :data:`rivelo.cameras.DJI_CAMERAS`, "custom", or None.
    camera_key: Optional[str] = None
    #: The camera the video names in its own metadata (a
    #: :class:`rivelo.videometa.CameraId`), or None.
    camera_id: Optional[object] = None
    #: Height of the take-off point above the water, for the flight-log altitude.
    takeoff_height_m: Optional[float] = None

    section_pts: list = field(default_factory=list)
    #: Further cross-sections, analysed with the first in one pass over the
    #: video: each a dict of "pts" (its two ends), "name" and "bathymetry_csv",
    #: and "extra" -- keys of a reopened survey's entry the wizard leaves alone.
    more_sections: list = field(default_factory=list)
    downstream_pts: list = field(default_factory=list)
    water_pts: list = field(default_factory=list)
    #: Further water polygons from a reopened survey, kept as they were.
    extra_water_polys: list = field(default_factory=list)
    #: Where ``water_pts`` came from: "auto", "manual", "loaded" or None.
    water_source: Optional[str] = None
    #: Time of the frame the points above were clicked or confirmed on, s.
    picks_t_s: Optional[float] = None

    n_stations: int = SectionConfig.n_stations
    velocity_range: tuple = tuple(StiConfig.velocity_range_ms)
    stabilise: bool = StabiliseConfig.enabled
    frame_step: Optional[int] = None
    window_px: int = StiConfig.window_px
    edge_trim: float = SectionConfig.edge_trim
    search_line_length_m: float = StiConfig.search_line_length_m
    #: The velocity method reported, those run beside it, STIV's angle
    #: estimator and LS-PIV's interrogation area (None: automatic).
    method: str = "stiv"
    compare: list = field(default_factory=list)
    estimator: str = StiConfig.estimator
    ia_size_m: Optional[float] = LspivConfig.ia_size_m
    section_name: Optional[str] = None
    #: The first section's entry keys the wizard leaves alone, from a reopened
    #: multi-section survey (see ``more_sections``).
    section_extra: dict = field(default_factory=dict)

    discharge_enabled: bool = False
    #: Write report.pdf with the results: on by default here, where it is a
    #: visible choice -- a single document is what a student hands in.
    pdf_report: bool = True
    bathymetry_csv: Optional[str] = None
    alpha: float = DischargeConfig.alpha
    bank_coefficient: float = DischargeConfig.bank_coefficient

    #: A reopened survey, as a raw config: what the wizard does not manage
    #: is taken from here.
    base_raw: Optional[dict] = None
    loaded_from: Optional[str] = None

    result: object = None
    out_path: Optional[Path] = None

    def clear(self) -> None:
        """Back to a blank survey, keeping only a results folder the user chose.

        Done in place rather than by replacing the object, because widget
        callbacks built earlier hold a reference to it.
        """
        self.__dict__.update(SurveyState(out_dir=self.out_dir).__dict__)


@dataclass
class PickerStatus:
    """What the cross-section picker should show after the latest change."""

    #: The prompt for the stage in hand (and any note about a changed frame).
    stage_notes: list
    #: About the water outline: found for you, not found, flowing the other way.
    water_notes: list
    can_confirm: bool
    show_skip: bool = False
    show_detect: bool = False
    show_flip: bool = False
    show_add: bool = False
    show_remove: bool = False
    show_cancel: bool = False


# --------------------------------------------------------------------------- #
class WizardModel:
    """The six steps of the survey wizard, without any widgets.

    A front end subclasses it, builds a screen per step from the state, and
    calls the methods here when the user does something.  Method names keep
    the leading underscore they had when this was all one Jupyter class: they
    are the front ends' business, not a public API.
    """

    _TITLES = ("Video", "Scale", "Cross-section", "Settings", "Run", "Results")
    _NEXT_LABELS = ("Next", "Next", "Next", "Next", "Run analysis", "Start a new survey")
    _PICK_STAGES = (
        {"attr": "section_pts", "min": 2, "max": 2, "label": "Cross-section",
         "prompt": "Click the two ends of the measurement cross-section: left bank, then right bank."},
        {"attr": "downstream_pts", "min": 1, "max": 1, "label": "Downstream point",
         "prompt": "Click one point further DOWNSTREAM of the section. This tells Rivelo which way the flow runs."},
        {"attr": "water_pts", "min": 0, "max": None, "label": "Water outline (optional)",
         "prompt": "Optional: click around the edge of the water, then Confirm. This stops the camera-shake "
                   "correction from locking onto the moving river. Press Skip to go without one."},
    )
    _PICK_COLOURS = {"section_pts": ORANGE, "downstream_pts": BLUE, "water_pts": GREEN}
    #: Keys of a ``sections`` entry the wizard shows and edits itself.
    _MANAGED_SECTION_KEYS = frozenset({"name", "start_px", "end_px", "bathymetry_csv"})

    def __init__(self, out_dir: Optional[str] = None):
        self.state = SurveyState(out_dir=out_dir)
        self.step = 0
        #: Furthest step reached with everything before it complete.
        self._furthest = 0
        self._pick_stage = 0
        #: Ends clicked so far of a cross-section being added, else None.
        self._adding_pts: Optional[list] = None
        #: Inputs of the last automatic water detection, and what it found.
        self._water_key = None
        self._water_detection = None
        #: When the picker opened on a later frame than the points were placed
        #: on, the time of that earlier frame; else None.
        self._stale_from: Optional[float] = None
        #: Where the demo video, and results with no folder chosen, are
        #: written; None for the working directory.  A desktop app, started
        #: from a menu, has no meaningful working directory.
        self.work_dir: Optional[Path] = None

    def _work_dir(self) -> Path:
        return Path(self.work_dir) if self.work_dir is not None else Path.cwd()

    def _forget_survey(self) -> None:
        """Drop everything tied to the current video: picks, scale, settings."""
        self.state.clear()
        self._pick_stage = 0
        self._adding_pts = None
        self._furthest = 0
        self._water_key = None
        self._water_detection = None
        self._stale_from = None

    # ------------------------------------------------------------------ #
    # navigation
    # ------------------------------------------------------------------ #
    def _advance(self) -> str:
        """Move on from steps 1-4 if the current one is complete.

        Returns "" having moved, else why not.
        """
        ok, msg = self._step_ready(self.step)
        if not ok:
            return msg
        self.step += 1
        self._furthest = max(self._furthest, self.step)
        return ""

    def _can_reach(self, i: int) -> bool:
        return i <= self._furthest and (i != 5 or self.state.result is not None)

    def _jump(self, target: int) -> Optional[str]:
        """Jump to a step from the stepper; forward only over completed steps.

        None when there is nowhere to go; "" having gone; else why not, having
        stopped at the first step on the way that is not complete.
        """
        if target == self.step or not self._can_reach(target):
            return None
        for j in range(self.step, min(target, 4)):
            ok, msg = self._step_ready(j)
            if not ok:
                self.step = j
                return msg
        self.step = target
        return ""

    def _stepper(self) -> list[tuple[str, str, bool]]:
        """Each step as the stepper shows it: (label, "current"/"done"/"todo", enabled)."""
        out = []
        for i, title in enumerate(self._TITLES):
            reachable = self._can_reach(i)
            if i == self.step:
                out.append((f"{i + 1}  {title}", "current", False))
            elif reachable:
                label = f"✓ {title}" if i < self.step or i < self._furthest else f"{i + 1}  {title}"
                out.append((label, "done", True))
            else:
                out.append((f"{i + 1}  {title}", "todo", False))
        return out

    def _step_ready(self, step: int) -> tuple[bool, str]:
        s = self.state
        if step == 0:
            if not s.video_path or s.info is None:
                return False, "Load a video, or generate the demo river, before continuing."
            return True, ""
        if step == 1:
            m = self._resolved_m_per_px()
            if not m or m <= 0:
                if s.scale_mode == "manual":
                    return False, "Enter the ground resolution (metres per pixel) before continuing."
                if s.altitude_m is None:
                    return False, "Enter the flight altitude above the water surface before continuing."
                return False, ("Choose your drone, or enter your camera's horizontal field of view "
                               "(between 0 and 180 degrees), before continuing.")
            if self._fps() is None:
                return False, ("This video does not record its frame rate. Enter the rate it was recorded "
                               "at (frames per second) below the time window before continuing.")
            if s.duration_s <= 0:
                return False, "Duration must be greater than zero."
            return True, ""
        if step == 2:
            if len(s.section_pts) != 2:
                return False, "Click both ends of the cross-section, then press Confirm."
            if len(s.downstream_pts) != 1:
                return False, "Click a point downstream of the section, then press Confirm."
            if self._pick_stage < len(self._PICK_STAGES):
                return False, "Confirm each picking stage (or skip the water outline), then press Next."
            if self._adding_pts is not None:
                return False, ("Finish the cross-section you are adding (click both ends, then "
                               "Confirm), or press Cancel.")
            return True, ""
        if step == 3:
            if s.discharge_enabled and not any(map(self._has_depths, self._sections())):
                return False, ("Choose a bathymetry CSV file, or turn discharge off."
                               if not s.more_sections else
                               "Choose a bathymetry CSV file for at least one cross-section, "
                               "or turn discharge off.")
            names = [sec["name"] for sec in self._sections()]
            folders = [section_folder(n).lower() for n in names]
            if len(set(folders)) < len(folders):
                return False, ("Two cross-sections have the same name (or names that make the "
                               "same results folder); give each its own name.")
            return True, ""
        return True, ""

    # ------------------------------------------------------------------ #
    # derived values
    # ------------------------------------------------------------------ #
    def _resolved_m_per_px(self) -> Optional[float]:
        s = self.state
        if s.info is None:
            return None
        if s.scale_mode == "manual":
            return s.m_per_px
        if s.altitude_m is None or s.hfov_deg is None or not s.hfov_deg < 180.0:
            return None
        r = RectifyConfig(method="scale", altitude_m=s.altitude_m, hfov_deg=s.hfov_deg)
        return r.resolve_m_per_px(s.info.width)

    def _sections(self) -> list[dict]:
        """Every cross-section marked so far: "name", "pts", "bathymetry_csv".

        The first is the one the picking stages mark.  A lone section is
        named as it always was -- the name given, else the video's -- and
        several ``section_1``, ``section_2``, ... unless named.
        """
        s = self.state
        multi = bool(s.more_sections)
        first_name = s.section_name or (
            "section_1" if multi else Path(s.video_path).stem if s.video_path else "section")
        out = [{"name": first_name, "pts": s.section_pts,
                "bathymetry_csv": s.bathymetry_csv, "extra": s.section_extra}]
        for k, sec in enumerate(s.more_sections, start=2):
            out.append({"name": sec.get("name") or f"section_{k}", "pts": sec["pts"],
                        "bathymetry_csv": sec.get("bathymetry_csv"),
                        "extra": sec.get("extra", {})})
        return out

    def _out_dir(self) -> str:
        """The results folder: the one chosen, else one named after the video.

        Named as ``rivelo init`` names it after the survey file.  A folder shared
        by every survey would let each one wipe the last one's results, since
        writing them first clears what the previous run there wrote.  In Colab
        it goes to Google Drive when that is mounted, since the Colab machine's
        own disk is wiped when the session ends; with a ``work_dir`` set, into
        that.
        """
        s = self.state
        if s.out_dir:
            return s.out_dir
        if s.loaded_out_dir:
            return s.loaded_out_dir
        if not s.video_path:
            return OutputConfig.out_dir
        from .cli import _default_out_dir

        name = _default_out_dir(Path(s.video_path))
        if self.work_dir is not None:
            return str(Path(self.work_dir) / name)
        drive = drive_dir()
        return str(drive / "stiv_results" / name) if drive else name

    def _water_at_run(self) -> bool:
        """True when a reopened survey's ``water_mask_px: auto`` will stand.

        That is, the file asked for the automatic outline at run time and the
        wizard has no outline of its own to put in its place.
        """
        s = self.state
        return (bool(s.base_raw)
                and is_auto_water_mask((s.base_raw.get("stabilise") or {}).get("water_mask_px"))
                and len(s.water_pts) < 3 and not s.extra_water_polys)

    def _fps(self) -> Optional[float]:
        """The frame rate the analysis will use: the user's, else the file's."""
        s = self.state
        if s.fps_override:
            return s.fps_override
        if s.info is not None and s.info.fps > 0:
            return s.info.fps
        return None

    def _frame_step_table(self, m_per_px: float) -> str:
        fps = self._fps()
        if fps is None:
            # Every suggestion would collapse to 1 without one.
            return ("<div class='rivelo-help'>Enter the frame rate below to get "
                    "<code>frame_step</code> suggestions.</div>")
        rows = []
        for v in FRAME_STEP_SPEEDS_MS:
            step = suggest_frame_step(m_per_px, fps, v)
            rows.append(f"<tr><td>{v:.1f} m/s</td><td>{step}</td></tr>")
        return (
            "<table class='rivelo-table'>"
            "<tr><th>expected speed</th><th>suggested frame_step</th></tr>"
            + "".join(rows) + "</table>"
        )

    def _summary_rows(self) -> list[tuple[Optional[bool], str, str, str]]:
        """The "Your survey" panel: (done, label, value, sub-label), as HTML.

        ``done`` is True (ticked), False (still to do) or None (a setting).
        """
        s = self.state
        rows = []

        def row(done: Optional[bool], label: str, value: str, sub: str = "") -> None:
            rows.append((done, label, value, sub))

        info = s.info
        if info is not None and s.video_path:
            fps = f"{self._fps():.3g} fps" if self._fps() else "frame rate unknown"
            row(True, "Video", esc(Path(s.video_path).name),
                f"{info.width}×{info.height} · {fps} · {info.duration_s:.1f} s"
                + (" · flight log" if s.srt_records else ""))
        else:
            row(False, "Video", "not chosen yet")

        m = self._resolved_m_per_px()
        if m:
            if s.scale_mode == "flight":
                preset = camera(s.camera_key or "")
                how = f"{s.altitude_m:g} m up · " + (esc(preset.label) if preset else f"{s.hfov_deg:g}° HFOV")
            else:
                how = "entered directly"
            row(True, "Scale", f"{m * 100:.2f} cm / pixel", how)
        else:
            row(False, "Scale", "not set yet")

        if info is not None:
            row(None, "Analysis window", f"{s.start_s:g} – {s.start_s + s.duration_s:g} s")

        if len(s.section_pts) == 2 and s.more_sections:
            secs = self._sections()
            widths = [float(np.hypot(*np.subtract(sec["pts"][1], sec["pts"][0]))) for sec in secs]
            row(True, "Cross-sections", f"{len(secs)} marked",
                " · ".join(f"{w * m:.1f} m" if m else f"{w:.0f} px" for w in widths)
                + (" · flow direction set" if s.downstream_pts else " · flow direction not set"))
        elif len(s.section_pts) == 2:
            px = float(np.hypot(*np.subtract(s.section_pts[1], s.section_pts[0])))
            row(True, "Cross-section", f"{px * m:.1f} m wide" if m else f"{px:.0f} px wide",
                "flow direction set" if s.downstream_pts else "flow direction not set")
        else:
            row(False, "Cross-section", "not marked yet")
        water = {"auto": "detected automatically", "manual": "drawn by hand",
                 "loaded": "from the reopened survey"}.get(s.water_source or "")
        if len(s.water_pts) >= 3 and water:
            row(None, "Water outline", water)
        elif self._water_at_run():
            row(None, "Water outline", "found when the analysis runs (auto)")
        elif self._pick_stage >= len(self._PICK_STAGES):
            row(None, "Water outline", "none (section corridors only)" if s.more_sections
                else "none (section corridor only)")

        row(None, "Stations", f"{s.n_stations}",
            f"expected {s.velocity_range[0]:g} to {s.velocity_range[1]:g} m/s")
        row(None, "Velocity method", METHOD_LABELS[s.method],
            ("compared with " + ", ".join(METHOD_LABELS[m] for m in s.compare)) if s.compare else "")
        row(None, "Drone motion", "compensated" if s.stabilise else "not compensated")
        if s.more_sections and s.discharge_enabled:
            with_depths = sum(map(self._has_depths, self._sections()))
            row(None, "Discharge", "on", f"depths for {with_depths} of {len(self._sections())} sections")
        else:
            row(None, "Discharge", "on" if s.discharge_enabled else "off",
                esc(self._bathymetry_rows()[0][1] or "") if s.discharge_enabled else "")
        if s.video_path:
            out = self._out_dir()
            row(None, "Results folder", esc(Path(out).name), esc(out) if out != Path(out).name else "")
        return rows

    # ------------------------------------------------------------------ #
    # step 1 -- the video
    # ------------------------------------------------------------------ #
    def _open_video(self, path: str, is_demo: bool) -> list[Note]:
        """Start a new survey on the video at ``path``; what to tell the user.

        Raises :class:`ConfigError`, leaving the survey in hand as it was, if
        the video cannot be read.
        """
        info = probe(path)
        frame = read_frame_at(path, 0.0)
        # A new video is a new survey: the previous video's picks would be
        # off-frame or on the wrong features, and its scale, station count and
        # velocity range were chosen for a different river.
        self._forget_survey()
        s = self.state
        s.video_path = str(path)
        s.is_demo = is_demo
        s.info = info
        s.frame_bgr = frame
        s.frame_t_s = 0.0
        s.duration_s = default_duration_s(info.duration_s)
        self._read_flight_log()
        self._identify_camera()
        named = s.camera_id
        # The drone the file names is chosen for the user, who can still change
        # it -- except in the vertical mode, which no preset describes.
        if named is not None and named.preset is not None and info.height <= info.width:
            s.scale_mode = "flight"
            s.camera_key = named.preset.key
            s.hfov_deg = round(named.preset.hfov_deg, 1)
        msg = f"Loaded <b>{esc(Path(path).name)}</b>."
        if s.srt_records:
            msg += f" Found its flight log, <code>{esc(Path(s.srt_path).name)}</code>."
        if named is not None:
            what = (f"a <b>{esc(named.preset.label)}</b>" if named.preset
                    else f"&ldquo;{esc(named.name)}&rdquo;")
            msg += f" The file says it was recorded by {what}."
        if named is None or named.preset is None:
            likely = preset_for_focal_length(shortest_focal_len(s.srt_records))
            if likely is not None:
                msg += (f" Its flight log points to a <b>{esc(likely.label)}</b>, from the focal "
                        f"length it records (see the next step).")
        notes = [("ok", msg)]
        if not info.fps > 0:
            notes.append(("warn", "The file does not record its frame rate; you will be asked for it "
                                  "in the next step."))
        return notes

    def _identify_camera(self) -> None:
        from .videometa import identify_camera

        s = self.state
        s.camera_id = (identify_camera(s.video_path)
                       if s.video_path and not s.is_demo else None)

    def _read_flight_log(self) -> None:
        from .srt import find_srt, parse_srt

        s = self.state
        srt = find_srt(s.video_path) if s.video_path else None
        s.srt_path = str(srt) if srt else None
        try:
            s.srt_records = parse_srt(srt) if srt else []
        except OSError:
            s.srt_records = []

    def _generate_demo_video(self) -> None:
        self._use_demo(*self._render_demo())

    def _render_demo(self) -> tuple:
        """Render the demo river: (river, video path).  Slow, and changes nothing.

        The same river and the same config as `rivelo demo`, so the wizard's
        demo reproduces the numbers the README quotes for it.
        """
        from .cli import make_demo_river
        from .synthetic import render

        river = make_demo_river()
        out_dir = self._work_dir() / "rivelo_demo_data"
        return river, render(river, out_dir / "synthetic_river.mp4", progress=False)

    def _use_demo(self, river, video_path) -> None:
        """Start a survey on the rendered demo, with its scale and section filled in."""
        from .cli import DEMO_N_STATIONS
        from .synthetic import make_config

        self._open_video(str(video_path), is_demo=True)
        s = self.state
        raw = make_config(river, video_path, Path(video_path).parent / "analysis",
                          n_stations=DEMO_N_STATIONS)
        s.scale_mode = "manual"
        s.m_per_px = raw["rectify"]["m_per_px"]
        s.section_pts = [tuple(raw["section"]["start_px"]), tuple(raw["section"]["end_px"])]
        s.downstream_pts = [tuple(raw["flow"]["downstream_px"])]
        s.water_pts = []
        s.picks_t_s = s.frame_t_s
        s.section_name = raw["section"]["name"]
        s.n_stations = raw["section"]["n_stations"]
        s.frame_step = raw["video"].get("frame_step")
        s.stabilise = raw["stabilise"]["enabled"]
        s.search_line_length_m = raw["stiv"]["search_line_length_m"]
        s.window_px = raw["stiv"]["window_px"]
        s.velocity_range = tuple(raw["stiv"]["velocity_range_ms"])
        self._pick_stage = len(self._PICK_STAGES)

    def _reopen(self, path: str) -> Optional[str]:
        """Fill the wizard from a saved survey, and go to the review step.

        Or to the first step that still needs input.  Returns None having
        done so, else why not (HTML), leaving the survey in hand as it was.
        """
        try:
            cfg = read_survey(path)
        except ConfigError as exc:
            return f"Could not read that survey: {esc(exc)}"
        if cfg.rectify.method == "gcp":
            return ("That survey uses ground control points (an oblique view), which this wizard "
                    f"does not cover. Run it from a terminal instead: <code>rivelo run {esc(path)}</code>")
        video = cfg.video.path
        if not video or not Path(video).is_file():
            return (f"The video the survey refers to was not found: <code>{esc(video)}</code>. "
                    "Put the video back there, or correct <code>video.path</code> in the file.")
        start = float(cfg.video.start_s or 0.0)
        try:
            info = probe(video)
            frame = read_frame_at(video, start)
        except ConfigError as exc:
            return esc(exc)

        self._forget_survey()
        s = self.state
        s.video_path, s.is_demo, s.info = video, False, info
        s.frame_bgr, s.frame_t_s, s.start_s = frame, start, start
        if cfg.video.duration_s:
            s.duration_s = float(cfg.video.duration_s)
        elif info.duration_s and info.duration_s > start:
            s.duration_s = round(info.duration_s - start, 3)        # null meant "to the end"
        else:
            s.duration_s = default_duration_s(info.duration_s, start)
        s.fps_override = cfg.video.fps_override
        s.frame_step = cfg.video.frame_step if cfg.video.frame_step > 1 else None
        self._read_flight_log()
        self._identify_camera()

        r = cfg.rectify
        if r.m_per_px is not None:
            s.scale_mode, s.m_per_px = "manual", float(r.m_per_px)
        elif r.altitude_m is not None and r.hfov_deg is not None:
            s.scale_mode, s.altitude_m, s.hfov_deg = "flight", float(r.altitude_m), float(r.hfov_deg)
            match = [p for p in DJI_CAMERAS if abs(round(p.hfov_deg, 1) - s.hfov_deg) < 0.051]
            # Drones can share a field of view (the Mini 3 Pro and Mini 4 Pro
            # do); the one the video names is the one it was.
            named = s.camera_id.preset if s.camera_id is not None else None
            if named in match:
                match = [named]
            s.camera_key = match[0].key if match else "custom"
        else:
            # Sensor width and focal length, which the wizard has no boxes for.
            s.scale_mode, s.m_per_px = "manual", r.resolve_m_per_px(info.width)

        sec = cfg.section
        if cfg.sections:
            self._reopen_sections(cfg)
        elif sec.start_px is not None and sec.end_px is not None:
            s.section_pts = [tuple(map(float, sec.start_px)), tuple(map(float, sec.end_px))]
        if cfg.flow.downstream_px is not None:
            s.downstream_pts = [tuple(map(float, cfg.flow.downstream_px))]
        # `auto` is outlined when the analysis runs; see _water_at_run.
        water_cfg = cfg.stabilise.water_mask_px
        polys = ([] if is_auto_water_mask(water_cfg)
                 else [list(map(tuple, p)) for p in (water_cfg or [])])
        if polys:
            s.water_pts, s.extra_water_polys, s.water_source = polys[0], polys[1:], "loaded"
        s.picks_t_s = start
        s.n_stations, s.edge_trim = sec.n_stations, sec.edge_trim
        s.velocity_range = tuple(cfg.stiv.velocity_range_ms)
        s.window_px, s.search_line_length_m = cfg.stiv.window_px, cfg.stiv.search_line_length_m
        s.method = cfg.velocimetry.method
        s.compare = [m for m in cfg.velocimetry.compare if m != s.method]
        s.estimator, s.ia_size_m = cfg.stiv.estimator, cfg.lspiv.ia_size_m
        s.stabilise = cfg.stabilise.enabled
        if cfg.sections:
            s.discharge_enabled = any(map(self._has_depths, self._sections()))
        else:
            s.section_name = sec.name
            # Depths typed into the file are used rather than its CSV, as in a run.
            if cfg.discharge.depths_m is not None:
                s.section_extra = {"depths_m": list(cfg.discharge.depths_m)}
            else:
                s.bathymetry_csv = cfg.discharge.bathymetry_csv
            s.discharge_enabled = cfg.discharge.enabled and self._has_depths(self._sections()[0])
        s.alpha, s.bank_coefficient = cfg.discharge.alpha, cfg.discharge.bank_coefficient
        s.loaded_out_dir = cfg.output.out_dir
        s.pdf_report = cfg.output.pdf_report
        s.base_raw = cfg.to_dict()
        s.loaded_from = str(path)

        if len(s.section_pts) == 2 and s.downstream_pts:
            self._pick_stage = len(self._PICK_STAGES)
        else:
            self._pick_stage = 1 if len(s.section_pts) == 2 else 0
        self._water_key = self._water_inputs()      # keep the file's outline, detect nothing

        # Straight to the review, or to the first step that still needs input.
        target = 4
        for j in range(4):
            if not self._step_ready(j)[0]:
                target = j
                break
        self._furthest = max(target, 1)
        self.step = target
        return None

    def _reopen_sections(self, cfg: Config) -> None:
        """Fill the wizard's cross-sections from a survey's ``sections``.

        A section whose ends are not filled in yet is left out, bar the
        first, which the picking stages then ask for.  Shared depths with
        ``discharge.enabled`` become each section's own.
        """
        from dataclasses import asdict

        s = self.state
        d = cfg.discharge
        shared_depths = d.depths_m if d.enabled else None
        shared = d.bathymetry_csv if d.enabled and shared_depths is None else None
        entries = []
        for k, e in enumerate(cfg.sections):
            have_ends = e.start_px is not None and e.end_px is not None
            if not have_ends and k > 0:
                continue
            extra = {key: v for key, v in asdict(e).items()
                     if v is not None and key not in self._MANAGED_SECTION_KEYS}
            if shared_depths is not None and e.bathymetry_csv is None:
                extra.setdefault("depths_m", list(shared_depths))
            entries.append({
                "name": e.name,
                "pts": ([tuple(map(float, e.start_px)), tuple(map(float, e.end_px))]
                        if have_ends else []),
                # Depths typed into the file are used rather than a CSV, as in a run.
                "bathymetry_csv": None if "depths_m" in extra else e.bathymetry_csv or shared,
                "extra": extra,
            })
        first, rest = entries[0], entries[1:]
        s.section_pts = first["pts"]
        s.section_name = first["name"]
        s.bathymetry_csv = first["bathymetry_csv"]
        s.section_extra = first["extra"]
        s.more_sections = rest

    # ------------------------------------------------------------------ #
    # step 2 -- the scale
    # ------------------------------------------------------------------ #
    @staticmethod
    def _camera_options() -> list[tuple[str, str]]:
        """The drone list: (label, key); "" is no choice yet, "custom" a typed FOV."""
        return ([("Choose your drone…", "")] + [(p.label, p.key) for p in DJI_CAMERAS]
                + [("Other camera: type its horizontal FOV", "custom")])

    def _camera_choice(self) -> str:
        """What the drone list should show for the state in hand."""
        s = self.state
        keys = {key for _, key in self._camera_options()}
        return s.camera_key if s.camera_key in keys else ("custom" if s.hfov_deg is not None else "")

    def _portrait(self) -> bool:
        info = self.state.info
        return info is not None and info.height > info.width

    @staticmethod
    def _fov_matches_preset(key: str, typed: Optional[float]) -> bool:
        """Whether a typed field of view is still the drone ``key``'s own.

        A different value is a different camera, and the list says "custom".
        """
        preset = camera(key)
        return not preset or (typed is not None and abs(typed - round(preset.hfov_deg, 1)) <= 1e-6)

    def _srt_stats(self):
        from .srt import altitude_stats

        s = self.state
        return altitude_stats(s.srt_records, s.start_s, s.duration_s) if s.srt_records else None

    def _srt_notes(self) -> tuple[list[Note], bool]:
        """What the flight log says, and whether it gives a height to use."""
        s = self.state
        st = self._srt_stats()
        if st is None:
            return ([("info", f"Found the flight log <code>{esc(Path(s.srt_path).name)}"
                              "</code>, but it records no height above take-off.")]
                    if s.srt_records else []), False
        spread = f" ({st.min_m:.1f}&ndash;{st.max_m:.1f} m)" if st.max_m - st.min_m >= 0.05 else ""
        assumed = (" The log calls this just &ldquo;altitude&rdquo;: on the Air 2S and Mavic 2 that "
                   "is the height above take-off, but check it is not the height above sea level."
                   if st.assumed else "")
        notes = [("info", f"<b>Flight log found.</b> During the analysis window the drone was "
                          f"<b>{st.median_m:.1f} m above its take-off point</b>{spread}.{assumed} That is "
                          f"not its height above the water: enter how far the take-off point was above "
                          f"the water surface (0 if you took off at water level, negative if below it).")]
        preset = camera(s.camera_key or "")
        narrowed = preset.zoomed_hfov_deg(st.focal_len_mm) if preset else None
        if narrowed is not None:
            zoom = st.focal_len_mm / preset.eq_focal_mm
            notes.append((
                "warn", f"The flight log shows a {st.focal_len_mm:g} mm-equivalent focal length -- about "
                        f"{zoom:.1f}x digital zoom -- so the view is narrower than the preset's: about "
                        f"{narrowed:.1f}&deg; horizontally. Type that into the field of view box if the "
                        f"zoom was on for this clip."))
        return notes, True

    def _altitude_from_log(self, takeoff_m: Optional[float]) -> tuple[Optional[float], Optional[Note]]:
        """The altitude above the water from the flight log and the take-off height."""
        st = self._srt_stats()
        if st is None:
            return None, None
        if takeoff_m is None:
            return None, ("warn", "Enter the take-off height above the water first "
                                  "(0 if you took off at water level).")
        alt = st.median_m + takeoff_m
        return alt, ("ok", f"Altitude set to {st.median_m:.1f} + {takeoff_m:g} = "
                           f"<b>{alt:.2f} m</b> above the water.")

    def _camera_notes(self, choice: str) -> list[Note]:
        """About the drone chosen in the list, and what the video and log say of it."""
        s = self.state
        named = s.camera_id
        portrait = self._portrait()
        # The lens the flight log records: zoom only lengthens it, so no lens
        # logs a focal length shorter than its own.
        shortest = shortest_focal_len(s.srt_records)
        likely = preset_for_focal_length(shortest)
        preset = camera(choice)
        notes: list[Note] = []
        if preset:
            notes.append(("help", f"<b>{esc(preset.label)}:</b> {preset.describe()}"))
        elif choice == "custom":
            notes.append(("help", "Enter your camera's horizontal field of view."))
        if named is not None:
            said = f"&ldquo;{esc(named.name)}&rdquo;"
            if named.preset is None:
                notes.append(("help", f"The video names its camera {said}, which is not in the list: "
                                      f"choose <i>Other camera</i> and type its horizontal field of view."))
            elif portrait:
                pass                            # the portrait warning says why not
            elif choice == named.preset.key:
                notes.append(("help", f"Chosen from the video itself, whose metadata says {said}."))
            elif preset is not None:
                notes.append((
                    "warn", f"The video's metadata says it was recorded by the "
                            f"<b>{esc(named.preset.label)}</b> ({said}), not the {esc(preset.label)}. "
                            f"Check which drone you flew."))
        if shortest is None or portrait:
            return notes
        if preset is not None and not preset.can_log_focal_length(shortest):
            notes.append((
                "warn", f"The flight log records a {shortest:g} mm-equivalent focal length, wider than "
                        f"the {esc(preset.label)}'s {preset.eq_focal_mm:g} mm lens can give"
                        + (f": of the drones listed, only the <b>{esc(likely.label)}</b>'s lens is "
                           f"that wide" if likely else "")
                        + ". Check which drone you flew."))
        elif likely is not None and not choice and (named is None or named.preset is None):
            notes.append((
                "info", f"The flight log records a {shortest:g} mm-equivalent focal length, and of the "
                        f"drones listed only the <b>{esc(likely.label)}</b>'s lens is that wide. If "
                        f"that is what you flew, choose it above."))
        return notes

    def _scale_tiles(self) -> Optional[list[tuple[str, str, Optional[str]]]]:
        """The scale's headline numbers, or None while it is not set."""
        m = self._resolved_m_per_px()
        if not m:
            return None
        width = self.state.info.width
        return [("Ground resolution", f"{m * 100:.2f} cm/px", f"{m:.4f} m per pixel"),
                ("Frame width on the ground", f"{m * width:.1f} m", f"{width} pixels")]

    def _scale_missing(self) -> str:
        """What to enter for the scale to show, while it is not set."""
        s = self.state
        if s.scale_mode == "manual" or s.altitude_m is None:
            return "Enter a ground resolution, or an altitude and a field of view, to see the scale."
        return "Choose your drone, or type its horizontal field of view, to see the scale."

    # ------------------------------------------------------------------ #
    # step 3 -- the cross-section picker
    # ------------------------------------------------------------------ #
    def _picker_frame(self) -> bool:
        """Make ``frame_bgr`` the frame at the analysis start time.

        The stabiliser takes the first *analysed* frame as its reference, so
        points clicked on any other frame are off by however far the aircraft
        drifted in between.  Returns True when points already clicked on a
        different frame need checking again.
        """
        s = self.state
        if s.frame_bgr is None or s.frame_t_s != s.start_s:
            s.frame_bgr = read_frame_at(s.video_path, s.start_s)
            s.frame_t_s = s.start_s
        has_points = bool(s.section_pts or s.downstream_pts or s.water_pts or s.more_sections)
        return has_points and s.picks_t_s is not None and s.picks_t_s != s.frame_t_s

    def _picker_key(self) -> tuple:
        """What the picker's frame depends on: a new one when this changes."""
        return (self.state.video_path, self.state.start_s)

    def _open_picker(self) -> None:
        """Get the picker's frame ready, when it opens on a new one.

        Points placed on another frame are kept, but every stage must then be
        looked at and confirmed again on this one before the wizard moves on.
        """
        stale_from = self.state.picks_t_s
        stale = self._picker_frame()
        if stale:
            self._pick_stage = 0
        self._stale_from = stale_from if stale else None
        self._pick_stage = min(self._pick_stage, len(self._PICK_STAGES))

    def _water_inputs(self) -> tuple:
        """What an automatic water outline depends on."""
        s = self.state
        return (s.video_path, s.frame_t_s, tuple(map(tuple, s.section_pts)),
                tuple(map(tuple, s.downstream_pts)))

    def _detect_water(self) -> None:
        """Outline the water automatically and put it in ``water_pts``."""
        key = self._water_inputs()
        self._use_water(key, self._find_water())

    def _find_water(self):
        """The automatic water outline for the picks in hand.

        Slow -- it reads a few seconds of the video -- and changes nothing, so a
        front end can run it off its UI thread and hand the result, with the
        :meth:`_water_inputs` it was found for, to :meth:`_use_water`.
        """
        from .watermask import WaterDetection, detect_water

        s = self.state
        try:
            return detect_water(s.video_path, s.frame_t_s, s.section_pts,
                                s.downstream_pts[0] if s.downstream_pts else None,
                                fps=s.fps_override)
        except Exception as exc:   # footage the detector cannot read: fall back to clicking
            return WaterDetection([], "failed", f"the detector stopped: {exc}")

    def _use_water(self, key: tuple, det) -> None:
        """Take the outline :meth:`_find_water` found for the picks ``key``."""
        s = self.state
        self._water_key = key
        self._water_detection = det
        if det.ok:
            s.water_pts[:] = list(det.polygon_px)
            s.water_source = "auto"
            s.picks_t_s = s.frame_t_s

    def _water_notes(self) -> list[Note]:
        s = self.state
        det = self._water_detection
        if s.water_source == "loaded" and len(s.water_pts) >= 3:
            return [("info", "The water outline (green) is the one saved with the survey.")]
        if det is None:
            return []
        out = []
        if s.water_source == "auto" and det.ok:
            kind = "ok" if det.confidence == "good" else "warn"
            check = ("" if det.confidence == "good" else
                     f"<br><b>Check it carefully:</b> {esc(det.message)}.")
            out.append((kind, "<b>The water was outlined automatically</b> (green). It should cover the "
                              "moving water around the section but not the banks; it need not be exact, "
                              "and too much water is better than too little. Press <b>Confirm</b> to "
                              "use it, or <b>Clear stage</b> and click your own outline." + check))
        elif not det.ok:
            out.append(("info", f"Could not outline the water automatically: {esc(det.message)}. Click "
                                "around the edge of the water and press <b>Confirm</b>, or press "
                                "<b>Skip</b>."))
        if det.flow_agrees is False and s.downstream_pts:
            out.append(("warn", "<b>The water appears to flow the other way</b>, towards the other side "
                                "of the cross-section from your downstream point. Use <b>Move "
                                "downstream point across</b> if it is on the wrong side."))
        return out

    def _stage_chips(self) -> list[tuple[str, str, str]]:
        """The picking stages: (label, colour, "done"/"now"/"todo")."""
        out = []
        for i, stage in enumerate(self._PICK_STAGES):
            colour = self._PICK_COLOURS[stage["attr"]]
            if i < self._pick_stage:
                out.append((f"✓ {stage['label']}", colour, "done"))
            elif i == self._pick_stage:
                out.append((f"{i + 1}. {stage['label']}", colour, "now"))
            else:
                out.append((f"{i + 1}. {stage['label']}", colour, "todo"))
        return out

    def _current_stage(self) -> Optional[dict]:
        return self._PICK_STAGES[self._pick_stage] if self._pick_stage < len(self._PICK_STAGES) else None

    def _stage_points(self, stage: dict) -> list:
        return getattr(self.state, stage["attr"])

    def _pick_wants_water(self) -> bool:
        """True when the water stage has opened on picks it has not looked at yet."""
        stage = self._current_stage()
        return (self._adding_pts is None and stage is not None and stage["attr"] == "water_pts"
                and len(self.state.water_pts) < 3 and self._water_key != self._water_inputs())

    def _pick_status(self) -> PickerStatus:
        """What the picker shows now.

        With every stage confirmed, it also marks the points as belonging to
        the frame on screen.
        """
        s = self.state
        stage = self._current_stage()
        if self._adding_pts is not None:
            n = len(self._adding_pts)
            return PickerStatus(
                stage_notes=[("info", f"<b>Cross-section {len(s.more_sections) + 2}.</b> Click its two "
                                      f"ends, bank to bank, then press <b>Confirm</b> ({n} of 2 clicked).")],
                water_notes=[], can_confirm=n >= 2, show_cancel=True)
        on_water = stage is not None and stage["attr"] == "water_pts"
        det = self._water_detection
        status = PickerStatus(
            stage_notes=[], can_confirm=False,
            water_notes=self._water_notes() if (on_water or stage is None) else [],
            show_detect=on_water,
            show_flip=bool(det and det.flow_agrees is False and s.downstream_pts),
            show_add=stage is None,
            show_remove=stage is None and bool(s.more_sections))
        if stage is None:
            s.picks_t_s = s.frame_t_s
            n_sec = len(s.more_sections) + 1
            if n_sec == 1:
                msg = ("<b>All set.</b> Press <b>Next</b> to continue, or <b>Restart</b> to redo the "
                       "picking. To measure in more than one place, <b>Add another "
                       "cross-section</b>: they are all analysed together.")
            else:
                msg = (f"<b>All set: {n_sec} cross-sections.</b> Press <b>Next</b> to continue, or add "
                       f"another. The one downstream point (blue) serves them all, so it should be "
                       f"downstream of every one.")
            status.stage_notes = [("ok", msg)]
            return status
        n = len(self._stage_points(stage))
        need = stage["min"]
        extra = f", need at least {need}" if n < need else ""
        if on_water and s.water_source == "auto":
            prompt = "Optional: check the water outline found for you, then Confirm."
        else:
            prompt = f"{stage['prompt']} ({n} point{'s' if n != 1 else ''} clicked{extra})"
        if self._stale_from is not None:
            status.stage_notes.append((
                "warn", f"The analysis now starts at {s.frame_t_s:.1f} s, so this is the frame at "
                        f"{s.frame_t_s:.1f} s; the points were placed on the frame at {self._stale_from:.1f} s. "
                        f"Any drone drift in between offsets them. Check each stage and press Confirm, "
                        f"or use Clear / Restart to re-click."))
        status.stage_notes.append(
            ("info", f"<b>Stage {self._pick_stage + 1} of {len(self._PICK_STAGES)}.</b> {prompt}"))
        status.can_confirm = n >= need
        status.show_skip = need == 0
        return status

    def _pick_click(self, x: float, y: float, button: int = 1) -> bool:
        """A click on the frame at (x, y) px; button 3 (right) undoes.

        Returns True when it changed anything.
        """
        s = self.state
        if button == 3:
            self._pick_undo()
            return True
        if self._adding_pts is not None:
            if len(self._adding_pts) < 2:
                self._adding_pts.append((float(x), float(y)))
                s.picks_t_s = s.frame_t_s
            return True
        stage = self._current_stage()
        if stage is None:
            return False
        pts = self._stage_points(stage)
        if stage["attr"] == "water_pts":
            if s.water_source in ("auto", "loaded"):
                pts.clear()      # a click starts a hand-drawn outline afresh
            s.water_source = "manual"
        if stage["max"] is not None and len(pts) >= stage["max"]:
            return False
        pts.append((float(x), float(y)))
        s.picks_t_s = s.frame_t_s   # the frame these points belong to
        return True

    def _pick_undo(self) -> None:
        s = self.state
        if self._adding_pts is not None:
            if self._adding_pts:
                self._adding_pts.pop()
            return
        stage = self._current_stage()
        if stage is None:
            return
        pts = self._stage_points(stage)
        if stage["attr"] == "water_pts" and s.water_source in ("auto", "loaded"):
            pts.clear()          # one undo removes the whole automatic outline
            s.water_source = None
        elif pts:
            pts.pop()

    def _pick_clear(self) -> None:
        if self._adding_pts is not None:
            self._adding_pts.clear()
            return
        stage = self._current_stage()
        if stage is None:
            return
        self._stage_points(stage).clear()
        if stage["attr"] == "water_pts":
            self.state.water_source = None

    def _pick_confirm(self) -> None:
        """Confirm the stage in hand (Skip, for the optional one), or the section being added."""
        s = self.state
        if self._adding_pts is not None:
            if len(self._adding_pts) == 2:
                s.more_sections.append({"name": None, "pts": list(self._adding_pts),
                                        "bathymetry_csv": None, "extra": {}})
                self._adding_pts = None
            return
        s.picks_t_s = s.frame_t_s
        self._pick_stage += 1

    def _pick_restart(self) -> None:
        s = self.state
        for stage in self._PICK_STAGES:
            self._stage_points(stage).clear()
        s.more_sections.clear()
        self._adding_pts = None
        s.extra_water_polys = []
        s.water_source = None
        s.picks_t_s = None
        self._pick_stage = 0
        self._water_key = None
        self._water_detection = None
        self._stale_from = None

    def _pick_redetect(self) -> None:
        """Look for the water again, replacing the outline in hand."""
        self._pick_drop_water()
        self._detect_water()

    def _pick_drop_water(self) -> None:
        """Clear the water outline, before looking for it again."""
        self.state.water_pts.clear()
        self.state.water_source = None

    def _pick_flip(self) -> None:
        """Mirror the downstream point across the line of the section."""
        s = self.state
        h, w = s.frame_bgr.shape[:2]
        a, b = (np.asarray(p, float) for p in s.section_pts)
        u = (b - a) / max(float(np.linalg.norm(b - a)), 1e-9)
        n = np.array([-u[1], u[0]])
        p = np.asarray(s.downstream_pts[0], float)
        q = p - 2.0 * float(np.dot(p - a, n)) * n
        q = np.clip(q, [0.0, 0.0], [w - 1.0, h - 1.0])
        s.downstream_pts[:] = [(float(q[0]), float(q[1]))]
        if self._water_detection is not None:
            self._water_detection.flow_agrees = True
        self._water_key = self._water_inputs()

    def _pick_add(self) -> None:
        self._adding_pts = []

    def _pick_remove(self) -> None:
        if self.state.more_sections:
            self.state.more_sections.pop()

    def _pick_cancel(self) -> None:
        self._adding_pts = None

    # ------------------------------------------------------------------ #
    # step 4 -- settings
    # ------------------------------------------------------------------ #
    def _set_methods(self, method: str, compare) -> None:
        """The method reported, and those run beside it; never itself as well."""
        s = self.state
        s.method = method
        s.compare = [m for m in METHODS if m in set(compare) and m != method]

    def _set_section_name(self, k: int, name: str) -> None:
        name = name.strip() or None
        if k == 0:
            self.state.section_name = name
        else:
            self.state.more_sections[k - 1]["name"] = name

    def _set_bathymetry(self, k: int, path: Optional[str]) -> None:
        """The depths of cross-section ``k`` (0 the first); None for none.

        Either way they replace any depths a reopened survey listed for it.
        """
        self._sections()[k]["extra"].pop("depths_m", None)
        if k == 0:
            self.state.bathymetry_csv = path
        else:
            self.state.more_sections[k - 1]["bathymetry_csv"] = path

    def _bathymetry_rows(self) -> list[tuple[str, Optional[str]]]:
        """Each cross-section and where its depths are from: ("1. name", source or None)."""
        def source(sec: dict) -> Optional[str]:
            if sec["bathymetry_csv"]:
                return Path(sec["bathymetry_csv"]).name
            return "depths listed in the survey file" if self._has_depths(sec) else None

        return [(f"{k + 1}. {sec['name']}", source(sec)) for k, sec in enumerate(self._sections())]

    @staticmethod
    def _has_depths(sec: dict) -> bool:
        """Whether a cross-section (of :meth:`_sections`) can give a discharge."""
        return bool(sec["bathymetry_csv"] or sec["extra"].get("depths_m"))

    # ------------------------------------------------------------------ #
    # step 5 -- run
    # ------------------------------------------------------------------ #
    def _build_config(self) -> Config:
        s = self.state
        if not s.video_path:
            raise ConfigError("no video has been loaded (step 1)")
        manual = s.scale_mode == "manual"
        water = ([s.water_pts] if len(s.water_pts) >= 3 else []) + list(s.extra_water_polys)
        secs = self._sections()
        sections = None
        if len(secs) > 1:
            sections = []
            for sec in secs:
                pts = sec["pts"]
                sections.append({
                    "name": sec["name"],
                    "start_px": pts[0] if len(pts) == 2 else None,
                    "end_px": pts[1] if len(pts) == 2 else None,
                    "bathymetry_csv": sec["bathymetry_csv"] if s.discharge_enabled else None,
                })
        raw = survey_dict(
            s.video_path,
            start_s=s.start_s,
            duration_s=s.duration_s,
            frame_step=s.frame_step or VideoConfig.frame_step,
            fps_override=s.fps_override,
            m_per_px=s.m_per_px if manual else None,
            altitude_m=None if manual else s.altitude_m,
            hfov_deg=None if manual else s.hfov_deg,
            start_px=s.section_pts[0] if len(s.section_pts) == 2 else None,
            end_px=s.section_pts[1] if len(s.section_pts) == 2 else None,
            n_stations=s.n_stations,
            edge_trim=s.edge_trim,
            name=s.section_name or Path(s.video_path).stem,
            downstream_px=s.downstream_pts[0] if s.downstream_pts else None,
            stabilise=s.stabilise,
            water_mask_px=water or None,
            search_line_length_m=s.search_line_length_m,
            window_px=s.window_px,
            velocity_range_ms=s.velocity_range,
            bathymetry_csv=s.bathymetry_csv if s.discharge_enabled and sections is None else None,
            alpha=s.alpha,
            bank_coefficient=s.bank_coefficient,
            out_dir=self._out_dir(),
            sections=sections,
            method=s.method,
            compare=s.compare,
            estimator=s.estimator,
            ia_size_m=s.ia_size_m,
        )
        raw["output"]["pdf_report"] = bool(s.pdf_report)
        for entry, sec in zip(raw.get("sections", []), secs):
            # What a reopened survey gave each section that the wizard has no
            # control for: its own station count, downstream point, depths...
            for key, value in sec["extra"].items():
                if key == "depths_m" and not s.discharge_enabled:
                    continue
                entry.setdefault(key, copy.deepcopy(value))
        if s.base_raw:
            raw = merge_survey(s.base_raw, raw)
        # Several cross-sections have theirs in `sections`, above.  Set either
        # way: a file's depths would be used in place of a CSV chosen here.
        depths = secs[0]["extra"].get("depths_m") if sections is None else None
        raw["discharge"]["depths_m"] = copy.deepcopy(depths)
        if depths:
            raw["discharge"]["enabled"] = s.discharge_enabled
        return Config.from_dict(raw)

    def _recap_rows(self, cfg: Config) -> list[tuple[str, str]]:
        """The survey about to run, for review: (what, HTML value)."""
        s = self.state
        width_px = float(np.hypot(*(np.array(s.section_pts[0]) - np.array(s.section_pts[1]))))
        m = self._resolved_m_per_px()
        if s.scale_mode == "flight":
            preset = camera(s.camera_key or "")
            scale_how = (f"{s.altitude_m:g} m altitude, "
                         + (f"{esc(preset.label)} ({s.hfov_deg:g}° HFOV)" if preset else f"{s.hfov_deg:g}° HFOV"))
        else:
            scale_how = "entered directly"
        water = {"auto": "detected automatically", "manual": "drawn by hand",
                 "loaded": "from the reopened survey"}.get(s.water_source or "", "none")
        secs = self._sections()
        if len(secs) > 1:
            parts = []
            for sec in secs:
                px = float(np.hypot(*np.subtract(sec["pts"][1], sec["pts"][0])))
                parts.append(f"{esc(sec['name'])} {px * m:.1f} m")
            section_row = ("Cross-sections", f"{len(secs)}: " + ", ".join(parts)
                           + " <span class='rivelo-help'>(analysed together)</span>")
        else:
            section_row = ("Cross-section", f"{width_px * m:.1f} m ({width_px:.0f} px)")
        if s.discharge_enabled and len(secs) > 1:
            n_q = sum(map(self._has_depths, secs))
            discharge_row = ("Discharge", f"on, at {n_q} of {len(secs)} cross-sections")
        else:
            discharge_row = ("Discharge", "on" if s.discharge_enabled else "off")
        return [
            ("Video", esc(Path(s.video_path).name)),
            ("Ground resolution", f"{m:.4f} m/pixel <span class='rivelo-help'>({scale_how})</span>"),
            ("Frame rate", (f"{self._fps():.3f} fps" if self._fps() else "unknown")
             + (" (entered)" if s.fps_override else "")),
            ("Analysis window", f"{s.start_s:.1f} s → {s.start_s + s.duration_s:.1f} s"),
            section_row,
            ("Stations", str(s.n_stations) + (" at each" if len(secs) > 1 else "")),
            ("Expected velocity range", f"{s.velocity_range[0]:.1f} to {s.velocity_range[1]:.1f} m/s"),
            ("Velocity method", METHOD_LABELS[s.method]
             + (" (FFT angle)" if s.method == "stiv" and s.estimator == "fft" else "")
             + (f" <span class='rivelo-help'>compared with "
                f"{', '.join(METHOD_LABELS[m] for m in s.compare)}</span>" if s.compare else "")),
            ("Drone-motion compensation", "on" if s.stabilise else "off"),
            ("Water outline", water if len(s.water_pts) >= 3 or s.extra_water_polys
             else "found when the analysis runs (auto, from the survey file)"
             if self._water_at_run() else "none"),
            discharge_row,
            ("PDF report", "yes" if s.pdf_report else "no"),
            ("Results folder", f"<code>{esc(self._out_dir())}</code>"),
        ]

    @staticmethod
    def _run_notes(cfg: Config) -> list[Note]:
        """What to know before running: a previous run about to be replaced."""
        from .report import MANIFEST

        if (Path(cfg.output.out_dir) / MANIFEST).is_file():
            return [("warn", "That results folder already holds a previous run, which this run will "
                             "replace. Change the folder in step 4 to keep both.")]
        return []

    @staticmethod
    def _running_note(cfg: Config) -> str:
        return ("<b>Running the analysis&hellip;</b> reading the video and building a space-time "
                "image at every station"
                + (f" of all {len(cfg.sections)} cross-sections" if cfg.sections else "") + ".")

    @staticmethod
    def _analyse(cfg: Config, progress=True):
        """Run the survey and write its outputs: (result, results folder).

        One section's result is kept as it always was; several, as the survey.
        """
        from .analysis import run_survey
        from .report import write_survey_outputs

        survey = run_survey(cfg, progress=progress)
        out_path = write_survey_outputs(survey, cfg)
        return (survey if cfg.sections is not None else survey.results[0]), out_path

    def _finish_run(self, result, out_path: Path) -> None:
        self.state.result = result
        self.state.out_path = out_path
        self.step = 5
        self._furthest = 5

    # ------------------------------------------------------------------ #
    # step 6 -- results
    # ------------------------------------------------------------------ #
    def _results_multi(self) -> bool:
        from .analysis import SurveyResult

        return isinstance(self.state.result, SurveyResult)

    def _results_lead(self) -> str:
        result = self.state.result
        if self._results_multi():
            return (f"{len(result.results)} cross-sections &middot; "
                    f"{result.results[0].duration_s:.0f} s analysed together")
        return (f"{esc(result.config.section.name)} &middot; "
                f"{result.geometry.width_m:.1f} m wide &middot; {result.duration_s:.0f} s analysed")

    def _results_config(self) -> Config:
        """The config the results were run with: the survey's, or the one section's."""
        return self.state.result.config

    def _section_results(self) -> list[tuple[str, object, Path]]:
        """Each cross-section of a survey: (name, result, its results folder)."""
        survey, out = self.state.result, Path(self.state.out_path)
        return [(r.config.section.name, r, out / section_folder(r.config.section.name))
                for r in survey.results]


# --------------------------------------------------------------------------- #
class PickerOverlay:
    """The frame and every point placed on it, drawn on a matplotlib axes.

    Both front ends pick on a matplotlib canvas -- ipympl in a notebook, Qt on
    the desktop -- so the drawing is shared as well as the picking.
    """

    def __init__(self, model: WizardModel, ax):
        from matplotlib.patches import Polygon

        self.model, self.ax = model, ax
        frame = model.state.frame_bgr
        h, w = frame.shape[:2]
        ax.imshow(frame[:, :, ::-1])
        ax.set_xlim(-0.5, w - 0.5)
        ax.set_ylim(h - 0.5, -0.5)
        ax.set_autoscale_on(False)
        ax.set_axis_off()
        style = dict(markersize=7, markeredgecolor="white", markeredgewidth=1.3, lw=2)
        self.lines = {stage["attr"]: ax.plot([], [], "o-", color=model._PICK_COLOURS[stage["attr"]], **style)[0]
                      for stage in model._PICK_STAGES}
        self.water_fill = Polygon(np.zeros((3, 2)), closed=True, facecolor=GREEN, edgecolor="none",
                                  alpha=0.25, visible=False)
        ax.add_patch(self.water_fill)
        self.more_line = ax.plot([], [], "o-", color=ORANGE, **style)[0]
        self.adding_line = ax.plot([], [], "o--", color=ORANGE, **style)[0]
        self.numbers: list = []

    @staticmethod
    def figsize(frame: np.ndarray) -> tuple[float, float]:
        """A figure the frame's own shape, at most 7 x 6 inches: no bands, nothing cut off."""
        h, w = frame.shape[:2]
        fig_w, fig_h = 7.0, 7.0 * h / w
        if fig_h > 6.0:
            fig_w, fig_h = 6.0 * w / h, 6.0
        return fig_w, fig_h

    def redraw(self) -> None:
        model, s, ax = self.model, self.model.state, self.ax
        for stage in model._PICK_STAGES:
            pts = getattr(s, stage["attr"])
            arr = np.array(pts) if pts else np.empty((0, 2))
            xs = list(arr[:, 0]) if len(arr) else []
            ys = list(arr[:, 1]) if len(arr) else []
            if stage["attr"] == "water_pts" and len(pts) >= 3:
                xs = xs + [xs[0]]
                ys = ys + [ys[0]]
            self.lines[stage["attr"]].set_data(xs, ys)
        # An automatic outline has dozens of vertices; draw it as an area.
        water = s.water_pts
        self.lines["water_pts"].set_marker("o" if s.water_source != "auto" else "")
        if len(water) >= 3:
            self.water_fill.set_xy(np.array(water))
            self.water_fill.set_visible(True)
        else:
            self.water_fill.set_visible(False)
        # The further cross-sections, and the one being added; numbered once
        # there is more than one.
        xs, ys = [], []
        for sec in s.more_sections:
            (x0, y0), (x1, y1) = sec["pts"]
            xs += [x0, x1, np.nan]
            ys += [y0, y1, np.nan]
        self.more_line.set_data(xs, ys)
        adding = model._adding_pts or []
        self.adding_line.set_data([p[0] for p in adding], [p[1] for p in adding])
        for t in self.numbers:
            t.remove()
        self.numbers.clear()
        if s.more_sections or model._adding_pts:
            ends = [s.section_pts] + [sec["pts"] for sec in s.more_sections] + [adding]
            for k, pts in enumerate(ends, start=1):
                if pts:
                    self.numbers.append(ax.annotate(
                        str(k), pts[0], xytext=(-9, 9), textcoords="offset points",
                        ha="right", va="bottom", color="white", fontsize=10, weight="bold",
                        bbox=dict(boxstyle="circle,pad=0.25", fc=ORANGE, ec="white", lw=1)))
        ax.figure.canvas.draw_idle()
