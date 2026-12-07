"""Record the notebook wizard working through examples/DJI_0659.MP4.

Drives the real ``notebooks/Rivelo_Interactive.ipynb`` in a throwaway
JupyterLab (see :mod:`lab`) with Playwright, and logs every action as an
event: the screenshot before and after it, where the click landed, and which
part of the screen the camera should frame.  ``render.py`` turns that log into
the video.

    python tools/walkthrough/capture.py            # -> build/walkthrough/capture/

The analysis writes ``notebooks/DJI_0659_output`` -- the wizard's own default.
A results folder already there is moved aside for the recording and put back
afterwards; the recorded run's folder is kept in ``build/walkthrough/run_output``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lab import NOTEBOOK_DIR, REPO, SCALE, VIEWPORT, chromium_executable, jupyter_lab  # noqa: E402

OUTPUT_NAME = "DJI_0659_output"
#: Height of the take-off point above the water, typed in step 2.  The flight
#: log gives the height above take-off; this is the one number it cannot.
TAKEOFF_M = "0"
CAMERA_LABEL = "DJI Air 2S"
#: The cross-section and downstream point, in full-resolution video pixels:
#: the clean reach documented in examples/dji_0659_test.yaml.  Flow runs
#: right to left, so the left bank (looking downstream) is the lower one.
VIDEO_W, VIDEO_H = 5472, 3078
LEFT_BANK = (600, 2830)
RIGHT_BANK = (600, 1040)
DOWNSTREAM = (200, 1900)

#: Where the real mouse waits between actions, so no hover state is captured.
PARK = (VIEWPORT["width"] - 4, VIEWPORT["height"] - 4)
FULL = [0, 0, VIEWPORT["width"], VIEWPORT["height"]]

_CSS = """
input, textarea, select { caret-color: transparent !important; }
.cm-cursorLayer { animation: none !important; }
.jupyter-matplotlib-toolbar { opacity: 1 !important; transition: none !important; }
* { scroll-behavior: auto !important; }
.jp-WindowedPanel-outer::-webkit-scrollbar { width: 0 !important; height: 0 !important; }
"""

_SETTLE_JS = """() => {
  if (!window.__riveloMut) {
    window.__riveloLast = performance.now();
    window.__riveloMut = new MutationObserver(() => { window.__riveloLast = performance.now(); });
    window.__riveloMut.observe(document.body, {subtree: true, childList: true, attributes: true,
                                              characterData: true});
  }
  const ind = document.querySelector('.jp-Notebook-ExecutionIndicator');
  return [performance.now() - window.__riveloLast, ind ? (ind.dataset.status || '') : 'idle'];
}"""


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


class Director:
    """Performs actions on the page and logs them as events for the edit."""

    def __init__(self, page: Page, out: Path):
        self.page = page
        self.out = out
        self.events: list[dict] = []
        self._n = 0
        self._last: str | None = None
        self._dirty = True

    # -- low level ----------------------------------------------------- #
    def settle(self, quiet: float = 0.6, timeout: float = 40.0) -> None:
        """Wait for the kernel to be idle and the page to stop changing."""
        time.sleep(0.25)
        t0 = time.time()
        while time.time() - t0 < timeout:
            since, status = self.page.evaluate(_SETTLE_JS)
            if since > quiet * 1000 and status in ("idle", ""):
                return
            time.sleep(0.1)
        print(f"  (settle timed out after {timeout:.0f} s)")

    def snap(self, force: bool = False) -> str:
        if not force and not self._dirty and self._last:
            return self._last
        self.page.mouse.move(*PARK)
        name = f"{self._n:04d}.png"
        self._n += 1
        self.page.screenshot(path=str(self.out / name))
        self._last, self._dirty = name, False
        return name

    def loc(self, target):
        return self.page.locator(target).first if isinstance(target, str) else target

    def box(self, *targets, pad: float = 10) -> list[float]:
        """Union of the targets' boxes, padded, in CSS pixels of the viewport."""
        xs, ys, xe, ye = [], [], [], []
        for t in targets:
            if isinstance(t, (list, tuple)):
                x, y, w, h = t
            else:
                b = self.loc(t).bounding_box()
                if b is None:
                    continue
                x, y, w, h = b["x"], b["y"], b["width"], b["height"]
            xs.append(x); ys.append(y); xe.append(x + w); ye.append(y + h)
        if not xs:
            return list(FULL)
        x0, y0 = min(xs) - pad, min(ys) - pad
        return [round(x0, 1), round(y0, 1), round(max(xe) + pad - x0, 1), round(max(ye) + pad - y0, 1)]

    def log(self, **event) -> None:
        self.events.append(event)
        print(f"  {event['kind']:<8} {event.get('note', '')}")

    # -- actions --------------------------------------------------------- #
    def chapter(self, eyebrow: str, title: str, subtitle: str = "") -> None:
        print(f"\n== {eyebrow}: {title}")
        self.log(kind="chapter", eyebrow=eyebrow, title=title, subtitle=subtitle)

    def view(self, *focus, hold: float = 2.5, pad: float = 12, note: str = "", **kw) -> None:
        """Show the screen as it is, with the camera on ``focus``."""
        self.settle()
        img = self.snap()
        self.log(kind="view", img=img, focus=self.box(*focus, pad=pad) if focus else list(FULL),
                 hold=hold, note=note, **kw)

    def click(self, target, *, focus=None, hold: float = 1.2, at=None, then=None, settle: bool = True,
              pad: float = 12, note: str = "", button: str = "left", **kw) -> None:
        """Click ``target`` (or the point ``at``); ``focus`` frames the result."""
        if at is None:
            loc = self.loc(target)
            b = loc.bounding_box()
            cy = b["y"] + b["height"] / 2
            in_notebook = loc.evaluate("e => !!e.closest('.jp-WindowedPanel-outer')")
            if in_notebook and not 110 <= cy <= VIEWPORT["height"] - 40:
                # The point to click is off screen: scroll it into view first.
                self.scroll_to(target, top=VIEWPORT["height"] * 0.62 - b["height"] / 2, note="to " + note)
                b = loc.bounding_box()
            at = (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
        self.settle()
        before = self.snap()
        self.page.mouse.click(at[0], at[1], button=button)
        self._dirty = True
        if then:
            then()
        if settle:
            self.settle()
        after = self.snap()
        foc = None
        if focus is not None:
            foc = self.box(*focus, pad=pad) if isinstance(focus, (list, tuple)) else self.box(focus, pad=pad)
        self.log(kind="click", before=before, after=after, at=[round(at[0], 1), round(at[1], 1)],
                 focus=foc, hold=hold, note=note or str(target)[:60], **kw)

    def type(self, text: str, *, focus=None, hold: float = 1.0, pad: float = 12, note: str = "") -> None:
        """Type into the focused field, a frame per keystroke."""
        imgs = []
        for ch in text:
            self.page.keyboard.type(ch)
            self._dirty = True
            time.sleep(0.15)
            imgs.append(self.snap())
        self.settle()
        self._dirty = True
        imgs.append(self.snap())
        foc = self.box(*focus, pad=pad) if focus else None
        self.log(kind="type", imgs=imgs, focus=foc, hold=hold, note=note or text)

    def keys(self, *combo: str, focus=None, hold: float = 1.0, pad: float = 12, note: str = "") -> None:
        """Press key combinations; shown as a cut with a key caption."""
        self.settle()
        before = self.snap()
        for k in combo:
            self.page.keyboard.press(k)
            time.sleep(0.2)
        self._dirty = True
        self.settle()
        after = self.snap()
        foc = self.box(*focus, pad=pad) if focus else None
        self.log(kind="keys", before=before, after=after, keys=list(combo), focus=foc, hold=hold,
                 note=note or " ".join(combo))

    def scroller(self):
        return self.page.locator(".jp-NotebookPanel .jp-WindowedPanel-outer").first

    def scroll_to(self, target, *, top: float = 120, steps: int = 12, dur: float = 0.8,
                  focus=None, note: str = "") -> None:
        """Scroll the notebook so ``target``'s top sits ``top`` px below the window top."""
        self.settle()
        sc = self.scroller()
        start = sc.evaluate("e => e.scrollTop")
        tb = self.loc(target).bounding_box()
        delta = tb["y"] - top
        maxs = sc.evaluate("e => e.scrollHeight - e.clientHeight")
        end = max(0.0, min(maxs, start + delta))
        if abs(end - start) < 2:
            return
        imgs = []
        for i in range(1, steps + 1):
            y = start + (end - start) * _ease(i / steps)
            sc.evaluate("(e, y) => { e.scrollTop = y; }", y)
            self._dirty = True
            time.sleep(0.04)
            imgs.append(self.snap())
        self.settle(quiet=0.3)
        self._dirty = True
        imgs[-1] = self.snap()
        foc = self.box(*focus) if focus else None
        self.log(kind="scroll", imgs=imgs, dur=dur, focus=foc, note=note or f"scroll {end - start:+.0f}px")

    def timelapse(self, done, *, every: float = 1.0, timeout: float = 900, focus=None, note: str = "") -> None:
        """Screenshots at intervals until ``done()``; played back sped up."""
        foc = self.box(*focus) if focus else None       # measured now: the run replaces the page
        imgs, times = [], []
        t0 = time.time()
        while time.time() - t0 < timeout:
            self._dirty = True
            imgs.append(self.snap())
            times.append(round(time.time() - t0, 2))
            if done():
                break
            time.sleep(every)
        self.log(kind="timelapse", imgs=imgs, times=times, focus=foc, note=note)


# --------------------------------------------------------------------------- #
# the walkthrough
# --------------------------------------------------------------------------- #
def wiz(sel: str = "") -> str:
    return f".rivelo-wiz {sel}".strip()


def button(page: Page, text: str):
    return page.locator(".rivelo-wiz button:visible", has_text=text).first


def field(page: Page, label: str, kind: str = "input"):
    return page.locator(f".rivelo-wiz .widget-inline-hbox:visible:has(label:text-is('{label}')) {kind}").first


def option_box(page: Page, select, text: str):
    """Box of one option of a list-box <select>."""
    return select.evaluate(
        """(s, text) => { const o = [...s.options].find(o => o.text.replace(/\u00a0/g, ' ') === text);
           if (!o) return null; o.scrollIntoView({block: 'nearest'});
           const r = o.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }""", text)


def sub_box(loc, fx0: float, fy0: float, fx1: float, fy1: float | None, height: float | None = None) -> tuple:
    """Part of an element's box, as fractions of its width and height (or a fixed height)."""
    b = loc.bounding_box()
    h = height if fy1 is None else (fy1 - fy0) * b["height"]
    return (b["x"] + fx0 * b["width"], b["y"] + fy0 * b["height"], (fx1 - fx0) * b["width"], h)


def canvas_point(page: Page, px: tuple[float, float]) -> tuple[float, float]:
    """A video pixel's position on the picker canvas."""
    b = page.locator(".rivelo-wiz .jupyter-matplotlib-canvas-div canvas").first.bounding_box()
    return (b["x"] + (px[0] + 0.5) / VIDEO_W * b["width"], b["y"] + (px[1] + 0.5) / VIDEO_H * b["height"])


def show_dropdown(page: Page, select, highlight: str | None) -> None:
    """Draw the open menu of a native <select>, which a headless screenshot never shows."""
    select.evaluate(
        """(s, hi) => {
          document.getElementById('rivelo-fake-menu')?.remove();
          const r = s.getBoundingClientRect();
          const m = document.createElement('div');
          m.id = 'rivelo-fake-menu';
          Object.assign(m.style, {position: 'fixed', left: r.x + 'px', top: (r.bottom + 2) + 'px',
            minWidth: r.width + 'px', background: '#fff', border: '1px solid rgba(0,0,0,.18)',
            borderRadius: '7px', boxShadow: '0 10px 28px rgba(0,0,0,.22)', padding: '4px',
            zIndex: 100000, font: getComputedStyle(s).font, fontSize: '13px'});
          for (const o of s.options) {
            // ipywidgets writes option labels with non-breaking spaces.
            const text = o.text.replace(/\u00a0/g, ' ');
            const d = document.createElement('div');
            d.textContent = text;
            d.dataset.text = text;
            Object.assign(d.style, {padding: '3px 10px', borderRadius: '4px', whiteSpace: 'nowrap',
              color: text === hi ? '#fff' : '#1d1d1b', background: text === hi ? '#2a78d6' : 'transparent'});
            m.appendChild(d);
          }
          document.body.appendChild(m);
        }""", highlight)


def hide_dropdown(page: Page) -> None:
    page.evaluate("() => document.getElementById('rivelo-fake-menu')?.remove()")


def aside(d: Director, note: str, hold: float = 3.0) -> None:
    """The "Your survey" panel, scrolled back into view first."""
    if d.loc(wiz(".rivelo-aside")).bounding_box()["y"] < 96:
        d.scroll_to(wiz(".rivelo-stepper"), top=104, note="back to the top")
    d.view(wiz(".rivelo-aside"), hold=hold, pad=16, note=note)


def record(d: Director) -> None:
    page = d.page

    # ---------------------------------------------------------------- setup
    d.chapter("Getting started", "Open the notebook",
              "notebooks/Rivelo_Interactive.ipynb in JupyterLab")
    d.view(hold=3.5, note="notebook opened")
    d.view(".jp-Notebook .jp-Cell >> nth=0 >> .jp-RenderedMarkdown h1",
           ".jp-Notebook .jp-Cell >> nth=0 >> .jp-RenderedMarkdown p >> nth=1", hold=3.0, note="intro")
    setup_md = page.locator(".jp-Notebook .jp-Cell >> nth=0 >> .jp-RenderedMarkdown h2").first
    d.scroll_to(setup_md, top=110, note="to Setup")
    setup_cell = page.locator(".jp-Notebook .jp-Cell").nth(1)
    d.view(setup_md, ".jp-Notebook .jp-Cell >> nth=0 >> .jp-RenderedMarkdown ul", hold=3.0, note="setup text")

    d.chapter("Setup", "Run the setup cell",
              "Installs Rivelo if needed; in Colab it also mounts Google Drive")
    d.scroll_to(setup_cell, top=110, note="to setup cell")
    d.click(setup_cell.locator(".jp-InputArea-editor"), at=None, focus=[setup_cell], hold=0.6,
            note="select setup cell")
    run_btn = page.locator(".jp-NotebookPanel-toolbar [data-command='notebook:run-cell-and-select-next']").first
    d.click(run_btn, focus=None, hold=0.3, note="run setup cell",
            then=lambda: page.wait_for_selector(".jp-Notebook .jp-Cell >> nth=1 >> .jp-OutputArea-output",
                                                timeout=120000))
    ob = setup_cell.locator(".jp-OutputArea").bounding_box()
    d.view((ob["x"], ob["y"] - 150, ob["width"] * 0.7, ob["height"] + 150), hold=2.5, note="setup output")

    # --------------------------------------------------------------- launch
    wiz_md = page.locator(".jp-Notebook .jp-Cell").nth(2)
    wiz_cell = page.locator(".jp-Notebook .jp-Cell").nth(3)
    d.scroll_to(wiz_md, top=100, note="to wizard text")
    d.view(wiz_md, hold=4.5, note="wizard instructions")
    d.chapter("The wizard", "Launch the survey builder",
              "Six steps, one decision at a time")
    d.click(wiz_cell.locator(".jp-InputArea-editor"), focus=[wiz_cell], hold=0.5, note="select wizard cell")
    d.click(run_btn, hold=0.2, note="run wizard cell",
            then=lambda: page.wait_for_selector(".rivelo-wiz .rivelo-header", timeout=60000))
    d.scroll_to(wiz("") , top=104, note="to wizard")
    d.view(wiz(""), hold=2.5, pad=8, note="wizard overview")
    d.view(wiz(".rivelo-header"), wiz(".rivelo-stepper"), hold=3.0, note="stepper")
    d.view(wiz(".rivelo-aside"), hold=3.0, pad=16, note="survey box")

    # ------------------------------------------------------- step 1, video
    d.chapter("Step 1 of 6", "Choose a video",
              "Browse to examples/DJI_0659.MP4: a DJI Air 2S hovering over a river")
    d.view(wiz(".rivelo-content"), hold=2.5, note="step 1")
    chooser = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Choose a video file").first
    d.click(chooser.locator("button", has_text="Select"), focus=chooser, hold=1.0, note="open file chooser")
    listing = chooser.locator("select[size]").first
    for entry, wait_for in (("..", "examples"), ("examples", "DJI_0659.MP4"), ("DJI_0659.MP4", None)):
        texts = listing.evaluate("s => [...s.options].map(o => o.text.replace(/\u00a0/g, ' '))")
        label = next(t for t in texts if t.strip().rstrip("/").lstrip("📁 ").strip() == entry
                     or t.strip() == entry or t.strip().endswith(entry) or t.strip().endswith(entry + "/"))
        x, y, w, h = option_box(page, listing, label)
        d.click(None, at=(x + min(w, 160) / 2, y + h / 2), focus=chooser, hold=0.9, note=f"chooser: {entry}")
    d.click(chooser.locator("button", has_text="Select"), hold=0.3, note="select the video",
            then=lambda: page.wait_for_selector(".rivelo-wiz img.rivelo-frame, .rivelo-wiz .rivelo-frame img",
                                                timeout=180000))
    d.view(wiz(".rivelo-aside"), hold=3.0, pad=16, note="survey: video")
    preview = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="DJI_0659.MP4").last
    d.scroll_to(preview, top=104, note="to preview")
    d.view(preview, hold=4.0, note="preview")
    d.click(button(page, "Next"), hold=0.3, note="next")

    # ------------------------------------------------------- step 2, scale
    d.scroll_to(wiz(".rivelo-stepper"), top=104, note="to step 2")
    d.chapter("Step 2 of 6", "Set the scale",
              "Metres per pixel, from the flight altitude and the drone's field of view")
    d.view(wiz(".rivelo-content"), hold=3.0, note="step 2")
    d.click(page.locator(".rivelo-wiz button:visible", has_text="Calculate from flight altitude").first,
            focus=wiz(".rivelo-content .rivelo-card >> nth=0"), hold=1.0, note="flight altitude mode")
    note_box = page.locator(".rivelo-wiz .rivelo-callout:visible", has_text="Flight log found").first
    d.scroll_to(note_box, top=110, note="to flight log note")
    d.view(note_box, hold=6.0, note="flight log note")
    takeoff = field(page, "Take-off height above water (m)")
    d.click(takeoff, focus=[note_box, takeoff], hold=0.2, note="take-off box")
    d.type(TAKEOFF_M, focus=[note_box, takeoff], hold=0.6, note="take-off height")
    d.click(button(page, "Use flight-log altitude"), hold=0.2, note="use flight-log altitude")
    alt = field(page, "Altitude above water (m)")
    d.view(button(page, "Use flight-log altitude"), alt,
           page.locator(".rivelo-wiz .rivelo-callout:visible", has_text="Altitude set to").first, hold=3.5,
           note="altitude filled")
    cam = field(page, "Drone / camera", "select")
    d.scroll_to(alt, top=150, note="to drone list")
    d.click(cam, focus=[alt, cam], hold=0.4, note="open drone list", settle=False,
            then=lambda: show_dropdown(page, cam, None))
    item = page.locator(f"#rivelo-fake-menu div[data-text='{CAMERA_LABEL}']")
    ib = item.bounding_box()
    d.log(kind="hover", before=d.snap(), at=[ib["x"] + 50, ib["y"] + ib["height"] / 2], after=None,
          focus=d.box("#rivelo-fake-menu", cam), note="menu")
    show_dropdown(page, cam, CAMERA_LABEL)
    d._dirty = True
    d.events[-1]["after"] = d.snap()

    def _pick():
        hide_dropdown(page)
        idx = cam.evaluate("(s, t) => [...s.options].findIndex(o => o.text.replace(/\u00a0/g, ' ') === t)",
                           CAMERA_LABEL)
        cam.select_option(index=idx)

    d.click(None, at=(ib["x"] + 50, ib["y"] + ib["height"] / 2), then=_pick, hold=0.3, note="pick Air 2S")
    hfov = field(page, "Horizontal FOV (degrees)")
    d.view(cam, hfov, page.locator(".rivelo-wiz .rivelo-help:visible", has_text="horizontal (DJI quotes").first,
           hold=4.0, note="preset filled")
    tiles = page.locator(".rivelo-wiz .rivelo-tiles:visible").first
    d.scroll_to(tiles, top=200, note="to scale tiles")
    d.view(tiles, page.locator(".rivelo-wiz .rivelo-content table:visible").first, hold=4.0,
           note="resolved scale")
    window = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Part of the video to analyse").first
    d.scroll_to(window, top=200, note="to analysis window")
    d.view(window, page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Frame rate").first, hold=3.0,
           note="analysis window")
    aside(d, "survey: scale")
    d.click(button(page, "Next"), hold=0.3, note="next",
            then=lambda: page.wait_for_selector(".rivelo-wiz .jupyter-matplotlib-canvas-div canvas",
                                                timeout=120000))

    # ----------------------------------------------- step 3, cross-section
    d.scroll_to(wiz(".rivelo-stepper"), top=104, note="to step 3")
    d.chapter("Step 3 of 6", "Mark the cross-section",
              "Click the two banks, then a point downstream")
    canvas = page.locator(".rivelo-wiz .jupyter-matplotlib-canvas-div").first
    time.sleep(1.5)
    d.view(wiz(".rivelo-content"), hold=2.5, note="step 3")
    stage = page.locator(".rivelo-wiz .rivelo-callout:visible", has_text="Stage").first
    d.scroll_to(stage, top=110, note="to picker")
    pick_focus = [stage, canvas]
    d.view(*pick_focus, hold=3.0, note="stage 1 prompt")
    for i, pt in enumerate((LEFT_BANK, RIGHT_BANK)):
        d.click(None, at=canvas_point(page, pt), focus=pick_focus, hold=0.8, note=f"bank {i + 1}",
                then=lambda: time.sleep(1.0))
    confirm = button(page, "Confirm")
    d.click(confirm, focus=pick_focus, hold=2.0, note="confirm section", then=lambda: time.sleep(1.0))
    d.click(None, at=canvas_point(page, DOWNSTREAM), focus=pick_focus, hold=0.8, note="downstream",
            then=lambda: time.sleep(1.0))
    d.click(confirm, hold=0.5, note="confirm downstream",
            then=lambda: (page.wait_for_selector(".rivelo-wiz .rivelo-callout:has-text('outlined automatically'), "
                                                 ".rivelo-wiz .rivelo-callout:has-text('Could not outline')",
                                                 timeout=180000), time.sleep(1.5)))
    water = page.locator(".rivelo-wiz .rivelo-callout:visible", has_text="outline").last
    d.view(stage, water, canvas, hold=6.0, note="auto water outline")
    d.click(confirm, focus=[stage, canvas], hold=2.0, note="confirm water", then=lambda: time.sleep(1.0))
    aside(d, "survey: section")
    d.click(button(page, "Next"), hold=0.3, note="next")

    # --------------------------------------------------- step 4, settings
    d.scroll_to(wiz(".rivelo-stepper"), top=104, note="to step 4")
    d.chapter("Step 4 of 6", "Analysis settings",
              "The defaults suit most surveys")
    d.view(wiz(".rivelo-content"), hold=2.5, note="step 4")
    meas = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Measurement").first
    d.view(meas, hold=4.0, note="measurement")
    out_card = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Save results to").first
    d.scroll_to(out_card, top=260, note="to output")
    d.view(page.locator(".rivelo-wiz .rivelo-card:visible", has_text="Camera motion").first, out_card, hold=4.0,
           note="output")
    d.click(button(page, "Next"), hold=0.3, note="next")

    # -------------------------------------------------------- step 5, run
    d.scroll_to(wiz(".rivelo-stepper"), top=104, note="to step 5")
    d.chapter("Step 5 of 6", "Review and run",
              "Check the survey, then run the analysis")
    d.view(wiz(".rivelo-content"), hold=5.0, note="recap")
    run = button(page, "Run analysis")
    d.click(run, hold=0.2, note="run", settle=False, then=lambda: time.sleep(1.5))
    progress = [wiz(".rivelo-content h3.rivelo-title"), wiz(".rivelo-content .rivelo-card")]
    d.timelapse(lambda: page.locator(".rivelo-wiz h3.rivelo-title", has_text="6. Results").count() > 0,
                every=1.0, focus=progress, note="analysis running")

    # ---------------------------------------------------- step 6, results
    d.settle(quiet=1.0)
    d.scroll_to(wiz(".rivelo-stepper"), top=104, note="to results")
    d.chapter("Step 6 of 6", "Results",
              "Surface velocity across the section, with every figure and table")
    d.view(wiz(".rivelo-content"), hold=2.5, note="results")
    tiles = page.locator(".rivelo-wiz .rivelo-tiles:visible").first
    d.view(tiles, hold=4.5, note="headline numbers")
    warn = page.locator(".rivelo-wiz .rivelo-content .rivelo-warn:visible").first
    if warn.count():
        d.view(warn, hold=4.0, note="warnings")
    tabbar = page.locator(".rivelo-wiz .lm-TabBar:visible, .rivelo-wiz .p-TabBar:visible").first
    pane_img = page.locator(".rivelo-wiz .widget-tab-contents img:visible, .rivelo-wiz .jupyter-widget-tab-contents img:visible")
    d.scroll_to(tabbar, top=104, note="to flow map")
    d.view(tabbar, pane_img.first, hold=3.5, note="flow map")
    # The arrows sit on the section near the left edge of this frame.
    d.view(sub_box(pane_img.first, 0.0, 0.28, 0.42, 0.97), hold=4.5, pad=0, min_w=520, note="flow arrows")
    pane = ".rivelo-wiz .widget-tab-contents > :visible >> nth=0"
    for tab, hold in (("Velocity profile", 4.5), ("Section check", 4.0), ("Space-time", 3.0),
                      ("Table", 4.0), ("Run report", 4.5)):
        t = page.locator(".rivelo-wiz .lm-TabBar-tab:visible", has_text=tab).first
        d.click(t, hold=0.2, note=f"tab {tab}", then=lambda: time.sleep(1.0))
        if tab == "Table":
            d.view(tabbar, sub_box(page.locator(pane).first, 0, 0, 0.62, None, height=330), hold=hold,
                   note=tab)
            continue
        d.view(tabbar, pane, hold=hold, note=tab)
        if tab == "Space-time":
            d.view(sub_box(pane_img.first, 0.0, 0.0, 0.5, 0.36), hold=4.0, pad=4, min_w=560,
                   note="space-time close-up")
    files = page.locator(".rivelo-wiz .rivelo-card:visible", has_text="config_used.yaml").last
    d.scroll_to(files, top=300, note="to files")
    d.view(files, hold=4.5, note="files")

    # ---------------------------------------------------- after a run
    after_md = page.locator(".jp-Notebook .jp-Cell").nth(4)
    last = page.locator(".jp-Notebook .jp-Cell").nth(5)
    d.scroll_to(after_md, top=100, note="to after-a-run")
    d.chapter("After a run", "Explore the results in Python",
              "wizard.state.result holds every number")
    d.view(after_md, last, hold=4.0, note="after-a-run text")
    d.click(last.locator(".jp-InputArea-editor"), focus=[last], hold=0.4, note="select last cell")
    d.keys("Meta+a", "Meta+/", focus=[last], hold=1.0, note="uncomment")
    d.click(run_btn, hold=0.3, note="run last cell",
            then=lambda: page.wait_for_selector(".jp-Notebook .jp-Cell >> nth=5 >> .jupyter-matplotlib",
                                                timeout=60000))
    d.scroll_to(last, top=110, note="to plot")
    time.sleep(1.0)
    d.view(last.locator(".jp-InputArea-editor"), last.locator(".jupyter-matplotlib").first, hold=5.0,
           note="plot")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work", default=str(REPO / "build" / "walkthrough"))
    args = ap.parse_args()
    work = Path(args.work).resolve()
    cap = work / "capture"
    if cap.exists():
        shutil.rmtree(cap)
    cap.mkdir(parents=True)

    existing = NOTEBOOK_DIR / OUTPUT_NAME
    stash = work / "stash" / OUTPUT_NAME
    if stash.exists():
        sys.exit(f"{stash} is left from an earlier recording: put it back in notebooks/ first")
    leftovers = {p for p in (NOTEBOOK_DIR / ".ipynb_checkpoints", NOTEBOOK_DIR / ".virtual_documents")
                 if not p.exists()}
    if existing.exists():
        stash.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(existing), str(stash))
        print(f"moved the existing {existing.name} aside to {stash}")

    d = None
    try:
        with jupyter_lab(work) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=chromium_executable(pw))
            page = browser.new_page(viewport=VIEWPORT, device_scale_factor=SCALE)
            page.set_default_timeout(60000)
            page.goto(url)
            page.wait_for_selector(".jp-Notebook .jp-Cell .jp-RenderedMarkdown h1", timeout=90000)
            page.add_style_tag(content=_CSS)
            # A clean window: no file browser, nothing selected yet.
            page.locator(".jp-SideBar.jp-mod-left .lm-TabBar-tab.lm-mod-current").first.click()
            page.wait_for_selector(".jp-Notebook-ExecutionIndicator", timeout=60000)
            page.wait_for_function(
                "document.querySelector('.jp-Notebook-ExecutionIndicator')?.dataset.status === 'idle'",
                timeout=90000)
            time.sleep(1.0)
            d = Director(page, cap)
            try:
                record(d)
            except Exception:
                page.screenshot(path=str(work / "capture-failed.png"))
                raise
            finally:
                (cap / "events.json").write_text(json.dumps(
                    {"viewport": VIEWPORT, "scale": SCALE, "events": d.events}, indent=1))
            browser.close()
    finally:
        made = NOTEBOOK_DIR / OUTPUT_NAME
        if made.exists():
            kept = work / "run_output"
            if kept.exists():
                shutil.rmtree(kept)
            shutil.move(str(made), str(kept))
            print(f"the recorded run's results are in {kept}")
        if stash.exists():
            shutil.move(str(stash), str(existing))
            print(f"put {existing.name} back")
        for p in leftovers:
            if p.exists():
                shutil.rmtree(p)
    print(f"\n{len(d.events) if d else 0} events -> {cap / 'events.json'}")


if __name__ == "__main__":
    main()
