# The iPhone app

[← Back to the README](../README.md)

The iPhone app measures surface velocity in the field from the phone's own
camera, with no drone. Stand on a bank or a bridge, aim at the river, and the
app takes you from the water level to a velocity profile in six screens. The
**LiDAR scanner supplies the scale**, so you need no flight height, ground
control points or tape measure.

It runs **STIV** only, with the paper's Eq. (14) estimator or the histogram
peak (see [the methods](methods.md#stiv-space-time-image-velocimetry)). LS-PIV,
particle tracking and the FFT estimator are not yet on the phone, but a survey
it exports can be re-analysed with them on a computer.

This page is the user's guide. The technical detail is in the app's own folder:

- [`ios/README.md`](../ios/README.md): how the scale, the camera-motion
  correction and the map registration work, with their error budgets;
- [`ios/DEPLOYING.md`](../ios/DEPLOYING.md): putting the app on a phone;
- [`ios/TESTING.md`](../ios/TESTING.md): what the tests prove, and the field
  checks.

---

## What you need

- An iPhone on **iOS 17 or later**. To measure the water level with LiDAR it
  must be a **Pro or Pro Max from the iPhone 12 onwards**. Other iPhones run the
  app with a camera height you type in.
- The app is not on the App Store. Install it from a Mac with **Xcode 16 or
  later**, with a cable and a free Apple ID, or from TestFlight if someone with
  a developer account has invited you.
  [`ios/DEPLOYING.md`](../ios/DEPLOYING.md) walks through each route.
- Water with visible texture: ripples, boils, foam or debris. A glassy pool
  cannot be measured, by this app or any other.

---

## A survey, screen by screen

1. **Welcome.** What the app measures, what it needs, and what it cannot do.

2. **Water level.** Aim at the **waterline**, where the water meets the bank,
   rather than at the water itself: water absorbs LiDAR's infrared, while the
   waterline is at water level by definition. The app fits the level of the
   water surface from the returns. Close in (a flume, a culvert, a footbridge)
   the sensor can reach the water directly, and a switch records that case.
   Without LiDAR, enter the camera's height above the water instead.

3. **Cross-section.** Tap the two ends of the section on the camera view, then a
   point downstream. The width appears in metres as soon as the second end is
   tapped: if it reads 2 m on a 20 m river, the water level is wrong, and you
   find out before recording. The app then outlines the water itself, for you
   to accept or redraw, and warns if the water seems to flow away from your
   downstream point. When a bank is too far away to tap accurately, or out of
   view, **Pick the section on a map** instead (see below).

4. **Settings.** The frame step comes first, because it decides whether the
   velocities land in the range where STIV is accurate. The other settings,
   including the angle estimator, are folded away, with the same defaults as
   the Python package.

5. **Record.** Hold the phone as still as you can for the recording (thirty
   seconds by default). A banner shows the quality of the phone's motion
   tracking: excessive movement degrades the tracking, and with it the scale
   every velocity is multiplied by.

6. **Results.** The velocity profile with its uncertainty, a flow map with an
   arrow per station, the station table, and the reasons to doubt any part of
   it. The **frame step is live** here: the recording keeps every frame, so
   moving the control re-runs the analysis in a second or two, and you can tune
   the measurement while looking at the answer instead of recording again.

---

## How it measures

**The scale.** ARKit's world frame is aligned with gravity, and still water is
horizontal, so the water surface is a flat plane at one height. LiDAR reaches
only about five metres, but that is enough to measure the height of the
waterline close by. Every pixel can then be projected onto that plane, which
gives metres on the water out to a far bank no depth sensor could reach.

**The cost.** The far-field scale is extrapolated, so its error grows with
range. The largest term goes as range divided by camera height: a phone 1.5 m
up on a bank looking 30 m across is much worse off than the same phone on a 6 m
bridge. That is why the app tells you to stand higher. The error is reported
per station and flagged, rather than left in a footnote.

**Camera motion.** The search-line points are fixed points on the water plane,
projected into every frame through the phone's full 3-D pose, so a moving hand
never enters the space-time images. A cross-check aligns patches of static
ground to catch drift in the phone's tracking, and corrects a small residual.
This replaces the drone footage's image-based motion compensation entirely.

[`ios/README.md`](../ios/README.md) derives all three.

---

## A cross-section from a map

The error of a tap grows with the square of its range, so a fingertip on a bank
60 m away can be ten metres out. A bank that far away, or one not in view at
all (from a bridge in mid-river), can be picked on a satellite map instead.

The map is tied to the camera by GPS and the compass, which are good to a few
metres and a few degrees (much worse beside steel). The section is drawn on the
camera view with how far out it may be, and two taps line it up:

- **Near end:** tap where it really is, close by, where a tap is accurate. This
  takes out the GPS error.
- **Far end:** tap it however far away it is. Only the direction of the tap is
  used, which is accurate at any range, and this takes out the compass error.

The map then contributes only the section's length; the scale still comes from
the water plane. A section from the map is saved with its latitude and
longitude, and so is every station. The satellite view needs a data
connection, so open it before walking out of signal.

---

## What you get

Each analysis is saved as soon as it finishes, in a folder per recording that
the Files app shows under *On My iPhone → Rivelo*. The share button sends the
same files.

| File | Contents |
|---|---|
| `velocity.csv` | per station, with the same columns as the Python package, then the phone's own (including latitude and longitude for a map section) |
| `summary.json`, `report.txt` | the run summary and its warnings |
| `velocity_map.png` | an arrow per station, drawn in plan and true to scale on the water |
| `report.pdf` | the headline velocities, the survey and every warning, the figures, the station table and the survey, on A4 pages |
| `survey.yaml` | the survey as a Rivelo survey file, for re-analysis on a computer |

**Re-analysing on a computer.** The phone's projection onto the water plane is
exactly what the Python package fits from ground control points, so
`survey.yaml` carries it over losslessly. Film the section with any camera at
the same time, fill in `video.path`, and run `rivelo run survey.yaml`, with
`--method` and `--compare` to try the other methods. See
[Re-analysing an iPhone survey](python-package.md#re-analysing-an-iphone-survey).

---

## What it does not do

- **Discharge.** The app reports surface velocity only. For discharge, use the
  [Python package](methods.md#from-surface-velocity-to-discharge).
- **LS-PIV, particle tracking and the FFT estimator.** STIV only, for now.
- **Save the video.** Only the space-time images are kept, so a recording cannot
  be re-analysed with a different section. The frame step can still be retuned
  afterwards, since every frame is recorded.
- **Record for as long as you like.** Every frame is kept in memory, within a
  300 MB budget. The defaults fit comfortably; many long search lines do not,
  and the app then shortens the recording or thins the lines, and says so before
  it starts.
- **Correct rolling shutter.** iOS gives no readout time, so the slight tilt
  rolling shutter puts on streaks in an oblique view is not corrected.

---

## Before trusting it

Two checks in the field are worth more than all the automated tests, because
they are the only ones that see real water, real light and a real hand. Do both
at each new site and with each new phone:

- **A null test.** Record still water, or a textured wall. No station may report
  a confident non-zero velocity.
- **A known velocity.** Time floats over a measured reach beside the section,
  and compare their speeds with the stations they passed.

[`ios/TESTING.md`](../ios/TESTING.md#4-in-the-field) gives the full protocol and
what to note for each run. [Getting good numbers](good-numbers.md) applies to
the phone as much as to a drone.
