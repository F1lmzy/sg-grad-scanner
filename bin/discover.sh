#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scan.py discover --config config/companies.json \
  --db data/jobscan.sqlite3 \
  --channel freehire --channel mcf \
  --posted-within-days 1 --max-sources 11 --max-leads 200 \
  --apply --scan "$@"
