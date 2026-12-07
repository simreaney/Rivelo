# Video compression tests

The evidence behind the codec and bit-rate advice in
[`droneRecommendations.md`](../../droneRecommendations.md) §2: does H.264,
H.265 or all-intra coding, at a given number of bits per pixel, change what
Rivelo measures with its default velocity method, STIV?

```bash
python tools/codec_test/synthetic_river.py   # ~5 min: scored against a known velocity profile
python tools/codec_test/real_clip.py         # ~10 min: scored against the original drone file
```

- **synthetic_river.py** renders the `rivelo.synthetic` river losslessly (FFV1,
  1080p/30, 90 px of drone drift, sway and yaw). It renders two scenes, the
  demo's strong texture and a faint, fine one. It encodes each at 0.05–0.8 bits
  per pixel as H.264 and H.265 long-GOP and H.264 all-intra, plus ProRes 422 HQ,
  and reports the error against the true profile.
- **real_clip.py** re-encodes `examples/DJI_0659.MP4` (Air 2S, 5.4K/30, H.265
  at 157 Mbps) down to 0.02 bits per pixel. It analyses each file with
  `examples/dji_0659_test.yaml` and compares it station by station with the
  original. The clip is git-ignored for size, so copy it into `examples/` first.

The long-GOP encodes copy what DJI drones record: one I-frame per second and no
B-frames. Each script writes `results.json` and prints a table. The output goes
to `build/codec_test/` unless a folder is given as the first argument. Encodes
are kept, so a re-run only repeats the analyses.

Needs ffmpeg with libx264, libx265 and prores_ks. Results move slightly with
encoder versions. Software encoders are also more efficient than a drone's
hardware encoder, so a drone at the same bit rate will do somewhat worse.
