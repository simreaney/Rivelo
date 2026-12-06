"""What the packaged desktop app runs: rivelo.desktop.main, frozen by PyInstaller."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()

    from rivelo.desktop import main

    sys.exit(main())
