"""Start PC Pocket with no console window.

Double-click this file, or let the scheduled task from install.ps1 start it.
"""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agent.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
