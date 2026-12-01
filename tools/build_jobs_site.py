#!/usr/bin/env python3
"""Build the static jobscan site (index.html + jobs.json) from SQLite.

Only open Singapore postings are included. The page is fully self-contained
except for `jobs.json` (download) and `latest.md` (scan report), both written
next to index.html.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")

CATEGORY = {
    "confirmed_title": "target",
    "confirmed_jd": "target",
    "likely_title": "likely",
    "likely_jd": "likely",
    "unconfirmed": "review",
    "senior": "senior",
    "rejected_experience": "senior",
    "non_target_title": "other",
    "non_target_domain": "other",
    "non_full_time": "other",
    "closed": "other",
}


def clean_text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = TAG_RE.sub(" ", text)
    text = WS_RE.sub(" ", text).strip()
    if limit and len(text) > limit:
        cut = text[:limit].rstrip()
        if " " in cut[-40:]:
            cut = cut[: cut.rfind(" ")]
        text = cut + "…"
    return text


def pick(raw: dict[str, Any], *keys: str, limit: int = 120) -> str:
    for key in keys:
        value = raw.get(key)
        if value:
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            return clean_text(value, limit)
    return ""


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _company_key(value: str) -> str:
    suffixes = {
        "pte", "ltd", "limited", "inc", "incorporated", "corp", "corporation",
        "llc", "plc", "co", "company", "holdings", "group",
    }
    tokens = [token for token in _normalize(value).split() if token not in suffixes]
    return " ".join(tokens) or _normalize(value)


def _location_key(value: str) -> str:
    text = _normalize(value)
    if "singapore" in text or re.search(r"\b(?:sg|sgp)\b", text):
        return "singapore"
    return text


def load_jobs(db_path: str, max_desc: int, max_full: int) -> tuple[list[dict[str, Any]], int]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT key, title, company, location, url, source, board, posted_at,
               first_seen_at, last_seen_at, eligible, entry_confidence,
               eligibility_reason, employment_type, remote, description,
               description_hash, raw_json
        FROM postings
        WHERE closed_at IS NULL AND singapore = 1
        ORDER BY first_seen_at DESC, posted_at DESC
        """
    ).fetchall()
    conn.close()

    jobs: list[dict[str, Any]] = []
    for row in rows:
        raw: dict[str, Any] = {}
        if row["raw_json"]:
            try:
                parsed = json.loads(row["raw_json"])
                if isinstance(parsed, dict):
                    raw = parsed
            except (TypeError, ValueError):
                pass
        confidence = str(row["entry_confidence"] or "")
        category = CATEGORY.get(confidence, "other")
        if row["eligible"]:
            category = "target"
        desc = clean_text(row["description"])
        full = ""
        if category in {"target", "likely"}:
            full = clean_text(row["description"], max_full)
        employment_type = clean_text(
            row["employment_type"] or pick(raw, "type", "employment_type", "employmentType", "job_type"),
            60,
        )
        desc_hash = str(row["description_hash"] or "")
        if desc and not desc_hash:
            desc_hash = hashlib.sha1(desc.encode("utf-8", "replace")).hexdigest()
        job = {
            "title": clean_text(row["title"], 240) or "(untitled role)",
            "company": clean_text(row["company"] or row["board"] or row["source"], 160),
            "location": clean_text(row["location"], 200) or "Singapore",
            "url": html.unescape(str(row["url"] or "")),
            "source": clean_text(row["source"], 40),
            "board": clean_text(row["board"], 120),
            "posted_at": clean_text(row["posted_at"], 40),
            "first_seen_at": str(row["first_seen_at"] or ""),
            "last_seen_at": str(row["last_seen_at"] or ""),
            "eligible": bool(row["eligible"]),
            "confidence": confidence,
            "reason": clean_text(row["eligibility_reason"], 80),
            "category": category,
            "desc": clean_text(desc, max_desc),
            "desc_full": full,
            "salary": pick(raw, "salary", "compensation", "pay", limit=120),
            "department": pick(raw, "department", "category", "team", "jobFamily", "function", limit=100),
            "employment_type": employment_type,
            "remote": bool(row["remote"]),
            "listings": 1,
            "alt_urls": [],
        }
        # Identical JDs are the same job syndicated to multiple boards; empty
        # descriptions fall back to a company/title/location key.
        if desc_hash:
            job["_dedupe"] = ("d", _normalize(job["title"]), desc_hash, _location_key(job["location"]))
        else:
            job["_dedupe"] = (
                "t", _normalize(job["title"]), _company_key(job["company"]),
                _location_key(job["location"]),
            )
        jobs.append(job)

    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for job in jobs:
        key = job.pop("_dedupe")
        grouped.setdefault(key, []).append(job)

    unique: list[dict[str, Any]] = []
    for group in grouped.values():
        group.sort(
            key=lambda item: (
                item["eligible"],
                bool(item["url"]),
                bool(item["desc"]),
                len(item["desc_full"] or item["desc"]),
                item["first_seen_at"] or "",
            ),
            reverse=True,
        )
        keep = group[0]
        seen_urls = {keep["url"]}
        alternatives = []
        for other in group[1:]:
            url = other["url"]
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            alternatives.append({"url": url, "source": other["source"], "board": other["board"]})
            if len(alternatives) >= 24:
                break
        keep["listings"] = len(group)
        keep["alt_urls"] = alternatives
        unique.append(keep)

    unique.sort(key=lambda item: item["first_seen_at"] or "", reverse=True)
    return unique, len(jobs)


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SG Job Scanner — Open Singapore Roles</title>
<meta name="description" content="Open Singapore roles found on company ATS boards, with search and filters.">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%230f766e'/%3E%3Ctext x='32' y='44' font-family='system-ui,sans-serif' font-size='34' font-weight='700' fill='white' text-anchor='middle'%3EJS%3C/text%3E%3C/svg%3E">
<style>
:root {
  color-scheme: light dark;
  --bg: #f4f6f8;
  --card: #ffffff;
  --ink: #111827;
  --muted: #667085;
  --line: #e4e7ec;
  --accent: #0f766e;
  --accent-strong: #115e59;
  --accent-soft: #ccfbf1;
  --amber: #92400e;
  --amber-soft: #fef3c7;
  --blue: #1e40af;
  --blue-soft: #dbeafe;
  --red: #991b1b;
  --red-soft: #fee2e2;
  --gray-soft: #f2f4f7;
  --shadow: 0 1px 2px rgba(16, 24, 40, .06), 0 8px 24px rgba(16, 24, 40, .06);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0b1220;
    --card: #111a2c;
    --ink: #e6edf7;
    --muted: #98a2b3;
    --line: #22304a;
    --accent: #5eead4;
    --accent-strong: #99f6e4;
    --accent-soft: #123d3a;
    --amber: #fcd34d;
    --amber-soft: #3b2c0a;
    --blue: #93c5fd;
    --blue-soft: #172554;
    --red: #fca5a5;
    --red-soft: #3f1414;
    --gray-soft: #182338;
    --shadow: 0 1px 2px rgba(0,0,0,.4), 0 12px 30px rgba(0,0,0,.35);
  }
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 15px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
button, input, select { font: inherit; color: inherit; }
button { cursor: pointer; }
.wrap { max-width: 1280px; margin: 0 auto; padding: 0 20px; }
.site-header {
  position: sticky; top: 0; z-index: 20;
  background: color-mix(in srgb, var(--card) 92%, transparent);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
}
.header-inner { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 0; }
.brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.logo {
  width: 42px; height: 42px; border-radius: 12px; flex: 0 0 auto;
  background: linear-gradient(135deg, #0f766e, #0d9488);
  color: #fff; display: grid; place-items: center; font-weight: 800; letter-spacing: .5px;
}
.brand h1 { margin: 0; font-size: 18px; line-height: 1.2; letter-spacing: -.01em; }
.brand p { margin: 2px 0 0; color: var(--muted); font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.header-actions { display: flex; align-items: center; gap: 8px; flex: 0 0 auto; }
.btn {
  display: inline-flex; align-items: center; gap: 6px;
  border: 1px solid var(--line); background: var(--card); color: var(--ink);
  border-radius: 9px; padding: 8px 12px; font-size: 13.5px; font-weight: 600;
  transition: border-color .15s, background .15s, transform .05s;
}
.btn:hover { border-color: var(--accent); text-decoration: none; }
.btn:active { transform: translateY(1px); }
.btn.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn.primary:hover { background: var(--accent-strong); }
.btn.ghost { background: transparent; }
.stats { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin: 20px 0 14px; }
.stat {
  text-align: left; border: 1px solid var(--line); background: var(--card);
  border-radius: 12px; padding: 13px 14px; box-shadow: var(--shadow);
  transition: border-color .15s, transform .05s;
}
.stat:hover { border-color: var(--accent); }
.stat:active { transform: translateY(1px); }
.stat.active { border-color: var(--accent); box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 22%, transparent); }
.stat .num { display: block; font-size: 24px; font-weight: 800; letter-spacing: -.03em; line-height: 1.15; }
.stat .lbl { display: block; color: var(--muted); font-size: 12px; font-weight: 600; margin-top: 2px; text-transform: uppercase; letter-spacing: .04em; }
.controls { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px; box-shadow: var(--shadow); }
.search-row { display: flex; gap: 10px; }
.search-wrap { position: relative; flex: 1; }
.search-wrap svg { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); width: 18px; height: 18px; color: var(--muted); pointer-events: none; }
#q {
  width: 100%; padding: 11px 12px 11px 40px;
  border: 1px solid var(--line); border-radius: 10px; background: var(--bg);
  outline: none; font-size: 15px;
}
#q:focus { border-color: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent); }
.filter-row { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.filter-row label { display: flex; flex-direction: column; gap: 4px; color: var(--muted); font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }
.filter-row select {
  width: 100%; padding: 8px 9px; border: 1px solid var(--line); border-radius: 8px;
  background: var(--bg); color: var(--ink); font-size: 13.5px; font-weight: 500; text-transform: none; letter-spacing: 0;
}
.filter-row select:focus { outline: 2px solid color-mix(in srgb, var(--accent) 35%, transparent); outline-offset: 1px; }
.result-bar { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 16px 2px 10px; }
#count { font-weight: 800; font-size: 16px; }
#pageinfo { color: var(--muted); font-size: 13px; }
.jobs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.job {
  display: flex; flex-direction: column; gap: 8px;
  background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 15px 16px 13px; box-shadow: var(--shadow);
  transition: border-color .15s, box-shadow .15s;
}
.job:hover { border-color: color-mix(in srgb, var(--accent) 55%, var(--line)); }
.job-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
.job-title { margin: 0; font-size: 16.5px; line-height: 1.3; font-weight: 750; letter-spacing: -.01em; overflow-wrap: anywhere; }
.job-title a { color: var(--ink); }
.job-title a:hover { color: var(--accent); text-decoration: none; }
.company { color: var(--muted); font-size: 13.5px; font-weight: 600; margin-top: 2px; }
.badges { display: flex; flex-wrap: wrap; gap: 5px; justify-content: flex-end; flex: 0 0 auto; }
.badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 8px; font-size: 11px; font-weight: 750; white-space: nowrap; border: 1px solid transparent; }
.badge.target { background: var(--accent-soft); color: var(--accent-strong); border-color: color-mix(in srgb, var(--accent) 25%, transparent); }
.badge.likely { background: var(--blue-soft); color: var(--blue); }
.badge.review { background: var(--amber-soft); color: var(--amber); }
.badge.senior, .badge.other { background: var(--gray-soft); color: var(--muted); }
.badge.listing { background: var(--gray-soft); color: var(--muted); }
.badge.new { background: var(--amber-soft); color: var(--amber); }
.badge.remote { background: var(--blue-soft); color: var(--blue); }
.meta { display: flex; flex-wrap: wrap; gap: 4px 12px; color: var(--muted); font-size: 12.5px; }
.meta span { display: inline-flex; align-items: center; gap: 4px; }
.job-desc { margin: 0; color: var(--muted); font-size: 13.5px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.job-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: auto; padding-top: 4px; }
.found { color: var(--muted); font-size: 12px; }
.job-actions { display: flex; gap: 8px; align-items: center; }
.linkbtn { border: 0; background: transparent; color: var(--accent); padding: 2px 0; font-size: 13px; font-weight: 700; }
.linkbtn:hover { text-decoration: underline; }
.apply { font-size: 13px; font-weight: 700; }
.empty { grid-column: 1 / -1; text-align: center; padding: 56px 16px; color: var(--muted); border: 1px dashed var(--line); border-radius: 12px; background: var(--card); }
.empty strong { display: block; color: var(--ink); font-size: 16px; margin-bottom: 4px; }
.pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 6px; margin: 20px 0 8px; }
.pager button { min-width: 36px; height: 36px; padding: 0 10px; border: 1px solid var(--line); background: var(--card); color: var(--ink); border-radius: 8px; font-weight: 650; font-size: 13px; }
.pager button:hover:not(:disabled) { border-color: var(--accent); }
.pager button.active { background: var(--accent); border-color: var(--accent); color: #fff; }
.pager button:disabled { opacity: .4; cursor: default; }
.pager .ellipsis { color: var(--muted); padding: 0 4px; }
.site-footer { margin: 28px 0 36px; padding-top: 14px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 8px 18px; justify-content: space-between; }
.modal { position: fixed; inset: 0; z-index: 60; display: grid; place-items: center; padding: 20px; background: rgba(2, 6, 23, .58); backdrop-filter: blur(3px); }
.modal-card {
  width: min(780px, 100%); max-height: 88vh; overflow: auto; position: relative;
  background: var(--card); color: var(--ink); border: 1px solid var(--line);
  border-radius: 16px; box-shadow: 0 24px 80px rgba(0,0,0,.4); padding: 22px 24px;
}
.modal-close { position: absolute; top: 10px; right: 10px; width: 34px; height: 34px; border: 0; border-radius: 8px; background: var(--gray-soft); color: var(--ink); font-size: 22px; line-height: 1; }
.modal-close:hover { background: var(--line); }
.modal h2 { margin: 0 42px 4px 0; font-size: 22px; line-height: 1.25; letter-spacing: -.02em; }
.modal h3 { margin: 18px 0 6px; color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .06em; }
.modal .modal-company { color: var(--muted); font-weight: 600; margin: 0 0 10px; }
.modal .badges { justify-content: flex-start; margin-bottom: 14px; }
.detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 18px; margin: 14px 0 16px; }
.detail-grid div { display: flex; flex-direction: column; gap: 1px; padding: 8px 10px; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; }
.detail-grid dt { color: var(--muted); font-size: 10.5px; font-weight: 750; text-transform: uppercase; letter-spacing: .05em; }
.detail-grid dd { margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.modal-desc { white-space: pre-line; color: var(--ink); font-size: 14px; line-height: 1.65; border-top: 1px solid var(--line); padding-top: 14px; }
.alt-list { margin: 6px 0 0; padding-left: 20px; color: var(--muted); font-size: 13px; }
.alt-list li { margin: 3px 0; }
.modal-actions { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
body.modal-open { overflow: hidden; }
@media (max-width: 900px) {
  .stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .filter-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .jobs { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .header-inner { flex-wrap: wrap; }
  .brand { flex: 1 1 100%; }
  .header-actions { width: 100%; }
  .header-actions .btn { flex: 1; justify-content: center; }
}
@media (max-width: 560px) {
  .wrap { padding: 0 12px; }
  .header-inner { align-items: flex-start; }
  .brand h1 { font-size: 16px; }
  .brand p { white-space: normal; }
  .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .stats .stat:last-child { grid-column: 1 / -1; }
  .stat .num { font-size: 21px; }
  .filter-row { grid-template-columns: 1fr; }
  .search-row { flex-direction: column; }
  .detail-grid { grid-template-columns: 1fr; }
  .job-head { flex-direction: column; }
  .badges { justify-content: flex-start; }
}
</style>
</head>
<body>
<header class="site-header">
  <div class="wrap header-inner">
    <div class="brand">
      <div class="logo" aria-hidden="true">JS</div>
      <div>
        <h1>SG Job Scanner</h1>
        <p id="header-summary">Unique Singapore roles from company ATS boards · built __BUILT_AT__</p>
      </div>
    </div>
    <div class="header-actions">
      <a class="btn ghost" href="latest.md">Scan report</a>
      <a class="btn ghost" href="jobs.json" download>Download JSON</a>
    </div>
  </div>
</header>

<main class="wrap">
  <section class="stats" aria-label="Summary">
    <button class="stat" type="button" data-stat="all"><span class="num" id="stat-total">…</span><span class="lbl">Unique roles</span></button>
    <button class="stat" type="button" data-stat="target"><span class="num" id="stat-target">…</span><span class="lbl">Target</span></button>
    <button class="stat" type="button" data-stat="likely"><span class="num" id="stat-likely">…</span><span class="lbl">Likely</span></button>
    <button class="stat" type="button" data-stat="review"><span class="num" id="stat-review">…</span><span class="lbl">Review</span></button>
    <button class="stat" type="button" data-stat="new"><span class="num" id="stat-new">…</span><span class="lbl">New · 7 days</span></button>
  </section>

  <section class="controls" aria-label="Search and filters">
    <div class="search-row">
      <div class="search-wrap">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>
        <input id="q" type="search" placeholder="Search title, company, location, description…  (press /)" autocomplete="off" aria-label="Search jobs">
      </div>
      <button class="btn" type="button" id="clear">Clear filters</button>
    </div>
    <div class="filter-row">
      <label>Category
        <select id="tier">
          <option value="all">All categories</option>
          <option value="target">Target (eligible)</option>
          <option value="likely">Likely</option>
          <option value="review">Review</option>
          <option value="senior">Senior / experience</option>
          <option value="other">Other / non-target</option>
        </select>
      </label>
      <label>Company
        <select id="company"><option value="">All companies</option></select>
      </label>
      <label>Source
        <select id="source"><option value="">All sources</option></select>
      </label>
      <label>Found
        <select id="new">
          <option value="0">Any time</option>
          <option value="1">Last 24 hours</option>
          <option value="7">Last 7 days</option>
          <option value="30">Last 30 days</option>
        </select>
      </label>
      <label>Sort
        <select id="sort">
          <option value="relevance">Relevance (target first)</option>
          <option value="found">Newest found</option>
          <option value="posted">Newest posted</option>
          <option value="company">Company A–Z</option>
          <option value="title">Title A–Z</option>
        </select>
      </label>
    </div>
  </section>

  <div class="result-bar">
    <span id="count" aria-live="polite">Loading…</span>
    <span id="pageinfo"></span>
  </div>

  <section id="jobs" class="jobs" aria-label="Jobs"></section>
  <nav id="pager" class="pager" aria-label="Pagination"></nav>

  <footer class="site-footer">
    <span>Open Singapore postings from <code>data/jobscan.sqlite3</code> · __DEDUPE_NOTE__ · built __BUILT_AT__</span>
    <span><a href="latest.md">Latest scan report</a> · <a href="jobs.json" download>JSON data</a></span>
  </footer>
</main>

<div id="modal" class="modal" hidden>
  <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title">
    <button class="modal-close" type="button" id="modal-close" aria-label="Close">×</button>
    <div id="modal-body"></div>
  </div>
</div>

<script type="application/json" id="jobs-data">__JOBS_JSON__</script>
<script>
(function () {
  "use strict";

  const DATA = JSON.parse(document.getElementById("jobs-data").textContent);
  const PER_PAGE = 48;
  const NOW = Date.now();
  const DAY = 86400000;
  const CAT_LABEL = { target: "Target", likely: "Likely", review: "Review", senior: "Senior", other: "Other" };
  const RANK = { target: 0, likely: 1, review: 2, senior: 3, other: 4 };
  const state = { q: "", tier: "all", company: "", source: "", newDays: 0, sort: "relevance", page: 1 };

  const $ = (id) => document.getElementById(id);
  const fmt = (n) => Number(n).toLocaleString("en-SG");
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const safeUrl = (value) => {
    try {
      const parsed = new URL(value, location.href);
      return (parsed.protocol === "http:" || parsed.protocol === "https:") ? parsed.href : "";
    } catch (_) { return ""; }
  };
  const dateLabel = (value) => {
    if (!value) return "";
    const parsed = new Date(value.length <= 10 ? value + "T00:00:00Z" : value);
    if (Number.isNaN(parsed.getTime())) return "";
    return parsed.toLocaleDateString("en-SG", { day: "numeric", month: "short", year: "numeric" });
  };
  const isNew = (job) => job._ts && (NOW - job._ts) <= 7 * DAY;
  const badge = (text, cls) => el("span", "badge " + cls, text);

  // Precompute search strings and timestamps once.
  DATA.forEach((job, index) => {
    job.id = index;
    job._ts = Date.parse(job.first_seen_at) || 0;
    job._search = [job.title, job.company, job.location, job.source, job.board, job.desc]
      .join(" ").toLowerCase();
  });

  const counts = DATA.reduce((acc, job) => {
    acc.total += 1;
    acc[job.category] = (acc[job.category] || 0) + 1;
    if (isNew(job)) acc.new += 1;
    return acc;
  }, { total: 0, target: 0, likely: 0, review: 0, senior: 0, other: 0, new: 0 });
  counts.companies = new Set(DATA.map((job) => job.company)).size;

  $("stat-total").textContent = fmt(counts.total);
  $("stat-target").textContent = fmt(counts.target);
  $("stat-likely").textContent = fmt(counts.likely);
  $("stat-review").textContent = fmt(counts.review);
  $("stat-new").textContent = fmt(counts.new);
  $("header-summary").textContent =
    fmt(counts.total) + " unique Singapore roles · " + fmt(counts.target) + " target · " +
    fmt(counts.companies) + " companies · built __BUILT_AT__";

  function fillSelect(select, values, allLabel) {
    select.replaceChildren();
    const all = el("option", "", allLabel);
    all.value = "";
    select.appendChild(all);
    values.forEach(([value, count]) => {
      const option = el("option", "", value + " (" + fmt(count) + ")");
      option.value = value;
      select.appendChild(option);
    });
  }

  const companyCounts = new Map();
  const sourceCounts = new Map();
  DATA.forEach((job) => {
    companyCounts.set(job.company, (companyCounts.get(job.company) || 0) + 1);
    sourceCounts.set(job.source, (sourceCounts.get(job.source) || 0) + 1);
  });
  const byCountThenName = (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]);
  fillSelect($("company"), [...companyCounts.entries()].sort(byCountThenName), "All companies");
  fillSelect($("source"), [...sourceCounts.entries()].sort(byCountThenName), "All sources");

  function filtered() {
    const query = state.q.trim().toLowerCase();
    const cutoff = state.newDays ? NOW - state.newDays * DAY : 0;
    const rows = DATA.filter((job) => {
      if (state.tier !== "all" && job.category !== state.tier) return false;
      if (state.company && job.company !== state.company) return false;
      if (state.source && job.source !== state.source) return false;
      if (cutoff && job._ts < cutoff) return false;
      if (query && !job._search.includes(query)) return false;
      return true;
    });
    if (state.sort === "relevance") {
      rows.sort((a, b) => (RANK[a.category] - RANK[b.category]) || b._ts - a._ts);
    } else if (state.sort === "posted") {
      rows.sort((a, b) => (b.posted_at || "").localeCompare(a.posted_at || "") || b._ts - a._ts);
    } else if (state.sort === "company") {
      rows.sort((a, b) => a.company.localeCompare(b.company) || a.title.localeCompare(b.title));
    } else if (state.sort === "title") {
      rows.sort((a, b) => a.title.localeCompare(b.title));
    } else {
      rows.sort((a, b) => b._ts - a._ts);
    }
    return rows;
  }

  function jobCard(job) {
    const card = el("article", "job");
    const head = el("div", "job-head");
    const titleWrap = el("div");
    const title = el("h2", "job-title");
    const url = safeUrl(job.url);
    if (url) {
      const link = el("a", "", job.title);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      title.appendChild(link);
    } else {
      title.textContent = job.title;
    }
    titleWrap.appendChild(title);
    titleWrap.appendChild(el("div", "company", job.company));
    head.appendChild(titleWrap);

    const badges = el("div", "badges");
    badges.appendChild(badge(CAT_LABEL[job.category] || "Other", job.category));
    if (isNew(job)) badges.appendChild(badge("New", "new"));
    if (job.remote) badges.appendChild(badge("Remote", "remote"));
    if (job.listings > 1) badges.appendChild(badge(job.listings + " listings", "listing"));
    head.appendChild(badges);
    card.appendChild(head);

    const meta = el("div", "meta");
    const bits = [job.location, dateLabel(job.posted_at) ? "Posted " + dateLabel(job.posted_at) : "",
                  job.source, job.salary, job.employment_type].filter(Boolean);
    bits.forEach((bit) => meta.appendChild(el("span", "", bit)));
    card.appendChild(meta);

    if (job.desc) card.appendChild(el("p", "job-desc", job.desc));

    const foot = el("div", "job-foot");
    foot.appendChild(el("span", "found", "Found " + (dateLabel(job.first_seen_at) || "recently")));
    const actions = el("div", "job-actions");
    const details = el("button", "linkbtn", "Details");
    details.type = "button";
    details.addEventListener("click", () => openModal(job));
    actions.appendChild(details);
    if (url) {
      const apply = el("a", "apply", "Open ↗");
      apply.href = url;
      apply.target = "_blank";
      apply.rel = "noopener noreferrer";
      actions.appendChild(apply);
    }
    foot.appendChild(actions);
    card.appendChild(foot);
    return card;
  }

  function renderPager(pages) {
    const pager = $("pager");
    pager.replaceChildren();
    if (pages <= 1) return;
    const add = (label, page, opts = {}) => {
      const button = el("button", opts.active ? "active" : "", label);
      button.type = "button";
      button.disabled = Boolean(opts.disabled);
      if (opts.label) button.setAttribute("aria-label", opts.label);
      if (!opts.disabled && !opts.active) {
        button.addEventListener("click", () => {
          state.page = page;
          render();
          const top = $("jobs").getBoundingClientRect().top + window.scrollY - 90;
          window.scrollTo({ top, behavior: "smooth" });
        });
      }
      pager.appendChild(button);
    };
    add("‹ Prev", state.page - 1, { disabled: state.page <= 1, label: "Previous page" });
    const shown = new Set([1, pages, state.page - 1, state.page, state.page + 1]);
    let previous = 0;
    for (let page = 1; page <= pages; page += 1) {
      if (!shown.has(page)) continue;
      if (previous && page - previous > 1) pager.appendChild(el("span", "ellipsis", "…"));
      add(String(page), page, { active: page === state.page, label: "Page " + page });
      previous = page;
    }
    add("Next ›", state.page + 1, { disabled: state.page >= pages, label: "Next page" });
  }

  function syncUrl() {
    const params = new URLSearchParams();
    if (state.q) params.set("q", state.q);
    if (state.tier !== "all") params.set("tier", state.tier);
    if (state.company) params.set("company", state.company);
    if (state.source) params.set("source", state.source);
    if (state.newDays) params.set("new", String(state.newDays));
    if (state.sort !== "relevance") params.set("sort", state.sort);
    if (state.page > 1) params.set("page", String(state.page));
    const next = params.toString();
    history.replaceState(null, "", location.pathname + (next ? "?" + next : ""));
  }

  function render() {
    const rows = filtered();
    const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
    state.page = Math.min(Math.max(1, state.page), pages);
    const start = (state.page - 1) * PER_PAGE;
    const slice = rows.slice(start, start + PER_PAGE);
    const list = $("jobs");
    list.replaceChildren();
    if (!rows.length) {
      const empty = el("div", "empty");
      empty.appendChild(el("strong", "", "No roles match these filters"));
      empty.appendChild(el("span", "", "Try clearing the search or widening the category/found filters."));
      list.appendChild(empty);
    } else {
      slice.forEach((job) => list.appendChild(jobCard(job)));
    }
    $("count").textContent = fmt(rows.length) + (rows.length === 1 ? " role" : " roles");
    $("pageinfo").textContent = rows.length
      ? "Showing " + fmt(start + 1) + "–" + fmt(Math.min(start + PER_PAGE, rows.length)) + " of " + fmt(rows.length)
      : "";
    renderPager(pages);
    document.querySelectorAll("[data-stat]").forEach((card) => {
      const key = card.dataset.stat;
      const active = key === "new"
        ? state.tier === "all" && state.newDays === 7
        : key === "all"
          ? state.tier === "all" && state.newDays === 0
          : state.tier === key && state.newDays === 0;
      card.classList.toggle("active", active);
      card.setAttribute("aria-pressed", active ? "true" : "false");
    });
    syncUrl();
  }

  function openModal(job) {
    const body = $("modal-body");
    body.replaceChildren();
    body.appendChild(el("h2", "", job.title)).id = "modal-title";
    body.appendChild(el("p", "modal-company", job.company));
    const badges = el("div", "badges");
    badges.appendChild(badge(CAT_LABEL[job.category] || "Other", job.category));
    if (isNew(job)) badges.appendChild(badge("New", "new"));
    if (job.remote) badges.appendChild(badge("Remote", "remote"));
    if (job.listings > 1) badges.appendChild(badge(job.listings + " listings", "listing"));
    body.appendChild(badges);

    const grid = el("dl", "detail-grid");
    const details = [
      ["Location", job.location],
      ["Posted", dateLabel(job.posted_at) || "—"],
      ["First seen", dateLabel(job.first_seen_at) || "—"],
      ["Last seen", dateLabel(job.last_seen_at) || "—"],
      ["Source", job.source + (job.board ? " · " + job.board : "")],
      ["Confidence", job.confidence || "—"],
      ["Salary", job.salary || "—"],
      ["Type", job.employment_type || "—"],
      ["Department", job.department || "—"],
      ["Listings", job.listings > 1 ? job.listings + " boards" : "1 board"],
      ["Why", job.reason || "—"],
    ];
    details.forEach(([label, value]) => {
      const cell = el("div");
      cell.appendChild(el("dt", "", label));
      cell.appendChild(el("dd", "", value));
      grid.appendChild(cell);
    });
    body.appendChild(grid);

    body.appendChild(el("h3", "", "Job description"));
    const desc = el("div", "modal-desc", job.desc_full || job.desc || "No description captured; open the original posting for the full JD.");
    body.appendChild(desc);

    if (job.alt_urls && job.alt_urls.length) {
      body.appendChild(el("h3", "", "Also listed on"));
      const list = el("ul", "alt-list");
      job.alt_urls.forEach((alt) => {
        const href = safeUrl(alt.url);
        if (!href) return;
        const item = el("li");
        const link = el("a", "", alt.source + (alt.board ? " · " + alt.board : ""));
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        item.appendChild(link);
        list.appendChild(item);
      });
      if (list.children.length) body.appendChild(list);
    }

    const actions = el("div", "modal-actions");
    const url = safeUrl(job.url);
    if (url) {
      const open = el("a", "btn primary", "Open original posting ↗");
      open.href = url;
      open.target = "_blank";
      open.rel = "noopener noreferrer";
      actions.appendChild(open);
    }
    const copy = el("button", "btn", "Copy link");
    copy.type = "button";
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(url || location.href);
        copy.textContent = "Copied";
        setTimeout(() => { copy.textContent = "Copy link"; }, 1200);
      } catch (_) { copy.textContent = "Copy failed"; }
    });
    actions.appendChild(copy);
    body.appendChild(actions);

    $("modal").hidden = false;
    document.body.classList.add("modal-open");
    $("modal-close").focus();
  }

  function closeModal() {
    $("modal").hidden = true;
    document.body.classList.remove("modal-open");
  }

  function applyStateToControls() {
    $("q").value = state.q;
    $("tier").value = state.tier;
    $("company").value = state.company;
    $("source").value = state.source;
    $("new").value = String(state.newDays);
    $("sort").value = state.sort;
  }

  function readStateFromUrl() {
    const params = new URLSearchParams(location.search);
    const tier = params.get("tier") || "all";
    state.tier = ["all", "target", "likely", "review", "senior", "other"].includes(tier) ? tier : "all";
    state.q = params.get("q") || "";
    state.company = params.get("company") || "";
    state.source = params.get("source") || "";
    const days = Number(params.get("new") || 0);
    state.newDays = [0, 1, 7, 30].includes(days) ? days : 0;
    const sort = params.get("sort") || "relevance";
    state.sort = ["relevance", "found", "posted", "company", "title"].includes(sort) ? sort : "relevance";
    const page = Number(params.get("page") || 1);
    state.page = Number.isFinite(page) && page > 0 ? page : 1;
  }

  let debounce;
  $("q").addEventListener("input", (event) => {
    clearTimeout(debounce);
    const value = event.target.value;
    debounce = setTimeout(() => { state.q = value; state.page = 1; render(); }, 120);
  });
  $("tier").addEventListener("change", (event) => { state.tier = event.target.value; state.page = 1; render(); });
  $("company").addEventListener("change", (event) => { state.company = event.target.value; state.page = 1; render(); });
  $("source").addEventListener("change", (event) => { state.source = event.target.value; state.page = 1; render(); });
  $("new").addEventListener("change", (event) => { state.newDays = Number(event.target.value); state.page = 1; render(); });
  $("sort").addEventListener("change", (event) => { state.sort = event.target.value; state.page = 1; render(); });
  $("clear").addEventListener("click", () => {
    Object.assign(state, { q: "", tier: "all", company: "", source: "", newDays: 0, sort: "relevance", page: 1 });
    applyStateToControls();
    render();
  });
  document.querySelectorAll("[data-stat]").forEach((card) => {
    card.addEventListener("click", () => {
      const key = card.dataset.stat;
      if (key === "new") {
        state.tier = "all"; state.newDays = 7;
      } else {
        state.tier = key; state.newDays = 0;
      }
      state.page = 1;
      applyStateToControls();
      render();
    });
  });
  $("modal-close").addEventListener("click", closeModal);
  $("modal").addEventListener("click", (event) => { if (event.target === $("modal")) closeModal(); });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !$("modal").hidden) { closeModal(); return; }
    if (event.key === "/" && document.activeElement !== $("q") && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) {
      event.preventDefault();
      $("q").focus();
    }
  });

  readStateFromUrl();
  applyStateToControls();
  if (state.company && ![...$("company").options].some((option) => option.value === state.company)) state.company = "";
  if (state.source && ![...$("source").options].some((option) => option.value === state.source)) state.source = "";
  render();
})();
</script>
</body>
</html>
"""


def build(
    db_path: str, out_dir: Path, max_desc: int = 500, max_full: int = 6000
) -> tuple[int, int, int, Path]:
    jobs, raw_total = load_jobs(db_path, max_desc, max_full)
    out_dir.mkdir(parents=True, exist_ok=True)
    built_at = datetime.now(timezone(timedelta(hours=8))).strftime("%d %b %Y, %H:%M SGT")
    note = (
        f"{raw_total:,} listings → {len(jobs):,} unique roles"
        if raw_total != len(jobs)
        else f"{len(jobs):,} unique roles"
    )
    payload = json.dumps(jobs, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = (
        TEMPLATE.replace("__JOBS_JSON__", payload)
        .replace("__BUILT_AT__", built_at)
        .replace("__DEDUPE_NOTE__", note)
    )

    index_tmp = out_dir / ".index.html.tmp"
    index_tmp.write_text(page, encoding="utf-8")
    os.replace(index_tmp, out_dir / "index.html")

    jobs_tmp = out_dir / ".jobs.json.tmp"
    jobs_tmp.write_text(json.dumps(jobs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(jobs_tmp, out_dir / "jobs.json")

    report_src = out_dir.parent / "latest.md"
    report_dst = out_dir / "latest.md"
    if report_src.exists():
        shutil.copyfile(report_src, report_dst)
    elif not report_dst.exists():
        report_dst.write_text("# Latest scan report\n\nNo report has been generated yet.\n", encoding="utf-8")

    return (
        len(jobs),
        raw_total,
        sum(1 for job in jobs if job["category"] == "target"),
        out_dir / "index.html",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/jobscan.sqlite3")
    parser.add_argument("--out", default="reports/site")
    parser.add_argument("--max-desc", type=int, default=500)
    parser.add_argument("--max-full", type=int, default=6000)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if not Path(args.db).exists():
        print(f"database not found: {args.db}", file=sys.stderr)
        return 2
    total, raw_total, target, index = build(args.db, Path(args.out), args.max_desc, args.max_full)
    if not args.quiet:
        size = index.stat().st_size / 1e6
        print(
            f"built {total:,} unique jobs from {raw_total:,} listings "
            f"({target:,} target) -> {index} ({size:.1f} MB)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
