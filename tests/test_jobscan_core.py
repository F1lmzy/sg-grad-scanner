from __future__ import annotations

import json

import pytest

from jobscan.config import ConfigError, load_config
from jobscan.discovery import extract_candidate
from jobscan.eligibility import evaluate
from jobscan.models import Job, canonical_url
from jobscan.report import render_markdown


def _job(title, location="Singapore", url="https://example.com/job/1", **kw):
    return Job(source=kw.pop("source", "greenhouse"), board="acme",
               external_id=kw.pop("external_id", "1"), company="Acme",
               title=title, location=location, url=url, **kw)


def test_canonical_url_drops_tracking_and_is_stable():
    assert canonical_url("HTTPS://X.COM/Job/1?utm_source=a&b=2#frag") == \
        "https://x.com/Job/1?b=2"
    assert canonical_url("https://x.com/job/1/") == "https://x.com/job/1/"


def test_entry_band_is_required_but_reviewable():
    assert evaluate(_job("Graduate Software Engineer")).eligible
    assert evaluate(_job("Associate Engineer")).eligible
    verdict = evaluate(_job("Software Engineer"))
    assert not verdict.eligible
    assert verdict.reason == "entry_band_unconfirmed"


def test_senior_and_non_target_titles_are_excluded():
    assert evaluate(_job("Senior Associate Engineer")).reason == "senior"
    assert evaluate(_job("Associate Director, AI")).reason == "senior"
    assert evaluate(_job("Associate Sales Engineer")).reason == "non_target_title"
    assert evaluate(_job("Research Associate (AI)")).reason == "non_target_title"
    assert evaluate(_job("Cloud Support Associate")).reason == "non_target_title"


def test_non_full_time_and_closed_titles_are_excluded():
    assert evaluate(_job("Graduate Engineer (Internship)")).reason == "non_full_time"
    assert evaluate(
        _job("Graduate Engineer (Attach and Train Programme)")
    ).reason == "non_full_time"
    assert evaluate(
        _job("Graduate Engineer [Not open for applications]")
    ).reason == "closed_listing"


def test_singapore_must_be_explicit():
    assert evaluate(_job("Graduate Software Engineer", "APAC")).reason == "not_singapore"
    assert evaluate(_job("Graduate Software Engineer", "Singapore, Singapore")).eligible


def test_config_accepts_valid_payload(tmp_path):
    path = tmp_path / "companies.json"
    path.write_text(json.dumps({"sources": [{
        "company": "Acme", "adapter": "greenhouse", "board": "acme",
        "enabled": True, "required": True,
    }]}))
    specs = load_config(path)
    assert len(specs) == 1
    assert specs[0].key == ("greenhouse", "acme")


def test_config_rejects_duplicate_and_unknown_adapter(tmp_path):
    path = tmp_path / "companies.json"
    path.write_text(json.dumps({"sources": [
        {"company": "A", "adapter": "greenhouse", "board": "a"},
        {"company": "B", "adapter": "greenhouse", "board": "a"},
        {"company": "C", "adapter": "nope", "board": "c"},
    ]}))
    with pytest.raises(ConfigError):
        load_config(path)


@pytest.mark.parametrize("url,expected", [
    ("https://job-boards.greenhouse.io/acme/jobs/123",
     ("greenhouse", "acme")),
    ("https://job-boards.eu.greenhouse.io/acme/jobs/123",
     ("greenhouse", "acme")),
    ("https://jobs.lever.co/acme/abc", ("lever", "acme")),
    ("https://jobs.ashbyhq.com/acme/123", ("ashby", "acme")),
    ("https://jobs.smartrecruiters.com/NCS3/123", ("smartrecruiters", "NCS3")),
    ("https://apply.workable.com/acme/j/123", ("workable", "acme")),
    ("https://acme.breezy.hr/p/123", ("breezy", "acme")),
    ("https://acme.recruitee.com/o/dev", ("recruitee", "acme")),
    ("https://acme.teamtailor.com/jobs/123", ("teamtailor", "acme.teamtailor.com")),
    ("https://acme.bamboohr.com/careers/123", ("bamboohr", "acme")),
    ("https://acme.jobs.personio.com/job/123", ("personio", "acme")),
    ("https://acme.applytojob.com/apply/abc/Dev", ("jazzhr", "acme")),
    ("https://careers-amd.icims.com/jobs/123/job", ("icims", "careers-amd.icims.com")),
    ("https://careers.example.com/global/en/job/123", None),
    ("https://www.linkedin.com/jobs/view/123", None),
])
def test_extract_candidate_maps_company_ats_only(url, expected):
    candidate = extract_candidate(url)
    if expected is None:
        assert candidate is None
    else:
        assert (candidate.adapter, candidate.board) == expected


def test_extract_workday_site_from_posting_url():
    c = extract_candidate(
        "https://accenture.wd103.myworkdayjobs.com/en-US/AccentureCareers/job/Singapore/Dev_123"
    )
    assert c.adapter == "workday"
    assert c.board == "accenture.wd103.myworkdayjobs.com/AccentureCareers"


def test_report_shows_coverage_failures():
    run = {"id": "r1", "started_at": "2026-01-01", "finished_at": "2026-01-01",
           "closed_postings": 0}
    rows = [{
        "source": "greenhouse", "board": "acme", "company": "Acme",
        "title": "Graduate Software Engineer", "location": "Singapore",
        "url": "https://x/1", "eligible": 1, "singapore": 1, "full_time": 1,
        "target_domain": 1, "entry_band": 1, "posted_at": "2026-01-01",
        "eligibility_reason": "eligible", "description": "",
    }]
    sources = [{
        "source": "workday", "board": "broken", "company": "Broken",
        "status": "error", "error": "HTTP 404", "jobs": 0, "total": 0,
        "pages": 0, "_required": True,
    }, {
        "source": "greenhouse", "board": "acme", "company": "Acme",
        "status": "ok", "error": "", "jobs": 1, "total": 1,
        "pages": 1, "_required": True,
    }]
    text = render_markdown(run, rows, sources, open_count=1, eligible_open=1)
    assert "Graduate Software Engineer" in text
    assert "Coverage problems" in text
    assert "HTTP 404" in text
    assert "1/2 required" in text
