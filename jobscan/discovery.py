from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .adapters import ADAPTERS
from .config import SourceSpec, load_config
from .db import upsert_discovered_board
from .eligibility import SG_RE
from .http import HttpClient, quoted

DEFAULT_TITLES = [
    "software engineer", "machine learning engineer", "data engineer",
    "data scientist", "quantitative developer", "quantitative analyst",
    "robotics engineer", "embedded engineer", "electrical engineer",
    "firmware engineer", "graduate engineer", "junior software engineer",
]

# ATS host patterns. Only company/ATS domains, never aggregators.
ATS_HOSTS = {
    "workday": "*.myworkdayjobs.com",
    "workday_site": "*.myworkdaysite.com",
    "greenhouse": "job-boards.greenhouse.io",
    "greenhouse_legacy": "boards.greenhouse.io",
    "lever": "jobs.lever.co",
    "ashby": "jobs.ashbyhq.com",
    "smartrecruiters": "jobs.smartrecruiters.com",
    "workable": "apply.workable.com",
    "icims": "*.icims.com",
    "eightfold": "*.eightfold.ai",
    "breezy": "*.breezy.hr",
    "recruitee": "*.recruitee.com",
    "teamtailor": "*.teamtailor.com",
    "bamboohr": "*.bamboohr.com",
    "personio": "*.jobs.personio.com",
    "jazzhr": "*.applytojob.com",
    "jobvite": "jobs.jobvite.com",
    "oracle": "*.oraclecloud.com",
}

AGENCY_RE = re.compile(
    r"\b(?:recruit(?:ment|er|ing|express)?|staffing|personnel|manpower|"
    r"randstad|adecco|hays|robert\s+walters|michael\s+page|kelly\s+services|"
    r"supreme\s+hr|scientec|achieve\s+group|hrnet|search\s+personnel|"
    r"talentsis|anradus|tech[-\s]?hire|success\s+resource|"
    r"talent\s+(?:acquisition|search|solutions|network))\b",
    re.I,
)


def _is_agency(company: str) -> bool:
    return bool(AGENCY_RE.search(company or ""))


BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}


@dataclass
class Candidate:
    adapter: str
    board: str
    company: str
    source_url: str
    query: str
    params: dict = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return self.adapter, self.board


def _segments(url: str) -> list[str]:
    return [urllib.parse.unquote(s) for s in urllib.parse.urlsplit(url).path.split("/") if s]


def _slug_from_host(host: str) -> str:
    host = host.split(".")[0]
    return host.replace("-", " ").replace("_", " ").title()


AGGREGATOR_HOSTS = {
    "linkedin.com", "mycareersfuture.gov.sg", "jobsdb.com", "indeed.com",
    "glassdoor.com", "jobstreet.com", "talent.com", "adzuna.com", "adzuna.sg",
    "foundit.sg", "foundit.com", "jobscentral.com.sg", "efinancialcareers.sg",
    "efinancialcareers.com", "jobrapido.com", "simplyhired.com", "monster.com",
    "ziprecruiter.com", "careerjet.sg", "careerjet.com", "jooble.org",
    "grabjobs.co", "fastjobs.sg", "internsg.com", "glints.com", "prosple.com",
    "gradconnection.com", "whatjobs.com", "whatjobs-sg.com",
}


def _is_aggregator(host: str) -> bool:
    return any(host == item or host.endswith("." + item) for item in AGGREGATOR_HOSTS)


def extract_candidate(url: str, query: str = "", source_hint: str = "") -> Candidate | None:
    """Map a company/ATS posting URL to (adapter, board), or None.

    Aggregator URLs are rejected by construction: only known ATS hosts or an
    explicit ATS source hint are mapped.  The board is always the employer's own
    board, never the result page.
    """
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    seg = _segments(url)
    if not host or _is_aggregator(host):
        return None
    hint = (source_hint or "").strip().lower()

    if host.endswith(".myworkdayjobs.com"):
        site = ""
        for index, part in enumerate(seg):
            if part.lower() in {"job", "details"} and index >= 1:
                site = seg[index - 1]
                break
        if site:
            return Candidate("workday", f"{host}/{site}", _slug_from_host(host), url, query)

    if host.endswith(".myworkdaysite.com"):
        # Workday's newer host: /recruiting/<tenant>/<site>/job/...
        for index, part in enumerate(seg):
            if part.lower() in {"job", "details"} and index >= 2:
                tenant, site = seg[index - 2], seg[index - 1]
                return Candidate("workday", f"{host}/{tenant}/{site}",
                                 _slug_from_host(host), url, query)
        if len(seg) >= 2:
            return Candidate("workday", f"{host}/{seg[0]}/{seg[1]}",
                             _slug_from_host(host), url, query)

    if host.endswith(".greenhouse.io") and seg and not host.startswith("boards-api."):
        return Candidate("greenhouse", seg[0], _slug_from_host(seg[0]), url, query)

    if host.endswith(".lever.co") and seg:
        return Candidate("lever", seg[0], _slug_from_host(seg[0]), url, query)

    if host == "jobs.ashbyhq.com" and seg:
        return Candidate("ashby", seg[0], _slug_from_host(seg[0]), url, query)

    if host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"} and seg:
        return Candidate("smartrecruiters", seg[0], _slug_from_host(seg[0]), url, query)

    if host == "apply.workable.com" and seg:
        return Candidate("workable", seg[0], _slug_from_host(seg[0]), url, query)
    if host.endswith(".workable.com") and host != "apply.workable.com":
        return Candidate("workable", host.split(".")[0], _slug_from_host(host), url, query)

    if host.endswith(".icims.com"):
        return Candidate("icims", host, _slug_from_host(host), url, query)

    if host.endswith(".eightfold.ai"):
        domain = host[: -len(".eightfold.ai")]
        for candidate_domain in (domain + ".com", domain, host):
            if candidate_domain:
                return Candidate("eightfold", f"{host}/{candidate_domain}",
                                 _slug_from_host(host), url, query,
                                 {"domain": candidate_domain})

    if host.endswith(".breezy.hr"):
        return Candidate("breezy", host.split(".")[0], _slug_from_host(host), url, query)

    if host.endswith(".recruitee.com"):
        return Candidate("recruitee", host.split(".")[0], _slug_from_host(host), url, query)

    if host.endswith(".teamtailor.com"):
        return Candidate("teamtailor", host, _slug_from_host(host), url, query)

    if host.endswith(".bamboohr.com"):
        return Candidate("bamboohr", host.split(".")[0], _slug_from_host(host), url, query)

    if host.endswith(".jobs.personio.com") or host.endswith(".jobs.personio.de"):
        return Candidate("personio", host.split(".")[0], _slug_from_host(host), url, query)

    if host.endswith(".applytojob.com"):
        return Candidate("jazzhr", host.split(".")[0], _slug_from_host(host), url, query,
                         {"default_location": "Singapore"})

    if host == "jobs.jobvite.com" and seg:
        return Candidate("jobvite", seg[0], _slug_from_host(seg[0]), url, query)

    if host.endswith(".oraclecloud.com"):
        site = ""
        for index, part in enumerate(seg):
            if part.lower() == "sites" and index + 1 < len(seg):
                site = seg[index + 1]
                break
        if site:
            return Candidate("oracle", f"{host}/{site}", _slug_from_host(host), url, query)

    # Source hints cover ATS families whose public URL is the employer's own
    # domain (SuccessFactors, Phenom, iCIMS, Workatsea, ByteDance).
    if hint in {"successfactors", "sf"}:
        return Candidate("successfactors", host, _slug_from_host(host), url, query)
    if hint in {"phenom"}:
        return Candidate("phenom", host, _slug_from_host(host), url, query)
    if hint in {"icims"}:
        return Candidate("icims", host, _slug_from_host(host), url, query)
    if hint in {"workatsea"}:
        return Candidate("workatsea", host, _slug_from_host(host), url, query)
    if hint in {"bytedance", "feishujobs", "tiktok"}:
        return Candidate("bytedance", host, _slug_from_host(host), url, query)
    if hint in {"jazzhr", "applytojob"}:
        slug = host.split(".")[0]
        return Candidate("jazzhr", slug, _slug_from_host(host), url, query,
                         {"default_location": "Singapore"})
    if hint in {"breezy", "br"}:
        return Candidate("breezy", host.split(".")[0], _slug_from_host(host), url, query)
    if hint in {"smartrecruiters", "sr"} and seg:
        return Candidate("smartrecruiters", seg[0], _slug_from_host(seg[0]), url, query)
    if hint in {"oracle", "oraclecloud"}:
        site = ""
        for index, part in enumerate(seg):
            if part.lower() == "sites" and index + 1 < len(seg):
                site = seg[index + 1]
                break
        if site:
            return Candidate("oracle", f"{host}/{site}", _slug_from_host(host), url, query)
        return None
    if hint in {"custom", "company", "custom_html"}:
        return Candidate("custom_html", url, _slug_from_host(host), url, query)

    return None

def _ddg(query: str, limit: int, pages: int, client: HttpClient) -> tuple[list[str], str]:
    urls: list[str] = []
    for page in range(pages):
        offset = page * 25
        url = f"https://html.duckduckgo.com/html/?q={quoted(query)}"
        if offset:
            url += f"&s={offset}"
        response = client.get(url, headers=BROWSER_HEADERS)
        if not response.ok:
            return urls, f"ddg: {response.error or response.status}"
        found = re.findall(r"uddg=([^\"&]+)", response.text)
        decoded = [urllib.parse.unquote(v) for v in found]
        if not decoded:
            decoded = re.findall(r'class="result__a"[^>]+href="([^"]+)"', response.text)
        if not decoded and page == 0:
            return urls, "ddg returned no result links (possible block)"
        for link in decoded:
            if link.startswith("http") and link not in urls:
                urls.append(link)
            if len(urls) >= limit:
                return urls, ""
    return urls, ""


def _ddgs(query: str, limit: int, pages: int, client: HttpClient) -> tuple[list[str], str]:
    """Metasearch through the optional ``ddgs`` package.

    Backends are tried in order (default: Bing, then DuckDuckGo) so one blocked
    engine does not fail the query.  The package owns its HTTP stack, hence the
    unused ``client`` argument; the signature matches the other channels.
    """
    del client
    try:
        from ddgs import DDGS
    except ImportError:
        return [], (
            "ddgs unavailable: install with `pip install ddgs` "
            "or `uv sync --extra search`"
        )

    try:
        timeout = float(os.environ.get("JOBSCAN_DDGS_TIMEOUT", "12"))
    except ValueError:
        timeout = 12.0
    backends = [
        item.strip()
        for item in os.environ.get(
            "JOBSCAN_DDGS_BACKEND",
            "yahoo,duckduckgo,startpage,mojeek,brave",
        ).split(",")
        if item.strip()
    ] or ["duckduckgo"]
    usable = backends
    try:
        # ddgs 9.x ships some engines disabled; asking for one of those makes
        # the library silently fall back to its "auto" mixer (which includes
        # unreachable engines).  Filter to what this install actually has.
        from ddgs.engines import ENGINES

        available = set(ENGINES.get("text", {}))
        usable = [item for item in backends if item in available]
        if not usable:
            return [], (
                "ddgs: no enabled backends in "
                f"{backends!r} (available: {', '.join(sorted(available))})"
            )
    except Exception:  # noqa: BLE001 - private module layout may change
        # Keep the configured list; versions without ddgs.engines still work.
        usable = backends
    backends = usable
    region = os.environ.get("JOBSCAN_DDGS_REGION", "us-en").strip() or "us-en"
    timelimit = os.environ.get("JOBSCAN_DDGS_TIMELIMIT", "").strip() or None
    proxy = os.environ.get("JOBSCAN_DDGS_PROXY", "").strip() or None

    urls: list[str] = []
    errors: list[str] = []
    for page in range(max(1, pages)):
        page_urls: list[str] = []
        for backend in backends:
            try:
                results = DDGS(timeout=timeout, proxy=proxy).text(
                    query,
                    region=region,
                    max_results=max(1, limit),
                    page=page + 1,
                    backend=backend,
                    timelimit=timelimit,
                )
            except Exception as exc:  # noqa: BLE001 - a blocked engine must not kill the run
                detail = str(exc).replace("\n", " ")[:180]
                errors.append(f"{backend}: {type(exc).__name__}: {detail}")
                continue
            for item in results or []:
                if isinstance(item, dict):
                    href = item.get("href") or item.get("url")
                else:
                    href = None
                if isinstance(href, str) and href.startswith("http") and href not in urls:
                    urls.append(href)
                    page_urls.append(href)
            if page_urls:
                break
            errors.append(f"{backend}: no results")
        if not page_urls:
            break
        if len(urls) >= limit:
            return urls[:limit], ""

    if not urls and errors:
        return [], "ddgs: " + "; ".join(errors[-3:])
    return urls[:limit], ""


def _google(query: str, limit: int, pages: int, client: HttpClient) -> tuple[list[str], str]:
    key = os.environ.get("GOOGLE_CSE_KEY", "").strip()
    cx = os.environ.get("GOOGLE_CSE_CX", "").strip()
    if not key or not cx:
        return [], "google skipped: set GOOGLE_CSE_KEY and GOOGLE_CSE_CX"
    urls: list[str] = []
    for page in range(pages):
        start = 1 + page * 10
        url = (
            "https://www.googleapis.com/customsearch/v1"
            f"?key={quoted(key)}&cx={quoted(cx)}&q={quoted(query)}&num=10&start={start}"
        )
        data, error = client.get_json(url)
        if error:
            return urls, f"google: {error}"
        items = data.get("items") if isinstance(data, dict) else None
        if not items:
            break
        for item in items:
            link = item.get("link") if isinstance(item, dict) else None
            if link and link not in urls:
                urls.append(link)
            if len(urls) >= limit:
                return urls, ""
    return urls, ""


def _serping(query: str, limit: int, pages: int, client: HttpClient) -> tuple[list[str], str]:
    key = os.environ.get("SERPINGAPI_KEY", "").strip()
    if not key:
        return [], "serping skipped: set SERPINGAPI_KEY"
    urls: list[str] = []
    for page in range(pages):
        num = min(limit, 100)
        url = f"https://api.serpingapi.com/v1/search?q={quoted(query)}&num={num}"
        if page:
            url += f"&page={page + 1}"
        response = client.get(url, headers={"X-API-Key": key})
        if not response.ok:
            return urls, f"serping: {response.error or response.status}"
        try:
            data = response.json()
        except ValueError as exc:
            return urls, f"serping: {exc}"
        for item in data.get("organic", []) if isinstance(data, dict) else []:
            link = item.get("link") if isinstance(item, dict) else None
            if link and link not in urls:
                urls.append(link)
            if len(urls) >= limit:
                return urls, ""
    return urls, ""


def _bing(query: str, limit: int, pages: int, client: HttpClient) -> tuple[list[str], str]:
    """Bing's RSS endpoint returns direct result links and needs no API key."""
    urls: list[str] = []
    for page in range(pages):
        first = page * 10 + 1
        url = (
            f"https://www.bing.com/search?q={quoted(query)}"
            f"&format=rss&count=10&first={first}"
        )
        response = client.get(
            url,
            headers={"Accept": "application/rss+xml, application/xml, text/xml"},
        )
        if not response.ok:
            return urls, f"bing: {response.error or response.status}"
        links = re.findall(r"<item>.*?<link>(.*?)</link>", response.text, re.S)
        if not links and page == 0:
            return urls, "bing returned no result links (possible block)"
        for link in links:
            link = link.strip().replace("&amp;", "&")
            if link.startswith("http") and link not in urls:
                urls.append(link)
            if len(urls) >= limit:
                return urls, ""
    return urls, ""


CHANNELS = {
    "ddg": _ddg,
    "ddgs": _ddgs,
    "google": _google,
    "serping": _serping,
    "bing": _bing,
}


def build_queries(
    titles: Iterable[str],
    location: str,
    hosts: Iterable[str],
    explicit: str = "",
) -> list[str]:
    if explicit:
        return [explicit]
    clean_hosts: list[str] = []
    for host in hosts:
        host = str(host).strip().rstrip("/")
        host = host.removeprefix("*.")
        if host and host not in clean_hosts:
            clean_hosts.append(host)
    out: list[str] = []
    seen: set[str] = set()
    # Title-major order spreads a small --max-queries budget across every ATS
    # host instead of exhausting the first host's titles.
    for title in titles:
        for host in clean_hosts:
            query = f'site:{host} "{title}" "{location}"'
            if query not in seen:
                seen.add(query)
                out.append(query)
    return out


def validate_candidate(
    candidate: Candidate,
    client: HttpClient,
    *,
    max_details: int = 0,
    require_sg: bool = False,
) -> tuple[bool, int, str]:
    """Fetch the candidate board through its real adapter, once.

    ``require_sg`` rejects boards with no Singapore-located posting.  Search
    engines happily return global ATS boards for a "Singapore" query; this
    keeps discovery from registering employers with no local roles.
    """
    fn = ADAPTERS.get(candidate.adapter)
    if fn is None:
        return False, 0, f"no adapter {candidate.adapter}"
    params = dict(candidate.params)
    params.setdefault("max_details", max_details)
    spec = SourceSpec(
        company=candidate.company,
        adapter=candidate.adapter,
        board=candidate.board,
        enabled=True,
        required=False,
        params=params,
    )
    try:
        result = fn(spec, client, set())
    except Exception as exc:  # noqa: BLE001
        return False, 0, f"{type(exc).__name__}: {exc}"
    if result.error:
        return False, 0, result.error[:300]
    if require_sg:
        sg_jobs = sum(
            1 for job in result.jobs
            if SG_RE.search(job.location or "") or SG_RE.search(job.title or "")
        )
        if not sg_jobs:
            return False, len(result.jobs), "no Singapore roles found"
    return True, len(result.jobs), ""


def _register_candidate(
    conn,
    candidate: Candidate,
    *,
    channel: str,
    query: str,
    now: str,
    apply: bool,
) -> None:
    if apply:
        from .db import upsert_board, upsert_discovered_board

        upsert_board(
            conn,
            source=candidate.adapter,
            board=candidate.board,
            company=candidate.company,
            now=now,
            enabled=True,
            required=False,
            auto=True,
            tier="warm",
            careers_url=candidate.source_url,
            discovered_from=channel,
            params=candidate.params,
        )
        upsert_discovered_board(conn, {
            "adapter": candidate.adapter,
            "board": candidate.board,
            "company": candidate.company,
            "careers_url": candidate.source_url,
            "source_url": candidate.source_url,
            "query": query,
            "validated": 1,
            "job_count": 0,
            "status": "validated",
            "now": now,
        })


def _resolve_lead(lead, client: HttpClient, cache: dict[str, Candidate | None] | None = None) -> Candidate | None:
    """Resolve a lead to a validated board without ever using an aggregator URL."""
    from .sources.careers_page import resolve_company
    from .sources.freehire import find_company_candidate

    cache = cache if cache is not None else {}
    company_key = lead.company.casefold().strip()
    candidate = None
    if lead.url:
        candidate = extract_candidate(lead.url, source_hint=lead.ats_source)
    if candidate is None and company_key in cache:
        candidate = cache[company_key]
    if candidate is None and lead.company:
        candidate = find_company_candidate(lead.company, client)
        if candidate is None:
            candidate, _jobs, _error = resolve_company(lead.company, client)
        if candidate is not None:
            cache[company_key] = candidate
    if candidate is None:
        lead.status = "unresolved"
        return None
    if lead.company:
        candidate.company = lead.company
    ok, jobs, error = validate_candidate(candidate, client)
    if not ok or not jobs:
        lead.status = "unresolved"
        lead.raw = {**lead.raw, "resolve_error": error[:300]}
        return None
    lead.board_source = candidate.adapter
    lead.board = candidate.board
    lead.status = "promoted"
    return candidate


def _seed_companies(config_path: str) -> list[dict]:
    """Load a seed list from config/seed_companies.json or the legacy registry."""
    from pathlib import Path

    seed_path = Path(config_path).parent / "seed_companies.json"
    if seed_path.exists():
        try:
            payload = json.loads(seed_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        rows = payload.get("companies") if isinstance(payload, dict) else payload
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict) and row.get("company")]
    legacy = Path(config_path).parent.parent / "careers_registry.json"
    if legacy.exists():
        try:
            payload = json.loads(legacy.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return [
            {"company": name, "careers_url": entry.get("url") or ""}
            for name, entry in payload.items() if isinstance(entry, dict)
        ]
    return []


def discover(
    *,
    db_path: str,
    config_path: str,
    titles: list[str] | None = None,
    location: str = "Singapore",
    hosts: list[str] | None = None,
    query: str = "",
    channels: list[str] | None = None,
    limit: int = 10,
    pages: int = 1,
    delay: float = 1.2,
    max_candidates: int = 200,
    max_queries: int = 0,
    apply: bool = False,
    client: HttpClient | None = None,
    posted_within_days: int = 1,
    max_leads: int = 200,
    max_sources: int = 11,
    max_resolve: int = 25,
    max_seed: int = 20,
    scan: bool = False,
    write_config: bool = False,
    from_seed: bool = False,
    careers_url: str = "",
    report_dir: str = "",
) -> dict:
    from .db import connect, init_schema, upsert_lead
    from .sources.careers_page import fingerprint, resolve_company
    from .sources.freehire import fetch_leads as freehire_leads
    from .sources.mcf import fetch_leads as mcf_leads

    client = client or HttpClient(timeout=30, retries=2)
    conn = connect(db_path)
    init_schema(conn)
    config = load_config(config_path)
    configured = {(s.adapter, s.board) for s in config if s.enabled}

    titles = titles or DEFAULT_TITLES
    host_keys = hosts or list(ATS_HOSTS.keys())
    host_patterns = [ATS_HOSTS[k] for k in host_keys if k in ATS_HOSTS]
    channels = channels or (["ddgs"] if query else ["freehire", "mcf"])
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    seen_urls: set[str] = set()
    candidates: dict[tuple[str, str], Candidate] = {}
    search_keys: set[tuple[str, str]] = set()
    leads: list = []
    search_errors: list[str] = []
    channel_counts: dict[str, int] = {}
    registered: list[Candidate] = []
    unresolved: list = []
    resolve_cache: dict[str, Candidate | None] = {}
    resolve_attempts = 0

    queries: list[str] = []
    search_channels = [c for c in channels if c in CHANNELS or c == "search"]
    if "search" in search_channels:
        search_channels = ["ddgs"]
    if search_channels:
        queries = build_queries(titles, location, host_patterns, query)
        for index, search_query in enumerate(queries):
            if max_queries and index >= max_queries:
                break
            for channel in search_channels:
                fn = CHANNELS.get(channel)
                if fn is None:
                    search_errors.append(f"unknown channel: {channel}")
                    continue
                urls, error = fn(search_query, limit, pages, client)
                if error:
                    search_errors.append(error)
                channel_counts[channel] = channel_counts.get(channel, 0) + len(urls)
                for url in urls:
                    if url in seen_urls:
                        continue
                    seen_urls.add(url)
                    candidate = extract_candidate(url, search_query)
                    if candidate is None:
                        continue
                    search_keys.add(candidate.key)
                    candidates.setdefault(candidate.key, candidate)
                    if len(candidates) >= max_candidates:
                        break
                time.sleep(delay)
            if len(candidates) >= max_candidates:
                break

    if "freehire" in channels:
        found, errors, counts = freehire_leads(
            client,
            posted_within_days=posted_within_days,
            max_sources=max_sources,
            max_leads=max_leads,
            max_pages=1,
        )
        channel_counts["freehire"] = sum(counts.values())
        search_errors.extend(errors)
        for lead in found:
            if _is_agency(lead.company):
                lead.status = "dropped"
                leads.append(lead)
                upsert_lead(conn, lead.to_record(now))
                continue
            needs_probe = not lead.url or extract_candidate(
                lead.url, source_hint=lead.ats_source
            ) is None
            if needs_probe and resolve_attempts >= max_resolve:
                lead.status = "unresolved"
                leads.append(lead)
                upsert_lead(conn, lead.to_record(now))
                continue
            if needs_probe:
                resolve_attempts += 1
            candidate = _resolve_lead(lead, client, resolve_cache)
            if candidate is not None and candidate.key not in candidates:
                candidates[candidate.key] = candidate
                if apply and candidate.key not in configured:
                    _register_candidate(conn, candidate, channel="freehire", query=lead.title, now=now, apply=True)
                    registered.append(candidate)
            leads.append(lead)
            upsert_lead(conn, lead.to_record(now))

    if "mcf" in channels:
        resolve_attempts = 0
        found, errors, counts = mcf_leads(
            client,
            max_queries=min(12, max(1, max_leads // 10 or 1)),
            max_leads=max_leads,
        )
        channel_counts["mcf"] = sum(counts.values())
        search_errors.extend(errors)
        for lead in found:
            if _is_agency(lead.company):
                lead.status = "dropped"
                leads.append(lead)
                upsert_lead(conn, lead.to_record(now))
                continue
            needs_probe = not lead.url or extract_candidate(
                lead.url, source_hint=lead.ats_source
            ) is None
            if needs_probe and resolve_attempts >= max_resolve:
                lead.status = "unresolved"
                leads.append(lead)
                upsert_lead(conn, lead.to_record(now))
                continue
            if needs_probe:
                resolve_attempts += 1
            candidate = _resolve_lead(lead, client, resolve_cache)
            if candidate is not None and candidate.key not in candidates:
                candidates[candidate.key] = candidate
                if apply and candidate.key not in configured:
                    _register_candidate(conn, candidate, channel="mcf", query=lead.title, now=now, apply=True)
                    registered.append(candidate)
            leads.append(lead)
            upsert_lead(conn, lead.to_record(now))

    if "careers" in channels or careers_url or from_seed:
        if careers_url:
            found, error = fingerprint(careers_url, client)
            if error:
                search_errors.append(error)
            for candidate in found:
                candidates.setdefault(candidate.key, candidate)
        if from_seed:
            configured_names = {s.company.casefold().strip() for s in config}
            seed_rows = [
                row for row in _seed_companies(config_path)
                if str(row.get("company") or "").strip()
                and str(row.get("company") or "").casefold().strip() not in configured_names
            ][:max_seed]
            for row in seed_rows:
                company = str(row.get("company") or "").strip()
                if not company:
                    continue
                candidate, jobs, error = resolve_company(
                    company, client, careers_url=str(row.get("careers_url") or "")
                )
                if candidate is not None and jobs:
                    candidates.setdefault(candidate.key, candidate)
                elif error:
                    search_errors.append(f"{company}: {error}")

    rows = []
    for candidate in sorted(candidates.values(), key=lambda c: (c.adapter, c.board)):
        if candidate.key in configured:
            status, job_count, error = "already_configured", 0, ""
        else:
            ok, job_count, error = validate_candidate(
                candidate, client, require_sg=candidate.key in search_keys
            )
            status = "validated" if ok and job_count else ("empty" if ok else "invalid")
            if apply and status == "validated":
                _register_candidate(conn, candidate, channel="search", query="", now=now, apply=True)
                if candidate not in registered:
                    registered.append(candidate)
        rows.append({
            "adapter": candidate.adapter,
            "board": candidate.board,
            "company": candidate.company,
            "careers_url": candidate.source_url,
            "source_url": candidate.source_url,
            "query": candidate.query,
            "validated": 1 if status == "validated" else 0,
            "job_count": job_count,
            "status": status,
            "error": error,
            "now": now,
        })
        from .db import upsert_discovered_board
        upsert_discovered_board(conn, rows[-1])

    validated = [r for r in rows if r["status"] == "validated"]
    if write_config and validated:
        payload = json.loads(open(config_path, encoding="utf-8").read())
        existing = {(s.get("adapter"), s.get("board")) for s in payload.get("sources", [])}
        for row in validated:
            if (row["adapter"], row["board"]) in existing:
                continue
            params = {}
            if row["adapter"] == "workday":
                parts = row["board"].split("/")
                if len(parts) == 3:
                    params = {"host": parts[0], "tenant": parts[1], "site": parts[2]}
                else:
                    params = {"host": parts[0], "site": parts[1]}
            if row["adapter"] == "eightfold":
                host, domain = row["board"].split("/", 1)
                params = {"host": host, "domain": domain}
            if row["adapter"] == "jazzhr":
                params = {"default_location": "Singapore"}
            payload.setdefault("sources", []).append({
                "company": row["company"],
                "adapter": row["adapter"],
                "board": row["board"],
                "enabled": True,
                "required": False,
                "careers_url": row["careers_url"],
                "params": params,
                "notes": f"discovered by {row['query']}",
            })
        payload["sources"] = sorted(
            payload["sources"], key=lambda s: (s.get("adapter", ""), s.get("board", ""))
        )
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1, ensure_ascii=False)
            handle.write("\n")

    unresolved = [lead for lead in leads if lead.status == "unresolved"]
    scan_payload = None
    if scan and registered:
        from .run import RunOptions, run_once

        code, _markdown, scan_payload = run_once(RunOptions(
            config_path=config_path,
            db_path=db_path,
            report_dir=report_dir or str(Path(config_path).parent.parent / "reports"),
            board_keys=tuple(c.key for c in registered),
            subset=True,
            include_auto=True,
        ))
        scan_payload["exit_code"] = code

    return {
        "generated": now,
        "queries": len(queries) if search_channels else 0,
        "channels": channels,
        "channel_counts": channel_counts,
        "search_errors": sorted(set(search_errors)),
        "candidates": len(candidates),
        "validated": len(validated),
        "registered": len(registered),
        "leads": len(leads),
        "unresolved": len(unresolved),
        "rows": rows,
        "lead_rows": [lead.__dict__ for lead in leads],
        "applied": bool(apply and validated),
        "scan": scan_payload,
    }


def render_discovery(report: dict) -> str:
    lines = [
        "## ATS discovery",
        f"**{report['validated']} validated boards from "
        f"{report['candidates']} candidates ({report['queries']} queries); "
        f"{report['registered']} registered, {report['leads']} leads, "
        f"{report['unresolved']} unresolved.**",
        "",
    ]
    if report["validated"]:
        lines.append("### New boards")
        for row in report["rows"]:
            if row["status"] != "validated":
                continue
            lines.append(
                f"- **{row['company']}** `{row['adapter']}:{row['board']}` "
                f"({row['job_count']} jobs) — {row['source_url']}"
            )
        lines.append("")
    if report.get("lead_rows"):
        lines.append("### Leads")
        for lead in report["lead_rows"][:30]:
            status = lead.get("status") or "new"
            board = lead.get("board") or "no ATS"
            lines.append(
                f"- **{lead.get('company')}**: {lead.get('title')} "
                f"(`{lead.get('channel')}` → {board}, {status})"
            )
        lines.append("")
    invalid = [r for r in report["rows"] if r["status"] == "invalid"]
    if invalid:
        lines.append("### Rejected candidates")
        for row in invalid[:20]:
            lines.append(f"- `{row['adapter']}:{row['board']}` — {row['error']}")
        lines.append("")
    if report["search_errors"]:
        lines.append("### Search errors")
        for error in report["search_errors"][:10]:
            lines.append(f"- {error}")
    if report.get("scan"):
        lines.append("")
        lines.append(f"Immediate scan: {report['scan'].get('counts', {})}")
    return "\n".join(lines).strip() + "\n"
