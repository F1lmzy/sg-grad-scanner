import json
import os
import stat
from pathlib import Path

from jobscan.apply.profile import Profile, ProfileError, load_profile


def _profile(tmp_path, *, email="a@example.com", policy_email="a@example.com", salary=None, transcript=None):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    variant = tmp_path / "embedded.pdf"
    variant.write_bytes(b"%PDF-1.4 embedded")
    config = {
        "identity": {
            "legal_name": "Test Person",
            "first_name": "Test",
            "middle_name": None,
            "last_name": "Person",
        },
        "contact": {
            "email": email,
            "phone_digits_only": "6591234567",
            "phone_display": "+65 9123 4567",
        },
        "education": {
            "degree": "BEng",
            "school": "NUS",
            "grad_month_year": "05/2027",
        },
        "work_authorization": {
            "needs_sponsorship": True,
            "sponsorship_answer": "Yes, I require sponsorship",
        },
        "residency": {
            "nationality": "Indian",
            "citizenship": "Indian",
            "is_citizen_or_pr": "No",
        },
        "uploads": {
            "resume_pdf": str(resume),
            "resume_variants": {
                "embedded": {"pdf": str(variant), "use_when": "embedded, firmware, fpga"},
            },
            **({"transcript_pdf": str(transcript)} if transcript else {}),
        },
        "salary": salary or {"expectations_policy": "Open"},
        "field_overrides": {"Nationality": "Indian"},
    }
    policy = {
        "full_auto_submit": True,
        "application_email": policy_email,
        "approved_uploads": [str(resume), str(variant)],
    }
    config_path = tmp_path / "application_config.json"
    policy_path = tmp_path / "application_policy.json"
    config_path.write_text(json.dumps(config))
    policy_path.write_text(json.dumps(policy))
    return Profile.load(config_path, policy_path)


def test_doctor_accepts_complete_profile(tmp_path):
    profile = _profile(tmp_path)
    report = profile.doctor()
    assert report.ok, report.errors
    assert profile.application_email == "a@example.com"
    assert profile.needs_sponsorship is True


def test_doctor_rejects_email_mismatch_and_missing_resume(tmp_path):
    profile = _profile(tmp_path, email="other@example.com")
    report = profile.doctor()
    assert not report.ok
    assert any("does not match" in error for error in report.errors)

    broken = _profile(tmp_path)
    broken.config["uploads"]["resume_pdf"] = str(tmp_path / "missing.pdf")
    report = broken.doctor()
    assert any("default resume is missing" in error for error in report.errors)


def test_doctor_warns_on_open_salary_with_number(tmp_path):
    profile = _profile(
        tmp_path,
        salary={"expectations_policy": "Open", "expected_monthly_sgd": 5500},
    )
    report = profile.doctor()
    assert any("expected_monthly_sgd" in warning for warning in report.warnings)


def test_upload_allowlist_fails_closed(tmp_path):
    profile = _profile(tmp_path)
    assert profile.is_approved_upload(profile.get("uploads.resume_pdf"))
    assert not profile.is_approved_upload("/etc/passwd")
    unlisted = tmp_path / "unlisted.pdf"
    unlisted.write_bytes(b"%PDF")
    assert not profile.is_approved_upload(unlisted)


def test_resume_variant_selection_and_tie_fallback(tmp_path):
    profile = _profile(tmp_path)
    assert profile.select_resume("Embedded Firmware Engineer", "FPGA and RTOS").name == "embedded.pdf"
    assert profile.select_resume("Data Analyst", "SQL dashboards").name == "resume.pdf"

    # A second, different matching variant makes the choice ambiguous -> default.
    hardware = tmp_path / "hardware.pdf"
    hardware.write_bytes(b"%PDF-1.4 hardware")
    variants = profile.get("uploads.resume_variants")
    variants["hardware"] = {
        "pdf": str(hardware),
        "use_when": "fpga, embedded",
    }
    profile.policy["approved_uploads"].append(str(hardware))
    assert profile.select_resume("FPGA Engineer", "hardware design").name == "resume.pdf"


def test_hash_changes_when_policy_changes(tmp_path):
    profile = _profile(tmp_path)
    first = profile.policy_hash
    policy = json.loads(profile.policy_path.read_text())
    policy["application_email"] = "a@example.com"
    policy["extra"] = True
    profile.policy_path.write_text(json.dumps(policy))
    assert Profile.load(profile.config_path, profile.policy_path).policy_hash != first


def test_permissions_warning_is_actionable(tmp_path):
    profile = _profile(tmp_path)
    os.chmod(profile.config_path, 0o644)
    report = profile.doctor()
    assert any("chmod 600" in warning for warning in report.warnings)
