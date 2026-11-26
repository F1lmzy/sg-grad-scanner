#!/usr/bin/env python3
"""Deprecated shim: use ``jobscan.apply.runner``."""

from __future__ import annotations

import sys

from jobscan.apply.runner import *  # noqa: F401,F403
from jobscan.apply.runner import main


if __name__ == "__main__":
    main(sys.argv[1:])
