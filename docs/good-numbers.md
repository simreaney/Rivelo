# Getting good numbers

[← Back to the README](../README.md)

This page applies whichever way you run Rivelo. It covers what makes a
measurement trustworthy, the settings that matter most, and how to read the
quality flags on each station. Much of it is decided before take-off: for which
drone to use and how to set it up, see
[`droneRecommendations.md`](../droneRecommendations.md), which covers frame
rate and resolution against the speeds you expect, codec and bit rate (with
tests on compressed footage), hover precision, and a field checklist.

- [The water must have visible texture](#the-water-must-have-visible-texture)
- [Get the scale right](#get-the-scale-right)
- [Hold the camera still, and let the software finish the job](#hold-the-camera-still-and-let-the-software-finish-the-job)
- [Keep `tan φ` near 1](#keep-tan-φ-near-1)
- [Use constant-frame-rate footage](#use-constant-frame-rate-footage)
- [Leave the STI smoothing on](#leave-the-sti-smoothing-on)
- [Bracket the velocity, but not too tightly](#bracket-the-velocity-but-not-too-tightly)
- [Fly straight down if you can](#fly-straight-down-if-you-can)
- [Give the analysis enough to work with](#give-the-analysis-enough-to-work-with)
- [Reading the quality flags](#reading-the-quality-flags)
- [What the ± means](#what-the--means)
- [Limitations](#limitations)

---

## The water must have visible texture

Every method measures the motion of a *pattern*. Ripples, boils, foam, floating
debris and suspended sediment all work; a glassy pool does not. This is a
physical limit of image velocimetry, not of the code.

## Get the scale right

Every velocity is proportional to the scale, so there is no safe default for
it. Rivelo refuses to run a survey until the scale has been given.

For a straight-down drone view the scale comes from the flight height above the
water and the camera's **horizontal** field of view. DJI spec sheets quote the
*diagonal* field of view (84° for a 24 mm-equivalent lens), but the horizontal
one is about 71.5° for that lens on a 4:3 sensor. Using the quoted figure as
the horizontal one makes every velocity about 25% too high. Rivelo's drone list
(`rivelo cameras`, or the list in the wizards) does the conversion for you; for
another camera, convert with `rivelo.cameras.hfov_from_diagonal`.

A DJI flight log (`.SRT`) records height above the **take-off point**, not above
the water. Rivelo uses it only once you say how far the take-off point was above
the water surface.

## Hold the camera still, and let the software finish the job

Camera motion is the dominant error source in drone gauging. At 2 cm/px and
30 fps, a drift of one pixel per frame is a spurious **0.6 m/s** on every
station.

Camera-motion compensation (`stabilise`) is on by default. It tracks features
on the static banks, so it needs to know where the water is: without an
outline, the tracker may lock onto the moving water surface. The run report
warns you when fewer than half the tracked features agree with the fitted
motion.

- `rivelo pick` and the wizards outline the water for you, and let you check it.
- In a survey written by hand, `stabilise.water_mask_px: auto` finds the outline
  when the run starts. Nobody checks that outline, so it is used only when the
  detection is clear-cut. Otherwise the run carries on without one, and the
  warnings and the summary's `water mask` line say what happened. `auto` stays
  in `config_used.yaml`, so a re-run looks again rather than reusing the
  outline.
- If fewer than 6 trackable features are found on static ground, the motion
  cannot be fitted and compensation switches itself off. The summary then reads
  `DISABLED AUTOMATICALLY`, the warnings say so in capitals, and every velocity
  includes whatever the aircraft drifted. Give it `stabilise.static_mask_px`
  around textured bank, or set `stabilise.enabled: false` if the camera really
  was fixed.

The iPhone app handles camera motion differently, from the phone's own 3-D
pose; see the [iPhone guide](iphone-app.md#how-it-measures).

## Keep `tan φ` near 1

This applies to STIV. Accuracy is best when a surface feature moves about one
STI column per row, and the paper validated only `tan φ` from 0.1 to 7.

Since `tan φ = U·St/Sx`, the setting to change is `video.frame_step` (analyse
every *n*-th frame). The run warns you and suggests a better value when the
median drifts out of range. If `tan φ` is still above about 4 at
`frame_step: 1`, `St` cannot get any shorter, so make `Sx` coarser instead:
record at a higher frame rate, fly higher, or set a smaller `stiv.n_samples` so
the samples along each search line are further apart. A longer search line does
not help: with the default automatic `n_samples` it only adds columns at the
same spacing, and leaves `tan φ` where it was.

## Use constant-frame-rate footage

`St = frame_step/fps` is taken to be the same for every STI row. If it is not,
the streaks bend and nothing downstream can tell. The run reads every frame's
timestamp and warns when the intervals are irregular (variable frame rate,
which phones often record, or dropped frames), or when they disagree with the
frame rate the file reports, since velocities scale with it. Raw
`.h264`/`.mjpeg` streams carry no timing at all, so set `video.fps_override`
for them; a file that records no frame rate is an error until you do.

## Leave the STI smoothing on

`stiv.smooth_sigma` defaults to 1.5 px, and it does more than tidy up noise. A
feature advancing `tan φ` columns per STI row *aliases* once `tan φ` approaches
a third of the finest wavelength in the surface texture. Aliasing biases the
velocity **low** by tens of percent, while the coherency stays high enough that
nothing flags it.

On fine texture (finest wavelength about 6 STI columns) the error at
`tan φ` = 2.5 is −23% unsmoothed and −1.6% at `smooth_sigma: 1.5`. Where the
pattern is already well sampled, the smoothing costs nothing measurable. This
is also section 2.3 of the paper, which reports the same for its "Case C"
smooth patterns.

## Bracket the velocity, but not too tightly

`stiv.velocity_range_ms` sets the range of velocities that are accepted. For
STIV it is the `φ_min`/`φ_max` of Eq. (14), the mechanism the paper uses to
throw away vectors corrupted by obstacles; it also bounds LS-PIV's search and
the tracks particle tracking keeps. Too wide admits noise; too narrow biases the
answer toward the range you guessed.

## Fly straight down if you can

A straight-down (nadir) view needs only a scale, and its resolution is uniform
across the frame. Oblique views need ground control points and lose resolution
with range. Survey at least 5 control points, and 6 or more is better: a
homography has exactly enough freedom to pass through 4, so with 4 their RMSE is
zero whatever their errors, a blunder goes undetected, and the run warns you of
this.

## Give the analysis enough to work with

Each STI must be at least as large as the `stiv.window_px` analysis window, in
rows (frames) and in columns (samples along the search line). A clip or search
line too short for that is refused before any frames are processed, with a
message naming what to change, rather than failing every station as
`sti_too_small`.

---

## Reading the quality flags

Every station in `velocity.csv` carries a list of flags. Most are specific to
one method.

| Flag | Method | Meaning |
|---|---|---|
| `no_orientation` | STIV | no window gave a usable streak angle at all |
| `sti_too_small` | STIV | this station's STI is smaller than the `window_px` analysis window; lengthen its search line (if every station would be, the run stops up front) |
| `low_coherency` | STIV | no streak-like structure; check the surface has texture |
| `high_uncertainty` | STIV | the angle histogram is flat; usually a line straddling the bank |
| `low_valid_fraction` | STIV | most windows fell outside `velocity_range_ms`; widen it |
| `tan_phi_high` / `tan_phi_low` | STIV | outside the validated range; adjust `frame_step` |
| `no_correlation_peak` | LS-PIV | nothing correlated: featureless water, or the patch off the frame |
| `low_peak_ratio` | LS-PIV | the correlation peak hardly stands above the next one (`quality.min_peak_ratio`) |
| `displacement_at_search_edge` | LS-PIV | the texture moved as far as the search reaches; raise the upper bound of `stiv.velocity_range_ms` |
| `displacement_low` | LS-PIV | under half a sample per pair; raise `lspiv.pair_step` |
| `too_few_tracks` | PTV | fewer tracks crossed the station than `quality.min_tracks` |
| `cross_flow_high` | LS-PIV, PTV | the water runs more than 30° off the flow direction: an eddy, or the direction is set wrong |
| `out_of_frame` | STIV, LS-PIV | the search line or patch left the image, often after camera drift |
| `interpolated` | all | this station failed and was filled from its neighbours |
| `median_filtered` | all | `quality.median_filter_stations` moved this station's velocity |

**Advisory flags** (`tan_phi_*`, `median_filtered`, `displacement_low`,
`cross_flow_high`) never trigger interpolation. A genuinely slow patch near the
bank is measuring correctly, and pulling it toward its faster neighbours would
add error rather than remove it.

**Failed stations.** By default a failed station is filled in from its
neighbours and flagged `interpolated`. With `quality.interpolate_flagged: false`
it is reported with no velocity instead (empty in `velocity.csv`, a gap in
`velocity_profile.png`). Its untrusted estimate stays in the `velocity_raw_ms`
column and is drawn hollow on the plot. Summary statistics are only ever taken
over the reported profile.

## What the ± means

For STIV, the σ column of `velocity.csv` (`velocity_std_ms`) is the *spread*
of the individual window velocities about the station's value: how much the
streaks in that STI disagree. It is not the standard error of the station's
velocity, which is smaller by a factor nothing here can estimate, since the
overlapping windows are not independent. It is empty wherever the reported
velocity is not the station's own measurement: interpolated, median-filtered or
failed. In code it is `StationResult.velocity_spread_ms` (`velocity_std_ms`
still works).

For LS-PIV the ± is the scatter of one-second sub-ensembles, and for FFT-STIV
it comes from the width of the spectral peak (see [the methods](methods.md)).

---

## Limitations

- **STIV is one-dimensional.** It measures the velocity component along the
  search line. That suits unidirectional flow, which is where discharge gauging
  happens, but it cannot resolve recirculation or vortex shedding. LS-PIV and
  particle tracking give 2-D vectors, and Table 1 of the paper compares STIV
  with PIV.
- **A flat, horizontal water surface** at a known level is assumed. Steep or
  strongly superelevated reaches break the planar mapping.
- **Wind waves** travelling at an angle to the flow, heavy rain, and specular
  glare all degrade the pattern, as the paper's own conclusions note.
- **The velocity index `alpha`** used for discharge is an assumption, not a
  measurement.
