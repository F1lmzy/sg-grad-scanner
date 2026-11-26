from __future__ import annotations

from jobscan.eligibility import evaluate
from jobscan.models import Job
from jobscan.seniority import parse_experience, title_band


def _job(title, description="", location="Singapore", employment_type="Full-time"):
    return Job(source="greenhouse", board="acme", external_id="1", company="Acme",
               title=title, location=location, url="https://example.com/1",
               description=description, employment_type=employment_type)


def test_explicit_title_bands():
    assert title_band("Graduate Software Engineer")[0] == "explicit"
    assert title_band("Software Engineer I")[0] == "explicit"
    assert title_band("#EG Data Engineer")[0] == "explicit"
    assert title_band("Management Associate")[0] == "explicit"
    assert title_band("Associate Engineer 2")[0] == "likely"
    assert title_band("Software Engineer")[0] == "none"


def test_experience_parser_ranges_and_floors():
    assert parse_experience("Requirements: 0-2 years of experience.").confidence == "confirmed"
    assert parse_experience("Requirements: 1-2 years of experience.").confidence == "confirmed"
    assert parse_experience("Requirements: 1-3 years of experience.").confidence == "likely"
    assert parse_experience("Requirements: 0-4 years of experience.").confidence == "likely"
    assert parse_experience("Requirements: 5+ years of experience.").confidence == "rejected"
    assert parse_experience("Fresh graduates are welcome to apply.").confidence == "confirmed"
    assert parse_experience("No prior experience required.").confidence == "confirmed"


def test_preferred_section_is_ignored():
    text = """
    Requirements
    Bachelor's degree in Computer Science.
    Preferred
    3+ years of experience with distributed systems.
    """
    evidence = parse_experience(text)
    assert evidence.confidence == "unknown"


def test_jd_evidence_admits_plain_engineer_title():
    verdict = evaluate(_job("Software Engineer", "Requirements: 0-2 years of experience."))
    assert verdict.eligible
    assert verdict.confidence == "confirmed_jd"
    assert "0-2 years" in verdict.evidence_quote
    assert verdict.evidence_hash


def test_jd_floor_rejects_even_with_graduate_word():
    verdict = evaluate(_job("Graduate Software Engineer", "Requirements: 5+ years of experience."))
    assert not verdict.eligible
    assert verdict.reason == "experience_floor"
    assert verdict.confidence == "rejected_experience"


def test_senior_boilerplate_is_not_entry_evidence():
    verdict = evaluate(_job(
        "Senior Software Engineer",
        "You will mentor recent graduates. Requirements: 5+ years of experience.",
    ))
    assert not verdict.eligible
    assert verdict.reason == "senior"


def test_likely_title_is_review_not_eligible():
    verdict = evaluate(_job("Research Analyst, Vietnam Equities"))
    assert not verdict.eligible
    assert verdict.reason == "entry_band_likely"
    assert verdict.confidence == "likely_title"
