from __future__ import annotations

import sys
import types

from jobscan import discovery
from jobscan.models import FetchResult, Job
from jobscan.sources import freehire, mcf
from jobscan.sources.careers_page import _slug_variants


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get_json(self, url, **kwargs):
        self.calls.append(url)
        return self.payload, ""


def test_company_matching_is_strict():
    assert freehire._same_company("DBS Bank Ltd", "DBS")
    assert freehire._same_company("MACRO-INTEGRATION PTE. LTD.", "Macro Integration")
    assert not freehire._same_company("TECH-HIRE (S) PTE. LTD.", "Tech in Asia")
    assert not freehire._same_company("VERTIS DIGITAL PTE. LTD.", "Egup")


def test_freehire_company_lookup_requires_name_match():
    payload = {"data": [
        {"company": "Tech in Asia", "url": "https://techinasia.applytojob.com/apply/1",
         "source": "applytojob"},
        {"company": "DBS", "url": "https://dbs.wd3.myworkdayjobs.com/DBS_Careers/job/1",
         "source": "workday"},
    ]}
    client = FakeClient(payload)
    candidate = freehire.find_company_candidate("DBS Bank Ltd", client)
    assert candidate is not None
    assert candidate.adapter == "workday"

    candidate = freehire.find_company_candidate("TECH-HIRE (S) PTE. LTD.", client)
    assert candidate is None


def test_mcf_position_and_employment_filters():
    item = {
        "positionLevels": [{"position": "Fresh/entry level"}],
        "employmentTypes": [{"employmentType": "Full Time"}],
    }
    assert mcf._positions(item) == {"Fresh/entry level"}
    assert mcf._full_time(item)
    assert not mcf._full_time({"employmentTypes": [{"employmentType": "Part Time"}]})


def test_slug_variants_strip_company_suffixes():
    variants = _slug_variants("Acme Robotics Pte. Ltd.")
    assert "acmerobotics" in variants


def test_build_queries_strips_wildcards_and_interleaves_hosts():
    queries = discovery.build_queries(
        ["software engineer", "data engineer"],
        "Singapore",
        ["*.myworkdayjobs.com", "jobs.lever.co", "*.myworkdayjobs.com"],
    )
    assert queries == [
        'site:myworkdayjobs.com "software engineer" "Singapore"',
        'site:jobs.lever.co "software engineer" "Singapore"',
        'site:myworkdayjobs.com "data engineer" "Singapore"',
        'site:jobs.lever.co "data engineer" "Singapore"',
    ]


def test_ddgs_channel_collects_results(monkeypatch):
    calls = []

    class FakeDDGS:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def text(self, query, **kwargs):
            calls.append((query, self.kwargs, kwargs))
            return [
                {"href": "https://boards.greenhouse.io/acme/jobs/1"},
                {"href": "https://jobs.lever.co/foo/2"},
                {"title": "no href here"},
            ]

    module = types.ModuleType("ddgs")
    module.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", module)
    monkeypatch.setenv("JOBSCAN_DDGS_BACKEND", "yahoo")
    monkeypatch.delenv("JOBSCAN_DDGS_REGION", raising=False)

    urls, error = discovery._ddgs("site:example.com test", 5, 1, None)

    assert error == ""
    assert urls == [
        "https://boards.greenhouse.io/acme/jobs/1",
        "https://jobs.lever.co/foo/2",
    ]
    assert calls[0][0] == "site:example.com test"
    assert calls[0][2]["backend"] == "yahoo"
    assert calls[0][2]["region"] == "us-en"
    assert calls[0][2]["max_results"] == 5
    assert calls[0][2]["page"] == 1


def test_ddgs_channel_falls_back_to_next_backend(monkeypatch):
    seen = []

    class FakeDDGS:
        def __init__(self, **kwargs):
            pass

        def text(self, query, **kwargs):
            seen.append(kwargs["backend"])
            if kwargs["backend"] == "duckduckgo":
                raise RuntimeError("blocked")
            return [{"href": "https://jobs.ashbyhq.com/acme/1"}]

    module = types.ModuleType("ddgs")
    module.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", module)
    monkeypatch.setenv("JOBSCAN_DDGS_BACKEND", "duckduckgo,startpage")

    urls, error = discovery._ddgs("query", 5, 1, None)

    assert error == ""
    assert urls == ["https://jobs.ashbyhq.com/acme/1"]
    assert seen == ["duckduckgo", "startpage"]


def test_ddgs_channel_reports_missing_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "ddgs", None)
    urls, error = discovery._ddgs("query", 5, 1, None)
    assert urls == []
    assert "ddgs unavailable" in error


def test_validate_candidate_requires_singapore(monkeypatch):
    def fake_fetch(spec, client, known):
        return FetchResult(
            source=spec.adapter,
            board=spec.board,
            company=spec.company,
            jobs=[Job(
                source="fake", board=spec.board, external_id="1",
                company="Acme", title="Software Engineer",
                location="London", url="https://example.com/1",
            )],
            exhausted=True,
        )

    monkeypatch.setitem(discovery.ADAPTERS, "fake", fake_fetch)
    candidate = discovery.Candidate("fake", "acme", "Acme", "https://example.com", "")
    ok, count, error = discovery.validate_candidate(candidate, None, require_sg=True)
    assert not ok
    assert count == 1
    assert error == "no Singapore roles found"
