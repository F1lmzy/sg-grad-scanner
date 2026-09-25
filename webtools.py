#!/usr/bin/env python3
"""Run the browser web tools under the DNS-pinning safe CONNECT proxy.

Why a wrapper instead of calling node directly: the proxy is what enforces that
browser traffic only reaches globally-routable HTTPS destinations, and it lives
in Python (safe_connect_proxy.safe_proxy). Wrapping here means the engine scripts
never have to be trusted to police their own egress.

Every argument is passed as an argv element. Nothing is interpolated into a
shell, so externally-sourced URLs and queries cannot become shell syntax.

Usage:
  python3 webtools.py search --query "<q>" [--limit N] [--engine auto] [--out f.json]
  python3 webtools.py fetch  --url <https://...> [--out f.json] [--wait ms] [--selector css]

Exit codes are the engine's: 0 ok | 2 failed | 3 blocked/rejected | 1 usage.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safe_connect_proxy  # noqa: E402

JOBSCAN = Path(__file__).resolve().parent
ENGINES = {
    "search": JOBSCAN / "websearch_browser.mjs",
    "fetch": JOBSCAN / "webfetch_browser.mjs",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description="browser web tools behind the safe CONNECT proxy")
    parser.add_argument("tool", choices=sorted(ENGINES))
    parser.add_argument("--timeout", type=int, default=240, help="seconds to allow the tool to run")
    parser.add_argument("tool_args", nargs=argparse.REMAINDER,
                        help="arguments forwarded verbatim to the engine script")
    ns = parser.parse_args(argv)

    engine = ENGINES[ns.tool]
    if not engine.exists():
        parser.error(f"engine script not found: {engine}")

    forwarded = [a for a in ns.tool_args if a != "--"]
    if not forwarded:
        sys.stderr.write("no arguments given; pass the engine's own flags after a '--' separator\n")
        return 1

    with safe_connect_proxy.safe_proxy() as proxy:
        environment = os.environ.copy()
        environment["WEBTOOL_PROXY"] = proxy
        try:
            completed = subprocess.run(
                ["node", str(engine), *forwarded],
                capture_output=True,
                text=True,
                timeout=ns.timeout,
                env=environment,
                cwd=str(JOBSCAN),
            )
        except subprocess.TimeoutExpired:
            sys.stderr.write(f"timeout after {ns.timeout}s\n")
            return 2

    if completed.stdout:
        sys.stdout.write(completed.stdout)
    if completed.stderr:
        sys.stderr.write(completed.stderr)
    return completed.returncode


if __name__ == "__main__":
    sys.exit(main())
