"""Does video compression bias Rivelo's STIV?  Synthetic rivers, known profile.

Renders the synthetic river of :mod:`rivelo.synthetic` losslessly (FFV1), encodes
it at matched bits per pixel as H.264 and H.265 long-GOP -- one I-frame per
second and no B-frames, the structure DJI drones record -- and as H.264
all-intra, plus one ProRes 422 HQ copy, then analyses every file with the stock
pipeline and scores it against the true velocity profile.

These are the synthetic results in section 2 of droneRecommendations.md::

    python tools/codec_test/synthetic_river.py [OUT_DIR]

OUT_DIR defaults to build/codec_test/synthetic.  Takes about 5 minutes; the
encodes are kept, so a re-run only repeats the analyses.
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

import rivelo.synthetic as syn  # noqa: E402
from rivelo.analysis import run as run_analysis  # noqa: E402
from rivelo.config import Config  # noqa: E402

W, H, FPS, DUR = 1920, 1080, 30.0, 12.0
PIX_RATE = W * H * FPS
N_STATIONS = 25
BPPS = (0.05, 0.1, 0.2, 0.4, 0.8)
#: Stations slower than this are left out of the relative error, as in `rivelo demo`.
MOVING_MS = 0.15

SCENES = {
    # the texture `rivelo demo` uses: strong, 6 px correlation length
    "textured": dict(texture_contrast=0.35, texture_scale_px=6.0),
    # faint, finer ripples -- closer to a smooth real river
    "subtle": dict(texture_contrast=0.10, texture_scale_px=4.0),
}


class _FFV1Writer:
    """Stands in for cv2.VideoWriter: frames piped to ffmpeg as lossless FFV1."""

    def __init__(self, path: Path, fps: float, w: int, h: int):
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
             "-c:v", "ffv1", "-level", "3", "-pix_fmt", "yuv420p", str(path)],
            stdin=subprocess.PIPE)

    def write(self, frame):
        self.proc.stdin.write(np.ascontiguousarray(frame).tobytes())

    def release(self):
        self.proc.stdin.close()
        if self.proc.wait():
            raise RuntimeError("ffmpeg failed writing the lossless master")


def _ffv1_open_writer(path, fps, w, h):
    p = Path(path).with_suffix(".mkv")
    return _FFV1Writer(p, fps, w, h), p


# rivelo.synthetic writes MPEG-4 part 2 by default, which is itself lossy.
syn._open_writer = _ffv1_open_writer


def encoder_args(bpp: float) -> dict[str, list[str]]:
    """ffmpeg output options for each codec at ``bpp`` bits per pixel per frame."""
    kbps = int(round(bpp * PIX_RATE / 1000))
    vbv = ["-maxrate", f"{kbps}k", "-bufsize", f"{kbps}k"]
    x265 = (f"log-level=error:keyint=30:min-keyint=30:bframes=0:"
            f"vbv-maxrate={kbps}:vbv-bufsize={kbps}")
    return {
        "h264_longgop": ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k", *vbv,
                         "-g", "30", "-bf", "0", "-pix_fmt", "yuv420p"],
        "h265_longgop": ["-c:v", "libx265", "-preset", "fast", "-b:v", f"{kbps}k",
                         "-pix_fmt", "yuv420p", "-x265-params", x265],
        "h264_allI": ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k", *vbv,
                      "-g", "1", "-bf", "0", "-pix_fmt", "yuv420p"],
    }


def encode(src: Path, dst: Path, args: list[str]) -> None:
    if not dst.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), *args, str(dst)],
                       check=True)


def score(river: syn.SyntheticRiver, video: Path, out_dir: Path) -> dict:
    """Analyse ``video`` and compare it with the river's true profile."""
    raw = syn.make_config(river, video, out_dir, n_stations=N_STATIONS)
    raw["output"]["save_sti_images"] = False
    cfg = Config.from_dict(raw)
    t0 = time.time()
    res = run_analysis(cfg, progress=False)
    elapsed = time.time() - t0

    _, truth = river.truth_profile(N_STATIONS, edge_trim=cfg.section.edge_trim)
    got = np.asarray(res.velocities, float)
    m = (truth > MOVING_MS) & np.isfinite(got)
    err = got[m] - truth[m]
    return dict(
        rmse_ms=float(np.sqrt(np.mean(err ** 2))) if m.any() else None,
        bias_ms=float(np.mean(err)) if m.any() else None,
        rel_rmse_pct=float(100 * np.sqrt(np.mean((err / truth[m]) ** 2))) if m.any() else None,
        n_failed=sum(1 for s in res.stations
                     if "interpolated" in s.flags or not np.isfinite(s.velocity_ms)),
        median_coherency=float(np.nanmedian([s.coherency for s in res.stations])),
        analysis_s=round(elapsed, 1),
    )


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else REPO / "build" / "codec_test" / "synthetic")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for scene, texture in SCENES.items():
        river = syn.SyntheticRiver(
            width_px=W, height_px=H, fps=FPS, duration_s=DUR, m_per_px=0.02,
            bank_top_px=240, bank_bottom_px=840, v_max_ms=1.2, noise=0.02,
            drone_drift_px=90.0, drone_sway_px=90.0 / 8, drone_yaw_deg=1.5, seed=7, **texture)
        master = out / f"{scene}_master.mkv"
        if not master.exists():
            print(f"rendering {master.name} ...", flush=True)
            syn.render(river, master, progress=False)

        variants = [("lossless_ffv1", None, master)]
        prores = out / f"{scene}_prores422hq.mov"
        encode(master, prores, ["-c:v", "prores_ks", "-profile:v", "3"])
        variants.append(("prores422hq_allI", None, prores))
        for bpp in BPPS:
            for codec, args in encoder_args(bpp).items():
                f = out / f"{scene}_{codec}_{bpp}.mp4"
                encode(master, f, args)
                variants.append((codec, bpp, f))

        for codec, bpp, f in variants:
            mbps = f.stat().st_size * 8 / DUR / 1e6
            row = dict(scene=scene, codec=codec, target_bpp=bpp, mbps=round(mbps, 1),
                       bpp=round(mbps * 1e6 / PIX_RATE, 3))
            row.update(score(river, f, out / "runs" / f.stem))
            rows.append(row)
            print(json.dumps(row), flush=True)
            (out / "results.json").write_text(json.dumps(rows, indent=1))

    print()
    print(f"{'scene':9} {'codec':17} {'bpp':>6} {'Mbps':>6} {'rel RMSE':>9} {'bias m/s':>9} "
          f"{'failed':>6} {'coherency':>9}")
    for r in rows:
        rel = "-" if r["rel_rmse_pct"] is None else f"{r['rel_rmse_pct']:.1f}%"
        bias = "-" if r["bias_ms"] is None else f"{r['bias_ms']:+.3f}"
        print(f"{r['scene']:9} {r['codec']:17} {r['bpp']:6.3f} {r['mbps']:6.1f} {rel:>9} "
              f"{bias:>9} {r['n_failed']:6d} {r['median_coherency']:9.2f}")
    print(f"\nresults in {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
