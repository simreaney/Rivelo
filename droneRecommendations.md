# Drone recommendations for STIV

What to look for in a drone, and how to set it up, for river surface velocity
measurement with this repository. Each recommendation is tied to how the code
works ([`rivelo/config.py`](rivelo/config.py), [`rivelo/stabilise.py`](rivelo/stabilise.py),
[`rivelo/cameras.py`](rivelo/cameras.py)). The compression advice comes from
running this pipeline on footage encoded at different bit rates, described in
[§2](#2-compression).

## The short version

| | Minimum | Recommended | Why it matters here |
|---|---|---|---|
| **Resolution** | 2.7K (1080p for streams under ~15 m wide) | **4K UHD, 3840×2160, full sensor width** | Sets the ground sample distance (GSD) once the banks are in frame |
| **Frame rate** | 25/30 fps | **50/60 fps**; 100/120 fps for floods, *if* the mode keeps the full sensor width and the bit rate | Sets the fastest flow you can measure at a given GSD |
| **Codec** | H.264 long-GOP | **H.265 (HEVC) long-GOP** at the highest bit rate offered | In tests, H.265 needed half H.264's bit rate, and All-I *read high* at drone bit rates (§2) |
| **Bit rate** | H.265 ≥ 0.15 bits per pixel per frame; H.264 ≥ 0.3 | **H.265 ≥ 0.3 bits per pixel** (4K60 at ≥ 150 Mbps; 4K30 at ≥ 100 Mbps) | Too few bits and the faint water texture is lost, so stations fail (§2) |
| **Colour** | 8-bit, Normal profile | 8-bit Normal, or 10-bit if you need log | 8-bit log leaves too few grey levels across the water |
| **Gimbal** | 3-axis mechanical, pitches to −90° | same | Nadir view: one scale for the whole frame |
| **Hover** | GNSS (±0.5 m vertical, ±1.5 m horizontal) | **RTK** (±0.1 m) | Vertical error is a direct velocity scale error; horizontal drift is corrected in software |
| **Sensor** | 1/1.3-inch | **1-inch or 4/3** | Less noise on dull days, at dawn and dusk |
| **Exposure** | Manual or locked exposure, white balance and focus | Shutter ≤ GSD / U<sub>max</sub> (typically 1/500 s or faster) | Exposure changes and focus hunting add stripes and blur to the space-time image (STI) |
| **Flight log** | DJI `.SRT` "video captions" on | `.SRT` plus RTK | `rivelo info` reads altitude and zoom from it |
| **Wind rating** | ~10 m/s | ≥ 12 m/s, heavier airframe | Steadier hover in gusts |

Roughly: a current 4K/60 drone with a 1-inch sensor, 150 Mbps or more of H.265, a
flight log, and RTK if the budget allows it. More resolution than 4K helps
less than more frame rate, bit rate or hover precision.

---

## 1. Frame rate and resolution: one equation

STIV reads velocity from the slope of streaks in the space-time image:

```
U = (Sx / St) · tan φ        St = frame_step / fps        Sx ≈ GSD (one sample per image pixel)
```

The orientation analysis is accurate when the streaks lie near 45°
(`tan φ ≈ 1`). The paper validated `0.1 < tan φ < 7`, and the run warns
outside `0.2–4` ([`rivelo/analysis.py`](rivelo/analysis.py), `_TAN_PHI_ADVICE_BAND`).
At `frame_step: 1` that gives:

```
tan φ = U / (GSD × fps)
```

`frame_step` can always be increased for slow water. It cannot go below 1. So
**the frame rate sets the fastest flow you can measure well at a given GSD**,
and the resolution sets that GSD once you have chosen how much ground has to fit
in the frame.

### Choosing the GSD

Fly high enough to see **textured bank on both sides**: the stabiliser tracks
static ground and gives up below 6 features (README, "Getting good numbers").
For a 24 mm-equivalent lens (71.5° horizontal FOV), ground width ≈ 1.44 × altitude.

| Altitude above water | Ground width | GSD at 4K | GSD at 1080p |
|---|---|---|---|
| 20 m | 29 m | 0.75 cm | 1.5 cm |
| 40 m | 58 m | 1.5 cm | 3.0 cm |
| 60 m | 86 m | 2.25 cm | 4.5 cm |
| 100 m | 144 m | 3.75 cm | 7.5 cm |

### What frame rate does that GSD need?

For a 60 m wide frame (a ~40 m river with banks), the table gives the velocity at
`tan φ = 1` with `frame_step: 1`, and the velocity at which `tan φ` reaches 4,
where the run starts to warn:

| Resolution (GSD) | 25 fps | 30 fps | 50 fps | 60 fps | 100 fps | 120 fps |
|---|---|---|---|---|---|---|
| 1080p (3.1 cm) | 0.8 / 3.1 m/s | 0.9 / 3.8 | 1.6 / 6.3 | 1.9 / 7.5 | — | — |
| 2.7K (2.2 cm) | 0.6 / 2.2 | 0.7 / 2.7 | 1.1 / 4.4 | 1.3 / 5.3 | 2.2 / 8.8 | 2.7 / 10.6 |
| **4K (1.6 cm)** | 0.4 / 1.6 | 0.5 / 1.9 | 0.8 / 3.1 | **0.9 / 3.8** | 1.6 / 6.3 | 1.9 / 7.5 |
| 5.4K (1.1 cm) | 0.3 / 1.1 | 0.3 / 1.3 | 0.6 / 2.2 | 0.7 / 2.6 | 1.1 / 4.4 | 1.3 / 5.3 |

So:

- **4K/30 runs out at about 2 m/s** over a 40 m river. That is enough at low
  flow, but not for a spate.
- **4K/60 covers about 4 m/s**, which is most of what a hovering drone will be
  asked to measure. This is the recommended mode.
- **5.4K at 30 fps is worse for fast water than 4K/60.** The extra pixels make
  the GSD finer, so `tan φ` rises. The README's fallbacks for `tan φ > 4` at
  `frame_step: 1` (fly higher, or set a smaller `stiv.n_samples`) both throw the
  extra resolution away again. The second one also samples the search line more
  sparsely than the pixels without filtering first, which can alias fine texture.
- For slow water, high frame rates cost nothing. `rivelo info` suggests a
  `frame_step` that brings `tan φ` back near 1. Keep the clip long enough to
  give the STI plenty of rows after the step: 20–40 s is the default advice.

`rivelo info flight.mp4 --camera <drone> --altitude-m <h>` prints the GSD and the
suggested `frame_step` for 0.5, 1, 2 and 3 m/s before you analyse anything.

**Resolution still matters for texture.** A surface feature has to span a few
pixels to make a streak. Fine ripples on a small, slow stream need the GSD of
4K at low altitude, which is why 1080p is only a minimum for small channels.

### Check the frame-rate mode itself

- **Full sensor width.** The FOV presets in [`rivelo/cameras.py`](rivelo/cameras.py)
  assume the video uses the whole sensor width. Many 100/120 fps modes, digital
  zoom and portrait modes crop. In those modes, measure the scale on the ground
  (two targets a known distance apart at water level, or GCPs). Do not use the preset.
- **"Slow motion" modes.** Some drones record 100/120 fps but write the file
  with a 25/30 fps *playback* rate. The container then reports the wrong rate,
  and every velocity is wrong by the same factor. Use a normal video mode at the
  high rate. If you must use slow motion, set `video.fps_override` to the
  capture rate. Nothing in such a file shows the capture rate: its timestamps
  agree with the playback rate, so the frame-timing check in
  [`rivelo/video.py`](rivelo/video.py) cannot catch it. Check the mode at the
  site.
- **Constant frame rate.** `St` is assumed constant. Drones record constant
  frame rate; phones and screen recordings often do not.
- **Never use the controller's live feed** or a screen recording of it. It is
  low bit rate, often variable frame rate, and is not the camera's recording.

---

## 2. Compression

**Recommendation: H.265 long-GOP at the highest bit rate the drone offers,
aiming for at least 0.3 bits per pixel per frame. Do not choose all-intra
(All-I) over it.** That is the opposite of the common advice to avoid
inter-frame codecs for image velocimetry, so the evidence is below.

### Bits per pixel, not Mbps

A bit rate only means something relative to the pixels it covers:

```
bpp = bit rate / (width × height × fps)
```

| Mode | bpp |
|---|---|
| 4K/30 at 100 Mbps | 0.40 |
| 4K/30 at 150 Mbps | 0.60 |
| **4K/60 at 150 Mbps** | **0.30** |
| 4K/60 at 200 Mbps | 0.40 |
| 4K/120 at 150 Mbps | 0.15 |
| 5.4K/30 at 157 Mbps (the Air 2S example clip) | 0.31 |
| Controller live feed, ~1080p/30 at ~8 Mbps | ~0.13, and variable frame rate |

Raising the frame rate at a fixed bit rate lowers the bpp. 4K/120 at 150 Mbps has
half the bits per pixel of 4K/60.

### What was tested

Two tests, each running every encoding through the stock pipeline (`rivelo.analysis.run`).
The long-GOP encodes used DJI's structure: one I-frame per second and no
B-frames, which is what `ffprobe` shows in the example clip. Both tests can be
re-run with the scripts in [`tools/codec_test/`](tools/codec_test/README.md).

1. **Synthetic river, known truth.** `rivelo.synthetic` rendered losslessly
   (FFV1) at 1080p/30 with 90 px of drone drift, sway and yaw: once with the
   demo's strong texture and once with faint, fine texture (contrast 0.10,
   4 px). The renders were encoded with x264/x265 and scored against the true
   profile (relative RMSE over stations faster than 0.15 m/s).
2. **Real water.** `examples/DJI_0659.MP4` (Air 2S, 5.4K/30, H.265 at 157
   Mbps, fast rough water, median 1.77 m/s; git-ignored for size) was re-encoded
   at lower bit rates and analysed with
   [`examples/dji_0659_test.yaml`](examples/dji_0659_test.yaml). It was compared
   station by station with the analysis of the original file.

**Synthetic, faint texture: relative RMSE against the true velocity**

| bpp | H.265 long-GOP | H.264 long-GOP | H.264 All-I |
|---|---|---|---|
| lossless (FFV1) | 0.2% | | |
| ProRes 422 HQ (All-I, 3.75 bpp) | | | 0.2% |
| 0.8 | 0.2% | 0.2% | 0.3% |
| 0.4 | 0.2% | 0.2% | 0.6% |
| 0.2 | 0.3% | 0.2% | 3.0% |
| 0.1 | 0.3% | 0.4% | **47%** |
| 0.05 | 0.3% | 1.0% | **95%** |

The strong-texture scene gave the same pattern: All-I at 0.4% / 1.3% / 5.4% /
84% for 0.4 / 0.2 / 0.1 / 0.05 bpp; long-GOP at 0.2–0.3% everywhere.

**Air 2S clip: difference from the original 157 Mbps file (30 stations)**

| bpp (Mbps) | H.265 long-GOP | H.264 long-GOP | H.264 All-I |
|---|---|---|---|
| 0.31 (157) | *the original* | | RMSE 0.12 m/s (7%), **reads 5% high** |
| 0.15 (75) | RMSE 0.05 m/s (3%), no bias | RMSE 0.09 m/s (5%) | RMSE 0.23 m/s (13%), **reads 11% high** |
| 0.08 (40) | RMSE 0.05 m/s (3%), no bias | **22 of 30 stations fail** | |
| 0.04 (20) | RMSE 0.09 m/s (5%), no bias | **all 30 fail** | |
| 0.02 (10) | RMSE 0.11 m/s (6%), no bias | **all 30 fail** | |

### What the results show

1. **Long-GOP coding does not damage STIV at drone bit rates.** Motion-compensated
   prediction moves texture along with the flow, which is what STIV measures.
   The often-cited worry about I-frame "pulsing" did not appear in either test.
2. **H.265 needs about half H.264's bit rate.** On real water H.264
   collapsed below about 0.1 bpp. The encoder spent too few bits on the water and the
   stations failed for lack of coherent streaks. H.265 still gave a usable
   profile at 0.02 bpp.
3. **All-I is worse at equal bit rate, and its error is a bias, not noise.**
   It reads high in both tests. Each frame is coded independently, so the coding
   error flickers from frame to frame. In the STI, flicker is horizontal texture,
   which is the direction of very fast flow, and it probably pulls the estimate up.
   All-I only catches up at ProRes-class rates (≥ 0.4 bpp in the synthetic
   test; ProRes 422 HQ matched lossless). That costs 10–25× the storage of
   high-bit-rate H.265, with no measurable gain.
4. **Coherency does not show compression damage.** The re-encoded clips had
   *higher* median coherency (0.81–0.86) than the original (0.71) even as they
   drifted from it. Compression strips fine texture and noise and leaves
   smoother streaks. Do not judge a bit-rate setting by coherency.

### Limits of the test, and why 0.3 bpp

- The synthetic water slides rigidly downstream, which is the best case for
  long-GOP prediction. Real ripples form and decay. The real-clip test is the
  better guide, but it is one clip of fast, well-textured water. Slow, glassy
  water with faint texture will be more sensitive to bit rate.
- The real-clip reference is itself compressed (0.31 bpp H.265), so the test
  measures only the *extra* loss below that. Re-encoding also compounds the
  losses.
- x264/x265 are more efficient than a drone's hardware encoder at the same bit
  rate, so a drone will lose more than these numbers show.

Hence the margin: **H.265 at ≥ 0.3 bpp** (4K/60 at ≥ 150 Mbps), which is the
example clip's own quality and 4–8× the rate at which H.265 began to drift. Do not
go below **0.15 bpp** with H.265 or **0.3 bpp** with H.264. On an H.264-only drone, 4K/30
at 100 Mbps (0.40 bpp) is safer than 4K/60 at the same 100 Mbps (0.20 bpp),
unless the water is too fast for 30 fps (§1).

**Bit depth and chroma.** STIV uses only brightness, so 4:2:0 is fine and
4:2:2 gains nothing. 10-bit was not tested, and STIV does not need it.
Choose it only if it does not come with a lower bit rate.

---

## 3. Hover precision

What hurts STIV is **image motion during the clip**, not where the aircraft is
in absolute terms. A drift of one pixel per frame at 2 cm/px and 30 fps adds
**0.6 m/s** to every station. The pipeline handles most of this. It tracks
static bank features and moves the search-line samples with the camera
(similarity model: shift, rotation, uniform scale). On the synthetic demo the
residual is 0.24 px, with 59 px of drift absorbed. That changes what matters in
a hover specification:

| Motion | What happens in STIV | Spec that matters |
|---|---|---|
| Horizontal drift and sway | Removed by stabilisation, provided bank features stay in view and the section stays in frame (otherwise `out_of_frame`) | Typical GNSS hover (±1.5 m) is fine: at 1.5 cm GSD that is ~100 px, within range. Keep the section in the central part of the frame |
| Yaw | Removed (the similarity model includes rotation) | Gimbal in Follow mode; avoid yaw input during the clip |
| **Altitude change** | The image scale change is tracked, but **`m_per_px` is fixed**, so velocity is wrong by Δh/h | **Vertical hover accuracy.** ±0.5 m (GNSS/barometer) at 40 m is ±1.25%; RTK's ±0.1 m is ±0.25% |
| **Altitude above water** | Every velocity is proportional to it | **The largest scale error in most surveys.** Barometric height is relative to take-off and drifts. A 1 m error at 30 m is 3.3% on every velocity |

Recommendations:

1. **Prefer RTK** (or PPK), mainly for the vertical. With the water-surface
   elevation measured once (RTK pole at the waterline), the altitude above water
   is known to a few centimetres. Without RTK, use `--takeoff-height` with the
   `.SRT` log and measure the take-off point's height above the water. Better
   still, lay two targets a known distance apart at water level and check
   `m_per_px` against them.
2. **Beware vision positioning over water.** At low heights the downward
   cameras hold position by watching the surface below. Over flowing water they
   can see the river move and let the aircraft drift downstream with it. The
   stabiliser can remove that drift, but the drone may be descending or
   wandering at the same time. Fly high enough that the downward vision system
   is not in use, or disable vision positioning if the app allows it. Check
   the clip for steady downstream drift either way.
3. **Fly high enough to avoid rotor downwash**. Rings of ripples spreading
   from under the drone are motion that is not the flow. This is mainly a
   problem at low height, and heavier aircraft push it higher. Watch the live
   view for rings before you start recording. If you need a fine GSD on a small
   stream, a telephoto camera from higher up is better than a wide camera from
   low down (see §4).
4. **Wind**: hover stability in gusts improves with mass and wind rating. Wind
   also writes its own ripples on the water. They move with the wind, not the
   flow, and bias STIV, especially on slow reaches. That is a weather limit,
   not a drone one.
5. **Gimbal**: a 3-axis mechanical gimbal set to exactly −90°. Tilt makes the
   scale vary across the frame. With a 24 mm-equivalent lens, 2° of tilt
   changes the scale by about 5% at the frame edge and under 2% in the central
   third. That is another reason to keep the section central. Avoid electronic
   stabilisation, horizon-levelling and FPV-style "RockSteady" modes. They warp
   each frame differently, and the stabiliser's model does not include that.

---

## 4. Camera and lens

- **Rectilinear lens with distortion correction on.** The `scale` method assumes one
  GSD across the frame. Leave the drone's dewarping on and keep the
  cross-section away from the frame edges. Avoid fisheye FPV cameras.
- **A telephoto second camera is useful** (e.g. a 70 mm-equivalent): the same GSD
  from about three times higher, so less downwash and a steadier hover relative
  to the GSD. Two caveats: the frame must still contain static bank for the
  stabiliser, and the presets in `rivelo.cameras` cover only the main (wide)
  camera. Give `--hfov-deg` for the telephoto, converted from the diagonal FOV
  with `rivelo.cameras.hfov_from_diagonal`.
- **Sensor size.** STIV needs texture with contrast above the noise. Sensor
  noise is random from frame to frame. It lowers coherency, and it uses up bit
  rate. A 1-inch or 4/3 sensor keeps usable texture on overcast days and in low
  sun.
- **Lock exposure, white balance and focus.** STI rows are frames. An exposure
  step brightens a whole row at once and draws a horizontal stripe. STIV mostly
  rejects stripes as out-of-range velocities, but they lower coherency. Low-contrast
  water is exactly what makes autofocus hunt. Use manual focus at infinity, or
  AF lock.
- **Fast shutter; skip the ND filter.** During the exposure the texture smears by `U × t / GSD` pixels along the flow. Keep that to about one
  pixel: `t ≤ GSD / U`. At 1.5 cm GSD and 2 m/s that is 1/130 s. Daylight auto
  exposure is usually 1/500 s or faster. The "180° rule" (1/60 s at 30 fps)
  would blur by 2 px.
- **Circular polariser (optional).** It cuts sky reflection and sun glint, so
  more of the surface texture and suspended sediment is visible. Sun glint is
  the main cause of saturated, textureless patches in nadir footage when the
  sun is high. A polariser, or moving the drone sideways so the glint falls off the
  section, both help.
- **Colour profile.** The water fills only a narrow band of brightness. An 8-bit
  log profile (D-Log, etc.) squeezes that band into fewer grey levels. Use the
  Normal profile in 8-bit. 10-bit log is fine if you need it for other reasons,
  but gives STIV no advantage, since each STI is normalised anyway.
- **Thermal (specialist).** A radiometric thermal camera (typically 640×512 at
  30 fps) can see surface temperature texture at night or on glassy water. Its
  GSD is coarse, so it suits wide, fast rivers. Check that the temperature
  texture is really there before relying on it.

---

## 5. Logging, storage and practicalities

- **Turn on the flight log.** DJI calls it "video captions"; it writes an `.SRT` beside the video. `rivelo
  info`, `rivelo pick` and the notebook wizard read the height above take-off and
  the focal length (digital zoom) from it.
- **Storage**: a V30 or faster card. 150 Mbps is ~1.1 GB per minute.
- **Battery**: a 30 s clip needs little, but repeat each section 2–3 times. The
  spread between repeats is the best uncertainty estimate you will get, and it
  also shows up wind and drift problems.
- **Weight class**: a sub-250 g drone is much easier to fly legally near people
  and over rivers in towns in many jurisdictions. Current models meet most of
  this list; what you give up is RTK and the steadier hover of a heavier airframe
  in wind. Check your local rules.
- **Processing load**: the pipeline decodes every frame through OpenCV.
  5.4K H.265 decodes noticeably slower than 4K, for little gain (§1).

---

## 6. Field settings checklist

```
Mode            Normal video (not Slow Motion, not Hyperlapse, no digital zoom)
Resolution      3840×2160, 16:9, full sensor width
Frame rate      50 or 60 fps (100/120 fps for floods if not cropped)
Codec           H.265, highest bit-rate setting
Colour          Normal, 8-bit (or 10-bit)
Exposure        Manual or AE-locked; 1/500 s or shorter; lowest ISO that allows
White balance   Fixed (sunny/cloudy), not auto
Focus           MF at infinity or AF-lock
Gimbal          −90°, Follow mode; no EIS / horizon balancing
Captions        On (.SRT flight log)
Flight          RTK if available; hover high enough to clear downwash and
                vision positioning; both banks in frame; section near the
                centre; 30 s steady hover, no stick input; 2–3 repeats
Before leaving  rivelo info flight.mp4 --camera <drone> --takeoff-height <m>
                (check fps, GSD, suggested frame_step, logged altitude)
```
