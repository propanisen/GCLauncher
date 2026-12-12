"""Entry script for the Windows exe (PyInstaller); the same as ``python -m gclauncher``."""

import sys

from gclauncher.elevation import helper_main

code = helper_main(sys.argv)  # the elevated helper runs without the window
if code is None:
    from gclauncher.ui import main

    code = main()
sys.exit(code)
