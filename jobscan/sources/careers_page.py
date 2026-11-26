from __future__ import annotations

import concurrent.futures as cf
import ipaddress
import re
import socket
import urllib.parse

from ..discovery import Candidate, extract_candidate, validate_candidate
from ..http import HttpClient
from ..models import clean_text

ATS_URL_PATTERNS = [
    r"https?://(?:job-boards|boards)\.greenhouse\.io/[^\"'<> ]+",
    r"https?://jobs\.lever\.co/[^\"'<> ]+",
    r"https?://jobs\.ashbyhq\.com/[^\"'<> ]+",
    r"https?://apply\.workable\.com/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.myworkdayjobs\.com/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.myworkdaysite\.com/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.icims\.com/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.eightfold\.ai/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.smartrecruiters\.com/[^\"'<> ]+",
    r"https?://[^\"'<> ]*\.oraclecloud\.com/[^\"'<> ]+",
]
_HREF = re.compile(r'href=["\']([^"\']+)["\']', re.I)


def _public_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".localhost"):
        return False
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addresses = {
                ipaddress.ip_address(info[4][0])
                for info in socket.getaddrinfo(host, parsed.port or 443)
            }
        except (OSError, ValueError):
            return False
    return bool(addresses) and all(address.is_global for address in addresses)


def fingerprint(url: str, client: HttpClient) -> tuple[list[Candidate], str]:
    """Fetch a careers page and return ATS board candidates found on it."""
    if not _public_url(url):
        return [], "careers page is not a public URL"
    response = client.get(url, accept="text/html,application/xhtml+xml")
    if not response.ok:
        return [], f"careers page {url}: {response.error or response.status}"
    html = response.text or ""
    final_url = response.url or url
    candidates: dict[tuple[str, str], Candidate] = {}
    for pattern in ATS_URL_PATTERNS:
        for match in re.findall(pattern, html, re.I):
            candidate = extract_candidate(match, source_hint="")
            if candidate:
                candidates.setdefault(candidate.key, candidate)
    for href in _HREF.findall(html):
        absolute = urllib.parse.urljoin(final_url, href)
        candidate = extract_candidate(absolute, source_hint="")
        if candidate:
            candidates.setdefault(candidate.key, candidate)
    # A SuccessFactors tenant usually exposes /job_sitemap.xml or a
    # /search/?...locationsearch= page rather than a multi-tenant host.
    host = urllib.parse.urlsplit(final_url).hostname or ""
    if host and re.search(r"/job_sitemap\.xml|/search/\?", html, re.I):
        candidates.setdefault(
            ("successfactors", host),
            Candidate("successfactors", host, host.split(".")[0].title(), final_url, ""),
        )
    return list(candidates.values()), ""


def _slug_variants(company: str) -> list[str]:
    text = clean_text(company).casefold()
    text = re.sub(r"[^a-z0-9]+", "", text)
    base = re.sub(r"[^a-z0-9]+", " ", clean_text(company).casefold()).strip()
    for suffix in (
        "private limited", "pte limited", "pte ltd", "limited", "ltd", "llc",
        "inc", "incorporated", "singapore", "group", "holdings", "technologies",
        "technology",
    ):
        base = re.sub(rf"\b{re.escape(suffix)}\b", " ", base)
    base = re.sub(r"[^a-z0-9]+", "", base)
    out = []
    for value in (text, base):
        if value and value not in out:
            out.append(value)
    return out


def probe_company_slug(company: str, client: HttpClient) -> tuple[Candidate | None, int, str]:
    """Probe the common public ATS APIs with slug variants of a company name."""
    probes: list[Candidate] = []
    for slug in _slug_variants(company):
        probes.extend([
            Candidate("greenhouse", slug, company, "", "", {"max_pages": 1}),
            Candidate("lever", slug, company, "", "", {"max_pages": 1}),
            Candidate("workable", slug, company, "", "", {"max_pages": 1}),
        ])
    # Probe in parallel with a short timeout: this is a discovery fallback, not
    # the scan path, and a dead slug should not stall the whole run.
    fast = HttpClient(timeout=8, retries=0)
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(validate_candidate, candidate, fast): candidate for candidate in probes}
        for future in cf.as_completed(futures):
            try:
                ok, jobs, error = future.result()
            except Exception:
                continue
            if ok and jobs:
                candidate = futures[future]
                return candidate, jobs, ""
    return None, 0, "no ATS slug matched"


def resolve_company(
    company: str,
    client: HttpClient,
    *,
    careers_url: str = "",
) -> tuple[Candidate | None, int, str]:
    """Resolve a company name/careers URL to a validated ATS board."""
    if careers_url:
        candidates, error = fingerprint(careers_url, client)
        for candidate in candidates:
            ok, jobs, err = validate_candidate(candidate, client)
            if ok and jobs:
                return candidate, jobs, ""
        if error:
            return None, 0, error
    return probe_company_slug(company, client)
