# Rivelo — river surface velocity and discharge from video

Rivelo measures how fast the surface of a river is flowing from a video of it.
Mark a cross-section on the footage, and Rivelo returns the surface velocity at
evenly spaced stations across it and, given the depths, the discharge. It was
built for drone footage, and also runs on an iPhone, where the LiDAR scanner
supplies the scale.

Rivelo has three velocity methods: **STIV**, **LS-PIV** and **particle
tracking**. Each can run on its own, or beside the others on the same video, so
you can see which suits your river. You can use them from Python, a notebook, a
desktop app or an iPhone.

- [The velocity methods](#the-velocity-methods)
- [What every method shares](#what-every-method-shares)
- [Four ways to run it](#four-ways-to-run-it)
- [Quick start](#quick-start)
- [Getting good numbers](#getting-good-numbers)
- [Documentation](#documentation)

**En français :** [Guide de l'utilisateur](docs/guide-utilisateur-fr.md)

---

## The velocity methods

Every method follows the texture on the water surface (ripples, boils, foam,
debris) and measures how far it moves in a known time. They differ in what they
follow and how they follow it.

### STIV: space-time image velocimetry (the default)

At each station, a short search line is laid along the flow. The brightness
along that line is read from every frame and stacked into a **space-time image**
(STI), with distance along the line across and time down. Texture drifting along
the line draws slanted streaks, and the slope of the streaks gives the
velocity:

```
U = (Sx / St) · tan φ      Sx: metres per STI column,  St: seconds per STI row,  φ: streak angle
```

Rivelo follows Fujita, Watanabe & Tsubaki (2007), extended for drone footage.
STIV measures only the velocity component along the search line. It copes well
with sparse or patchy texture and with oblique views. It can read the streak
angle in three ways (`stiv.estimator`):

- **`eq14`** (the default) is the paper's method. The structure tensor gives an
  angle, and a coherency saying how streak-like the image is, for small windows
  of the STI. The angles are combined in a coherency-weighted histogram
  (the paper's Eq. 14).
- **`peak`** takes the highest peak of that histogram rather than its weighted
  mean. It holds on to the flow when wind waves or glare add a second streak
  direction.
- **`fft`** (FFT-STIV) reads the angle from the STI's two-dimensional Fourier
  spectrum, where the streaks concentrate their energy along one line. It
  suits faint, noisy STIs.

### LS-PIV: large-scale particle image velocimetry

At each station, a small patch of water surface is mapped onto a ground grid in
every frame and cross-correlated with the same patch a few frames later. The
correlation peak shows how far the texture moved. The correlations of every
pair of frames are summed before the peak is found, so intermittent texture
still adds up. LS-PIV gives a **two-dimensional** vector, so an eddy, or a flow
direction set wrong, shows up directly. It needs dense texture that lasts from
frame to frame.

### Particle tracking (PTV)

Distinct features on the water are found in each station's area and followed
from frame to frame by Lucas–Kanade optical flow (the KLT tracker, as in
KLT-IV), with each step checked by tracking backwards. The camera's own motion
is removed from each track, and the tracks through a station give its velocity.
Particle tracking also gives a **two-dimensional** vector. It suits water
carrying distinct tracers such as foam, leaves and debris.

### Which to use

| Method | Gives | Works best on | Struggles with |
|---|---|---|---|
| **STIV** (`stiv`) | velocity along the flow | sparse or patchy texture, oblique views | flow far off the search lines |
| **STIV, `peak`** | velocity along the flow | a second streak direction from wind waves or glare | flat angle histograms |
| **FFT-STIV** (`fft`) | velocity along the flow | faint, noisy space-time images | short clips (a few seconds) |
| **LS-PIV** (`lspiv`) | 2-D vector | dense, lasting texture: ripples, boils | glassy water, very sparse tracers |
| **Particle tracking** (`ptv`) | 2-D vector | distinct tracers: foam, leaves, debris | smooth water with no corners |

Start with STIV: the paper validates it, and it needs only streaks. When you are
unsure, run the methods together and compare them:

```yaml
velocimetry:
  method: stiv            # the method reported, and used for the discharge
  compare: [lspiv, ptv]   # also run these, and report them alongside
stiv:
  estimator: eq14         # eq14 | peak | fft
```

or `rivelo run survey.yaml --compare lspiv,ptv`. The video is still read only
once, and the results of each method are tabulated and plotted side by side.
Where the methods agree, the answer is safe; where they differ, the quality
flags and diagnostic figures show why.

On a synthetic river with a known velocity profile and a drifting drone, the
RMS errors are 0.004 m/s for STIV, 0.011 for FFT-STIV, 0.019 for LS-PIV and
0.022 for particle tracking, against 1.2 m/s at the centre. That river's texture
favours STIV, since it never renews; real water does, which is why comparing
the methods on your own footage is worthwhile.

**[The methods in detail →](docs/methods.md)** How each method works, how
Rivelo differs from the 2007 paper, their settings, and how surface velocity
becomes discharge.

---

## What every method shares

- **Stations and cross-sections.** Velocities are measured at evenly spaced
  stations along a cross-section you mark. One video can hold several
  cross-sections, all measured in a single pass.
- **Rectification.** Pixels are mapped to metres on the water surface, from the
  flight height and the camera's field of view for a straight-down view, or
  from ground control points for an oblique one.
- **Camera-motion compensation.** A hovering drone drifts, and that drift would
  look like water movement. Rivelo tracks the static banks and removes the
  camera's motion before any method sees the frames. It outlines the water
  automatically, so the tracker keeps to the banks.
- **Quality control.** Every station carries flags saying what, if anything,
  is doubtful about it, and failed stations can be filled from their
  neighbours.
- **Discharge.** Given a bed profile and a velocity index, the reported
  method's velocities are integrated by the mid-section method of standard
  current-meter gauging.
- **Results.** A table per station (`velocity.csv`), a summary, figures
  (velocity profile, flow-arrow map, space-time images) and a PDF report.

---

## Four ways to run it

| | Best for | Methods | Discharge | Guide |
|---|---|---|---|---|
| **Python package and command line** | scripted and batch surveys, oblique views with ground control points, research | all | yes | [Python package](docs/python-package.md) |
| **Notebook wizard** (Jupyter or Google Colab) | students and first surveys: step by step, with nothing to install in Colab | all | yes | [Notebook](docs/notebook.md) |
| **Desktop app** (Windows, macOS, Linux) | the same step-by-step wizard, as a standalone app | all | yes | [Desktop app](docs/desktop-app.md) |
| **iPhone app** | measuring in the field with the phone's camera, with no drone | STIV | not yet | [iPhone app](docs/iphone-app.md) |

The notebook, the desktop app and the command line all run the same Python
analysis and write the same results. The iPhone app is a Swift port of STIV,
checked against the Python; a survey it exports can be re-analysed on a computer
with any of the methods.

---

## Quick start

**In a browser:** open the notebook wizard in Google Colab.

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/simreaney/Rivelo/blob/main/notebooks/Rivelo_Interactive.ipynb)

**On the command line**, with Python 3.10 or later:

```bash
pip install "rivelo[gui] @ git+https://github.com/simreaney/Rivelo.git"

rivelo demo                                  # analyse a synthetic river with a known answer
rivelo pick flight.mp4 -o survey.yaml        # click the cross-section on a frame
rivelo run survey.yaml                       # analyse, plot, tabulate
```

`rivelo demo` should report a relative RMSE of about 0.6%. `rivelo pick` leaves
the scale for you to fill in unless you give it the flight height and camera
(`--altitude-m 60 --camera mini-4-pro`), because every velocity is proportional
to it. The [Python package guide](docs/python-package.md) walks through a whole
survey.

---

## Getting good numbers

Image velocimetry is only as good as the footage and the scale. The points that
matter most:

- **The water must have visible texture.** Ripples, boils, foam and debris all
  work; a glassy pool cannot be measured by any method.
- **Get the scale right.** Use the camera's *horizontal* field of view. DJI spec
  sheets quote the diagonal one, which makes every velocity about 25% too high.
  Rivelo's drone list converts it for you.
- **Hold the camera still.** At 2 cm/px and 30 fps, a drift of one pixel per
  frame adds 0.6 m/s to every station. Camera-motion compensation removes most
  of it, as long as it can see static bank.
- **Keep `tan φ` near 1** for STIV, by changing the frame step; the run tells you
  when to.
- **Use constant-frame-rate footage**, and fly straight down if you can. Oblique
  views need at least 5 ground control points.

[Getting good numbers](docs/good-numbers.md) explains each of these, and how to
read the quality flags. For choosing and setting up a drone, see
[`droneRecommendations.md`](droneRecommendations.md).

---

## Documentation

| Guide | Covers |
|---|---|
| [The methods in detail](docs/methods.md) | STIV and its estimators, LS-PIV, particle tracking, comparing them, discharge |
| [Getting good numbers](docs/good-numbers.md) | footage, scale, settings, quality flags, uncertainty, limitations |
| [Python package and command line](docs/python-package.md) | install, a survey step by step, several cross-sections, outputs, library use, development |
| [Notebook wizard](docs/notebook.md) | opening it in Colab or Jupyter, the six steps |
| [Desktop app](docs/desktop-app.md) | installing on Windows, macOS or Linux, the six steps, building it |
| [iPhone app](docs/iphone-app.md) | what you need, a survey screen by screen, how the LiDAR scale works, exports |
| [Guide de l'utilisateur (French)](docs/guide-utilisateur-fr.md) | the user guide in French: install, the six steps, command line, iPhone, discharge, reading the results, a glossary |
| [Drone recommendations](droneRecommendations.md) | frame rate, resolution, compression, hover precision, a field checklist |
| [iPhone app: technical](ios/README.md), [deploying](ios/DEPLOYING.md), [testing](ios/TESTING.md) | the app's internals, putting it on a phone, its tests and field checks |

---

## Limitations

- STIV measures only the velocity along the flow; use LS-PIV or particle
  tracking where the flow turns or recirculates.
- A flat, horizontal water surface is assumed. Steep or strongly superelevated
  reaches break the mapping from image to water.
- Wind waves across the flow, heavy rain and specular glare all degrade the
  surface pattern.
- The velocity index used for discharge is an assumption unless you calibrate
  it, for example against an ADCP transect.

## Reference

STIV follows

> Fujita, I., Watanabe, H. & Tsubaki, R. (2007). *Development of a non-intrusive
> and efficient flow monitoring technique: The space-time image velocimetry
> (STIV).* International Journal of River Basin Management **5**(2), 105–114.

## License

MIT: see [LICENSE](LICENSE).
