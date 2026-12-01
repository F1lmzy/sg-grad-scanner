"""Tests for the ATS keyword-tailored 1-page resume builder and upload gate."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from jobscan.apply import runner
from jobscan.apply.profile import Profile
from jobscan.apply.resume_builder import (
    ResumeBuildError,
    build_resume_spec,
    build_tailored_resume,
    extract_ats_keywords,
    is_verified_tailored_resume,
    load_resume_bank,
    render_latex,
)


def test_extract_ats_keywords_weights_title_and_canonicalizes():
    kws = extract_ats_keywords(
        title="Full-Stack Python & PostgreSQL Engineer",
        description="Experience with Postgres, ReactJS, Docker, FastAPI, and machine learning pipelines.",
    )
    assert kws["full stack"] >= 2.5
    assert kws["python"] >= 2.5
    assert kws["postgresql"] >= 2.5
    assert "react" in kws
    assert "fastapi" in kws
    assert "machine learning" in kws
    # Short ambiguous token 'c' must not trigger on random prose
    assert "c" not in kws


def test_spec_tailors_projects_skills_and_section_order_by_domain():
    bank = load_resume_bank()

    ai_spec = build_resume_spec(
        bank,
        title="AI Backend Engineer",
        description="Python FastAPI microservices, LLM multi-agent systems, RAG with ChromaDB, MCP, PostgreSQL, Docker, pytest.",
    )
    assert ai_spec["projects"][0]["id"] == "trip_agent"
    assert ai_spec["skill_groups" if "skill_groups" in ai_spec else "skill_rows"][0]["label"] == "Programming"
    assert ai_spec["skill_rows"][0]["skills"][0] == "Python"
    assert ai_spec["publications_first"] is False

    emb_spec = build_resume_spec(
        bank,
        title="Embedded Firmware Engineer",
        description="STM32 ARM Cortex-M microcontrollers, FreeRTOS real-time ISR, CAN bus, I2C sensor drivers, C/C++, FPGA Hardcaml.",
    )
    proj_ids = [p["id"] for p in emb_spec["projects"]]
    assert proj_ids[0] == "stm32_synth"
    assert "sleepsense_pro" in proj_ids
    skill_labels = [r["label"] for r in emb_spec["skill_rows"]]
    assert "Embedded & Hardware" in skill_labels

    research_spec = build_resume_spec(
        bank,
        title="Applied Research Scientist - Computer Vision",
        description="Deep learning, PyTorch, 3D Gaussian splatting, optical flow, HPC PBS Pro cluster training.",
    )
    assert research_spec["publications_first"] is True
    thesis_joined = " ".join(research_spec["thesis"]["selected_bullets"])
    assert "PBS Pro" in thesis_joined


def test_render_latex_enforces_no_em_dash_and_banned_terms():
    bank = load_resume_bank()
    spec = build_resume_spec(bank, title="Software Engineer", description="Python React TypeScript")
    tex = render_latex(spec, bank=bank)
    assert "\u2014" not in tex
    assert "MobileKey_KN_RCE" not in tex
    assert r"\documentclass[11pt,a4paper]{article}" in tex

    bad_spec = build_resume_spec(bank, title="Software Engineer", description="Python")
    bad_spec["projects"][0]["selected_bullets"].append("Built MobileKey_KN_RCE exploit")
    with pytest.raises(ResumeBuildError, match="banned term"):
        render_latex(bad_spec, bank=bank)


def test_compile_one_page_pdf_and_fail_closed_tamper_verification(tmp_path, monkeypatch):
    if not (shutil.which("pdflatex") or (Path.home() / ".local" / "bin" / "pdflatex").is_file()):
        pytest.skip("pdflatex not installed")

    profile = Profile.load()
    result = build_tailored_resume(
        title="AI Software Engineer (Graduate)",
        company="NCS",
        description="Python FastAPI multi-agent LLM workflows, PostgreSQL, Docker, Linux, pytest, React TypeScript.",
        application_id=42,
        profile=profile,
        output_dir=tmp_path,
        compile_pdf=True,
    )
    assert result.compiled is True
    assert result.page_count == 1
    assert result.pdf_path.is_file()
    assert result.meta_path.is_file()
    assert result.ats_score_after > result.ats_score_before
    assert "fastapi" in result.matched_keywords
    assert is_verified_tailored_resume(result.pdf_path, allowed_dir=tmp_path)

    # Policy check: rejected when allow_tailored_resumes is false, accepted when true
    policy_path = tmp_path / "policy.json"
    default_resume = tmp_path / "base.pdf"
    default_resume.write_bytes(b"%PDF-1.4\nbase")
    policy_path.write_text(
        json.dumps(
            {
                "full_auto_submit": True,
                "allow_tailored_resumes": False,
                "tailored_resumes_dir": str(tmp_path),
                "approved_uploads": [str(default_resume)],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "POLICY_PATH", policy_path)
    plan = {"actions": [{"action": "upload", "target": "#resume", "value": str(result.pdf_path)}]}
    with pytest.raises(ValueError, match="not an approved profile artifact"):
        runner.validate_plan(plan, tmp_path / "out", submit=False)

    # Opt in: now passes validation
    policy_data = json.loads(policy_path.read_text(encoding="utf-8"))
    policy_data["allow_tailored_resumes"] = True
    policy_path.write_text(json.dumps(policy_data), encoding="utf-8")
    runner.validate_plan(plan, tmp_path / "out", submit=False)

    # Tamper with PDF bytes -> fails SHA-256 verification and is rejected!
    result.pdf_path.write_bytes(result.pdf_path.read_bytes() + b"\n%tampered")
    assert not is_verified_tailored_resume(result.pdf_path, allowed_dir=tmp_path)
    with pytest.raises(ValueError, match="not an approved profile artifact"):
        runner.validate_plan(plan, tmp_path / "out", submit=False)
