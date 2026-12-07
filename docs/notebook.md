# The notebook wizard

[← Back to the README](../README.md)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/simreaney/Rivelo/blob/main/notebooks/Rivelo_Interactive.ipynb)

The notebook wizard is a guided, click-through way to run a survey, aimed at
students setting up their first one. It is a Jupyter notebook,
[`notebooks/Rivelo_Interactive.ipynb`](../notebooks/Rivelo_Interactive.ipynb),
that takes you through six steps, one decision per screen, with a side panel
that keeps every choice in view. It runs the same analysis as the
[command line](python-package.md) and writes the same results.

The same wizard is also available as a standalone [desktop app](desktop-app.md),
if you would rather not use Jupyter.

---

## Opening it

**In Google Colab**, with nothing to install: click the badge above. The first
cell installs Rivelo and connects Google Drive, which is the easiest place to
keep large videos and the results.

**In JupyterLab or VS Code**, download the notebook and open it. Its first cell
installs what it needs if Rivelo is not installed yet:

```bash
pip install "rivelo[widgets] @ git+https://github.com/simreaney/Rivelo.git"
```

**From a clone of the repository:**

```bash
pip install -e '.[notebook]'
jupyter lab notebooks/Rivelo_Interactive.ipynb
```

---

## The six steps

1. **Video.** Browse to a file or upload one. You can also generate a synthetic
   demo river with a *known* velocity profile, to try the workflow without
   risk, or reopen a saved survey (any run's `config_used.yaml`) to change a
   setting and run again without clicking everything again.

2. **Scale.** Every velocity is proportional to the scale, so nothing here is
   assumed. Enter a ground resolution directly, or let it be worked out from the
   flight height and the camera's field of view:
   - Pick a DJI drone from the list (Mini 3/4/5 Pro, Air 2S/3/3S, Mavic Pro,
     Mavic 2 Pro, Mavic 3, ...) and its horizontal field of view is filled in.
     When the video names its drone in its own metadata, as the Mini 4/5 Pro,
     Air 3/3S and Mavic 3 do, it is chosen for you; older DJIs mostly do not
     record it.
   - If the drone saved a flight log (`.SRT`, same name as the video), its
     height is offered too, once you say how far the take-off point was above
     the water. The focal length in the log is checked against the drone you
     chose: a log reading about 22 mm can only be an Air 2S, so that is
     suggested.

   This step also sets which part of the clip to analyse.

3. **Cross-section.** Click the two ends of the section, then a point
   downstream, on the frame at the analysis start time (the frame the
   drone-motion correction measures drift from). The water is then outlined
   automatically, from where the image moves once the drone's drift is removed;
   check it and confirm it, or draw your own. You are warned if the water seems
   to flow away from your downstream point. To measure in more than one place,
   click **Add another cross-section** once the first is done: every section is
   analysed together, in one pass over the video. Loading a different video
   starts the survey afresh.

4. **Settings.** The number of stations, the expected velocity range,
   drone-motion compensation and optional discharge, with sensible defaults.
   This is also where you choose the **velocity method** (STIV, LS-PIV or
   particle tracking) and any others to run alongside for comparison. The
   fussier options are under "Advanced", including how STIV reads the streak
   angle (the paper's Eq. 14, the histogram peak, or the Fourier spectrum). A
   PDF report is written with the results unless you untick it. With several
   cross-sections you name each one here and give each its own depth file;
   those without one report velocities only.

5. **Run.** Review the choices, then analyse the video with a progress bar.

6. **Results.** The headline numbers, then tabs with:
   - the flow map (an arrow per station, its length proportional to the
     velocity);
   - the velocity profile;
   - the space-time images;
   - the station table;
   - the PDF report (or a button to make one), and a zip of the results folder.

   When methods were compared, a table puts them side by side. With several
   cross-sections, a row of buttons switches between all of them together (a
   table, and the flow map with every section on one frame) and each one's own
   results.

The results folder holds the same files as a command-line run; see
[Outputs](python-package.md#outputs).

---

## What it does not cover

The wizard covers the common case: a drone looking straight down, scaled from
its height and field of view. For oblique views with ground control points, or
to script a batch of surveys, use the [command line](python-package.md).

Before you fly, read [Getting good numbers](good-numbers.md), and in particular
[Get the scale right](good-numbers.md#get-the-scale-right): using the field of
view printed on a DJI spec sheet makes every velocity about 25% too high.

---

## For developers

The wizard is `rivelo/notebook_ui.py`; the notebook itself only launches it.
Notebooks are committed without outputs; see
[Development](python-package.md#development) for the git filter that strips
them.
