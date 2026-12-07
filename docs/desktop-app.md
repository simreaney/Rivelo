# The desktop app

[← Back to the README](../README.md)

The desktop app is the survey wizard in a window of its own, for Windows, macOS
and Linux. It has the same six steps as the [notebook wizard](notebook.md),
with the same rules and messages, without Jupyter or a browser. Use it if you
want to point and click through a survey on your own computer. It runs the same
analysis as the [command line](python-package.md), offers all three velocity
methods, and writes the same results.

- [Installing](#installing)
- [Opening a video or a survey](#opening-a-video-or-a-survey)
- [The six steps](#the-six-steps)
- [Where the results go](#where-the-results-go)
- [Checking an installation](#checking-an-installation)
- [Building the app yourself](#building-the-app-yourself)

---

## Installing

### A packaged build

Each release on GitHub carries a build for each platform, with Python and
everything else included:

| Platform | File |
|---|---|
| Windows (64-bit) | `Rivelo-<version>-windows-x64.zip`: unzip it and run `Rivelo.exe` |
| macOS, Apple silicon | `Rivelo-<version>-macos-arm64.dmg`: open it and drag Rivelo to Applications |
| macOS, Intel | `Rivelo-<version>-macos-x64.dmg` |
| Linux (64-bit) | `Rivelo-<version>-linux-x64.tar.gz`: unpack it and run `Rivelo/Rivelo` |

The macOS build needs the newest macOS that any library it carries was built
for, and says so if yours is older: with today's libraries that is macOS 15 on
Apple silicon. The Linux build is made on Ubuntu 22.04 and runs on that or
newer, on an X11 or Wayland desktop; if it reports that it cannot load the
`xcb` plugin, install `libxcb-cursor0`.

The builds are not code-signed, so the first time you open one your system
will warn you. On macOS, open it once, dismiss the warning, then go to
**System Settings → Privacy & Security** and choose **Open Anyway** beside the
note about Rivelo. On Windows, choose **More info** and then **Run anyway** in
the SmartScreen dialog.

### From Python

If you already have Python 3.10 or later:

```bash
pip install "rivelo[desktop] @ git+https://github.com/simreaney/Rivelo.git"
rivelo-desktop
```

or `python -m rivelo.desktop`. This uses PySide6 (Qt) for the window.

---

## Opening a video or a survey

Start a survey by any of these:

- The **File** menu, or the first step: open a video, reopen a saved survey
  (`.yaml`), or try the demo river. **File → Start a new survey** clears the
  one in hand.
- Drag a video or a survey file onto the window.
- On macOS, drop either onto the Dock icon, or use **Open With → Rivelo** in
  the Finder.
- From a terminal: `rivelo-desktop flight.mp4`, or `rivelo-desktop survey.yaml`.

Reopening a survey (any run's `config_used.yaml`) brings back every choice, so
you can change one setting and run again without marking the section again.

---

## The six steps

The steps match the [notebook wizard](notebook.md#the-six-steps):

1. **Video**: choose a file, reopen a survey, or generate a synthetic demo river
   with a known velocity profile to try the workflow.
2. **Scale**: a ground resolution, or the flight height and the drone's field of
   view. DJI drones can be picked from a list, and are recognised from the
   video's metadata when it names them; a DJI flight log (`.SRT`) beside the
   video offers its height.
3. **Cross-section**: click the two ends of the section and a point downstream.
   The water is outlined automatically for you to check, and **Add another
   cross-section** measures several places in one pass.
4. **Settings**: stations, the expected velocity range, drone-motion
   compensation, discharge, and the **velocity method**, with any others to run
   alongside for comparison. The STIV angle estimator is under the advanced
   settings.
5. **Run**: review the choices and start the analysis. A progress bar and the
   log show how it is going, and **Stop the analysis** cancels it; nothing is
   written until the analysis finishes.
6. **Results**: the headline numbers, the flow map, the velocity profile, the
   space-time images and the station table, with a side-by-side table when
   methods were compared. With several cross-sections, a **Show** list switches
   between all of them together and each one's own figures, table and report.
   Buttons open the results folder, make or open the PDF report, zip the
   results, or go back to change a setting and re-run.

The step buttons along the top take you back to any step, and a summary of
the survey keeps every choice in view.

The app covers the same ground as the notebook wizard: a drone looking straight
down, scaled from its height and field of view. For oblique views with ground
control points, use the [command line](python-package.md).

---

## Where the results go

Unless you choose a folder, results go in a work folder, `Documents/Rivelo`,
with one folder per video. The demo river is rendered there too. The results
folder holds the same files as a command-line run; see
[Outputs](python-package.md#outputs).

To use other folders from a terminal:

```bash
rivelo-desktop flight.mp4 --out results/            # this survey's results folder
rivelo-desktop --work-dir ~/surveys/rivelo          # the work folder
```

---

## Checking an installation

```bash
rivelo-desktop --self-test
```

renders a short demo river, drives the window through a whole survey without
showing it, and exits with 0 if everything worked. A packaged build takes the
same option: for example `Rivelo.app/Contents/MacOS/Rivelo --self-test` on macOS,
or `Rivelo.exe --self-test` on Windows. It writes a `self-test.log` in its work
folder.

---

## Building the app yourself

With Rivelo, its `desktop` extra and PyInstaller installed, from the repository
root:

```bash
pip install -e '.[desktop]' pyinstaller
pyinstaller packaging/desktop/rivelo.spec --noconfirm
```

It builds for the platform it runs on: `dist/Rivelo.app` on macOS, and the
folder `dist/Rivelo` on Windows (with `Rivelo.exe`) and Linux. Check the result
with its `--self-test`.

The GitHub workflow `.github/workflows/desktop.yml` builds and self-tests all
four platforms on every pull request that touches the app. Pushing a version
tag (`v1.3.0`, ...) also attaches the builds to a draft GitHub release, to check
and publish by hand.

The app's code is `rivelo/desktop/`. The wizard's rules and messages are shared
with the notebook in `rivelo/wizard_model.py`; only the widgets are Qt's.
