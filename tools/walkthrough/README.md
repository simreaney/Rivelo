# Notebook walkthrough video

Makes `build/walkthrough/Rivelo_notebook_walkthrough.mp4`: the notebook wizard
worked through `examples/DJI_0659.MP4`, with a full-screen title, lower-third
chapter headings and zooms onto each part of the screen as it is used.

```bash
python tools/walkthrough/capture.py   # ~10 min: drives the real notebook, runs the analysis
python tools/walkthrough/render.py    # ~5 min: edits the capture into 1080p30 H.264
```

- **capture.py** starts a private JupyterLab on `notebooks/Rivelo_Interactive.ipynb`
  (its own settings, autosave off, the kernel importing Rivelo from this checkout)
  and drives the wizard with Playwright, saving a 3840x2160 screenshot at every
  step plus `events.json`: what was clicked, where, and what the camera should
  frame. The values typed in (take-off height, drone, cross-section clicks) are
  constants at the top of the file. An existing `notebooks/DJI_0659_output` is
  moved aside during the run and put back; the recorded run's results are kept
  in `build/walkthrough/run_output`.
- **render.py** turns the capture into the video: eased camera moves, a drawn
  cursor with click ripples, the analysis run sped up, title and end cards over
  the drone footage. `--stills 12,40` writes single frames to check framing,
  `--timeline` lists when each step starts. Re-render without re-capturing to
  change timing or styling.

Needs Playwright's Chromium (an older cached build is used if the current one
is not installed) and ffmpeg. The title fonts are macOS system fonts (Avenir
Next, SF).
