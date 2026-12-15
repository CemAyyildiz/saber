"""The hook's fast path: is a SABER round possibly open here? Standard library only, no git call.

The hook runs before every tool call in every project where the plugin is installed, so the
common case (no round) must cost no more than starting Python.
"""
from __future__ import annotations

import os


def round_may_be_open(cwd: str) -> bool:
    """Walk up from cwd to the first folder holding .git; True when it has .saber/active.

    An unknown cwd answers True, so the full (fail-closed) check runs.
    """
    if not cwd:
        return True
    d = os.path.abspath(cwd)
    while True:
        if os.path.exists(os.path.join(d, ".saber", "active")):
            return True
        if os.path.exists(os.path.join(d, ".git")):
            return False
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent
