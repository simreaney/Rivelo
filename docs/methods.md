# The velocity methods in detail

[← Back to the README](../README.md)

Rivelo has three ways to measure surface velocity: **STIV**, **LS-PIV** and
**particle tracking**. STIV can read its streaks in three ways. This page
explains how each method works, how they differ, and how to compare them. It
ends with how surface velocity becomes discharge.

- [What every method shares](#what-every-method-shares)
- [STIV: space-time image velocimetry](#stiv-space-time-image-velocimetry)
  - [How it works](#how-it-works)
  - [What is different from the 2007 paper](#what-is-different-from-the-2007-paper)
  - [The three angle estimators](#the-three-angle-estimators)
- [LS-PIV: large-scale particle image velocimetry](#ls-piv-large-scale-particle-image-velocimetry)
- [Particle tracking (PTV)](#particle-tracking-ptv)
- [Choosing and comparing methods](#choosing-and-comparing-methods)
- [Methods not implemented](#methods-not-implemented)
- [From surface velocity to discharge](#from-surface-velocity-to-discharge)

---

## What every method shares

Each method measures the velocity at the same **stations**: evenly spaced
points along a cross-section you mark on the video. Everything around the
velocity measurement is common to all three:

- **Rectification.** Image pixels are mapped to metres on the water surface,
  either from one ground resolution (a straight-down view) or from ground
  control points (an oblique view).
- **Camera-motion compensation.** A hovering drone drifts, and that drift would
  look like water movement. Rivelo tracks features on the static banks, fits
  the camera's motion and removes it from every frame before any method sees
  the frame.
- **One pass over the video.** The video is read once, however many methods and
  cross-sections are being measured.
- **Quality control.** Every station gets flags saying what, if anything, is
  doubtful about it (see
  [Reading the quality flags](good-numbers.md#reading-the-quality-flags)).
- **Discharge.** Whichever method is reported is the one integrated into the
  discharge.

Choose the method in the survey file, on the command line, or in the wizard's
settings step:

```yaml
velocimetry:
  method: stiv            # stiv | lspiv | ptv: reported, and integrated into the discharge
  compare: [lspiv, ptv]   # also run these, and report them alongside
stiv:
  estimator: eq14         # eq14 | peak | fft: how STIV reads the streak angle
```

```bash
rivelo run survey.yaml --method lspiv --compare stiv --estimator fft
```

`--method`, `--compare` and `--estimator` work on `rivelo init`, `rivelo pick`,
`rivelo run` and `rivelo demo`.

---

## STIV: space-time image velocimetry

STIV follows the method of

> Fujita, I., Watanabe, H. & Tsubaki, R. (2007). *Development of a non-intrusive
> and efficient flow monitoring technique: The space-time image velocimetry
> (STIV).* International Journal of River Basin Management **5**(2), 105–114.

It is the default method, and the only one the iPhone app runs.

### How it works

STIV reads velocity from the *slope of a streak*, not from pattern matching.

1. **Search lines.** A line is laid along the flow direction at each station
   across the cross-section.
2. **Space-time image (STI).** The brightness along that line is sampled from
   every frame and stacked, with space across and time down. Ripples, boils
   and foam drifting along the line draw slanted streaks.
3. **Orientation analysis.** The streak angle `φ` is measured with the
   structure tensor (Eqs. 1–11 of the paper). Local gradients are integrated
   over a 31×31 window, and the tensor's eigenvectors give both the angle and a
   **coherency** `C = (λ₁−λ₂)/(λ₁+λ₂)` saying how streak-like the patch is.
4. **Averaging.** The angles of the windows are combined by the
   coherency-weighted histogram of Eq. (14). Angles are histogrammed at several
   coherency thresholds and the histograms summed, so clean streaks count more
   often than noisy ones.
5. **Velocity.** Eq. (16) gives `U = (Sx / St) · tan φ`, where `Sx` is metres
   per STI column and `St` is seconds per STI row.

STIV measures only the velocity component **along** the search line. That
suits the unidirectional flow where discharge gauging is done, but it cannot
resolve recirculation or eddies.

### What is different from the 2007 paper

| | Paper | Rivelo | Why |
|---|---|---|---|
| Camera | fixed tower or bridge | hovering drone | a drifting aircraft writes its own motion into every STI |
| Search-line sampling | uniform in image pixels | uniform in **world** metres | keeps `Sx` constant in an oblique view; the paper notes that STI length varies with obliqueness |
| Angle branch | `tan 2φ = 2J_xt/(J_tt−J_xx)` | minor eigenvector | see the note below |
| STI conditioning | none | static-background removal | a rock or a fixed glint draws a *vertical* streak, which is a vote for zero velocity |
| Output | velocity | velocity, quality control and discharge | gauging needs an uncertainty and a number in m³/s |

**A note on Eq. (6).** The vector `n` in Eqs. (1)–(2) is defined *normal to the
lines of constant grey value*, so maximising `nᵀJn` selects the image gradient,
which runs **across** the streaks. Eq. (16) needs the angle **of** the streaks,
ninety degrees away. Because Eq. (6) is a statement about `tan 2φ` it cannot
tell the two apart, and taking it literally returns `U = −(Sx/St)/tan φ_true`:
the wrong sign for half the cases and the wrong magnitude for all of them.
Rivelo takes the minor eigenvector, and
[`tests/test_orientation.py`](../tests/test_orientation.py) pins the behaviour.

### The three angle estimators

The estimator changes only how the streak angle is read from each STI. The
velocity formula, the quality control and the outputs are the same for all
three.

| Estimator | How it reads the angle | Use it when |
|---|---|---|
| `eq14` (default) | the paper's coherency-weighted histogram mean, as above | in general: it is the validated method |
| `peak` | the highest peak of the same summed histogram | a second streak direction, from wind waves or glare, pulls the mean away from the flow |
| `fft` | the STI's two-dimensional Fourier spectrum | the STIs are faint or grainy, and the clip is long enough to average |

**`peak`** takes the parabolically interpolated mode of the summed histogram
rather than its mean. Wind waves or glare add a second streak angle that pulls
the mean away from the water's true motion; the mode stays with the stronger
streak.

**`fft`** skips the structure tensor. Streaks put their energy on one line
through the origin of the STI's spectrum, at right angles to the streaks, and
the direction holding the most power gives `tan φ`. The spectrum is averaged
over square, half-overlapping tiles, each tapered with a Hann window, so the
estimate draws on the whole image rather than on small windows. That lets
faint streaks stand out from noise that would defeat a local estimate. It needs
an STI at least 16 rows by 16 columns, and its ± comes from the width of the
spectral peak.

The chosen estimator is written into `config_used.yaml`, so a re-run uses the
same one.

---

## LS-PIV: large-scale particle image velocimetry

LS-PIV follows a patch of surface texture by cross-correlation. It measures a
**two-dimensional** vector at each station. It works best on dense texture that
lasts from frame to frame, such as ripples and boils, and struggles on glassy
water or very sparse tracers. Its settings are in the `lspiv` block.

1. At each station, a square patch of water surface is sampled through the
   rectifier onto a ground grid, aligned with the flow.
2. The central *interrogation area* of one frame's patch is correlated against
   the whole patch `pair_step` frames later. The correlation peak lies at the
   distance the texture moved.
3. The correlations of every pair of frames are summed before the peak is found
   (*ensemble correlation*). Intermittent texture still adds up, while noise
   does not.
4. The clip's mean patch is subtracted first (`background: mean`), so a rock or
   a fixed glint does not correlate at zero velocity. This is exact even though
   the mean is known only at the end, because the correlation expands into
   running sums.
5. The peak is located to a fraction of a sample by a 2-D Gaussian fit, which
   stays unbiased when shear tilts the peak.

The defaults:

- `ia_size_m` (the interrogation area) is the station spacing, with at least 17
  samples.
- `gsd_m` (the ground grid) is the image's own resolution.
- `pair_step` is the largest step at which the top of
  `stiv.velocity_range_ms` still moves the texture no more than the
  interrogation area. Too tight an upper bound wastes resolution, as it does
  for STIV.

A station's `±` is the scatter of one-second sub-ensembles. The output
`correlation_panel.png` shows the correlation plane at each station on velocity
axes, so a sharp, isolated peak can be told apart from a smear.

---

## Particle tracking (PTV)

Particle tracking follows individual features, KLT-style, as in KLT-IV. It
measures a **two-dimensional** vector at each station. It works best with
distinct tracers such as foam, leaves and debris, and struggles on smooth water
with no corners to follow. Its settings are in the `ptv` block.

1. Corners are detected inside each station's box. The box is
   `stiv.search_line_length_m` long down the flow and one station spacing wide.
2. Each corner is followed for `track_frames` frames by pyramidal Lucas–Kanade
   optical flow, and each step is checked by tracking back (`fb_error_px`).
3. The two ends of each track are mapped through the inverse of the
   camera-motion transform, which removes the drone's own movement, and then
   through the rectifier onto the water. The distance between them over the
   time between gives one velocity.
4. Tracks are dropped when they are too fast for `stiv.velocity_range_ms`,
   more than `max_angle_deg` off the flow axis, or moving less than
   `min_displacement_px` (static glare).
5. The station's velocity is read at the centre of its box. With at least eight
   tracks spread across the box, a robust straight line is fitted across it and
   read at the middle, so tracks crowded on one side of a velocity gradient do
   not bias it. Otherwise the median of the tracks is used.

The output `tracks.png` draws the surviving tracks over the frame, coloured by
speed. It is the quickest way to see whether the tracker is following anything
real.

---

## Choosing and comparing methods

| Method | Measures | Works best on | Struggles with |
|---|---|---|---|
| **STIV** (`stiv`) | the slope of streaks along each search line; streamwise only | sparse or patchy texture, oblique views | flow far off the search lines |
| **STIV, `peak`** | the same streaks, from the histogram's highest peak | a second streak direction from wind waves or glare | flat histograms, where no peak stands out |
| **FFT-STIV** (`fft`) | the same streaks, from the STI's Fourier spectrum | noisy, low-contrast STIs | short clips (a few seconds) |
| **LS-PIV** (`lspiv`) | cross-correlation of a surface patch between frames; 2-D | dense, lasting texture such as ripples and boils | glassy water, very sparse tracers |
| **Particle tracking** (`ptv`) | features followed by optical flow; 2-D | distinct tracers such as foam, leaves and debris | smooth water with no corners |

**Start with STIV**, the default: the paper validates it and it needs only
streaks. Try `estimator: peak` if the profile is noisy beside the banks or the
angle histograms show a second peak. Try `estimator: fft` if the STIs are faint
or grainy. Use LS-PIV when the water carries dense texture that persists
between frames, and particle tracking when it carries distinct tracers. When
you are unsure, run them together with `compare` on the real footage: where the
methods agree, the answer is safe, and where they differ, the flags and the
diagnostic figures show why.

**The two-dimensional methods** report the velocity along the flow direction in
`velocity_ms`, as STIV does, and the component across it in
`velocity_cross_ms`. A wrongly set flow direction, or an eddy, then shows up
directly (the `cross_flow_high` flag), and their arrows on `velocity_map.png`
point where the water went.

**With `compare`**, the outputs carry every method:

- `velocity.csv` holds the reported method, plus a `velocity_<method>_ms`
  column for each compared one;
- `velocity_<method>.csv` holds each compared method's full table;
- `report.txt` and `summary.json` give each method's clean stations, mean and
  maximum velocity and discharge;
- the velocity profile plot draws them all.

Methods that disagree on which way the water flows are warned about.

**Accuracy on the synthetic river.** `rivelo demo` renders a river with a known
velocity profile (10 s, a drifting drone, 21 stations, 1.2 m/s at the centre).
The RMS errors against that profile are:

| Method | RMS error |
|---|---|
| STIV | 0.004 m/s |
| FFT-STIV | 0.011 m/s |
| LS-PIV | 0.019 m/s |
| Particle tracking | 0.022 m/s |

Most of the LS-PIV and tracking error is at the stations beside the banks. The
velocity changes fastest there, across their interrogation areas and boxes,
while a search line samples only one line of water. That river's texture also
suits STIV: it is a single pattern that never renews, sheared further and
further by the velocity profile. Real water renews its texture, so which method
wins on your footage is what `compare` is for. Run
`rivelo demo --compare lspiv,ptv` to repeat the test.

---

## Methods not implemented

These would also work, but are not implemented:

- dense optical flow (OpenCV's DIS), sampled in the station boxes;
- two-direction STIV, for 2-D vectors from STIs;
- optical tracking velocimetry;
- deep optical flow such as RAFT, which is too heavy a dependency for Colab or
  a phone.

The iPhone app runs STIV only, with the `eq14` and `peak` estimators. A survey
it exports has no `velocimetry` block, so it runs as STIV on the desktop, where
`--method`, `--compare` and `--estimator` apply as to any other survey.

---

## From surface velocity to discharge

Surface velocity is not discharge. Two things must come from outside the
imagery: the depth across the section, and how the depth-averaged velocity
relates to the surface velocity.

```yaml
discharge:
  enabled: true
  bathymetry_csv: bed.csv     # distance_m,depth_m  (or a bed-elevation column
                              # plus water_level_m)
  alpha: 0.85                 # velocity index: depth-averaged / surface
  bank_coefficient: 0.7
```

The integration is the mid-section method of standard current-meter gauging.

**`alpha` is the largest single uncertainty in the result.** 0.85 suits a
logarithmic velocity profile in a wide channel, but it varies with relative
roughness and wind. It is worth calibrating against an ADCP transect if the
site matters.

"The banks" here means the waterline found from the bed survey, not the ends of
the section as marked. Stations outside it own no panel and add nothing, and
`bank_coefficient` applies to the outermost stations that are in the water. A
station in the water with no velocity (failed, and not interpolated) is filled
from its neighbours for the discharge, with a warning. If no station has a
velocity at all, the run warns and reports no discharge, and still writes the
velocity results.

With [several cross-sections](python-package.md#several-cross-sections) each has
its own depths: `bathymetry_csv` (or `depths_m`) in its entry under
`sections`. A section given depths gets a discharge and the others report
velocities only. `discharge.enabled: true` asks for a discharge at every
section, so each then needs depths, its own or the `discharge` block's.

Discharge is available from the Python package, the notebook wizard and the
desktop app. The iPhone app reports velocities only.
