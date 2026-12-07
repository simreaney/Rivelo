# PyInstaller spec for the Rivelo desktop app.  From the repository root, with
# rivelo, its `desktop` extra and PyInstaller installed:
#
#     pyinstaller packaging/desktop/rivelo.spec --noconfirm
#
# It builds for the platform it runs on: dist/Rivelo.app on macOS, the folder
# dist/Rivelo (with Rivelo.exe) on Windows, and dist/Rivelo on Linux.  Check the
# result with its self-test, e.g. `dist/Rivelo.app/Contents/MacOS/Rivelo
# --self-test`.  .github/workflows/desktop.yml builds all three.

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]  # noqa: F821 - SPECPATH is PyInstaller's
sys.path.insert(0, str(ROOT))
from rivelo import __version__  # noqa: E402

NAME = "Rivelo"
ICON = ROOT / "rivelo" / "desktop" / "resources" / "icon.png"   # PyInstaller converts it


def minimum_macos() -> str:
    """The macOS the app needs: the newest any of its compiled wheels was built for.

    Taken from the wheels installed, since it moves with them: OpenCV 5.1, for
    one, is built for macOS 15 on Apple silicon.  macOS then refuses to open the
    app on anything older, with a message saying so, rather than letting it fail
    to load a library.
    """
    import re
    from importlib.metadata import PackageNotFoundError, distribution

    newest = (11, 0)
    for name in ("PySide6-Essentials", "shiboken6", "opencv-python-headless", "numpy", "scipy",
                 "pandas", "matplotlib", "pillow", "contourpy", "kiwisolver"):
        try:
            wheel = distribution(name).read_text("WHEEL") or ""
        except PackageNotFoundError:
            continue
        for major, minor in re.findall(r"macosx_(\d+)_(\d+)_", wheel):
            newest = max(newest, (int(major), int(minor)))
    return f"{newest[0]}.{newest[1]}"


a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=[(str(ICON), "rivelo/desktop/resources")],
    # Much of rivelo is imported inside functions; take all of it, bar the
    # notebook wizard, whose widgets the app does not ship.
    hiddenimports=collect_submodules("rivelo", filter=lambda name: name != "rivelo.notebook_ui"),
    excludes=[
        "tkinter", "PyQt5", "PyQt6", "PySide2",
        "IPython", "ipykernel", "ipywidgets", "ipympl", "ipyfilechooser", "jupyterlab", "notebook",
        "pytest", "matplotlib.backends.backend_tkagg", "matplotlib.backends.backend_webagg",
    ],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    console=False,
    icon=str(ICON),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)  # noqa: F821

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{NAME}.app",
        icon=str(ICON),
        bundle_identifier="org.rivelo.desktop",
        version=__version__,
        info_plist={
            "CFBundleDisplayName": NAME,
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": minimum_macos(),
            "NSHumanReadableCopyright": "MIT licence",
            # "Open With" for videos and surveys, and dropping either on the Dock icon.
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "Video", "CFBundleTypeRole": "Viewer",
                 "LSHandlerRank": "Alternate", "LSItemContentTypes": ["public.movie"]},
                {"CFBundleTypeName": "Rivelo survey", "CFBundleTypeRole": "Editor",
                 "LSHandlerRank": "Alternate", "CFBundleTypeExtensions": ["yaml", "yml"]},
            ],
        },
    )
