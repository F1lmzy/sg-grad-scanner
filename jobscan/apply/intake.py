"""Turn eligible scanner postings into ranked application-queue rows."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import queue
from .portals import PortalProfile, PortalRegistry, default_registry
from .profile import Profile
from .urls import normalize_url

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCAN_DB = ROOT / "data" / "jobscan.sqlite3"

SPONSORSHIP_RISK = re.compile(
    r"singaporeans? (?:or|/|and) prs? only|citizens? only|prs? only|"
    r"no (?:visa |employment pass )?sponsorship|unable to sponsor|"
    r"must (?:be|have) (?:a )?singaporean|only singapore citizens",
    re.I,
)
TARGET_ROLE_WORDS = {
    "software", "engineer", "developer", "programmer", "data", "machine",
    "learning", "ml", "ai", "artificial", "intelligence", "embedded",
    "firmware", "hardware", "electrical", "electronics", "quant",
    "quantitative", "robotics", "platform", "infrastructure", "devops",
    "reliability", "security", "backend", "frontend", "fullstack", "full",
    "stack", "analyst", "scientist", "cloud", "network", "systems",
}
ENTRY_CONFIDENCE = {
    "confirmed_title": 1.0,
    "confirmed_jd": 0.95,
    "likely_title": 0.75,
    "likely_jd": 0.7,
    "unconfirmed": 0.4,
    "rejected_experience": 0.0,
}


@dataclass
class Candidate:
    row: dict[str, Any]
    score: float
    reasons: list[str] = field(default_factory=list)
    portal: PortalProfile | None = None

    @property
    def posting_key(self) -> str:
        return str(self.row.get("key") or "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "posting_key": self.posting_key,
            "company": self.row.get("company"),
            "title": self.row.get("title"),
            "location": self.row.get("location"),
            "url": self.row.get("url"),
            "source": self.row.get("source"),
            "score": round(self.score, 4),
            "reasons": self.reasons,
            "portal": self.portal.name if self.portal else "generic",
            "strategy": self.portal.strategy if self.portal else "generic_form",
        }


def _norm(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _tokens(value: Any) -> set[str]:
    return set(_norm(value).split())


def _age_days(value: Any, now: datetime) -> float:
    text = str(value or "").strip()
    if not text:
        return 999.0
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return 999.0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    delta = now - moment.astimezone(timezone.utc)
    return max(0.0, delta.total_seconds() / 86400.0)


def _profile_keywords(profile: Profile) -> set[str]:
    values: list[str] = []
    skills = profile.get("skills")
    if isinstance(skills, dict):
        values.extend(str(item) for group in skills.values() for item in (group if isinstance(group, list) else [group]))
    elif isinstance(skills, list):
        values.extend(str(item) for item in skills)
    for key in ("experience", "projects"):
        raw = profile.get(key)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict):
                    values.append(str(entry.get("title") or ""))
                    values.append(str(entry.get("company") or ""))
                    values.extend(str(item) for item in entry.get("bullets") or [])
    return {token for value in values for token in _tokens(value) if len(token) > 2}


def score_posting(row: dict[str, Any], profile: Profile, now: datetime | None = None) -> tuple[float, list[str]]:
    now = now or datetime.now(timezone.utc)
    title = str(row.get("title") or "")
    description = str(row.get("description") or "")
    title_tokens = _tokens(title)
    target_hits = len(title_tokens & TARGET_ROLE_WORDS)
    title_fit = min(1.0, target_hits / 3.0)

    profile_tokens = _profile_keywords(profile)
    jd_tokens = _tokens(description)
    jd_fit = min(1.0, len(profile_tokens & jd_tokens) / 12.0) if jd_tokens else 0.0

    seen = row.get("last_seen_at") or row.get("first_seen_at") or ""
    age = _age_days(seen, now)
    freshness = math.exp(-age / 14.0)
    confidence = ENTRY_CONFIDENCE.get(str(row.get("entry_confidence") or ""), 0.3)
    company_preference = 0.5
    score = (
        0.35 * title_fit
        + 0.25 * jd_fit
        + 0.15 * freshness
        + 0.15 * confidence
        + 0.10 * company_preference
    )
    reasons = [
        f"title={title_fit:.2f}",
        f"jd={jd_fit:.2f}",
        f"fresh={freshness:.2f}",
        f"entry={confidence:.2f}",
    ]
    risk = SPONSORSHIP_RISK.search(f"{title}\n{description}")
    if risk:
        return 0.0, [f"sponsorship risk: {risk.group(0)}"]
    return round(score, 6), reasons


def load_candidates(
    scan_db: str | Path = DEFAULT_SCAN_DB,
    *,
    profile: Profile,
    limit: int = 50,
    min_score: float = 0.55,
    max_age_days: int = 30,
    registry: PortalRegistry | None = None,
    now: datetime | None = None,
    applied_urls: set[str] | None = None,
    applied_keys: set[str] | None = None,
) -> list[Candidate]:
    registry = registry or default_registry()
    now = now or datetime.now(timezone.utc)
    applied_urls = applied_urls or set()
    applied_keys = applied_keys or set()
    connection = sqlite3.connect(scan_db)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """SELECT * FROM postings
               WHERE eligible=1 AND closed_at IS NULL AND duplicate_of IS NULL
               ORDER BY COALESCE(last_seen_at, first_seen_at) DESC"""
        ).fetchall()
    finally:
        connection.close()

    candidates: list[Candidate] = []
    for raw in rows:
        row = dict(raw)
        if row.get("key") in applied_keys:
            continue
        url = str(row.get("url") or "")
        if not url or normalize_url(url) in applied_urls:
            continue
        age = _age_days(row.get("last_seen_at") or row.get("first_seen_at"), now)
        if age > max_age_days:
            continue
        score, reasons = score_posting(row, profile, now)
        if score < min_score:
            continue
        portal = registry.match(url, str(row.get("source") or ""))
        candidates.append(Candidate(row=row, score=score, reasons=reasons, portal=portal))

    candidates.sort(key=lambda item: (-item.score, str(item.row.get("last_seen_at") or "")), reverse=False)
    return candidates[:limit] if limit else candidates


def _existing_index(apply_db: str | Path) -> tuple[set[str], set[str], set[tuple[str, str]]]:
    urls: set[str] = set()
    keys: set[str] = set()
    names: set[tuple[str, str]] = set()
    connection = queue._connect(apply_db)
    try:
        rows = connection.execute(
            """SELECT posting_key, normalized_url, company, title, status FROM applications"""
        ).fetchall()
    finally:
        connection.close()
    for row in rows:
        if row["posting_key"]:
            keys.add(str(row["posting_key"]))
        if row["normalized_url"]:
            urls.add(str(row["normalized_url"]))
        names.add((_norm(row["company"]), _norm(row["title"])))
    return urls, keys, names


def enqueue_candidates(
    candidates: Iterable[Candidate],
    *,
    profile: Profile,
    apply_db: str | Path = queue.DB_PATH,
    mode: str = "auto",
    dry_run: bool = False,
) -> dict[str, Any]:
    urls, keys, names = _existing_index(apply_db)
    jobs: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for candidate in candidates:
        row = candidate.row
        url = str(row.get("url") or "")
        portal = candidate.portal or default_registry().generic
        marker = (normalize_url(url), str(row.get("key") or ""), (_norm(row.get("company")), _norm(row.get("title"))))
        if marker[0] in urls or marker[1] in keys or marker[2] in names:
            skipped.append({
                "posting_key": candidate.posting_key,
                "company": str(row.get("company") or ""),
                "title": str(row.get("title") or ""),
                "reason": "already in the application ledger",
            })
            continue
        resume = profile.select_resume(str(row.get("title") or ""), str(row.get("description") or ""))
        jobs.append({
            "posting_key": candidate.posting_key,
            "job_id": candidate.posting_key,
            "company": str(row.get("company") or ""),
            "title": str(row.get("title") or ""),
            "location": str(row.get("location") or ""),
            "url": url,
            "apply_url": portal.apply_url(url),
            "source": str(row.get("source") or "scanner"),
            "ats": portal.name,
            "strategy": portal.strategy,
            "priority": int(round(candidate.score * 100)),
            "match_score": candidate.score,
            "mode": mode,
            "resume_path": str(resume) if resume else None,
        })
        urls.add(marker[0])
        keys.add(marker[1])
        names.add(marker[2])

    if dry_run:
        return {"dry_run": True, "would_enqueue": len(jobs), "skipped": skipped, "jobs": jobs}

    result = queue.enqueue_jobs(jobs, db_path=apply_db, now=None)
    result["skipped"] = skipped
    result["candidates"] = len(jobs) + len(skipped)
    return result


def run_intake(
    *,
    profile: Profile,
    scan_db: str | Path = DEFAULT_SCAN_DB,
    apply_db: str | Path = queue.DB_PATH,
    limit: int = 20,
    min_score: float = 0.55,
    max_age_days: int = 30,
    mode: str = "auto",
    dry_run: bool = False,
    registry: PortalRegistry | None = None,
) -> dict[str, Any]:
    urls, keys, _ = _existing_index(apply_db)
    candidates = load_candidates(
        scan_db,
        profile=profile,
        limit=0,
        min_score=min_score,
        max_age_days=max_age_days,
        registry=registry,
        applied_urls=urls,
        applied_keys=keys,
    )
    if limit:
        candidates = candidates[:limit]
    return enqueue_candidates(
        candidates,
        profile=profile,
        apply_db=apply_db,
        mode=mode,
        dry_run=dry_run,
    )
