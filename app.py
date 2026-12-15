"""Entry point shared by the source distribution and standalone build."""

import os
import sys

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from vemo.smoke import run

        run()
    else:
        from vemo.ui import main

        raise SystemExit(main())
