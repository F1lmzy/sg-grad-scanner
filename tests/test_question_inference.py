"""Tests for the vague-question config inference engine and PII redaction."""

from __future__ import annotations

import json

from jobscan.agent.handlers.apply import resolve_plan_values
from jobscan.apply.inference import (
    infer_form_answers,
    load_inferred_values,
    redacted_candidate_facts,
    save_inferred_store,
)
from jobscan.apply.profile import Profile


def test_infer_form_answers_handles_vague_questions_and_framing():
    profile = Profile.load()
    fields = [
        {
            "label": "Are you legally authorized to work in Singapore without visa sponsorship?",
            "type": "select",
            "req": True,
            "options": ["Select...", "Yes", "No"],
        },
        {
            "label": "Will you now or in the future require sponsorship for employment visa status?",
            "type": "select",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Are you a Singapore Citizen or Permanent Resident?",
            "type": "radio",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Are you currently pursuing a Bachelor's degree?",
            "type": "radio",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Expected Year of Graduation",
            "type": "select",
            "req": True,
            "options": ["2025", "2026", "2027", "2028"],
        },
        {
            "label": "Total years of full-time working experience",
            "type": "select",
            "req": True,
            "options": ["0-1 years", "1-3 years", "3-5 years"],
        },
        {
            "label": "Do you have experience with Python or FastAPI?",
            "type": "select",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Do you have experience with Ruby on Rails?",
            "type": "select",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Have you ever been employed by Acme Labs before?",
            "type": "select",
            "req": True,
            "options": ["Yes", "No"],
        },
        {
            "label": "Have you ever worked at Kabam Robotics previously?",
            "type": "select",
            "req": True,
            "options": ["Yes", "No"],
        },
        {"label": "Expected Annual Salary (SGD)", "type": "number", "req": True},
        {"label": "Why do you want to join Acme Labs?", "type": "textarea", "req": True},
        {"label": "Cover Letter / Message to Hiring Team", "type": "textarea", "req": False},
        {"label": "Confirm your email address", "type": "email", "req": True},
        {"label": "Password", "type": "password", "req": True},
    ]

    report = infer_form_answers(
        fields,
        profile,
        job={
            "company": "Acme Labs",
            "title": "Graduate AI Software Engineer",
            "description": "Python FastAPI PyTorch robotics systems",
        },
    )
    assert report.unresolved == []
    assert report.skipped_sensitive == ["Password"]

    by_label = {ans.label: ans for ans in report.answers}
    assert by_label["Are you legally authorized to work in Singapore without visa sponsorship?"].value == "No"
    assert by_label["Will you now or in the future require sponsorship for employment visa status?"].value == "Yes"
    assert by_label["Are you a Singapore Citizen or Permanent Resident?"].value == "No"
    assert by_label["Are you currently pursuing a Bachelor's degree?"].value == "Yes"
    assert by_label["Expected Year of Graduation"].value == "2027"
    assert by_label["Total years of full-time working experience"].value == "0-1 years"
    assert by_label["Do you have experience with Python or FastAPI?"].value == "Yes"
    assert by_label["Do you have experience with Ruby on Rails?"].value == "No"
    assert by_label["Have you ever been employed by Acme Labs before?"].value == "No"
    assert by_label["Have you ever worked at Kabam Robotics previously?"].value == "Yes"
    assert by_label["Expected Annual Salary (SGD)"].value == "66000"

    why_val = by_label["Why do you want to join Acme Labs?"].value
    assert "Acme Labs" in why_val and "[" not in why_val and "\u2014" not in why_val

    cl_val = by_label["Cover Letter / Message to Hiring Team"].value
    assert "Acme Labs" in cl_val and "[" not in cl_val and "]" not in cl_val and "\u2014" not in cl_val


def test_infer_greenhouse_education_dates_degree_and_pdpa_notice():
    profile = Profile.load()
    fields = [
        {
            "label": "Degree*",
            "type": "select",
            "req": True,
            "options": [
                "High School",
                "Associate's Degree",
                "Bachelor's Degree",
                "Master's Degree",
                "Doctor of Philosophy (Ph.D.)",
            ],
        },
        {"label": "Start date month*", "type": "select", "req": True, "options": ["January", "August", "May"]},
        {"label": "Start date year*", "type": "text", "req": True},
        {"label": "End date month*", "type": "select", "req": True, "options": ["January", "August", "May"]},
        {"label": "End date year*", "type": "text", "req": True},
        {
            "label": 'This Data Protection Notice ("Notice") sets out the basis upon which SimplifyNext may collect personal data under PDPA.*',
            "type": "select",
            "req": True,
            "options": ["Acknowledge", "Decline"],
        },
    ]
    report = infer_form_answers(fields, profile)
    by_label = {a.label: a.value for a in report.answers}
    assert by_label["Degree*"] == "Bachelor's Degree"
    assert by_label["Start date month*"] == "August"
    assert by_label["Start date year*"] == "2023"
    assert by_label["End date month*"] == "May"
    assert by_label["End date year*"] == "2027"
    assert by_label[fields[-1]["label"]] == "Acknowledge"


def test_redacted_outputs_never_leak_raw_pii(tmp_path):
    profile = Profile.load()
    facts_json = json.dumps(redacted_candidate_facts(profile))
    for secret in (
        profile.get("identity.legal_name"),
        profile.get("contact.email"),
        profile.get("contact.phone_digits_only"),
        profile.get("address.line1"),
    ):
        assert str(secret) not in facts_json

    report = infer_form_answers(
        [
            {"label": "First Name", "type": "text", "req": True},
            {"label": "Confirm your email", "type": "email", "req": True},
        ],
        profile,
    )
    redacted_json = json.dumps(report.redacted_payload())
    assert profile.get("identity.first_name") not in redacted_json
    assert profile.application_email not in redacted_json

    # Local store persists values so resolve_plan_values can resolve inferred.<key>
    store = save_inferred_store(tmp_path / "inferred.json", report)
    loaded = load_inferred_values(store)
    confirm_key = [a.key for a in report.answers if "Confirm" in a.label][0]
    plan = {
        "actions": [
            {"action": "fill", "target": "@label|Confirm your email", "value_from": f"inferred.{confirm_key}"}
        ]
    }
    resolved = resolve_plan_values(plan, profile, profile.policy, inferred_values=loaded)
    assert resolved["actions"][0]["value"] == profile.application_email
