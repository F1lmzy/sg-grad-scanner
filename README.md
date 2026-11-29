# Singapore company/ATS job scanner

Deterministic scanner for new graduate / entry-level full-time roles in Singapore.
It fetches companies' **own career sites and ATS boards** directly, stores every
posting in SQLite, and reports new/closed roles as a database diff.

**No aggregators in the output path. No model in the scan path.** LinkedIn,
MyCareersFuture and similar sites are not output surfaces. Freehire and MCF are
used only to discover a company/role, which is then resolved to the employer's
own ATS URL before it is reported.

## Quick start

```bash
python3 scan.py validate-config          # check config + coverage counts
python3 scan.py run                      # scan every enabled board, print report
python3 scan.py run --tier hot --alert   # fast poll of high-priority boards
python3 scan.py list --new --eligible    # inspect new eligible postings
python3 scan.py boards --health          # per-board health and last scan
python3 scan.py discover --channel freehire --channel mcf --apply --scan
```

Discovery uses freehire's keyless API and the official MyCareersFuture API as
**lead engines only**. They are never output surfaces: a lead is resolved to the
employer's own ATS/careers URL before it can be registered or reported. MCF
apply links are never shown (the user cannot apply there).

State and reports:

| Path | Purpose |
|---|---|
| `config/companies.json` | typed sources: adapter, board, params, tier, required |
| `data/jobscan.sqlite3` | postings + runs + source runs + boards + leads + alerts |
| `reports/latest.md` / `latest.json` | latest full-run report |
| `reports/runs/<run_id>.json` | immutable per-run report |
| `reports/alerts.jsonl` | append-only alert outbox |
| `config/agent.json` | agent budgets, modes, runner and model names |
| `data/agent.sqlite3` | agent tasks, runs, events, artifacts |
| `data/agent-durable.sqlite3` | pi-durable turn state (derived; one writer) |
| `opencode.json` | generated MCP servers (`jobscan`, `browse`) and custom agents |

## How a run works

1. Load `config/companies.json` plus auto-discovered boards from the `boards`
   table (`auto=1`). Config boards win on duplicate keys; `--no-auto` excludes
   the discovered set.
2. Select a tier (`--tier hot|warm|cold|all`) and optionally only boards whose
   `poll_interval_minutes` has elapsed (`--due-only`).
3. Fetch each board through its adapter, concurrently. Each adapter must prove it
   enumerated the whole listing (`exhausted=true`) or the source is marked
   `partial`.
4. Normalise every posting to a stable key: `adapter:board:external_id`.
5. Upsert into `postings`. `first_seen_run` is the new-role marker. The first
   successful scan of a board is a **baseline**: its historical postings are
   indexed with `alertable=0` so adding a board does not flood alerts.
6. Eligibility is title-first, then JD-evidence. `entry_confidence` is
   `confirmed_title`, `confirmed_jd`, `likely_title`, `likely_jd`, `unconfirmed`,
   or `rejected_experience`. A stated floor of 3+ years always rejects.
7. On a fully enumerated board, increment `miss_count` for unseen postings.
   After two consecutive successful misses the posting is marked `closed`.
8. Compute coverage from **required** sources only. Optional sources are still
   scanned and reported, but a broken optional board does not fail the run.
9. Write the Markdown/JSON report. `--alert` emits one deduplicated alert per
   confirmed role (stdout, optional webhook, optional desktop notification).

Re-running immediately after a successful run returns `0 new` and changes
nothing: that is the idempotency contract.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | every required source fully enumerated |
| `2` | at least one required source failed or was partial |
| `3` | invalid config / no sources selected |
| `4` | another scan holds `data/scan.lock` |

## Supported adapters

`greenhouse`, `lever`, `workable`, `smartrecruiters`, `workday`,
`successfactors`, `phenom`, `eightfold`, `oracle`, `icims`, `ashby`, `breezy`,
`jobvite`, `personio`, `recruitee`, `teamtailor`, `bamboohr`, `jazzhr`,
`workatsea`, `bytedance`, `custom_html`.

`custom_html` is a fallback for company career pages: it reads schema.org
`JobPosting` JSON-LD first, then job-like links. It is optional because a
JavaScript-only page is not a deterministic source.

### Config entry

```json
{
  "company": "Mastercard",
  "adapter": "workday",
  "board": "mastercard.wd1.myworkdayjobs.com/Campus",
  "enabled": true,
  "required": false,
  "careers_url": "https://mastercard.wd1.myworkdayjobs.com/en-US/Campus",
  "params": {"host": "mastercard.wd1.myworkdayjobs.com", "site": "Campus"}
}
```

- `required: true` means a failure fails the run.
- `required: false` means the board is still scanned, but a failure is reported
  as an optional-source problem.
- `tier` is `hot`, `warm` (default), or `cold`; `poll_interval_minutes` controls
  `--due-only`.
- `params.default_location` is opt-in, only after the board has been audited as
  Singapore-scoped. It fixes boards whose listing omits the location column
  (for example KPMG and Synapxe SuccessFactors). Do not set it on global boards.
- `params.max_detail_backfill` lets the adapter re-read a known posting with an
  empty description, so JD evidence is not permanently lost.
- Disabled entries stay in the file with a `notes` reason so coverage is
  auditable.

## Adding a company

1. Find its ATS board (the company's own domain, not an aggregator):
   - Greenhouse: `https://boards-api.greenhouse.io/v1/boards/<slug>/jobs`
   - Lever: `https://api.lever.co/v0/postings/<slug>?mode=json`
   - Workday: `https://<tenant>.wdN.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs`
   - SmartRecruiters: `https://api.smartrecruiters.com/v1/companies/<slug>/postings`
   - SuccessFactors: `https://<host>/job_sitemap.xml` or `/search/?locationsearch=Singapore`
   - Phenom: `POST https://<host>/widgets` with `ddoKey=refineSearch`
   - Eightfold: `https://<host>/api/pcsx/search?domain=<domain>&location=Singapore`
   - Oracle: `https://<host>/hcmRestApi/.../recruitingCEJobRequisitions`
   - iCIMS: `https://<host>/sitemap.xml`
2. Add an entry to `config/companies.json`.
3. Run `python3 scan.py run --company "Company Name" --no-fail --json`.
4. If it works, set `required: true`; otherwise fix the board/params or disable
   it with a reason.

## Discovery channels

`scan.py discover` has five channel families:

1. **freehire** (default, keyless) — queries `https://freehire.me/api/v1/jobs/search`
   for recent Singapore postings on supported ATS providers, then resolves each
   employer URL to a real board. It is the broadest way to find companies not in
   `config/companies.json`.
2. **mcf** (default) — queries the official MyCareersFuture API for entry-level
   Singapore roles, then resolves the company to its own ATS. MCF is a **lead
   engine only**; its apply URL is stored in `raw_json`, never reported.
3. **careers** — fingerprints a careers page (`--careers-url`) or probes a seed
   list (`--from-seed`) for Greenhouse/Lever/Workable/Workday/SuccessFactors/
   iCIMS/Eightfold/SmartRecruiters/Oracle boards.
4. **search** — the classic Google/DDG/Bing/Serping `site:` queries.
5. **ddgs** — optional metasearch through the
   [`ddgs`](https://github.com/deedy5/ddgs) package. It runs
   `site:<ATS> "<role>" "Singapore"` queries across the enabled engines and feeds
   the result URLs through the same ATS resolver. A search-discovered board must
   have at least one Singapore posting before it is registered.

```bash
# Broad ATS firehose; register validated boards and scan them immediately
python3 scan.py discover --channel freehire --channel mcf \
  --posted-within-days 1 --apply --scan

# Metasearch ATS boards (optional; needs the `search` extra)
uv sync --extra search
.venv/bin/python scan.py discover --channel ddgs \
  --title "software engineer" --max-queries 12 --limit 5 --apply --scan

# One explicit query (wildcards are stripped; `site:*.example.com` fails)
.venv/bin/python scan.py discover \
  --query 'site:myworkdayjobs.com "Software Engineer" "Singapore"' \
  --channel ddgs

# Fingerprint a company careers page
python3 scan.py discover --channel careers \
  --careers-url https://www.example.com/careers --apply --scan
```

`--apply` registers validated boards in the `boards` table with `auto=1` and
`required=false`; the next run picks them up. `--write-config` also appends them
to `config/companies.json` when you want to promote a board permanently.
`--scan` immediately scans only the newly registered boards. Their first scan is
a baseline, so historical roles are indexed without alerting. Auto-discovered
boards that fail three consecutive scans are disabled automatically; config
boards are never disabled without a human edit. Staffing/recruitment agencies are
dropped rather than registered: they are not the end employer.

Search channels support `ddgs`, `google`, `ddg`, `serping`, and `bing`; `google`
needs `GOOGLE_CSE_KEY` and `GOOGLE_CSE_CX`, `serping` needs `SERPINGAPI_KEY`.
A run where every channel failed exits `2`, so a blocked backend is visible
instead of looking like “no new boards”.

`ddgs` is installed with `uv sync --extra search` (or
`python3 -m venv .venv && .venv/bin/pip install 'ddgs>=9.16,<10'`). It uses plain
HTTP search engines, so shared egress IPs that CAPTCHA-wall search traffic will
return no results; set `JOBSCAN_DDGS_PROXY` or run from a clean IP.
`JOBSCAN_DDGS_BACKEND` (default `yahoo,duckduckgo,startpage,mojeek,brave`),
`JOBSCAN_DDGS_REGION` (default `us-en`), `JOBSCAN_DDGS_TIMELIMIT` (`d/w/m/y`) and
`JOBSCAN_DDGS_TIMEOUT` tune it. Bing is disabled in ddgs 9.x, so it is filtered
out rather than allowed to trigger the library's `auto` fallback. The
freehire/mcf channels are unaffected by search-engine blocks.

Freehire’s keyless API is for personal/non-commercial use and is rate-limited
(120 requests/minute, 2,000/day). The scanner caps requests per run and falls
back to MCF/search if it is unavailable. If you ever productise this, use
freehire’s API plan.

## Cron

The scan must run as a script, not as an LLM agent. Hermes cron scripts live in
`~/.hermes/scripts/`. A three-tier setup works well:

```bash
# ~/.hermes/scripts/jobscan_hot.sh
#!/usr/bin/env bash
set -euo pipefail
cd /home/kavin/jobscan
exec python3 scan.py run --config config/companies.json \
  --db data/jobscan.sqlite3 --report-dir reports \
  --tier hot --due-only --alert --quiet-empty
```

```bash
# ~/.hermes/scripts/jobscan_all.sh
#!/usr/bin/env bash
set -euo pipefail
cd /home/kavin/jobscan
exec python3 scan.py run --config config/companies.json \
  --db data/jobscan.sqlite3 --report-dir reports --quiet-empty
```

```bash
# ~/.hermes/scripts/jobscan_discover.sh
#!/usr/bin/env bash
set -euo pipefail
cd /home/kavin/jobscan
exec .venv/bin/python scan.py discover --config config/companies.json \
  --db data/jobscan.sqlite3 \
  --channel freehire --channel mcf --channel ddgs \
  --posted-within-days 1 --max-sources 11 --max-leads 200 \
  --max-queries 3 --limit 5 --delay 2.0 \
  --apply --scan
```

Run `make search-setup` once to create `.venv` and install `ddgs`; `make
discover-ddgs` is the ddgs-only variant. The ddgs channel is best-effort: this
host's shared egress IP is often CAPTCHA-walled, so it gets a small query budget
and freehire/mcf carry the run. Remove `--channel ddgs` if the digest gets noisy.

```bash
# Hot boards every 10 minutes; full sweep every 2 hours; discovery every 15 minutes
hermes cron create --name jobscan-hot --schedule '*/10 * * * *' \
  --script jobscan_hot.sh --no-agent --deliver origin
hermes cron create --name jobscan-all --schedule '0 */2 * * *' \
  --script jobscan_all.sh --no-agent --deliver origin
hermes cron create --name jobscan-discover --schedule '*/15 * * * *' \
  --script jobscan_discover.sh --no-agent --deliver origin
```

The scan wrapper passes `--quiet-empty`, so a clean run with no new target roles
prints nothing (the report is still written to `reports/latest.md`). A full first
run is ~4 minutes and a steady-state run ~2 minutes; a hot subset is seconds.

### Agentic layer

The scan itself stays deterministic. Around it, an optional control plane runs
bounded `opencode` workers for two jobs that are hard to encode as adapters:
resolving awkward employer careers pages, and preparing plans for unfamiliar
application forms. The workers use the `browse` MCP server to drive the user's
real browser, while every database write is re-validated by deterministic code.

The full design is in [`docs/agentic-architecture.md`](docs/agentic-architecture.md).
Quick start:

```bash
make agent-init          # create data/agent.sqlite3
make durable-setup      # install @earendil-works/pi-durable (Node >= 22)
make durable-smoke       # offline: storage, one turn, requestId dedup, no key
make agent-doctor        # check the runner, browse, DBs, prompts, policy
make agent-search        # enqueue unresolved leads
make agent-discover      # enqueue a browser-led discovery task (no leads needed)
make agent-tick          # claim and spawn detached workers
make agent-status        # queue, budgets, recent tasks
```

Two model-turn runners exist. `runner: "opencode"` runs each turn as
`opencode run` with the generated MCP servers. `runner: "pi-durable"`
(default) hosts the turn on `@earendil-works/pi-durable` (SQLite, one
conversation per task, tool-call intents committed before execution): a worker
killed mid-turn resumes the same durable submission on the next attempt
instead of paying for a fresh one, and a tool call cut off by a crash comes
back to the model as an `interrupted` error result — never an automatic
replay of a page action. Set `durable.provider` / `durable.model` in
`config/agent.json`; the `opencode-go` provider reads its key from
`OPENCODE_API_KEY` (export it in the worker's environment, never in config
files). Flip `runner` back to `"opencode"` to roll back; the pi-durable
database is derived state and can be deleted without losing business state.

Browser tasks need the `browse` extension connected to the paired browser
profile; `make agent-doctor` reports `browse_connected` and warns when it is
offline.

`config/agent.json` ships in **review** mode: apply tasks inspect a form and
write a plan, then mark the queue row `needs_review`. They do not submit.
Submission requires all of:

1. `apply.mode = "auto"` and `apply.submit = true` in `config/agent.json`;
2. `full_auto_submit: true` in `application_policy.json`;
3. a plan that passes `validate_plan` and the deterministic preflight;
4. a claim token, a submission authorization file, and confirmation evidence.

The worker is detached from cron, so a 15-minute application survives a
1-minute tick. A lost lease during an irreversible step becomes `blocked`, never
an automatic retry.

**Assisted mode - `approve-plan`.** A reviewed plan can be executed per
application instead of flipping the global auto flag:

```bash
python3 -m jobscan.agent approve-plan 2            # fill preview: the engine
                                                   # runs the reviewed plan in a
                                                   # fresh headless browser,
                                                   # screenshots every step, and
                                                   # files nothing; the queue row
                                                   # is untouched.
python3 -m jobscan.agent approve-plan 2 --submit   # files THAT application through
                                                   # the full deterministic gates:
                                                   # claim token, submission
                                                   # authorization, preflight, a
                                                   # submit click appended by the
                                                   # code (never by the plan),
                                                   # same-origin confirmation text
                                                   # plus a hash-verified
                                                   # screenshot.
```

The reviewed plan is stripped of any submit-shaped action on load - even a
hand-edited plan cannot smuggle a filing click. Every approval is audited in
the ledger (`operator.approve_plan` event with the plan's SHA-256). A row that
previously crossed the submission boundary refuses `--submit` and points at
`verify-receipt` instead.

Cron entry point (copy to `~/.hermes/scripts/`):

```bash
# Review-mode rollout: create it paused, run `make agent-doctor`, then resume.
hermes cron create --name jobscan-agent --script jobscan_agent.sh \
  --no-agent --deliver origin --paused \
  --paused-reason 'review mode: vet the first plans, then resume' '*/10 * * * *'
hermes cron resume jobscan-agent
```

The agent layer has its own SQLite database (`data/agent.sqlite3`), its own
event log and artifacts, and a kill switch (`enabled: false` or
`JOBSCAN_AGENT_DISABLED=1`). It does not change the scanner's coverage rules or
the apply queue's existing state machine.

### Alerts

`--alert` sends one alert per new confirmed role, deduplicated across runs:

- stdout by default (cron delivers it);
- `JOBSCAN_WEBHOOK_URL` for a JSON POST to Slack/Discord/Telegram bridges;
- `JOBSCAN_DESKTOP=1` for `notify-send` when available;
- every alert is also appended to `reports/alerts.jsonl` and the `alerts` table.

`--include-likely` adds review-tier roles. `--max-alerts` caps the digest.
`--alert-baseline` is available for manual use but is off by default.

## Static jobs site

`tools/build_jobs_site.py` renders a self-contained page from
`data/jobscan.sqlite3`:

- open Singapore postings only (global boards tracked for closure/baseline are excluded);
- duplicate listings collapsed by title + JD hash; `jobs.json` keeps the
  alternate board URLs, and a card badge shows when a role was listed more than once;
- client-side search, category/company/source/date filters, relevance-first sort,
  pagination, and a detail modal with the captured JD.

```bash
make site
# or: python3 tools/build_jobs_site.py --db data/jobscan.sqlite3 --out reports/site
```

Outputs `reports/site/index.html` (~8 MB), `jobs.json`, and a copy of the latest
scan report.

### Serving on Tailscale

`reports/site` is served by the `jobscan-site` systemd user service on
`127.0.0.1:8090`, and Tailscale Serve exposes it tailnet-only:

```bash
tailscale serve --bg --http=8080 8090
# http://kavin-thinkpad.tail39cb23.ts.net:8080/
```

The `jobscan-site` Hermes cron job rebuilds the page every 10 minutes. Check the
server with `systemctl --user status jobscan-site.service`. HTTPS Serve
(`--https=443`) requires enabling Serve for the tailnet; HTTP on 8080 is enough
for tailnet access. To stop exposing it: `tailscale serve --http=8080 off`.

## Tests

```bash
uvx pytest -q tests
```

The suite covers eligibility gates, JD-evidence parsing, config validation,
every adapter's parsing against fixtures, location defaults, URL-to-board
discovery, SQLite migrations/idempotency, baseline suppression, lead dedupe,
closure after two misses, reopening, and report coverage. No network is used by
the tests.

## Legacy files

`sg_ats_fetch.py`, `careers_registry.py`, `registry_cli.py`,
`application_queue.py`, `application_runner.py`, `webtools.py` and their tests
remain for the optional application pipeline. One-off probe scripts and scratch
data were moved to `attic/` (gitignored). The old freeform registry is kept as a
legacy seed; `config/companies.json` is the canonical source list.

The discovery design was informed by
[freehire](https://github.com/strelov1/freehire) (MIT), which solves the same
ATS board-discovery problem for a much larger catalogue.
