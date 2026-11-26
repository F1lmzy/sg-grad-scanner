"""Description-based eligibility evidence.

A title can be genuinely entry-band while containing no entry-band word at all.
"Machinery Engineer" is the real example: the JD states "Minimum Bachelor Degree
in Electrical Engineering" and no years-of-experience requirement, yet the title
trips every keyword list, so the role sat in the vault pending manual apply
instead of entering the queue.

Rather than widen the vocabulary until it admits non-target roles, such a role
may qualify on hash-pinned description evidence. These tests pin both the
permissive and the restrictive edges.
"""

import hashlib
import shutil
from pathlib import Path

import pytest

from jobscan.apply import queue as aq
import registry_cli

JOB = {
    "company": "TUV SUD",
    "title": "Machinery Engineer",
    "location": "Singapore",
    "url": "https://jobs.tuvsud.com/job/Machinery-Engineer/5918-en_US",
    "job_id": "5918",
}

QUOTE = "Minimum Bachelor Degree in Electrical Engineering discipline"

JD_BODY = (
    "Machinery Engineer - TUV SUD PSB Pte. Ltd. Singapore. Working Model: Onsite. "
    "Org Unit Code 19101299. We, TUV SUD AG, use cookies to enhance navigation on our "
    "website, analyze website usage, and support our marketing activities. By clicking "
    "Accept all cookies you consent to the processing of your personal data.\n"
    "Your tasks: safety evaluation and testing of machinery and installations according "
    "to EN 60204-1 and ISO 12100, assessment of control systems and protective measures, "
    "business development of new test services, project planning and coordination with "
    "clients, and preparation of technical reports for customers across the region.\n"
    "Your qualifications: Minimum Bachelor Degree in Electrical Engineering discipline. "
    "Familiarity with EN 60204-1 and/or ISO 12100 standards will be an added advantage. "
    "Strong in project planning and coordinating work. Good command of written English.\n"
    "Employment Type: Full time / regular.\n"
    "Apply online via the careers portal. TUV SUD is a global leader in certification.\n"
)


@pytest.fixture
def run_dir():
    """A real scanner run dir, so the TMPDIR/base anchoring is exercised for real."""
    directory = Path(registry_cli.make_run_dir())
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def write_capture(run_dir, text=JD_BODY, name="jd.txt"):
    artifact = run_dir / name
    artifact.write_bytes(text.encode("utf-8"))
    return artifact


def evidence_for(artifact, **overrides):
    evidence = {
        "artifact_path": str(artifact),
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "url": JOB["url"],
        "evidence_quote": QUOTE,
        "no_experience_required": True,
    }
    evidence.update(overrides)
    return evidence


def verdict(job=None, evidence=None):
    payload = dict(job or JOB)
    if evidence is not None:
        payload["jdexp"] = evidence
    ok, why = aq._eligible(payload)
    return bool(ok), str(why or "")


def test_title_without_evidence_is_still_rejected(run_dir):
    ok, why = verdict()
    assert not ok
    assert "graduate/entry-level title" in why


def test_valid_description_evidence_admits_the_role(run_dir):
    ok, why = verdict(evidence=evidence_for(write_capture(run_dir)))
    assert ok, why


def test_hard_exclusions_cannot_be_overridden_by_description_evidence(run_dir):
    evidence = evidence_for(write_capture(run_dir))
    for title in ["Senior Machinery Engineer", "Principal Machinery Engineer",
                  "Machinery Engineer Intern", "Part-Time Machinery Engineer",
                  "Machinery Engineer Co-op"]:
        ok, why = verdict(job={**JOB, "title": title}, evidence=evidence)
        assert not ok, f"{title} must stay excluded even with description evidence"


def test_non_target_domain_cannot_be_overridden_by_description_evidence(run_dir):
    evidence = evidence_for(write_capture(run_dir))
    # No target-domain noun in the title: evidence cannot admit it.
    ok, why = verdict(job={**JOB, "title": "Relationship Associate"}, evidence=evidence)
    assert not ok
    assert "domains" in why
    # And a senior title is stopped even earlier, by the title rules.
    ok, why = verdict(job={**JOB, "title": "Relationship Manager"}, evidence=evidence)
    assert not ok
    assert "senior" in why


def test_non_singapore_location_cannot_be_overridden(run_dir):
    evidence = evidence_for(write_capture(run_dir))
    ok, why = verdict(job={**JOB, "location": "London"}, evidence=evidence)
    assert not ok
    assert "Singapore" in why


def test_evidence_must_assert_the_boolean_explicitly(run_dir):
    artifact = write_capture(run_dir)
    for value in ["yes", 1, "true", None]:
        ok, why = verdict(evidence=evidence_for(artifact, no_experience_required=value))
        assert not ok, f"no_experience_required={value!r} must not be accepted"
        assert "no_experience_required" in why


def test_tampered_capture_is_rejected(run_dir):
    artifact = write_capture(run_dir)
    ok, why = verdict(evidence=evidence_for(artifact, artifact_sha256="0" * 64))
    assert not ok
    assert "hash mismatch" in why


def test_quote_must_appear_verbatim_in_the_capture(run_dir):
    artifact = write_capture(run_dir)
    ok, why = verdict(evidence=evidence_for(artifact, evidence_quote="Ph.D. in Astrobiology"))
    assert not ok
    assert "not present in the capture" in why


def test_hash_must_be_a_full_sha256_digest(run_dir):
    artifact = write_capture(run_dir)
    for bad in ["nope", "abc123", hashlib.sha256(b"x").hexdigest().upper() + "z"]:
        ok, why = verdict(evidence=evidence_for(artifact, artifact_sha256=bad))
        assert not ok, f"digest {bad!r} must be rejected"


def test_evidence_must_be_bound_to_the_job_origin(run_dir):
    artifact = write_capture(run_dir)
    ok, why = verdict(evidence=evidence_for(artifact, url="https://evil.example/job/1"))
    assert not ok
    assert "origin" in why


def test_evidence_outside_a_scanner_run_dir_is_rejected(run_dir):
    outside = Path(run_dir).parent / "not-a-scanner-dir"
    outside.mkdir(exist_ok=True)
    try:
        artifact = outside / "jd.txt"
        artifact.write_bytes(JD_BODY.encode())
        ok, why = verdict(evidence=evidence_for(artifact))
        assert not ok
        assert "scanner run directory" in why
    finally:
        shutil.rmtree(outside, ignore_errors=True)


def test_missing_artifact_is_rejected(run_dir):
    missing = run_dir / "gone.txt"
    ok, why = verdict(evidence={
        "artifact_path": str(missing),
        "artifact_sha256": hashlib.sha256(b"x").hexdigest(),
        "url": JOB["url"],
        "evidence_quote": QUOTE,
        "no_experience_required": True,
    })
    assert not ok
    assert "missing" in why


def test_capture_too_short_to_be_a_posting_is_rejected(run_dir):
    artifact = write_capture(run_dir, text="Minimum Bachelor Degree. Full time.")
    ok, why = verdict(evidence=evidence_for(artifact, evidence_quote="Minimum Bachelor Degree"))
    assert not ok
    assert "too short" in why


@pytest.mark.parametrize("phrase,label", [
    ("Minimum 2 years of experience in machinery safety.", "years floor"),
    ("At least 1 year of relevant experience is required.", "at-least floor"),
    ("Requires 3 years experience in a similar role.", "requires floor"),
])
def test_a_stated_experience_floor_disqualifies_the_evidence(run_dir, phrase, label):
    artifact = write_capture(run_dir, text=JD_BODY + phrase)
    ok, why = verdict(evidence=evidence_for(artifact))
    assert not ok, f"{label} must disqualify the evidence"
    assert "years-of-experience" in why


@pytest.mark.parametrize("phrase", [
    "This is an internship position.",
    "The successful apprentice will rotate across teams.",
    "Part-time arrangement available.",
])
def test_non_full_time_language_disqualifies_the_evidence(run_dir, phrase):
    artifact = write_capture(run_dir, text=JD_BODY + phrase)
    ok, why = verdict(evidence=evidence_for(artifact))
    assert not ok
    assert "non-full-time" in why


def test_a_degree_only_posting_must_actually_say_full_time(run_dir):
    """No schedule line at all is not evidence of a full-time role."""
    body = JD_BODY.replace("Employment Type: Full time / regular.\n", "")
    artifact = write_capture(run_dir, text=body)
    ok, why = verdict(evidence=evidence_for(artifact))
    assert not ok
    assert "full-time schedule" in why


def test_minimum_bachelor_degree_is_not_read_as_an_experience_floor():
    """"Minimum Bachelor" has no digits and must not trip the experience regex."""
    assert not aq.EXPERIENCE_REQUIRED.search("Minimum Bachelor Degree in Electrical Engineering")
    assert aq.EXPERIENCE_REQUIRED.search("Minimum 2 years of relevant experience")
    assert aq.EXPERIENCE_REQUIRED.search("2-3 years working experience")


# --- A markets title with no entry-band word -----------------------------------
# DRW *Trader* (Greenhouse drweng req 8210375, posting text "As a Junior Trader...")
# and QCP Capital's *Junior Trader* were both blocked twice over: the domain gate
# did not know the word "Trader", and the title carries no entry-band word. The
# vocabulary fix puts them in scope; these tests pin that description evidence can
# now actually admit them, which is what the scanner's queue-rejected-title path
# depends on.
DRW_JOB = {
    "company": "DRW",
    "title": "Trader",
    "location": "Singapore",
    "url": "https://job-boards.greenhouse.io/drweng/jobs/8210375",
    "job_id": "8210375",
}

DRW_QUOTE = "Bachelor's degree in Computer Science, Engineering, Mathematics, Statistics"

DRW_JD_BODY = (
    "Trader - DRW Singapore. As a Junior Trader, you will operate automated "
    "latency-sensitive trading systems, research strategy performance through "
    "back-testing and refinement, adjust dynamic parameters to market conditions "
    "and take manual positions to reduce risk exposure across the desk.\n"
    "You will also build automation tooling for monitoring, operational "
    "efficiency and desk processes, and analyse system logs, executions and "
    "market data to improve execution quality across venues and instruments.\n"
    "Requirements: Bachelor's degree in Computer Science, Engineering, "
    "Mathematics, Statistics, Computational Finance, or an equivalent STEM "
    "field. Strong analytical and quantitative mindset. Proficiency in Python or "
    "C++. Ability to reason about complex distributed trading systems.\n"
    "Nice to have: prior trading analyst experience preferred.\n"
    "Employment Type: Regular, Full time. Location: Singapore.\n"
    "Apply via the company careers portal.\n"
)


def test_a_markets_title_with_evidence_is_admitted(run_dir):
    """DRW *Trader*: in-scope after the vocabulary fix, admitted on evidence."""
    artifact = write_capture(run_dir, text=DRW_JD_BODY)
    ok, why = verdict(job=DRW_JOB, evidence=evidence_for(
        artifact, url=DRW_JOB["url"], evidence_quote=DRW_QUOTE))
    assert ok, why


def test_the_trader_evidence_is_held_to_the_same_standard(run_dir):
    """The exemption is not a bypass: a trader posting that states a years floor,
    or is part-time, is still refused."""
    floored = DRW_JD_BODY + "Minimum 3 years of trading experience required.\n"
    artifact = write_capture(run_dir, text=floored)
    ok, why = verdict(job=DRW_JOB, evidence=evidence_for(
        artifact, url=DRW_JOB["url"], evidence_quote=DRW_QUOTE))
    assert not ok
    assert "years-of-experience" in why

    part_time = DRW_JD_BODY + "Part-time applications considered.\n"
    artifact = write_capture(run_dir, text=part_time)
    ok, why = verdict(job=DRW_JOB, evidence=evidence_for(
        artifact, url=DRW_JOB["url"], evidence_quote=DRW_QUOTE))
    assert not ok
    assert "non-full-time" in why


def test_a_trader_title_without_evidence_is_refused(run_dir):
    ok, why = verdict(job=DRW_JOB)
    assert not ok
    assert "graduate/entry-level title" in why
