#!/usr/bin/env bash
# Cron entry point for the agentic control plane.
#
# The deterministic scan still runs first and stays cheap.  The agent tick only
# claims a small amount of work and spawns detached workers, so the application
# or browser turn can outlive the cron invocation.
set -euo pipefail
cd /home/kavin/jobscan

PYTHON="${JOBSCAN_PYTHON:-python3}"

# 1. Keep the deterministic signal fresh.
"$PYTHON" scan.py run --tier hot --due-only --alert --quiet-empty || true

# 2. Rank new eligible postings into the apply queue, then queue bounded agent
#    work.  Intake and enqueue are idempotent: an unchanged posting or lead set
#    will not create a second task.
if "$PYTHON" -c 'import json,sys; sys.exit(0 if json.load(open("config/agent.json"))["apply"]["enabled"] else 1)' 2>/dev/null; then
  APPLY_MODE="$("$PYTHON" -c 'import json; print(json.load(open("config/agent.json"))["apply"].get("mode", "review"))' 2>/dev/null || echo review)"
  "$PYTHON" scan.py apply enqueue --limit 3 --mode "$APPLY_MODE" >/dev/null 2>&1 || true
  "$PYTHON" -m jobscan.agent enqueue-apply --limit 3 >/dev/null 2>&1 || true
fi
"$PYTHON" -m jobscan.agent enqueue-search --limit 12 >/dev/null 2>&1 || true

# 3. Recover leases, check budgets, and spawn at most two workers.
exec "$PYTHON" -m jobscan.agent tick --max-tasks 2 --json
