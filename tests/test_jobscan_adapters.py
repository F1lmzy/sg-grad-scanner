from __future__ import annotations

import json
from types import SimpleNamespace

from jobscan.adapters import (
    ashby, bamboohr, breezy, bytedance, custom_html, eightfold, greenhouse,
    icims, jazzhr, jobvite, lever, oracle, personio, phenom, recruitee,
    smartrecruiters, successfactors, teamtailor, workatsea, workday, workable,
)
from jobscan.config import SourceSpec


class FakeClient:
    def __init__(self, *, json_responses=None, text_responses=None):
        self.json_responses = list(json_responses or [])
        self.text_responses = list(text_responses or [])
        self.calls = []

    def get_json(self, url, **kwargs):
        self.calls.append(("get_json", url))
        return self.json_responses.pop(0)

    def post_json(self, url, payload, **kwargs):
        self.calls.append(("post_json", url))
        return self.json_responses.pop(0)

    def get(self, url, **kwargs):
        self.calls.append(("get", url))
        text = self.text_responses.pop(0)
        if isinstance(text, Exception):
            return SimpleNamespace(ok=False, text="", status=500, error=str(text))
        return SimpleNamespace(ok=True, text=text, status=200, error="")

    def post(self, url, **kwargs):
        return self.get(url, **kwargs)


def spec(adapter, board, **params):
    return SourceSpec(company="Acme", adapter=adapter, board=board,
                      params={"max_details": 0, **params})


def test_greenhouse_fixture():
    payload = {"jobs": [{
        "id": 1, "title": "Graduate Software Engineer",
        "location": {"name": "Singapore"},
        "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
        "content": "<p>Build things</p>", "updated_at": "2026-01-01T00:00:00Z",
        "metadata": [{"name": "Employment Type", "value": "Full-time"}],
    }]}
    result = greenhouse.fetch(spec("greenhouse", "acme"),
                              FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].key == "greenhouse:acme:1"
    assert result.jobs[0].location == "Singapore"
    assert result.jobs[0].employment_type == "Full-time"


def test_lever_fixture():
    payload = [{"id": "abc", "text": "Graduate Engineer",
                "categories": {"location": "Singapore", "commitment": "Full-time"},
                "hostedUrl": "https://jobs.lever.co/acme/abc",
                "createdAt": 1700000000000, "descriptionPlain": "Build"}]
    result = lever.fetch(spec("lever", "acme"),
                         FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].external_id == "abc"
    assert result.jobs[0].location == "Singapore"


def test_workable_fixture():
    payload = {"jobs": [{
        "shortcode": "ABC", "title": "Graduate Developer",
        "location": {"city": "Singapore", "country": "Singapore"},
        "url": "https://apply.workable.com/acme/j/ABC",
        "published": "2026-01-01", "employment_type": "Full-time",
    }]}
    result = workable.fetch(spec("workable", "acme"),
                            FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].location == "Singapore"


def test_smartrecruiters_fixture():
    payload = {"totalFound": 1, "content": [{
        "id": "123", "name": "Graduate Data Engineer",
        "releasedDate": "2026-01-01",
        "location": {"city": "Singapore", "region": "", "country": "sg"},
    }]}
    result = smartrecruiters.fetch(spec("smartrecruiters", "NCS3"),
                                   FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].location == "Singapore"
    assert result.jobs[0].url.endswith("/NCS3/123")


def test_workday_fixture():
    payload = {"total": 1, "jobPostings": [{
        "title": "Graduate Software Engineer",
        "locationsText": "Singapore",
        "externalPath": "/job/Singapore/Dev_123",
        "bulletFields": ["123"],
        "postedOn": "Posted Today",
    }]}
    result = workday.fetch(
        spec("workday", "acme.wd1.myworkdayjobs.com/Careers"),
        FakeClient(json_responses=[(payload, "")]),
    )
    assert result.ok
    assert result.pages == 1
    assert result.jobs[0].external_id == "123"
    assert result.jobs[0].url.endswith("/en-US/Careers/job/Singapore/Dev_123")


def test_successfactors_search_fixture():
    html = """
    <tr class="data-row">
      <td><a href="/job/Graduate-Engineer/12345/">Graduate Engineer</a></td>
      <td><span class="jobLocation">Singapore, Singapore</span></td>
    </tr>
    """
    result = successfactors.fetch(
        spec("successfactors", "careers.acme.com", max_pages=2),
        FakeClient(text_responses=[html, "<html>No results</html>"]),
    )
    assert result.ok
    assert result.jobs[0].external_id == "12345"
    assert result.jobs[0].location == "Singapore, Singapore"


def test_phenom_fixture():
    payload = {"refineSearch": {"data": {"totalHits": 1, "jobs": [{
        "jobId": "R1", "title": "Graduate Software Engineer",
        "city": "Singapore", "country": "Singapore",
        "postedDate": "2026-01-01", "jobUrl": "/global/en/job/R1",
    }]}}}
    result = phenom.fetch(spec("phenom", "careers.acme.com"),
                          FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].location == "Singapore"
    assert result.jobs[0].url == "https://careers.acme.com/global/en/job/R1"


def test_eightfold_fixture():
    payload = {"data": {"count": 1, "positions": [{
        "id": 99, "name": "Graduate ML Engineer",
        "locations": ["Singapore"], "postedTs": 1767225600,
        "canonicalPositionUrl": "https://careers.acme.com/careers/job/99",
    }]}}
    result = eightfold.fetch(
        spec("eightfold", "careers.acme.com/acme.com"),
        FakeClient(json_responses=[(payload, "")]),
    )
    assert result.ok
    assert result.jobs[0].location == "Singapore"
    assert result.jobs[0].external_id == "99"


def test_oracle_fixture():
    payload = {"items": [{"TotalJobsCount": 1, "requisitionList": [{
        "Id": "123", "Title": "Graduate Engineer",
        "PostedDate": "2026-01-01", "PrimaryLocation": "Singapore",
    }]}]}
    result = oracle.fetch(
        spec("oracle", "acme.fa.oraclecloud.com/CX_1"),
        FakeClient(json_responses=[(payload, "")]),
    )
    assert result.ok
    assert result.jobs[0].external_id == "123"
    assert result.jobs[0].location == "Singapore"


def test_icims_sitemap_fixture():
    sitemap = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://careers-acme.icims.com/jobs/123/graduate-engineer/job</loc>
      <lastmod>2026-01-01</lastmod></url>
    </urlset>"""
    result = icims.fetch(spec("icims", "acme"),
                         FakeClient(text_responses=[sitemap]))
    assert result.ok
    assert result.jobs[0].external_id == "123"
    assert "graduate engineer" in result.jobs[0].title.lower()


def test_jazzhr_fixture():
    html = '<a href="/apply/ABC123/Graduate-Engineer">Graduate Engineer</a>'
    result = jazzhr.fetch(
        spec("jazzhr", "acme", default_location="Singapore", max_pages=2),
        FakeClient(text_responses=[html, "<html>No jobs</html>"]),
    )
    assert result.ok
    assert result.jobs[0].external_id == "ABC123"
    assert result.jobs[0].location == "Singapore"


def test_breezy_fixture():
    payload = [{"id": "1", "name": "Graduate Engineer",
                "location": {"name": "Singapore"},
                "url": "https://acme.breezy.hr/p/1",
                "published_date": "2026-01-01", "type": "Full-time"}]
    result = breezy.fetch(spec("breezy", "acme"),
                          FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].title == "Graduate Engineer"


def test_workatsea_fixture():
    payload = {"data": {"total_count": 1, "job_list": [{
        "job_id": 1, "job_name": "Graduate Software Engineer",
        "city_id": 6, "city_name": "Singapore",
    }]}}
    result = workatsea.fetch(spec("workatsea", "careers.shopee.sg"),
                             FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].url == "https://careers.shopee.sg/job/1"


def test_custom_html_json_ld_fixture():
    html = """
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Graduate Software Engineer",
     "url":"https://acme.com/jobs/1","datePosted":"2026-01-01",
     "employmentType":"FULL_TIME",
     "jobLocation":{"@type":"Place","address":{"addressLocality":"Singapore","addressCountry":"SG"}},
     "description":"<p>Build</p>",
     "identifier":{"value":"1"}}
    </script>
    """
    result = custom_html.fetch(
        spec("custom_html", "https://acme.com/careers"),
        FakeClient(text_responses=[html]),
    )
    assert result.ok
    assert result.jobs[0].location == "Singapore, SG"
    assert result.jobs[0].title == "Graduate Software Engineer"


def test_ashby_fixture():
    payload = {"jobs": [{
        "id": "1", "title": "Graduate Engineer", "location": "Singapore",
        "jobUrl": "https://jobs.ashbyhq.com/acme/1",
        "employmentType": "Full-time", "publishedAt": "2026-01-01",
    }]}
    result = ashby.fetch(spec("ashby", "acme"),
                         FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].external_id == "1"
    assert result.jobs[0].location == "Singapore"


def test_bamboohr_fixture():
    payload = {"result": [{
        "id": "1", "jobOpeningName": "Graduate Engineer",
        "location": {"city": "Singapore"},
        "employmentStatusLabel": "Full-Time",
    }]}
    result = bamboohr.fetch(spec("bamboohr", "acme"),
                            FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].url == "https://acme.bamboohr.com/careers/1"


def test_personio_fixture():
    xml = """<positions><position><id>1</id><name>Graduate Engineer</name>
    <office>Singapore</office><employmentType>permanent</employmentType>
    <createdAt>2026-01-01</createdAt></position></positions>"""
    result = personio.fetch(spec("personio", "acme"),
                            FakeClient(text_responses=[xml]))
    assert result.ok
    assert result.jobs[0].external_id == "1"
    assert result.jobs[0].location == "Singapore"


def test_recruitee_fixture():
    payload = {"offers": [{
        "id": 1, "title": "Graduate Engineer", "location": "Singapore",
        "careers_url": "https://acme.recruitee.com/o/1",
        "created_at": "2026-01-01", "employment_type_code": "fulltime",
    }]}
    result = recruitee.fetch(spec("recruitee", "acme"),
                             FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].title == "Graduate Engineer"


def test_teamtailor_fixture():
    html = '<a href="/jobs/123/graduate-engineer">Graduate Engineer</a>'
    result = teamtailor.fetch(
        spec("teamtailor", "acme.teamtailor.com", default_location="Singapore", max_pages=2),
        FakeClient(text_responses=[html, "<html>No jobs</html>"]),
    )
    assert result.ok
    assert result.jobs[0].external_id == "123"
    assert result.jobs[0].location == "Singapore"


def test_jobvite_fixture():
    html = '<a href="/acme/job/ABC123">Graduate Engineer</a>'
    result = jobvite.fetch(
        spec("jobvite", "acme", default_location="Singapore", max_pages=2),
        FakeClient(text_responses=[html, "<html>No jobs</html>"]),
    )
    assert result.ok
    assert result.jobs[0].external_id == "ABC123"


def test_bytedance_fixture():
    payload = {"data": {"count": 1, "job_post_list": [{
        "id": "1", "title": "Graduate Software Engineer",
        "city_info": {"name": "Singapore"},
        "recruit_type": {"name": "Campus"},
        "publish_time": "2026-01-01",
    }]}}
    result = bytedance.fetch(spec("bytedance", "careers.tiktok.com"),
                             FakeClient(json_responses=[(payload, "")]))
    assert result.ok
    assert result.jobs[0].location == "Singapore"
    assert result.jobs[0].url == "https://careers.tiktok.com/position/1/detail"
