from __future__ import annotations

from types import SimpleNamespace

from jobscan.adapters import successfactors
from jobscan.adapters.base import detail_candidates
from jobscan.config import SourceSpec
from jobscan.discovery import extract_candidate
from jobscan.models import Job
from jobscan.normalize import normalize_posted_at


class FakeClient:
    def __init__(self, text_responses=None):
        self.text_responses = list(text_responses or [])

    def get(self, url, **kwargs):
        return SimpleNamespace(ok=True, text=self.text_responses.pop(0), status=200,
                               error="", url=url)


def spec(adapter, board, **params):
    return SourceSpec(company="Acme", adapter=adapter, board=board,
                      params={"max_details": 0, **params})


def test_successfactors_default_location_is_opt_in():
    html = """
    <tr><td><a href="/job/Graduate-Engineer/12345/">Graduate Engineer</a></td></tr>
    """
    with_default = successfactors.fetch(
        spec("successfactors", "careers.acme.com", max_pages=1,
             default_location="Singapore", max_details=0),
        FakeClient([html, "<html>No results</html>"]),
    )
    assert with_default.jobs[0].location == "Singapore"
    assert with_default.jobs[0].location_source == "default"

    without_default = successfactors.fetch(
        spec("successfactors", "careers.acme.com", max_pages=1, max_details=0),
        FakeClient([html, "<html>No results</html>"]),
    )
    assert without_default.jobs[0].location == ""


def test_detail_candidates_backfill_known_missing_description():
    job = Job(source="greenhouse", board="acme", external_id="1", company="Acme",
              title="Software Engineer", location="Singapore", url="https://x/1")
    known = {job.key: False}
    selected = detail_candidates(
        spec("greenhouse", "acme", max_details=10, max_detail_backfill=2),
        [job], known,
    )
    assert selected == [job]

    known[job.key] = True
    assert detail_candidates(
        spec("greenhouse", "acme", max_details=10, max_detail_backfill=2),
        [job], known,
    ) == []


def test_relative_posted_at_is_estimated():
    posted, estimated = normalize_posted_at("Posted 7 Days Ago", "2026-11-04T12:00:00+00:00")
    assert posted == "2026-10-28"
    assert estimated


def test_myworkdaysite_board_mapping():
    candidate = extract_candidate(
        "https://wd1.myworkdaysite.com/recruiting/onto/ONTO_Careers/job/Singapore/Eng_R-1"
    )
    assert candidate.adapter == "workday"
    assert candidate.board == "wd1.myworkdaysite.com/onto/ONTO_Careers"


def test_successfactors_source_hint_maps_company_domain():
    candidate = extract_candidate(
        "https://careers.hcltech.com/job/Junior-Java-Developer/1350528855/",
        source_hint="successfactors",
    )
    assert candidate.adapter == "successfactors"
    assert candidate.board == "careers.hcltech.com"
