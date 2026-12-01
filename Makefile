.PHONY: scan hot discover discover-ddgs search-setup site test validate init list boards \
	agent-init agent-doctor agent-status agent-tasks agent-tick agent-search agent-apply agent-opencode \
	agent-autopilot agent-autopilot-review agent-build-resume \
	durable-setup durable-smoke

scan:
	python3 scan.py run

hot:
	python3 scan.py run --tier hot --due-only --alert

discover:
	python3 scan.py discover --channel freehire --channel mcf --apply --scan

discover-ddgs:
	.venv/bin/python scan.py discover --config config/companies.json \
	  --db data/jobscan.sqlite3 --channel ddgs \
	  --max-queries 3 --limit 5 --delay 2.0 --apply --scan

search-setup:
	uv venv --python 3.12 .venv
	uv pip install --python .venv/bin/python 'ddgs>=9.16,<10'

site:
	python3 tools/build_jobs_site.py --db data/jobscan.sqlite3 --out reports/site

test:
	uvx pytest -q tests

validate:
	python3 scan.py validate-config

init:
	python3 scan.py init

list:
	python3 scan.py list --new --eligible --limit 50

boards:
	python3 scan.py boards --health

# --- agentic control plane -------------------------------------------------
# Long turns run in detached workers; `tick` only claims and spawns.

agent-init:
	python3 -m jobscan.agent init

agent-doctor:
	python3 -m jobscan.agent doctor

agent-status:
	python3 -m jobscan.agent status

agent-tasks:
	python3 -m jobscan.agent tasks --limit 30

agent-tick:
	python3 -m jobscan.agent tick --max-tasks 2

agent-search:
	python3 -m jobscan.agent enqueue-search --limit 12

agent-discover:
	python3 -m jobscan.agent enqueue-search --discover

agent-apply:
	python3 -m jobscan.agent enqueue-apply --limit 3

agent-autopilot:
	python3 -m jobscan.agent autopilot --auto-submit --limit 3 --json

agent-autopilot-review:
	python3 -m jobscan.agent autopilot --review-only --limit 3 --json

agent-build-resume:
	python3 -m jobscan.agent build-resume --id $(ID) --json

agent-opencode:
	python3 -m jobscan.agent install-opencode --force

# --- pi-durable worker runtime -------------------------------------------
durable-setup:
	cd jobscan/agent/durable && npm install --no-audit --no-fund

durable-smoke:
	node jobscan/agent/durable/smoke.mjs
