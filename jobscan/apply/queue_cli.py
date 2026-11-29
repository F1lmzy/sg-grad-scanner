#!/usr/bin/env python3
"""Script-mode launcher for the apply queue CLI.

The fill engine's submit guard runs this file exactly as the engine sees a
CLI: ``python3 <this file> verify-authorization <auth> <url>``.  Plain script
mode puts ``jobscan/apply/`` first on ``sys.path``, which cannot resolve the
repo-root modules the queue imports (``registry_cli``, ``sg_ats_fetch``) - the
previous direct path to ``queue.py`` crashed on import and every real submit
died at the authorization guard before any click was dispatched.  Bootstrap
the repo root and delegate to the package entry point unchanged.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from jobscan.apply.queue import main

if __name__ == "__main__":
    main(sys.argv[1:])
