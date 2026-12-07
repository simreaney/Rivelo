"""How far can real drone footage be compressed before Rivelo's STIV notices?

Re-encodes the Air 2S example clip (5.4K/30, H.265 at 157 Mbps) at lower bits
per pixel as H.264 and H.265 long-GOP -- one I-frame per second and no
B-frames, as the original is -- and as H.264 all-intra, analyses each with
examples/dji_0659_test.yaml, and compares it station by station with the
analysis of the original file.  The original is itself compressed, so this
measures only the extra loss below 0.31 bits per pixel.

These are the real-clip results in section 2 of droneRecommendations.md::

    python tools/codec_test/real_clip.py [OUT_DIR]

OUT_DIR defaults to build/codec_test/real_clip.  The clip is not in the
repository (it is git-ignored for size); put it at examples/DJI_0659.MP4
first.  Takes about 10 minutes; the encodes are kept, so a re-run only repeats
the analyses.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from rivelo.analysis import run as run_analysis  # noqa: E402
from rivelo.config import Config  # noqa: E402
from rivelo.video import probe  # noqa: E402

SRC = REPO / "examples" / "DJI_0659.MP4"
SURVEY = REPO / "examples" / "dji_0659_test.yaml"
LONG_GOP_BPPS = (0.15, 0.08, 0.04, 0.02)
ALL_I_BPPS = (0.31, 0.15)


def analyse(video: Path, out_dir: Path):
    raw = yaml.safe_load(SURVEY.read_text())
    raw["video"]["path"] = str(video)
    raw["output"].update(out_dir=str(out_dir), save_sti_images=False, save_diagnostics=False)
    cfg = Config.from_dict(raw, base=SURVEY.parent)
    t0 = time.time()
    res = run_analysis(cfg, progress=False)
    v = np.asarray(res.velocities, float)
    failed = sum(1 for s in res.stations
                 if "interpolated" in s.flags or not np.isfinite(s.velocity_ms))
    coherency = float(np.nanmedian([s.coherency for s in res.stations]))
    return v, failed, coherency, time.time() - t0


def encoder_args(codec: str, kbps: int) -> list[str]:
    if codec == "h265_longgop":
        return ["-c:v", "libx265", "-preset", "veryfast", "-b:v", f"{kbps}k",
                "-pix_fmt", "yuv420p", "-tag:v", "hvc1", "-x265-params",
                f"log-level=error:keyint=30:min-keyint=30:bframes=0:"
                f"vbv-maxrate={kbps}:vbv-bufsize={kbps}"]
    gop = "30" if codec == "h264_longgop" else "1"
    return ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k",
            "-maxrate", f"{kbps}k", "-bufsize", f"{kbps}k", "-g", gop, "-bf", "0",
            "-pix_fmt", "yuv420p"]


def main() -> int:
    if not SRC.exists():
        print(f"{SRC.relative_to(REPO)} is not here: it is git-ignored for size, so copy "
              "the clip in first", file=sys.stderr)
        return 1
    out = Path(sys.argv[1] if len(sys.argv) > 1 else REPO / "build" / "codec_test" / "real_clip")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    info = probe(str(SRC))
    pix_rate = info.width * info.height * info.fps
    duration = info.duration_s

    ref, failed, coh, dt = analyse(SRC, out / "runs" / "original")
    mbps = SRC.stat().st_size * 8 / duration / 1e6
    rows = [dict(codec="original_h265_longgop", bpp=round(mbps * 1e6 / pix_rate, 3),
                 mbps=round(mbps, 1), rmse_vs_original_ms=0.0, mean_diff_ms=0.0,
                 median_u_ms=float(np.nanmedian(ref)), n_failed=failed,
                 median_coherency=coh, analysis_s=round(dt, 1))]
    print(json.dumps(rows[-1]), flush=True)

    variants = [(c, b) for b in LONG_GOP_BPPS for c in ("h265_longgop", "h264_longgop")]
    variants += [("h264_allI", b) for b in ALL_I_BPPS]
    for codec, bpp in variants:
        f = out / f"{codec}_{bpp}.mp4"
        if not f.exists():
            kbps = int(round(bpp * pix_rate / 1000))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(SRC),
                            "-map", "0:v:0", "-an", *encoder_args(codec, kbps), str(f)],
                           check=True)
        v, failed, coh, dt = analyse(f, out / "runs" / f.stem)
        both = np.isfinite(v) & np.isfinite(ref)
        d = v[both] - ref[both]
        mbps = f.stat().st_size * 8 / duration / 1e6
        rows.append(dict(
            codec=codec, bpp=bpp, mbps=round(mbps, 1),
            rmse_vs_original_ms=float(np.sqrt(np.mean(d ** 2))) if both.any() else None,
            mean_diff_ms=float(np.mean(d)) if both.any() else None,
            median_u_ms=float(np.nanmedian(v)) if np.isfinite(v).any() else None,
            n_failed=failed, median_coherency=coh, analysis_s=round(dt, 1)))
        print(json.dumps(rows[-1]), flush=True)
        (out / "results.json").write_text(json.dumps(rows, indent=1))

    med = rows[0]["median_u_ms"]
    print()
    print(f"{'codec':22} {'bpp':>6} {'Mbps':>6} {'RMSE vs original':>17} {'mean diff':>10} "
          f"{'failed':>6} {'coherency':>9}")
    for r in rows:
        if r["rmse_vs_original_ms"] is None:
            rmse, diff = "all failed", "-"
        else:
            rmse = f"{r['rmse_vs_original_ms']:.3f} ({100 * r['rmse_vs_original_ms'] / med:.0f}%)"
            diff = f"{r['mean_diff_ms']:+.3f}"
        print(f"{r['codec']:22} {r['bpp']:6.3f} {r['mbps']:6.1f} {rmse:>17} {diff:>10} "
              f"{r['n_failed']:6d} {r['median_coherency']:9.2f}")
    print(f"\nresults in {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
