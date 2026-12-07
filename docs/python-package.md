# The Python package and command line

[← Back to the README](../README.md)

The `rivelo` Python package holds every method, and the `rivelo` command runs
them from a terminal. Use it to script surveys, process batches, work with
oblique views and ground control points, or call the analysis from your own
code. The [notebook wizard](notebook.md) and the [desktop app](desktop-app.md)
are built on this package and write the same results.

- [Install](#install)
- [Check it works](#check-it-works)
- [A survey from start to finish](#a-survey-from-start-to-finish)
  - [1. Look at the video](#1-look-at-the-video)
  - [2. Define the survey](#2-define-the-survey)
  - [Several cross-sections](#several-cross-sections)
  - [3. Run](#3-run)
- [Choosing a velocity method](#choosing-a-velocity-method)
- [Outputs](#outputs)
- [Re-analysing an iPhone survey](#re-analysing-an-iphone-survey)
- [Library use](#library-use)
- [Development](#development)

---

## Install

From GitHub:

```bash
pip install "rivelo @ git+https://github.com/simreaney/Rivelo.git"
```

or from a clone of the repository:

```bash
pip install -e .            # or: pip install -e '.[test,gui]'
```

Rivelo needs Python 3.10 or later, with numpy, scipy, opencv-python-headless,
matplotlib, pandas, PyYAML and tqdm, which pip installs for you. The optional
extras are:

| Extra | Adds |
|---|---|
| `gui` | PyQt5, for the click-on-a-frame picker in `rivelo pick` |
| `widgets` | the notebook wizard, for a Jupyter you already have (Colab, JupyterHub, VS Code) |
| `notebook` | the notebook wizard plus JupyterLab to run it in |
| `desktop` | the [desktop app](desktop-app.md) |
| `test` | pytest |

OpenCV is the *headless* build. Nothing in Rivelo opens an OpenCV window (the
point picker is a matplotlib window), and the headless wheel avoids clashing
with the Qt libraries a GUI brings in. If something else in your environment
needs the full `opencv-python`, keep just one of the two: both install the same
`cv2` module and overwrite each other.

## Check it works

```bash
rivelo demo
```

renders a synthetic river with a known parabolic velocity profile, including
simulated drone drift, sway and yaw, analyses it, and reports the error against
the known answer. Expect about **0.6% relative RMSE**:

```
stations       19/21 clean, 2 failed (2 interpolated)
surface U      mean 0.783  median 0.902  max 1.209 m/s
stabilisation: 1200 features, median residual 0.24 px, max frame shift 59.2 px,
               0/299 frames fell back to the previous transform, 18 feature top-up(s)

  RMSE           : 0.0033 m/s
  bias           : +0.0015 m/s
  relative RMSE  : 0.6 %
```

The relative RMSE is taken over the stations moving faster than 0.15 m/s, since
a relative error is meaningless where the true velocity approaches zero; the
run prints how many stations that was. `rivelo demo --compare lspiv,ptv` tests
every method against the same river.

---

## A survey from start to finish

```bash
rivelo info flight.mp4 --camera mini-4-pro --altitude-m 60   # 1. check the footage and scale
rivelo pick flight.mp4 -o survey.yaml                         # 2. click the cross-section
rivelo run survey.yaml                                        # 3. analyse, plot, tabulate
```

### 1. Look at the video

```bash
rivelo info flight.mp4 --camera mini-4-pro --altitude-m 60
```

reports the resolution and frame rate, converts the flight height into a ground
resolution, and suggests a `frame_step` for the velocity you expect.

**The camera.** `--camera` takes a DJI drone and fills in its *horizontal* field
of view; `rivelo cameras` lists the ones it knows (Mini 2 to Mini 5 Pro, Air
2S/3/3S, Mavic Pro, Mavic 2 Pro, Mavic 3, Phantom 4 Pro). For any other camera
give `--hfov-deg`: the horizontal field of view, not the diagonal one most spec
sheets quote (see [Get the scale right](good-numbers.md#get-the-scale-right)).

Give neither, and the drone is read from the video file when it names one. The
Mini 4 Pro, Mini 5 Pro, Air 3, Air 3S and Mavic 3 record it in a metadata track;
older DJIs (the Air 2S among them) mostly do not, and editing software usually
strips it. The output says which drone was found and where, and a `--camera`
that disagrees with the file is warned about.

**The height.** If the drone saved its flight log beside the video (`.SRT`,
same name; "video captions" in the DJI app), `rivelo info` reports the height it
recorded. That is the height above the **take-off point**, not above the water,
so it is used only when you say how far the take-off point was above the water
surface (`0` if you took off at water level):

```bash
rivelo info flight.mp4 --camera mini-4-pro --takeoff-height 1.5
```

When the log shows the camera was zoomed, you are told the narrower field of
view to use instead of the preset. The log's focal length also says which lenses
could have recorded it, since zoom only ever lengthens it. The Air 2S's 22 mm
lens is the widest of the presets (all the others are 24 mm or longer), so a log
reading about 22 mm suggests `--camera air-2s`, and a `--camera` whose lens is
longer than the log shows is warned about.

`--altitude-m` and `--takeoff-height` are alternatives, as are `--camera` and
`--hfov-deg`. `rivelo init` and `rivelo pick` take the same options and write
the scale into the survey, with a comment saying where each number came from.

### 2. Define the survey

```bash
rivelo pick flight.mp4 -o survey.yaml
```

opens a frame and asks you to click the two ends of the cross-section, then a
point downstream (which fixes the flow direction).

The water is then outlined automatically, from what still moves once the
drone's drift is taken out, and shown on the frame. Press enter to accept it,
or `n` to turn it down and click the outline yourself (or press enter at once to
go without one). If no outline can be found (still water, say) the terminal
says why and asks you to click it. It also warns when the water seems to flow
away from your downstream point. `--no-auto-water` goes straight to clicking.

`-t SECONDS` shows a later frame, and that time also becomes `video.start_s`,
since drift is measured from the first analysed frame.

**The scale must be filled in.** Unless the scale options above are given, the
survey it writes leaves the scale as `m_per_px: null` (with `--gcps`, the world
coordinates of the control points as `null`s), and `rivelo run` refuses the
file until you fill it in.

**Other starting points.** `rivelo init flight.mp4` writes the same skeleton
with the section ends also `null`, for filling in by hand. Or start from
[`examples/nadir_drone.yaml`](../examples/nadir_drone.yaml) (a straight-down
view) or [`examples/oblique_gcp.yaml`](../examples/oblique_gcp.yaml) (an oblique
view with ground control points). Neither command overwrites an existing file
unless given `--force`. The video path is written relative to the survey file's
folder (or absolute, if the video is elsewhere), because that is what relative
paths in a survey are resolved against.

### Several cross-sections

One clip can be measured at several places at once:

```bash
rivelo pick flight.mp4 --sections 3 -o survey.yaml
```

asks for each cross-section in turn (each window shows those already clicked),
then for one point downstream of all of them. The survey lists them under
`sections`, and the `section` block then holds only what they share:

```yaml
section:   {n_stations: 40, edge_trim: 0.02}    # shared by every section
sections:
  - {name: gauge, start_px: [330, 880], end_px: [1608, 830],
     bathymetry_csv: gauge_depths.csv}
  - {name: riffle, start_px: [340, 1250], end_px: [1640, 1210], n_stations: 30}
flow:      {direction: auto, downstream_px: [1000, 2100]}
```

An entry needs only its ends. Whatever else it leaves out (`n_stations`,
`edge_trim`, `downstream_px`, the depths) comes from the shared blocks. A
section can have its own `downstream_px` where no one point is downstream of
them all, and its own `bathymetry_csv` (or `depths_m`, `water_level_m`), which
turns its discharge on. [`examples/multi_section.yaml`](../examples/multi_section.yaml)
has three; `rivelo init --sections 3` writes the skeleton with the ends as
`null`.

`rivelo run` analyses them together, in **one pass over the video**: the frames
are read and the drone's drift tracked once, and every section's search lines
are sampled from each frame. Each section is then analysed as it would be on its
own, with its own flow direction, quality control and discharge. The one
difference is that the drift correction keeps off the water around every
section's search lines, not just one section's, so it follows slightly
different bank features. On the synthetic test river the velocities move by a
couple of mm/s, and with `stabilise.enabled: false` they are identical.

### 3. Run

```bash
rivelo run survey.yaml
rivelo run survey.yaml --pdf     # ...and report.pdf as well
```

The results go in the folder named by `output.out_dir`; see [Outputs](#outputs).

For discharge, add the bed profile and a velocity index to the survey; see
[From surface velocity to discharge](methods.md#from-surface-velocity-to-discharge).

---

## Choosing a velocity method

STIV is the default. To report another method, or run others beside it for
comparison:

```bash
rivelo run survey.yaml --method lspiv --compare stiv,ptv
rivelo run survey.yaml --estimator fft          # STIV, reading the angle from the spectrum
```

or in the survey file:

```yaml
velocimetry:
  method: stiv            # stiv | lspiv | ptv
  compare: [lspiv, ptv]
stiv:
  estimator: eq14         # eq14 | peak | fft
```

The same options work on `rivelo init`, `rivelo pick` and `rivelo demo`.
[`examples/compare_methods.yaml`](../examples/compare_methods.yaml) is a worked
example. [The methods in detail](methods.md) explains each one and when to use
it.

---

## Outputs

In `output.out_dir`:

| File | Contents |
|---|---|
| `velocity.csv` | per station: distance, φ, tan φ, velocity, σ, coherency, flags (σ is explained in [What the ± means](good-numbers.md#what-the--means)) |
| `summary.json` | machine-readable run summary |
| `report.txt` | the console summary, including warnings |
| `velocity_profile.png` | velocity across the section with its uncertainty band, and coherency below |
| `overview.png` | the frame with the section, search lines and flow direction drawn |
| `velocity_map.png` | the frame with one flow arrow per station, its length proportional to the velocity |
| `sti_panel.png` | contact sheet of up to 24 STIs, evenly spaced across the section (cf. Fig. 4 of the paper) |
| `sti/*.png` | every station's STI at full resolution (`output.save_sti_images`) |
| `sti_detail/*.png` | orientation vectors, coherency map and angle histogram (Figs. 8, 9 and 11 of the paper) for the first, middle and last stations |
| `discharge.png`, `discharge_panels.csv` | if depths were supplied |
| `orientation_fields.npz` | per-window orientation and coherency fields, if `output.save_fields` |
| `config_used.yaml` | the fully resolved survey, for reproducibility |
| `report.pdf` | one document to keep or hand in: the headline velocities, the survey details and every warning, then each figure, the station table and the survey used. Written with `--pdf` or `output.pdf_report: true`; the wizards write it by default |
| `velocity_<method>.csv` | each method in `velocimetry.compare`, station by station |
| `correlation_panel.png` | LS-PIV's correlation plane at each station, on velocity axes |
| `tracks.png` | particle tracking's tracks over the frame, coloured by speed |

**Several cross-sections.** Each section's files go in a sub-folder named after
it, and its own `config_used.yaml` re-runs that section alone. The top of
`output.out_dir` holds what compares them:

- `sections.csv`: a row per section, with width, stations passing, mean and
  maximum velocity, and discharge;
- `report.txt`, `summary.json` and the survey's `config_used.yaml`;
- `overview.png` and `velocity_map.png` with every section on one frame, at one
  arrow scale so the arrows compare between sections;
- a single `report.pdf` covering them all.

**Re-runs.** Each run lists the files it wrote in `.rivelo_outputs.json`, and a
re-run into the same folder first removes exactly those, so a run with fewer
stations, or without discharge, leaves nothing stale behind. Nothing else is
ever deleted: a folder with no such list (a survey folder holding its own
`overview.png`, say) keeps everything, and same-named files are simply
overwritten.

In `summary.json` a value that could not be computed is `null`.

---

## Re-analysing an iPhone survey

The iPhone app exports a `survey.yaml` alongside its results. Its ray–plane
mapping is exactly the plane-to-plane projection that
`rivelo.geometry.HomographyRectifier` fits, so the survey carries it over
losslessly as ground control points. Fill in `video.path` with footage of the
same section and `rivelo run survey.yaml` reproduces the analysis, where
`--method`, `--compare` and `--estimator` then work as for any other survey.
See the [iPhone guide](iphone-app.md).

---

## Library use

```python
from rivelo import Config, run

result = run(Config.from_yaml("survey.yaml"))

print(result.summary())
result.to_frame().to_csv("velocity.csv", index=False)

for s in result.stations:
    if s.failed:  # interpolated from its neighbours, or no value at all
        print(f"{s.station_m:6.2f} m  not measured ({', '.join(s.flags)})")
    elif s.ok:
        print(f"{s.station_m:6.2f} m  {s.velocity_ms:.3f} m/s "
              f"(window spread {s.velocity_spread_ms:.3f} m/s)")
    else:  # a real measurement with a caveat, e.g. tan_phi_low
        print(f"{s.station_m:6.2f} m  {s.velocity_ms:.3f} m/s ({', '.join(s.flags)})")
```

A survey with several `sections` is analysed with `run_survey`, which reads the
video once and returns a result per section:

```python
from rivelo import Config, run_survey
from rivelo.report import write_survey_outputs

cfg = Config.from_yaml("survey.yaml")
survey = run_survey(cfg)
print(survey.to_frame())                 # a row per section
for result in survey:                    # each a RiveloResult, as above
    print(result.config.section.name, result.velocities)
write_survey_outputs(survey, cfg)        # the folder layout `rivelo run` writes
```

The pieces work on their own too. `structure_tensor_field` and
`mean_orientation_angle` take any 2-D array, so you can run the orientation
analysis on STIs produced by other software.

---

## Development

### Tests

```bash
pip install -e '.[test]'
pytest
```

The end-to-end tests render synthetic footage with a known velocity field and
check the pipeline recovers it: with a fixed camera, with drone motion, across
all three stabilisation models, and at several `frame_step` values.

Notebooks are committed without outputs, and CI fails if one still has them.
Running the wizard embeds a frame of whatever footage was loaded, so set git up
once per clone to strip notebooks on commit (your working copy keeps its
outputs):

```bash
git config filter.strip-notebook.clean "python3 tools/strip_notebooks.py --filter"
```

### Layout

```
rivelo/
  config.py       schema and validation for the survey YAML
  geometry.py     rectification (scale or GCP homography), cross-section, search lines
  video.py        frame iteration, the brightness field g(x,t)
  stabilise.py    drone-motion tracking and compensation
  sti.py          space-time image construction and conditioning
  orientation.py  structure tensor, coherency, Eq. (14), Eq. (16), and the FFT estimator
  lspiv.py        LS-PIV: ortho-image patches, ensemble correlation
  ptv.py          particle tracking: KLT tracks through each station's box
  vectors.py      what LS-PIV and PTV hand the analysis; sub-pixel peak fit
  analysis.py     the pipeline, quality control, warnings
  discharge.py    velocity-area integration
  report.py       writing tables, figures and the summary for a completed run
  pdf_report.py   the PDF report
  plotting.py     diagnostic figures
  picker.py       interactive point selection (matplotlib window)
  wizard_model.py the survey wizard's steps, rules and messages, without widgets
  notebook_ui.py  the Jupyter wizard (ipywidgets)
  desktop/        the desktop app (Qt / PySide6)
  cameras.py      field-of-view presets for DJI drones (diagonal to horizontal)
  srt.py          reads DJI flight logs (.SRT) for the altitude
  videometa.py    reads which drone recorded a video from its own metadata
  watermask.py    automatic water outline for the drone-motion correction
  synthetic.py    synthetic river with a known velocity field
  cli.py          the command line

notebooks/
  Rivelo_Interactive.ipynb   launches the notebook wizard

ios/                         the iPhone app (see docs/iphone-app.md)

packaging/desktop/           PyInstaller spec for the desktop app (see docs/desktop-app.md)

tools/
  strip_notebooks.py         keeps run outputs out of committed notebooks
  codec_test/                compression tests behind droneRecommendations.md
```
