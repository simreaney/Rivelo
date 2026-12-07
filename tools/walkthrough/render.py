"""Edit the captured walkthrough into a 1080p video.

Reads ``capture/events.json`` and its screenshots (see ``capture.py``) and
composes: a full-screen title over the drone footage, eased camera moves that
zoom into the part of the screen each action is about, a drawn cursor with
click ripples, lower-third chapter headings, a sped-up run of the analysis
and an end card.  Frames are piped to ffmpeg (H.264, yuv420p, faststart).

    python tools/walkthrough/render.py                 # full video
    python tools/walkthrough/render.py --stills 12,40  # check frames at 12 s, 40 s
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import REPO  # noqa: E402

W, H, FPS = 1920, 1080, 30
VIDEO = REPO / "examples" / "DJI_0659.MP4"
AVENIR = "/System/Library/Fonts/Avenir Next.ttc"
_FACE = {"bold": 0, "demi": 2, "medium": 5, "regular": 7, "heavy": 8}

NAVY = (13, 54, 107)
DEEP = (7, 26, 51)
BLUE = (42, 120, 214)
ORANGE = (235, 104, 52)
ORANGE_LIGHT = (255, 150, 105)
WHITE = (255, 255, 255)

#: Zoom limit: the narrowest crop, in CSS pixels (the screen is 1440 wide).
MIN_CROP_W = 640
#: Cursor sprite: height (output px at no zoom) and the tip's inset, in sprite units.
CURSOR_H = 44
CURSOR_OFF = 1.8
SYMBOLS = "/System/Library/Fonts/SFNS.ttf"


def font(face: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(AVENIR, size, index=_FACE[face])


def smooth(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def ease_in_out(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


# --------------------------------------------------------------------------- #
# tracks
# --------------------------------------------------------------------------- #
@dataclass
class Track:
    """Piecewise motion: hold a value, then ease to the next over a span."""

    keys: list = field(default_factory=list)       # (t_start, t_end, value_from, value_to)
    value: object = None
    t: float = 0.0

    def move(self, t0: float, dur: float, to) -> None:
        if self.value is None:
            self.value = to
        self.keys.append((t0, t0 + max(dur, 1e-6), self.value, to))
        self.value = to

    def set(self, t0: float, to) -> None:
        self.move(t0, 1e-6, to)

    def at(self, t: float, lerp):
        cur = self.keys[0][2] if self.keys else self.value
        for t0, t1, a, b in self.keys:
            if t < t0:
                break
            cur = b if t >= t1 else lerp(a, b, ease_in_out((t - t0) / (t1 - t0)))
        return cur


def lerp_box(a, b, u):
    """Centre moves linearly, size geometrically: zooms read as even speed."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy, bcx, bcy = ax + aw / 2, ay + ah / 2, bx + bw / 2, by + bh / 2
    w = math.exp(math.log(aw) + (math.log(bw) - math.log(aw)) * u)
    cx, cy = acx + (bcx - acx) * u, acy + (bcy - acy) * u
    return (cx - w / 2, cy - w * 9 / 32, w, w * 9 / 16)


def lerp_pt(a, b, u):
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)


# --------------------------------------------------------------------------- #
# the edit
# --------------------------------------------------------------------------- #
class Edit:
    def __init__(self, cap: Path, run_output: Path | None):
        meta = json.loads((cap / "events.json").read_text())
        self.cap = cap
        self.vw, self.vh = meta["viewport"]["width"], meta["viewport"]["height"]
        self.scale = meta["scale"]
        self.events = meta["events"]
        self.run_output = run_output
        self.full = (0.0, 0.0, float(self.vw), float(self.vh))

        self.t = 0.0
        self.shots: list = []          # (t0, t1, kind, payload)
        self.cam = Track()
        self.cursor = Track()
        self.cursor_alpha = Track()
        self.ripples: list = []        # (t, (x, y))
        self.presses: list = []        # (t,)
        self.thirds: list = []         # (t0, t1, chapter)
        self.keycaps: list = []        # (t0, t1, [keys], label)
        self.badges: list = []         # (t0, t1, text)
        self.cards: list = []          # (t0, t1, kind)
        self.cur_img: str | None = None
        self.marks: list = []          # (t, kind, note): where each event starts

    # -- framing ------------------------------------------------------- #
    def frame(self, focus, min_w: float = MIN_CROP_W) -> tuple:
        """A 16:9 crop around ``focus``, no tighter than ``min_w``, inside the screen."""
        if focus is None:
            return self.cam.value or self.full
        x, y, w, h = focus
        cx, cy = x + w / 2, y + h / 2
        cw = max(w * 1.06, h * 1.06 * 16 / 9, min_w)
        cw = min(cw, self.vw)
        ch = cw * 9 / 16
        x0 = min(max(cx - cw / 2, 0.0), self.vw - cw)
        y0 = min(max(cy - ch / 2, 0.0), self.vh - ch)
        return (x0, y0, cw, ch)

    def include(self, box, pt, margin=0.12):
        """Shift ``box`` the least distance that brings ``pt`` well inside it."""
        x, y, w, h = box
        mx, my = w * margin, h * margin
        nx = min(max(x, pt[0] + mx - w), pt[0] - mx)
        ny = min(max(y, pt[1] + my - h), pt[1] - my)
        nx = min(max(nx, 0.0), self.vw - w)
        ny = min(max(ny, 0.0), self.vh - h)
        return (nx, ny, w, h)

    # -- image track ---------------------------------------------------- #
    def show(self, t0: float, img: str, fade: float = 0.25) -> None:
        """From ``t0`` the screen is ``img`` (cross-faded from the one before)."""
        if img == self.cur_img:
            return
        self.shots.append((t0, "img", img, self.cur_img, fade if self.cur_img else 0.0))
        self.cur_img = img

    def seq(self, t0: float, imgs: list, times: list) -> None:
        """Play ``imgs`` at the given offsets from ``t0`` (no cross-fades)."""
        for img, dt in zip(imgs, times):
            self.shots.append((t0 + dt, "img", img, self.cur_img, 0.0))
            self.cur_img = img

    def cam_to(self, t0: float, box, min_dur=0.7, max_dur=1.5) -> float:
        cur = self.cam.value or self.full
        d = math.hypot(box[0] + box[2] / 2 - cur[0] - cur[2] / 2, box[1] + box[3] / 2 - cur[1] - cur[3] / 2)
        z = abs(math.log(box[2] / cur[2]))
        dur = 0.0 if d < 1 and z < 0.01 else min(max_dur, max(min_dur, 0.55 + d / 900 + z * 0.7))
        self.cam.move(t0, dur, box)
        return dur

    def cursor_to(self, t0: float, pt) -> float:
        if self.cursor.value is None:
            # Enter from below the point, fading in.
            start = (pt[0] + 140, pt[1] + 120)
            self.cursor.set(t0, start)
            self.cursor_alpha.set(0.0, 0.0)
            self.cursor_alpha.move(t0, 0.3, 1.0)
        cur = self.cursor.value
        d = math.hypot(pt[0] - cur[0], pt[1] - cur[1])
        dur = 0.0 if d < 1 else min(1.0, max(0.35, 0.3 + d / 1300))
        self.cursor.move(t0, dur, pt)
        return dur

    # -- events --------------------------------------------------------- #
    def build(self) -> None:
        t = 0.0
        title_dur = 6.5
        self.cards.append((0.0, title_dur, "title"))
        t = title_dur - 0.9                          # cross-fade into the notebook
        self.notebook_start = t
        self.cam.set(0.0, self.full)
        pending = None
        for ev in self.events:
            k = ev["kind"]
            if k == "chapter":
                pending = ev
                continue
            start = t
            if k == "view":
                self.show(t, ev["img"])
                box = self.frame(ev["focus"], ev.get("min_w", MIN_CROP_W))
                t += self.cam_to(t, box) + ev["hold"]
            elif k in ("click", "hover"):
                self.show(t, ev["before"])
                pt = tuple(ev["at"])
                cam = self.cam.value or self.full
                need = self.include(cam, pt)
                lead = self.cam_to(t, need, min_dur=0.5, max_dur=0.9) if need != cam else 0.0
                move = self.cursor_to(t + lead * 0.4, pt)
                t += lead * 0.4 + move + 0.08
                if k == "click":
                    self.ripples.append((t, pt))
                    self.presses.append(t)
                    t += 0.12
                if ev.get("after"):
                    self.show(t, ev["after"], fade=0.12)
                if ev.get("focus"):
                    t += 0.15
                    t += self.cam_to(t, self.frame(ev["focus"]))
                t += ev.get("hold", 0.3)
            elif k == "type":
                if ev.get("focus"):
                    t += self.cam_to(t, self.frame(ev["focus"]))
                n = len(ev["imgs"])
                self.seq(t, ev["imgs"], [i * 0.14 for i in range(n)])
                t += 0.14 * n + ev["hold"]
            elif k == "keys":
                self.show(t, ev["before"])
                if ev.get("focus"):
                    t += self.cam_to(t, self.frame(ev["focus"]))
                self.keycaps.append((t, t + 2.6, ev["keys"], ev.get("note", "")))
                t += 1.0
                self.show(t, ev["after"], fade=0.15)
                t += 1.0 + ev["hold"]
            elif k == "scroll":
                n = len(ev["imgs"])
                dur = ev.get("dur", 0.8)
                self.seq(t, ev["imgs"], [dur * i / n for i in range(n)])
                if ev.get("focus"):
                    self.cam_to(t, self.frame(ev["focus"]))
                t += dur + 0.1
            elif k == "timelapse":
                imgs, times = ev["imgs"], ev["times"]
                real = max(times[-1], 1.0)
                play = min(9.0, max(5.0, real / 8))
                speed = real / play
                if ev.get("focus"):
                    t += self.cam_to(t, self.frame(ev["focus"]))
                self.seq(t, imgs, [tt / speed for tt in times])
                self.badges.append((t, t + play, f"{speed:.0f}× speed"))
                t += play + 0.6
            self.marks.append((start, k, ev.get("note", "")))
            if pending is not None:
                self.thirds.append((start + 0.35, start + 0.35 + 5.0, pending))
                pending = None
        end = t + 0.4
        self.cards.append((end, end + 6.0, "end"))
        self.duration = end + 6.0


# --------------------------------------------------------------------------- #
# drawing
# --------------------------------------------------------------------------- #
class Painter:
    def __init__(self, edit: Edit, footage: Path):
        self.e = edit
        self.footage = footage
        self.cursor_sprite = self._cursor_sprite()
        self.lower = {}
        self._title = self._card_text("title")
        self._end = self._card_text("end")

    # -- sources ----------------------------------------------------------- #
    @lru_cache(maxsize=8)
    def levels(self, name: str):
        full = cv2.imread(str(self.e.cap / name), cv2.IMREAD_COLOR)
        half = cv2.resize(full, (full.shape[1] // 2, full.shape[0] // 2), interpolation=cv2.INTER_AREA)
        return full, half

    def crop(self, name: str, box) -> np.ndarray:
        """The CSS-pixel ``box`` of screenshot ``name``, resampled to the output size."""
        full, half = self.levels(name)
        x, y, w, h = box
        k = self.e.scale                      # device px per CSS px
        s = W / (w * k)                       # output px per device px
        src, f = (half, 0.5) if s <= 0.5 + 1e-6 else (full, 1.0)
        ss = s / f
        m = np.array([[ss, 0, -x * k * f * ss], [0, ss, -y * k * f * ss]], dtype=np.float64)
        interp = cv2.INTER_CUBIC if ss > 1.0 + 1e-6 else cv2.INTER_LINEAR
        return cv2.warpAffine(src, m, (W, H), flags=interp, borderMode=cv2.BORDER_REPLICATE)

    def screen(self, t: float):
        """(image, previous image, cross-fade weight) on screen at time t."""
        cur = prev = None
        mix = 1.0
        for t0, _kind, img, before, fade in self.e.shots:
            if t0 > t:
                break
            cur, prev = img, before
            mix = 1.0 if fade <= 0 else smooth((t - t0) / fade)
        return cur, prev, mix

    @lru_cache(maxsize=4)
    def footage_frame(self, i: int) -> np.ndarray:
        files = sorted(self.footage.glob("*.jpg"))
        return cv2.imread(str(files[min(max(i, 0), len(files) - 1)]))

    # -- sprites ------------------------------------------------------------- #
    def _cursor_sprite(self) -> Image.Image:
        """A black arrow pointer with a white rim and a soft shadow, tip at (OFF, OFF) units."""
        ss = 10
        pts = [(0, 0), (0, 16.2), (4.1, 12.4), (6.9, 18.7), (9.5, 17.6), (6.8, 11.5), (12.2, 11.5)]
        size = (int(18 * ss), int(24 * ss))
        off = CURSOR_OFF
        poly = [((x + off) * ss, (y + off) * ss) for x, y in pts]
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).polygon([(x + 0.6 * ss, y + 1.1 * ss) for x, y in poly], fill=(0, 0, 0, 120),
                                       outline=(0, 0, 0, 120), width=int(1.6 * ss))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(1.1 * ss)))
        d = ImageDraw.Draw(img)
        d.polygon(poly, fill=(255, 255, 255, 255), outline=(255, 255, 255, 255), width=int(1.5 * ss))
        d.polygon(poly, fill=(18, 18, 18, 255))
        return img

    @lru_cache(maxsize=64)
    def cursor_at(self, h: int, press: bool) -> np.ndarray:
        if press:
            h = int(h * 0.88)
        w = int(self.cursor_sprite.width * h / self.cursor_sprite.height)
        return np.asarray(self.cursor_sprite.resize((w, h), Image.LANCZOS))

    def _lower_third(self, ch: dict) -> Image.Image:
        eyebrow = ch["eyebrow"].upper()
        f_eye, f_title, f_sub = font("demi", 21), font("bold", 44), font("medium", 25)
        pad_x, pad_top, gap1, gap2, pad_bot, bar = 30, 20, 6, 6, 22, 8

        def tw(f, s, spacing=0):
            return f.getlength(s) + spacing * max(len(s) - 1, 0)

        w = int(max(tw(f_eye, eyebrow, 2.4), tw(f_title, ch["title"]), tw(f_sub, ch.get("subtitle", ""))) + 2 * pad_x + bar)
        a_eye, a_title, a_sub = (f.getmetrics() for f in (f_eye, f_title, f_sub))
        h = pad_top + a_eye[0] + gap1 + a_title[0] + a_title[1] // 2 + (gap2 + a_sub[0] + a_sub[1] if ch.get("subtitle") else 0) + pad_bot
        m = 40
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((m + 4, m + 10, m + w + 4, m + h + 10), 14, fill=(0, 0, 0, 120))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(14)))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((m, m, m + w, m + h), 14, fill=DEEP + (250,))
        d.rounded_rectangle((m, m, m + bar + 14, m + h), 14, fill=ORANGE + (255,))
        d.rectangle((m + bar, m, m + bar + 16, m + h), fill=DEEP + (250,))
        x = m + bar + pad_x
        y = m + pad_top
        cx = x
        for c in eyebrow:
            d.text((cx, y), c, font=f_eye, fill=ORANGE_LIGHT)
            cx += f_eye.getlength(c) + 2.4
        y += a_eye[0] + gap1
        d.text((x, y), ch["title"], font=f_title, fill=WHITE)
        y += a_title[0] + a_title[1] // 2
        if ch.get("subtitle"):
            d.text((x, y + gap2), ch["subtitle"], font=f_sub, fill=(255, 255, 255, 210))
        return img

    def _card_text(self, kind: str) -> Image.Image:
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        x = 150
        if kind == "title":
            eyebrow = "SPACE-TIME IMAGE VELOCIMETRY"
            cx, y = x, 318
            for c in eyebrow:
                d.text((cx, y), c, font=font("demi", 28), fill=ORANGE_LIGHT)
                cx += font("demi", 28).getlength(c) + 4
            d.rounded_rectangle((x, 372, x + 120, 378), 3, fill=ORANGE)
            d.text((x - 6, 400), "Rivelo", font=font("heavy", 150), fill=WHITE)
            d.text((x, 590), "Interactive survey builder", font=font("demi", 66), fill=WHITE)
            d.text((x, 685), "A walkthrough of the Jupyter notebook, from drone video",
                   font=font("medium", 34), fill=(255, 255, 255, 220))
            d.text((x, 732), "to surface velocity across a river", font=font("medium", 34),
                   fill=(255, 255, 255, 220))
            d.text((x, 930), "Example footage: DJI_0659.MP4  ·  DJI Air 2S, hovering over the river",
                   font=font("regular", 25), fill=(255, 255, 255, 170))
        else:
            cx, y = x, 360
            for c in "RIVELO":
                d.text((cx, y), c, font=font("demi", 28), fill=ORANGE_LIGHT)
                cx += font("demi", 28).getlength(c) + 4
            d.rounded_rectangle((x, 414, x + 120, 420), 3, fill=ORANGE)
            d.text((x - 3, 440), "Now try your own footage", font=font("bold", 82), fill=WHITE)
            lines = [("notebooks/Rivelo_Interactive.ipynb", "demi"),
                     ("in JupyterLab, VS Code or Google Colab", "medium"),
                     ("github.com/simreaney/Rivelo", "medium")]
            y = 570
            for text, face in lines:
                d.text((x, y), text, font=font(face, 38), fill=(255, 255, 255, 225))
                y += 58
        return img

    # -- compositing --------------------------------------------------------- #
    @staticmethod
    def over(base: np.ndarray, rgba: np.ndarray, x: int, y: int, alpha: float = 1.0) -> None:
        """Alpha-composite an RGBA sprite onto a BGR frame in place."""
        h, w = rgba.shape[:2]
        x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, base.shape[1]), min(y + h, base.shape[0])
        if x1 <= x0 or y1 <= y0:
            return
        s = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
        a = s[..., 3:4].astype(np.float32) / 255.0 * alpha
        rgb = s[..., 2::-1].astype(np.float32)
        roi = base[y0:y1, x0:x1].astype(np.float32)
        base[y0:y1, x0:x1] = (roi * (1 - a) + rgb * a).astype(np.uint8)

    def card_background(self, t: float, kind: str, t0: float, dur: float) -> np.ndarray:
        """Drone footage, slowly pushing in, under a navy gradient."""
        n = len(list(self.footage.glob("*.jpg")))
        i = int((t - t0) * FPS) + (0 if kind == "title" else max(0, n - int(dur * FPS) - 1))
        fr = self.footage_frame(i)
        z = 1.0 + 0.05 * ((t - t0) / dur)
        m = cv2.getRotationMatrix2D((W * 0.62, H * 0.5), 0, z)
        fr = cv2.warpAffine(fr, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        grad = self._gradient()
        return (fr.astype(np.float32) * (1 - grad[..., 3:4]) + grad[..., :3] * grad[..., 3:4]).astype(np.uint8)

    @lru_cache(maxsize=1)
    def _gradient(self) -> np.ndarray:
        x = np.linspace(0, 1, W, dtype=np.float32)[None, :, None]
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        a = 0.9 - 0.55 * np.clip((x - 0.15) / 0.85, 0, 1) ** 1.2 + 0.08 * (y - 0.5) ** 2
        col = np.array(DEEP[::-1], np.float32)[None, None, :] * np.ones((H, W, 1), np.float32)
        return np.concatenate([col, np.clip(a, 0, 0.92) * np.ones((H, W, 1), np.float32)], axis=2)

    def card(self, t: float, kind: str, t0: float, t1: float) -> np.ndarray:
        dur = t1 - t0
        fr = self.card_background(t, kind, t0, dur)
        text = np.asarray(self._title if kind == "title" else self._end)
        u = t - t0
        a = ease_out((u - 0.5) / 0.9) if kind == "title" else ease_out((u - 0.3) / 0.8)
        dy = int(18 * (1 - a))
        self.over(fr, text, 0, dy, a)
        if kind == "title":
            fade = smooth(u / 0.6)
        else:
            fade = smooth((t1 - t) / 0.9)
        return (fr.astype(np.float32) * fade).astype(np.uint8)

    def notebook(self, t: float) -> np.ndarray:
        e = self.e
        box = e.cam.at(t, lerp_box) or e.full
        cur, prev, mix = self.screen(t)
        fr = self.crop(cur, box)
        if prev is not None and mix < 1.0:
            fr = cv2.addWeighted(self.crop(prev, box), 1 - mix, fr, mix, 0)
        zoom = e.vw / box[2]
        k = W / box[2]                                  # output px per CSS px

        def to_out(p):
            return ((p[0] - box[0]) * k, (p[1] - box[1]) * k)

        # click ripples
        for tr, p in e.ripples:
            u = (t - tr) / 0.55
            if 0 <= u <= 1:
                ox, oy = to_out(p)
                r = (8 + 34 * ease_out(u)) * zoom ** 0.5
                ov = fr.copy()
                cv2.circle(ov, (int(ox * 4), int(oy * 4)), int(r * 4), ORANGE[::-1], int(4 * 3 * zoom ** 0.4),
                           cv2.LINE_AA, shift=2)
                cv2.circle(ov, (int(ox * 4), int(oy * 4)), int(r * 0.55 * 4), ORANGE[::-1], -1, cv2.LINE_AA, shift=2)
                al = 0.75 * (1 - u)
                fr = cv2.addWeighted(ov, al, fr, 1 - al, 0)
        # cursor
        if e.cursor.keys:
            a = e.cursor_alpha.at(t, lambda p, q, u: p + (q - p) * u) or 0.0
            if a > 0.01:
                p = e.cursor.at(t, lerp_pt)
                press = any(0 <= t - tp < 0.16 for tp in e.presses)
                spr = self.cursor_at(int(round(CURSOR_H * zoom ** 0.45)), press)
                ox, oy = to_out(p)
                unit = spr.shape[0] / 24.0
                self.over(fr, spr, int(ox - CURSOR_OFF * unit), int(oy - CURSOR_OFF * unit), a)
        return fr

    def overlays(self, fr: np.ndarray, t: float) -> None:
        e = self.e
        for t0, t1, ch in e.thirds:
            if t0 <= t <= t1:
                key = (ch["eyebrow"], ch["title"])
                if key not in self.lower:
                    self.lower[key] = np.asarray(self._lower_third(ch))
                spr = self.lower[key]
                a_in = ease_out((t - t0) / 0.55)
                a_out = smooth((t1 - t) / 0.45)
                a = min(a_in, a_out)
                dx = int(-60 * (1 - a_in)) + int(-30 * (1 - a_out))
                self.over(fr, spr, 72 - 40 + dx, H - 96 - spr.shape[0] + 40, a)
        for t0, t1, keys, label in e.keycaps:
            if t0 <= t <= t1:
                a = min(ease_out((t - t0) / 0.3), smooth((t1 - t) / 0.3))
                self.over(fr, self._keycaps(tuple(keys), label), (W - self._keycaps(tuple(keys), label).shape[1]) // 2,
                          H - 190, a)
        for t0, t1, text in e.badges:
            if t0 <= t <= t1:
                a = min(ease_out((t - t0) / 0.3), smooth((t1 - t) / 0.3))
                spr = self._badge(text)
                self.over(fr, spr, W - spr.shape[1] - 48, 44, a)

    @lru_cache(maxsize=8)
    def _keycaps(self, keys: tuple, label: str) -> np.ndarray:
        names = {"Meta": "⌘", "Shift": "⇧", "Enter": "↩", "Control": "⌃", "Alt": "⌥"}
        f = ImageFont.truetype(SYMBOLS, 34)          # Avenir has no ⌘
        f.set_variation_by_axes([100, 28, 400, 600])
        fl = font("medium", 24)
        fn = font("regular", 20)
        labels = {"Meta+a": "select all", "Meta+/": "comment / uncomment"}
        caps = []
        for k in keys:
            parts = [names.get(p, p.upper() if len(p) == 1 else p) for p in k.split("+")]
            caps.append((" ".join(parts), labels.get(k, "")))
        ws = [max(f.getlength(c) + 40, fl.getlength(l) + 10) for c, l in caps]
        gap = 28
        note = "Ctrl instead of Cmd on Windows and Linux" if any("Meta" in k for k in keys) else ""
        w = int(max(sum(ws) + gap * (len(ws) - 1) + 40, fn.getlength(note) + 40 if note else 0))
        h = 160 if note else 128
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 16, fill=DEEP + (245,))
        x = (w - (sum(ws) + gap * (len(ws) - 1))) / 2
        for (c, l), cw in zip(caps, ws):
            kw = f.getlength(c) + 40
            kx = x + (cw - kw) / 2
            d.rounded_rectangle((kx, 16, kx + kw, 70), 10, fill=(255, 255, 255, 240))
            d.text((kx + kw / 2, 43), c, font=f, fill=DEEP, anchor="mm")
            d.text((x + cw / 2, 98), l, font=fl, fill=(255, 255, 255, 220), anchor="mm")
            x += cw + gap
        if note:
            d.text((w / 2, 137), note, font=fn, fill=(255, 255, 255, 150), anchor="mm")
        return np.asarray(img)

    @lru_cache(maxsize=8)
    def _badge(self, text: str) -> np.ndarray:
        f = font("demi", 30)
        w = int(f.getlength(text) + 96)
        img = Image.new("RGBA", (w, 60), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w - 1, 59), 30, fill=DEEP + (240,))
        for x0 in (24, 40):                                  # fast-forward mark; Avenir has no ▶
            d.polygon([(x0, 19), (x0 + 16, 30), (x0, 41)], fill=ORANGE_LIGHT)
        d.text((72, 31), text, font=f, fill=WHITE, anchor="lm")
        return np.asarray(img)

    def frame(self, t: float) -> np.ndarray:
        e = self.e
        title = e.cards[0]
        end = e.cards[1]
        if t < title[1] - 0.9:
            fr = self.card(t, "title", title[0], title[1])
        elif t < title[1]:
            u = smooth((t - (title[1] - 0.9)) / 0.9)
            fr = cv2.addWeighted(self.card(t, "title", title[0], title[1]), 1 - u, self.notebook(t), u, 0)
        elif t < end[0]:
            fr = self.notebook(t)
        elif t < end[0] + 0.8:
            u = smooth((t - end[0]) / 0.8)
            fr = cv2.addWeighted(self.notebook(t), 1 - u, self.card(t, "end", end[0], end[1]), u, 0)
        else:
            fr = self.card(t, "end", end[0], end[1])
        if title[1] <= t < end[0]:
            self.overlays(fr, t)
        return fr


# --------------------------------------------------------------------------- #
def extract_footage(dest: Path, seconds: float = 10.7) -> None:
    if dest.exists() and len(list(dest.glob("*.jpg"))) > 100:
        return
    dest.mkdir(parents=True, exist_ok=True)
    print("extracting the title footage...")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(VIDEO), "-t", str(seconds),
                    "-vf", f"scale={W}:{H}:flags=area,fps={FPS}", "-q:v", "2", str(dest / "%04d.jpg")],
                   check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", default=str(REPO / "build" / "walkthrough"))
    ap.add_argument("--out", default=None, help="video file (default: <work>/Rivelo_notebook_walkthrough.mp4)")
    ap.add_argument("--stills", default=None, help="comma-separated times (s): write PNG frames instead")
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--timeline", action="store_true", help="print when each event starts")
    args = ap.parse_args()
    work = Path(args.work).resolve()
    edit = Edit(work / "capture", work / "run_output")
    edit.build()
    footage = work / "footage"
    extract_footage(footage)
    painter = Painter(edit, footage)
    print(f"duration {edit.duration:.1f} s, {len(edit.thirds)} chapters")
    for t0, t1, ch in edit.thirds:
        print(f"  {t0:6.1f}s  {ch['eyebrow']}: {ch['title']}")
    if args.timeline:
        for t0, kind, note in edit.marks:
            print(f"    {t0:6.1f}s  {kind:<9} {note}")

    if args.stills:
        sd = work / "stills"
        sd.mkdir(exist_ok=True)
        for s in args.stills.split(","):
            t = float(s)
            cv2.imwrite(str(sd / f"t{t:06.1f}.png"), painter.frame(t))
        print(f"stills in {sd}")
        return

    out = Path(args.out) if args.out else work / "Rivelo_notebook_walkthrough.mp4"
    n = int(math.ceil(edit.duration * FPS))
    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", str(args.crf), "-pix_fmt", "yuv420p",
         "-profile:v", "high", "-tune", "stillimage", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE)
    for i in range(n):
        enc.stdin.write(painter.frame(i / FPS).tobytes())
        if i % (FPS * 10) == 0:
            print(f"  {i / FPS:6.1f} / {edit.duration:.1f} s", flush=True)
    enc.stdin.close()
    enc.wait()
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
