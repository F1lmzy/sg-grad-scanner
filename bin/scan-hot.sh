#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scan.py run --config config/companies.json \
  --db data/jobscan.sqlite3 --report-dir reports \
  --tier hot --due-only --alert --quiet-empty "$@"
