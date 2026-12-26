"""The desktop wizard's screens for steps 1, 2, 4 and 5: video, scale, settings, review.

Each is built afresh from the wizard model whenever it is shown, as the
notebook builds its steps, and writes what the user changes straight back to
the model.  The picker (step 3) and the results (step 6) have modules of their
own.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import METHOD_LABELS, METHODS, ConfigError
from ..wizard_model import ESTIMATOR_OPTIONS, METHOD_NOTES, METHOD_OPTIONS, esc, fmt_opt, parse_float, parse_positive
from .widgets import (
    Callout,
    Card,
    FitImage,
    NotesView,
    Segmented,
    Tiles,
    bgr_to_pixmap,
    clear_layout,
    heading,
    help_label,
    rich_label,
)

if TYPE_CHECKING:  # pragma: no cover
    from .window import MainWindow


def page_layout() -> tuple[QWidget, QVBoxLayout]:
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(0, 0, 4, 0)
    lay.setSpacing(12)
    return page, lay


def hrow(*widgets, stretch: bool = True) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    for w in widgets:
        row.addWidget(w)
    if stretch:
        row.addStretch(1)
    return row


def form() -> QFormLayout:
    f = QFormLayout()
    f.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    f.setHorizontalSpacing(12)
    return f


def wrap(layout) -> QWidget:
    w = QWidget()
    layout.setContentsMargins(0, 0, 0, 0)
    w.setLayout(layout)
    return w


def line_edit(value: str, placeholder: str, width: int = 220) -> QLineEdit:
    box = QLineEdit(value)
    box.setPlaceholderText(placeholder)
    box.setMaximumWidth(width)
    return box


# --------------------------------------------------------------------------- #
# step 1 -- the video
# --------------------------------------------------------------------------- #
def video_page(win: "MainWindow") -> QWidget:
    s = win.model.state
    page, lay = page_layout()
    lay.addWidget(heading("1. Choose a video",
                          "A steady, straight-down (nadir) drone hover over the river works best."))
    mode = Segmented([("Use my own video", "own"), ("Reopen a saved survey", "reopen"),
                      ("Try the demo river", "demo")], win.video_mode)
    lay.addWidget(mode)

    choose = QPushButton("Choose a video…")
    choose.setObjectName("primary")
    choose.clicked.connect(win.choose_video)
    own = QWidget()
    own_lay = QVBoxLayout(own)
    own_lay.setContentsMargins(0, 0, 0, 0)
    own_lay.addWidget(Card(
        "Choose a video file", wrap(hrow(choose)),
        help_label("Or drag the video onto this window. If the drone saved a flight log next to the "
                   "video (<code>.SRT</code>, same name), it is picked up automatically and can fill in "
                   "the altitude.")))
    own_lay.addWidget(NotesView(win.status.get("own", [])))

    reopen_btn = QPushButton("Choose a survey file…")
    reopen_btn.setObjectName("primary")
    reopen_btn.clicked.connect(win.choose_survey)
    reopen = QWidget()
    reopen_lay = QVBoxLayout(reopen)
    reopen_lay.setContentsMargins(0, 0, 0, 0)
    reopen_lay.addWidget(Card(
        "Reopen a saved survey", wrap(hrow(reopen_btn)),
        help_label("Every run saves <code>config_used.yaml</code> in its results folder; a survey from "
                   "<code>rivelo init</code> or <code>rivelo pick</code> works too. Everything is filled "
                   "in from the file -- the scale, the clicked points and the settings -- so you can "
                   "change what you need and run again.")))
    reopen_lay.addWidget(NotesView(win.status.get("reopen", [])))

    demo_btn = QPushButton("Generate demo river")
    demo_btn.setObjectName("primary")
    demo_btn.clicked.connect(win.generate_demo)
    demo = QWidget()
    demo_lay = QVBoxLayout(demo)
    demo_lay.setContentsMargins(0, 0, 0, 0)
    demo_lay.addWidget(Card(
        "Try the demo river",
        help_label("Renders a short synthetic river with a <b>known</b> velocity profile and mild "
                   "simulated drone drift &mdash; a safe way to learn the workflow, and to check "
                   "Rivelo works on this computer, before using real footage. The scale and "
                   "cross-section are filled in for you in the next steps, but you can still edit them."),
        wrap(hrow(demo_btn))))
    demo_lay.addWidget(NotesView(win.status.get("demo", [])))

    panes = {"own": own, "reopen": reopen, "demo": demo}

    def _on_mode(key: str) -> None:
        win.video_mode = key
        for k, pane in panes.items():
            pane.setVisible(k == key)

    mode.changed.connect(_on_mode)
    for pane in panes.values():
        lay.addWidget(pane)
    _on_mode(win.video_mode)

    if s.info is not None:
        info = s.info
        chips = [f"{info.width} × {info.height}",
                 f"{info.fps:.3f} fps" if info.fps > 0 else "frame rate not recorded",
                 f"{info.duration_s:.1f} s"]
        if info.n_frames_total > 0:
            chips.append(f"{info.n_frames_total} frames")
        if s.srt_records:
            chips.append(f"flight log: {esc(Path(s.srt_path).name)}")
        title = QLabel(Path(s.video_path).name)
        title.setObjectName("cardTitle")
        chip_label = QLabel(" · ".join(chips))
        chip_label.setObjectName("chips")
        preview = Card(None, title, chip_label)
        if s.frame_bgr is not None:
            preview.add(FitImage(bgr_to_pixmap(s.frame_bgr), max_width=720))
        lay.addWidget(preview)
    lay.addStretch(1)
    return page


# --------------------------------------------------------------------------- #
# step 2 -- the scale
# --------------------------------------------------------------------------- #
def scale_page(win: "MainWindow") -> QWidget:
    model = win.model
    s = model.state
    info = s.info
    page, lay = page_layout()
    lay.addWidget(heading("2. Set the scale",
                          "How many metres one pixel covers on the water. Every velocity is proportional "
                          "to it, so it is never filled in for you."))

    mode = Segmented([("I know the ground resolution", "manual"),
                      ("Calculate from flight altitude", "flight")], s.scale_mode)
    # Text boxes rather than number boxes, so they can start out blank: the
    # scale has no safe default and must be entered, not accepted.
    m_box = line_edit(fmt_opt(s.m_per_px), "e.g. 0.02")
    alt_box = line_edit(fmt_opt(s.altitude_m), "e.g. 60")
    cam = QComboBox()
    for label, key in model._camera_options():
        cam.addItem(label, key)
    cam.setCurrentIndex(max(0, cam.findData(model._camera_choice())))
    cam.setMaximumWidth(420)
    hfov_box = line_edit(fmt_opt(s.hfov_deg), "e.g. 71.5")
    cam_notes = NotesView()

    manual_form = form()
    manual_form.addRow("Ground resolution (m/pixel)", m_box)
    manual_form.addRow(help_label("The ground distance one pixel covers, e.g. from a measured distance "
                                  "between two marks visible in the frame."))
    manual_w = wrap(manual_form)

    flight_lay = QVBoxLayout()
    flight_lay.setSpacing(8)
    if model._portrait():
        flight_lay.addWidget(Callout(
            "warn", "This video is taller than it is wide (vertical shooting mode). The drone presets "
                    "describe the normal landscape view and do not apply: enter the ground resolution "
                    "directly, or the horizontal field of view of this mode."))

    srt_notes = NotesView()
    srt_msg = NotesView()
    takeoff_box = line_edit(fmt_opt(s.takeoff_height_m), "e.g. 1.5 (0 if at water level)")
    use_btn = QPushButton("Use flight-log altitude")
    takeoff_form = form()
    takeoff_form.addRow("Take-off height above water (m)", takeoff_box)
    takeoff_form.addRow("", wrap(hrow(use_btn)))
    takeoff_w = wrap(takeoff_form)
    if s.srt_records:
        for w in (srt_notes, takeoff_w, srt_msg):
            flight_lay.addWidget(w)

    flight_form = form()
    flight_form.addRow("Altitude above water (m)", alt_box)
    flight_form.addRow("", help_label("Height above the <b>water surface</b>, not the take-off point."))
    flight_form.addRow("Drone / camera", cam)
    flight_form.addRow("Horizontal FOV (degrees)", hfov_box)
    flight_lay.addLayout(flight_form)
    flight_lay.addWidget(cam_notes)
    flight_lay.addWidget(help_label(
        "DJI spec sheets quote the <b>diagonal</b> field of view (e.g. 84&deg;); the scale needs the "
        "<b>horizontal</b> one, which is narrower, so the presets convert it for you. They assume the "
        "normal landscape video mode, which uses the full width of the sensor; digital zoom and cropped "
        "high-frame-rate modes narrow the view. If in doubt, check the scale against a distance you "
        "have measured on the ground."))
    flight_w = wrap(flight_lay)

    resolved = QWidget()
    resolved_lay = QVBoxLayout(resolved)
    resolved_lay.setContentsMargins(0, 4, 0, 0)

    def _update_srt_note() -> None:
        notes, usable = model._srt_notes()
        srt_notes.set_notes(notes)
        takeoff_w.setVisible(usable)

    def _use_srt() -> None:
        altitude, note = model._altitude_from_log(parse_float(takeoff_box.text()))
        if note is None:
            return
        if altitude is not None:
            alt_box.setText(f"{altitude:.2f}")
        srt_msg.set_notes([note])

    def _on_takeoff(text: str) -> None:
        s.takeoff_height_m = parse_float(text)

    def _cam_note() -> None:
        cam_notes.set_notes(model._camera_notes(cam.currentData() or ""))

    def _on_cam(_index: int) -> None:
        from ..cameras import camera

        key = cam.currentData() or ""
        s.camera_key = key or None
        preset = camera(key)
        if preset:
            hfov_box.setText(f"{preset.hfov_deg:.1f}")
        _cam_note()
        if s.srt_records:
            _update_srt_note()

    def _on_hfov(text: str) -> None:
        if not model._fov_matches_preset(cam.currentData() or "", parse_positive(text)):
            cam.setCurrentIndex(cam.findData("custom"))

    def _update_resolved(*_) -> None:
        s.scale_mode = mode.value()
        s.m_per_px = parse_positive(m_box.text())
        s.altitude_m = parse_positive(alt_box.text())
        s.hfov_deg = parse_positive(hfov_box.text())
        manual_w.setVisible(s.scale_mode == "manual")
        flight_w.setVisible(s.scale_mode == "flight")
        clear_layout(resolved_lay)
        tiles = model._scale_tiles()
        if tiles:
            resolved_lay.addWidget(Tiles(tiles))
            resolved_lay.addWidget(rich_label(model._frame_step_table(model._resolved_m_per_px())))
        else:
            resolved_lay.addWidget(Callout("info", model._scale_missing()))
        win.refresh_summary()

    use_btn.clicked.connect(_use_srt)
    takeoff_box.textChanged.connect(_on_takeoff)
    cam.currentIndexChanged.connect(_on_cam)
    hfov_box.textChanged.connect(_on_hfov)
    mode.changed.connect(_update_resolved)
    for box in (m_box, alt_box, hfov_box):
        box.textChanged.connect(_update_resolved)
    _cam_note()
    if s.srt_records:
        _update_srt_note()
    _update_resolved()

    lay.addWidget(Card("Scale", mode, manual_w, flight_w, resolved))

    max_dur = info.duration_s if info.duration_s and info.duration_s > 0 else 3600.0
    start_box = QDoubleSpinBox()
    start_box.setRange(0.0, max_dur)
    start_box.setSingleStep(0.5)
    start_box.setValue(min(s.start_s, max_dur))
    duration_box = QDoubleSpinBox()
    duration_box.setRange(1.0, max_dur)
    duration_box.setSingleStep(1.0)
    duration_box.setValue(min(s.duration_s, max_dur))
    for box in (start_box, duration_box):
        box.setSuffix(" s")
        box.setMaximumWidth(140)

    def _update_time(*_) -> None:
        s.start_s = start_box.value()
        s.duration_s = duration_box.value()
        if s.srt_records:
            _update_srt_note()
        win.refresh_summary()

    start_box.valueChanged.connect(_update_time)
    duration_box.valueChanged.connect(_update_time)
    time_form = form()
    time_form.addRow("Start", start_box)
    time_form.addRow("Duration", duration_box)
    lay.addWidget(Card("Part of the video to analyse",
                       help_label("20&ndash;40 s of steady hover is usually plenty. The cross-section is "
                                  "marked on the frame at the start time in the next step."),
                       wrap(time_form)))

    # Every velocity is proportional to the frame rate.  A file that does not
    # record one (a raw .h264 stream, say) cannot be analysed without it, and
    # one whose container reports the wrong rate needs correcting.
    known = info.fps > 0
    fps_box = line_edit(fmt_opt(s.fps_override), f"{info.fps:.3f} (from the file)" if known else "e.g. 30")
    fps_note = (help_label("Leave blank to use the frame rate the file reports; set it only if the run "
                           "warns that the rate is wrong.") if known else
                Callout("error", "<b>This video does not record its frame rate.</b> Enter the rate it "
                                 "was recorded at -- every velocity is proportional to it."))

    def _update_fps(text: str) -> None:
        s.fps_override = parse_positive(text)
        _update_resolved()            # the frame_step suggestions depend on it

    fps_box.textChanged.connect(_update_fps)
    fps_form = form()
    fps_form.addRow("Frame rate (fps)", fps_box)
    lay.addWidget(Card("Frame rate", fps_note, wrap(fps_form)))
    lay.addStretch(1)
    # For tests and the self-test: the boxes by what they are labelled.
    page.fields = {"m_per_px": m_box, "altitude": alt_box, "camera": cam, "hfov": hfov_box,
                   "takeoff": takeoff_box, "use_log": use_btn, "fps": fps_box, "mode": mode,
                   "start": start_box, "duration": duration_box, "cam_notes": cam_notes}
    return page


# --------------------------------------------------------------------------- #
# step 4 -- settings
# --------------------------------------------------------------------------- #
def settings_page(win: "MainWindow") -> QWidget:
    model = win.model
    s = model.state
    multi = bool(s.more_sections)
    page, lay = page_layout()
    lay.addWidget(heading("4. Analysis settings",
                          "The defaults suit most surveys; adjust them if you know the river."))
    fields: dict = {}

    # -- names, with several cross-sections ---------------------------- #
    bathy_target = QComboBox()
    bathy_note = rich_label()

    def _target_options() -> None:
        keep = max(0, bathy_target.currentIndex())
        bathy_target.blockSignals(True)
        bathy_target.clear()
        for k, (label, _) in enumerate(model._bathymetry_rows()):
            bathy_target.addItem(label, k)
        bathy_target.setCurrentIndex(min(keep, bathy_target.count() - 1))
        bathy_target.blockSignals(False)

    def _bathy_note() -> None:
        if not multi:
            using = s.bathymetry_csv or model._bathymetry_rows()[0][1]
            bathy_note.setText(f"<span>Using <code>{esc(using)}</code></span>" if using else "")
            bathy_note.setVisible(bool(using))
            return
        rows = "".join(
            f"<tr><td style='padding-right:14px'>{esc(label)}</td><td>"
            + (f"<code>{esc(name)}</code>" if name else "<i>none: velocities only</i>")
            + "</td></tr>"
            for label, name in model._bathymetry_rows())
        bathy_note.setText(f"<table cellspacing='0' cellpadding='2'>{rows}</table>")

    if multi:
        names_form = form()
        fields["names"] = []
        for k, sec in enumerate(model._sections()):
            box = QLineEdit(sec["name"])
            box.setMaximumWidth(260)

            def _on_name(text: str, k=k) -> None:
                model._set_section_name(k, text)
                _target_options()
                _bathy_note()
                win.refresh_summary()

            box.textChanged.connect(_on_name)
            names_form.addRow(f"Cross-section {k + 1}", box)
            fields["names"].append(box)
        lay.addWidget(Card("Cross-sections",
                           help_label("All are analysed together, in one pass over the video. Each name "
                                      "also names the folder its results go in."),
                           wrap(names_form)))

    # -- measurement --------------------------------------------------- #
    stations = QSpinBox()
    stations.setRange(5, 100)
    stations.setValue(s.n_stations)
    v_lo, v_hi = QDoubleSpinBox(), QDoubleSpinBox()
    for box, value in ((v_lo, s.velocity_range[0]), (v_hi, s.velocity_range[1])):
        box.setRange(-2.0, 10.0)
        box.setSingleStep(0.1)
        box.setDecimals(1)
        box.setSuffix(" m/s")
        box.setValue(value)
    frame_step = QSpinBox()
    frame_step.setRange(0, 100)
    frame_step.setSpecialValueText("auto (1)")
    frame_step.setValue(s.frame_step or 0)
    window_px = QSpinBox()
    window_px.setRange(11, 81)
    window_px.setSingleStep(2)
    window_px.setValue(s.window_px)
    edge_trim = QDoubleSpinBox()
    edge_trim.setRange(0.0, 0.4)
    edge_trim.setSingleStep(0.01)
    edge_trim.setValue(s.edge_trim)
    estimator = QComboBox()
    for label, key in ESTIMATOR_OPTIONS:
        estimator.addItem(label, key)
    estimator.setCurrentIndex(max(0, estimator.findData(s.estimator)))
    ia_box = line_edit(f"{s.ia_size_m:g}" if s.ia_size_m else "", "auto (the station spacing)")
    for w in (stations, frame_step, window_px, edge_trim):
        w.setMaximumWidth(140)

    def _sync(*_) -> None:
        if window_px.value() % 2 == 0:              # the window must be odd
            window_px.setValue(window_px.value() + 1)
            return
        lo, hi = v_lo.value(), v_hi.value()
        s.n_stations = stations.value()
        s.velocity_range = (min(lo, hi), max(lo, hi))
        s.frame_step = frame_step.value() or None
        s.window_px = window_px.value()
        s.edge_trim = edge_trim.value()
        s.estimator = estimator.currentData()
        s.ia_size_m = parse_positive(ia_box.text())
        win.refresh_summary()

    for w in (stations, v_lo, v_hi, frame_step, window_px, edge_trim):
        w.valueChanged.connect(_sync)
    estimator.currentIndexChanged.connect(_sync)
    ia_box.textChanged.connect(_sync)

    v_row = QHBoxLayout()
    v_row.addWidget(v_lo)
    v_row.addWidget(QLabel("to"))
    v_row.addWidget(v_hi)
    v_row.addStretch(1)
    measure_form = form()
    measure_form.addRow("Stations", stations)
    measure_form.addRow("Expected velocity", wrap(v_row))

    adv_toggle = QToolButton()
    adv_toggle.setText("Advanced (optional)")
    adv_toggle.setCheckable(True)
    adv_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    adv_toggle.setArrowType(Qt.RightArrow)
    adv_toggle.setAutoRaise(True)
    adv_form = form()
    adv_form.addRow(help_label(
        "Frame step: analyse every n-th frame (step 2 suggested values for your scale). Window size: the "
        "patch the streak angle is measured over. Edge trim: the fraction of the section skipped at each "
        "bank. STIV angle: how the streak angle is read from each space-time image; the Fourier spectrum "
        "copes better with noisy images. LS-PIV area: the side of the square of water each LS-PIV station "
        "correlates."))
    adv_form.addRow("Frame step", frame_step)
    adv_form.addRow("Window size (px)", window_px)
    adv_form.addRow("Edge trim", edge_trim)
    adv_form.addRow("STIV angle from", estimator)
    adv_form.addRow("LS-PIV area (m)", ia_box)
    advanced = wrap(adv_form)
    advanced.setVisible(False)

    def _toggle_advanced(on: bool) -> None:
        advanced.setVisible(on)
        adv_toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    adv_toggle.toggled.connect(_toggle_advanced)
    lay.addWidget(Card(
        "Measurement",
        help_label("Stations are the points across the section where velocity is measured"
                   + (" (the same number at every section)" if multi else "")
                   + ". The expected velocity range bounds the search: make it generous, but not absurd."),
        wrap(measure_form), adv_toggle, advanced))

    # -- velocity method ----------------------------------------------- #
    method = QComboBox()
    for label, key in METHOD_OPTIONS:
        method.addItem(label, key)
    method.setCurrentIndex(max(0, method.findData(s.method)))
    method.setMaximumWidth(360)
    compare = {m: QCheckBox(METHOD_LABELS[m]) for m in METHODS}
    for m, box in compare.items():
        box.setChecked(m in s.compare)
    method_note = help_label("")

    def _sync_methods(*_) -> None:
        chosen = method.currentData()
        for m, box in compare.items():
            box.setEnabled(m != chosen)
            if m == chosen and box.isChecked():
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
        model._set_methods(chosen, [m for m, box in compare.items() if box.isChecked()])
        method_note.setText(METHOD_NOTES[s.method])
        win.refresh_summary()

    method.currentIndexChanged.connect(_sync_methods)
    for box in compare.values():
        box.toggled.connect(_sync_methods)
    _sync_methods()
    method_form = form()
    method_form.addRow("Report", method)
    compare_row = QHBoxLayout()
    for box in compare.values():
        compare_row.addWidget(box)
    compare_row.addStretch(1)
    method_form.addRow("Also run, to compare", wrap(compare_row))
    lay.addWidget(Card(
        "Velocity method", wrap(method_form), method_note,
        help_label("Methods run to compare are measured in the same pass over the video and shown beside "
                   "the reported one, each with its own discharge; only the reported one is in the "
                   "headline numbers.")))

    # -- camera motion ------------------------------------------------- #
    stabilise = QCheckBox("Compensate for drone motion (leave on unless the camera was on a fixed mount)")
    stabilise.setChecked(s.stabilise)

    def _on_stabilise(on: bool) -> None:
        s.stabilise = on
        win.refresh_summary()

    stabilise.toggled.connect(_on_stabilise)
    lay.addWidget(Card("Camera motion", stabilise))

    # -- discharge ----------------------------------------------------- #
    discharge = QCheckBox("Also compute discharge (needs a depth / bathymetry file)")
    discharge.setChecked(s.discharge_enabled)
    choose_csv = QPushButton("Choose a bathymetry CSV…")
    no_depths = QPushButton("No depths for this section")
    alpha = QDoubleSpinBox()
    alpha.setRange(0.5, 1.2)
    alpha.setSingleStep(0.01)
    alpha.setValue(s.alpha)
    bank = QDoubleSpinBox()
    bank.setRange(0.0, 1.0)
    bank.setSingleStep(0.05)
    bank.setValue(s.bank_coefficient)
    for w in (alpha, bank):
        w.setMaximumWidth(140)

    def _target() -> int:
        return bathy_target.currentData() if multi else 0

    def _choose_csv() -> None:
        path, _ = QFileDialog.getOpenFileName(win, "Choose a bathymetry CSV", win.last_dir(),
                                              "CSV files (*.csv *.CSV);;All files (*)")
        if path:
            win.remember_dir(path)
            model._set_bathymetry(_target(), path)
            _bathy_note()
            win.refresh_summary()

    def _no_depths() -> None:
        model._set_bathymetry(_target(), None)
        _bathy_note()
        win.refresh_summary()

    def _on_coeffs(*_) -> None:
        s.alpha, s.bank_coefficient = alpha.value(), bank.value()

    choose_csv.clicked.connect(_choose_csv)
    no_depths.clicked.connect(_no_depths)
    alpha.valueChanged.connect(_on_coeffs)
    bank.valueChanged.connect(_on_coeffs)

    dis_lay = QVBoxLayout()
    if multi:
        _target_options()
        dis_lay.addWidget(help_label("Each cross-section has its own depths. Pick the section, then choose "
                                     "its CSV; sections without depths report velocities only."))
        target_form = form()
        target_form.addRow("Depths for", bathy_target)
        dis_lay.addWidget(wrap(target_form))
        dis_lay.addLayout(hrow(choose_csv, no_depths))
    else:
        dis_lay.addLayout(hrow(choose_csv))
    dis_lay.addWidget(help_label("Bathymetry CSV columns: <code>distance_m</code>, <code>depth_m</code>."))
    dis_lay.addWidget(bathy_note)
    coeff_form = form()
    coeff_form.addRow("Velocity index (alpha)", alpha)
    coeff_form.addRow("Bank coefficient", bank)
    dis_lay.addWidget(wrap(coeff_form))
    dis_lay.addWidget(help_label("alpha converts surface to depth-averaged velocity (0.85 is the usual value "
                                 "for natural channels)."))
    discharge_box = wrap(dis_lay)
    discharge_box.setVisible(s.discharge_enabled)
    _bathy_note()

    def _on_discharge(on: bool) -> None:
        s.discharge_enabled = on
        discharge_box.setVisible(on)
        win.refresh_summary()

    discharge.toggled.connect(_on_discharge)
    lay.addWidget(Card("Discharge", discharge, discharge_box))

    # -- output -------------------------------------------------------- #
    out_box = QLineEdit(model._out_dir())
    browse = QPushButton("Choose…")
    pdf = QCheckBox("Also write a PDF report (report.pdf)")
    pdf.setChecked(s.pdf_report)

    def _on_out(text: str) -> None:
        # Only an edit here is a choice that outlives this survey; the folder
        # shown until then follows the video, and an emptied box returns to it.
        s.out_dir = text.strip() or None
        win.refresh_summary()

    def _browse() -> None:
        # Into a folder of its own inside the one chosen, named as before --
        # unless the one chosen is a results folder already.
        start = str(Path(model._out_dir()).parent)
        folder = QFileDialog.getExistingDirectory(win, "Save the results in", start)
        if folder:
            out_box.setText(str(Path(folder) / Path(model._out_dir()).name)
                            if not Path(folder).name.endswith("_output") else folder)

    def _on_pdf(on: bool) -> None:
        s.pdf_report = on

    out_box.textChanged.connect(_on_out)
    browse.clicked.connect(_browse)
    pdf.toggled.connect(_on_pdf)
    out_row = QHBoxLayout()
    out_row.addWidget(out_box, 1)
    out_row.addWidget(browse)
    out_form = form()
    out_form.addRow("Save results to", wrap(out_row))
    lay.addWidget(Card(
        "Output", wrap(out_form), pdf,
        help_label("The PDF holds the summary, every figure, the station table and these settings in one "
                   "document, to keep or hand in. Running again into the same folder replaces the results "
                   "already there.")))
    lay.addStretch(1)
    fields.update({"stations": stations, "v_lo": v_lo, "v_hi": v_hi, "frame_step": frame_step,
                   "window_px": window_px, "edge_trim": edge_trim, "estimator": estimator, "ia": ia_box,
                   "method": method, "compare": compare, "stabilise": stabilise, "discharge": discharge,
                   "bathy_target": bathy_target, "out_dir": out_box, "pdf": pdf, "alpha": alpha, "bank": bank})
    page.fields = fields
    return page


# --------------------------------------------------------------------------- #
# step 5 -- review, and the analysis running
# --------------------------------------------------------------------------- #
def review_page(win: "MainWindow") -> QWidget:
    model = win.model
    page, lay = page_layout()
    lay.addWidget(heading("5. Review and run", "Check the survey, then press <b>Run analysis</b>."))
    try:
        cfg = model._build_config()
    except ConfigError as exc:
        lay.addWidget(Callout("error", f"Configuration problem: {esc(exc)}"))
    else:
        recap = "".join(f"<tr><td class='k'>{k}</td><td><b>{v}</b></td></tr>" for k, v in model._recap_rows(cfg))
        lay.addWidget(Card("Survey", rich_label(f"<table class='rivelo-table'>{recap}</table>", selectable=True)))
        lay.addWidget(NotesView(model._run_notes(cfg)))
    lay.addWidget(Callout("info", "A full-length clip can take a minute or two; progress appears here, and "
                                  "you can stop it. Nothing is written until the analysis finishes."))
    if win.last_log:
        log = QPlainTextEdit(win.last_log)
        log.setReadOnly(True)
        log.setMinimumHeight(160)
        lay.addWidget(Card("Log of the last run", log))
    lay.addStretch(1)
    return page


class RunningPage(QWidget):
    """Step 5 while the analysis runs: progress, the log, and Stop."""

    def __init__(self, note: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 4, 0)
        lay.setSpacing(12)
        lay.addWidget(heading("5. Review and run", "Analysing&hellip;"))
        lay.addWidget(Callout("info", note))
        self.phase = QLabel("Reading the video…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.stop = QPushButton("Stop the analysis")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(180)
        self.log.setPlaceholderText("Messages from the analysis appear here.")
        lay.addWidget(Card(None, self.phase, self.bar, wrap(hrow(self.stop))))
        lay.addWidget(Card("Log", self.log))
        lay.addStretch(1)

    def on_progress(self, done: int, total: int) -> None:
        if total <= 0:
            return
        if done >= total:
            self.bar.setRange(0, 0)
            self.phase.setText("Measuring the velocities and writing the results…")
            self.stop.setEnabled(False)
            self.stop.setText("Too late to stop: writing the results")
        else:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            self.phase.setText(f"Reading the video: frame {done} of {total}")

    def on_log(self, line: str) -> None:
        self.log.appendPlainText(line)

    def stopping(self) -> None:
        self.stop.setEnabled(False)
        self.stop.setText("Stopping…")
