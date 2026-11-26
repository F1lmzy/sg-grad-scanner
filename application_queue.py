#!/usr/bin/env python3
"""Deprecated shim: use ``jobscan.apply.queue``.

The implementation moved into the package so the apply subsystem can be tested
and imported without the repository root on ``sys.path``.  The CLI and public
functions remain available from this path for existing cron scripts.
"""

from __future__ import annotations

import sys

from jobscan.apply import queue as _queue
from jobscan.apply.queue import *  # noqa: F401,F403
from jobscan.apply.queue import main

# Keep the names used by older callers/tests.
_eligible = _queue._eligible
_connect = _queue._connect
_jd_evidence_allows = _queue._jd_evidence_allows


if __name__ == "__main__":
    main(sys.argv[1:])
