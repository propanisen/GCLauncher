import sys

from .elevation import helper_main

code = helper_main(sys.argv)  # the elevated helper on Windows runs without the window
if code is None:
    from .ui import main

    code = main()
sys.exit(code)
