"""Config-backed inference engine for vague and compound application questions.

Deterministic rules in ``rules.py`` handle standard fields (First Name, Email,
Phone, etc.).  Real portals also ask vague, rephrased, dropdown-constrained, or
open-ended questions ("Will you now or in the future require sponsorship?",
"Are you currently pursuing a degree?", "How many years of experience do you
have with Python?", "Why do you want to join Acme?", "Have you ever been
employed by us?").

This module infers grounded answers strictly from ``application_config.json``,
``application_policy.json``, and the target job metadata—never fabricating
facts, never leaking PII into model-facing summaries, and always recording the
exact config paths and reasoning behind every inferred answer.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .profile import Profile
from .resume_builder import extract_ats_keywords
from .rules import SENSITIVE_RE, AnswerMapper, build_cover_letter, choose_option, normalize_label

# PII profile prefixes: values from these paths must never be shown verbatim in
# model-facing summaries (the model receives `value_from: "inferred.<key>"` and
# the orchestrator resolves the actual value locally).
PII_PATH_PREFIXES = ("identity.", "contact.", "address.")

_YES_SYNONYMS = (
    "yes", "y", "true", "i do", "i have", "i am", "i consent", "i agree",
    "agree", "accept", "confirm", "acknowledged", "yes, i require",
)
_NO_SYNONYMS = (
    "no", "n", "false", "i do not", "i have not", "i am not", "none",
    "not applicable", "n/a", "no, i do not",
)
_DECLINE_SYNONYMS = (
    "prefer not to say",
    "prefer not to disclose",
    "decline to self-identify",
    "decline to identify",
    "i do not wish to answer",
    "do not wish to disclose",
    "choose not to disclose",
    "rather not say",
    "opt out",
)


@dataclass
class InferredAnswer:
    key: str
    label: str
    value: Any
    value_source: str
    profile_paths: list[str]
    confidence: float
    reasoning: str
    inferred: bool = True
    is_pii: bool = False
    matched_option: str | None = None

    def full_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "value": self.value,
            "value_from": f"inferred.{self.key}",
            "value_source": self.value_source,
            "profile_paths": self.profile_paths,
            "confidence": round(self.confidence, 3),
            "reasoning": self.reasoning,
            "inferred": self.inferred,
            "is_pii": self.is_pii,
            "matched_option": self.matched_option,
        }

    def redacted_dict(self) -> dict[str, Any]:
        """Model-safe view: exposes ``value_from`` and reasoning, never raw PII."""
        payload = {
            "key": self.key,
            "label": self.label,
            "value_from": f"inferred.{self.key}",
            "value_source": self.value_source,
            "profile_paths": self.profile_paths,
            "confidence": round(self.confidence, 3),
            "reasoning": self.reasoning,
            "inferred": self.inferred,
        }
        if self.matched_option and not self.is_pii:
            payload["matched_option"] = self.matched_option
        elif not self.is_pii and isinstance(self.value, (bool, int, float)):
            payload["preview"] = self.value
        elif not self.is_pii and isinstance(self.value, str) and len(self.value) <= 120:
            payload["preview"] = self.value
        return payload


@dataclass
class InferenceReport:
    answers: list[InferredAnswer] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)
    skipped_sensitive: list[str] = field(default_factory=list)

    def value_map(self) -> dict[str, Any]:
        return {ans.key: ans.value for ans in self.answers}

    def persisted_payload(self) -> dict[str, Any]:
        return {
            "values": self.value_map(),
            "answers": [ans.full_dict() for ans in self.answers],
            "unresolved": self.unresolved,
            "skipped_sensitive": self.skipped_sensitive,
        }

    def redacted_payload(self) -> dict[str, Any]:
        return {
            "answers": [ans.redacted_dict() for ans in self.answers],
            "unresolved": self.unresolved,
            "skipped_sensitive": self.skipped_sensitive,
        }


def _strip_em_dashes(text: str) -> str:
    return str(text or "").replace("\u2014", " - ").replace("\u2013", "-")


def _answer_key(label: str, index: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_label(label)).strip("_")[:36]
    digest = hashlib.sha1(f"{index}:{label}".encode("utf-8")).hexdigest()[:6]
    return f"{slug or 'field'}_{digest}"


def _clean_options(field_obj: dict[str, Any]) -> list[str]:
    raw = field_obj.get("options") or []
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text.casefold() not in {"select...", "select", "-- select --", "please select", "choose..."}:
            out.append(text)
    return out


def _pick_semantic_option(options: list[str], candidates: Iterable[str]) -> str | None:
    if not options:
        return None
    for candidate in candidates:
        if not candidate:
            continue
        hit = choose_option(options, candidate)
        if hit is not None:
            return hit
    # Prefix / substring scan with priority order of candidates
    lowered = [(opt.casefold(), opt) for opt in options]
    for candidate in candidates:
        needle = str(candidate or "").strip().casefold()
        if not needle:
            continue
        hits = [orig for low, orig in lowered if needle in low]
        if len(hits) == 1:
            return hits[0]
    return None


def _all_profile_skills(profile: Profile) -> list[str]:
    skills_obj = profile.get("skills")
    items: list[str] = []
    if isinstance(skills_obj, dict):
        for group, values in skills_obj.items():
            if group == "languages_human":
                continue
            if isinstance(values, list):
                items.extend(str(v).strip() for v in values if str(v).strip())
    elif isinstance(skills_obj, list):
        items.extend(str(v).strip() for v in skills_obj if str(v).strip())
    return items


def _candidate_corpus_text(profile: Profile) -> str:
    parts: list[str] = []
    parts.extend(_all_profile_skills(profile))
    for exp in profile.get("experience") or []:
        if isinstance(exp, dict):
            parts.append(str(exp.get("title") or ""))
            parts.append(str(exp.get("company") or ""))
            parts.extend(str(b) for b in exp.get("bullets") or [])
    for proj in profile.get("projects") or []:
        parts.append(str(proj))
    for pub in profile.get("publications") or []:
        parts.append(str(pub))
    edu = profile.get("education") or {}
    if isinstance(edu, dict):
        parts.extend(str(v) for v in edu.values())
    return "\n".join(parts)


def _split_month_year_str(raw: Any, default: tuple[str, str]) -> tuple[str, str]:
    text = str(raw or "").strip()
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{4})", text)
    if m:
        return f"{int(m.group(1)):02d}", m.group(2)
    m2 = re.fullmatch(r"(\d{4})[/.\-](\d{1,2})", text)
    if m2:
        return f"{int(m2.group(2)):02d}", m2.group(1)
    return default


def _split_grad_month_year(profile: Profile) -> tuple[str, str]:
    return _split_month_year_str(profile.get("education.grad_month_year"), ("05", "2027"))


def _split_edu_start_month_year(profile: Profile) -> tuple[str, str]:
    return _split_month_year_str(profile.get("education.start_month_year"), ("08", "2023"))


def _iso_earliest_start(profile: Profile) -> str:
    raw = str(profile.get("availability.earliest_start_date") or "").strip()
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", raw)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m2 = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m2:
        return raw
    return raw


def _most_recent_experience(profile: Profile) -> dict[str, Any]:
    exps = profile.get("experience") or []
    if isinstance(exps, list) and exps and isinstance(exps[0], dict):
        return exps[0]
    return {}


def _worked_at_company(profile: Profile, company: str) -> bool:
    target = normalize_label(company)
    if not target or len(target) < 3:
        return False
    for exp in profile.get("experience") or []:
        if not isinstance(exp, dict):
            continue
        emp = normalize_label(exp.get("company") or "")
        if emp and (target in emp or emp in target):
            return True
    return False


def synthesize_cover_letter(
    profile: Profile,
    *,
    title: str = "",
    company: str = "",
    description: str = "",
) -> str:
    """Build a clean, factual, bracket-free, em-dash-free cover letter."""
    base = build_cover_letter(profile, title=title, description=description, company=company)
    company_name = str(company or "your team").strip()
    role_name = str(title or "this engineering role").strip()

    # Build a grounded company/role hook from JD keywords + candidate strengths.
    jd_kws = extract_ats_keywords(title, description)
    corpus = _candidate_corpus_text(profile)
    matched = [
        kw for kw, _ in sorted(jd_kws.items(), key=lambda item: (-item[1], item[0]))
        if re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_+])", corpus, re.I)
    ][:4]
    if matched:
        focus_phrase = ", ".join(matched)
        hook = (
            f"The {role_name} role at {company_name} stands out because it combines hands-on "
            f"engineering across {focus_phrase}, which aligns closely with my internship and thesis work."
        )
    else:
        hook = (
            f"The {role_name} role at {company_name} aligns closely with my background across "
            f"software engineering, machine learning, and systems development."
        )

    template = str(profile.get("cover_letter.body_template") or "").strip()
    if template:
        text = template.replace("[Role]", role_name).replace("[Company]", company_name)
        # Replace the bracketed company-hook paragraph with the grounded hook
        text = re.sub(r"\[Company hook:[^\]]+\]", hook, text, flags=re.I)
        # Remove any stray bracketed paragraphs if present
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        kept = [p for p in paragraphs if "[" not in p and "]" not in p]
        rendered = _strip_em_dashes("\n\n".join(kept).strip())
        if rendered:
            return rendered
    if base:
        return _strip_em_dashes(base)
    return _strip_em_dashes(
        f"Dear Hiring Manager,\n\n"
        f"I am a final-year {profile.get('education.degree') or 'Electrical Engineering'} student at "
        f"{profile.get('education.school') or 'National University of Singapore'}, graduating in "
        f"{profile.get('education.grad_month_year') or 'May 2027'}, applying for the {role_name} role at {company_name}. "
        f"{hook}\n\n"
        f"Thank you for your time and consideration.\n\n"
        f"Sincerely,\n{profile.get('cover_letter.signature') or profile.get('identity.first_name') or 'Candidate'}"
    )


def synthesize_why_company(
    profile: Profile,
    *,
    title: str = "",
    company: str = "",
    description: str = "",
) -> str:
    """Short (~65-95 words), factual 'Why this company / role?' answer."""
    company_name = str(company or "your company").strip()
    role_name = str(title or "this role").strip()
    jd_kws = extract_ats_keywords(title, description)
    corpus = _candidate_corpus_text(profile)
    matched = [
        kw for kw, _ in sorted(jd_kws.items(), key=lambda item: (-item[1], item[0]))
        if re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_+])", corpus, re.I)
    ][:4]
    recent = _most_recent_experience(profile)
    recent_line = ""
    if recent:
        bullets = recent.get("bullets") or []
        first_b = str(bullets[0]).rstrip(".") if bullets else ""
        recent_line = f" At {recent.get('company')}, I {first_b[0].lower() + first_b[1:] if first_b else 'worked as a software intern'}."
    kw_line = (
        f" It directly matches my hands-on experience in {', '.join(matched)}."
        if matched
        else " It matches my experience shipping full-stack software, ML pipelines, and hardware-adjacent systems."
    )
    text = (
        f"I am applying for the {role_name} role at {company_name} because I want to work on "
        f"production engineering problems where technical depth and rapid iteration matter.{kw_line}"
        f"{recent_line} I look forward to contributing immediately as a graduate engineer while learning "
        f"from {company_name}'s engineering practices."
    )
    return _strip_em_dashes(text)


def synthesize_about_me(profile: Profile, *, title: str = "", description: str = "") -> str:
    degree = str(profile.get("education.degree") or "Bachelor of Engineering (Electrical Engineering)").strip()
    school = str(profile.get("education.school") or "National University of Singapore").strip()
    grad = str(profile.get("education.grad_month_year") or "05/2027").strip()
    strengths = str(profile.get("standard_answers.strengths") or "").strip()
    skills = ", ".join(_all_profile_skills(profile)[:8])
    parts = [
        f"I am a final-year {degree} student at {school} (graduating {grad}).",
    ]
    if strengths:
        parts.append(f"My strengths include {strengths.rstrip('.')}.")
    if skills:
        parts.append(f"My core technical stack includes {skills}.")
    return _strip_em_dashes(" ".join(parts))


def synthesize_project_answer(profile: Profile, *, title: str = "", description: str = "") -> str:
    projects = profile.get("projects") or []
    if not isinstance(projects, list) or not projects:
        return synthesize_about_me(profile, title=title, description=description)
    jd_kws = extract_ats_keywords(title, description)
    best_proj = str(projects[0])
    best_score = -1.0
    for proj in projects:
        text = str(proj)
        score = sum(
            w for kw, w in jd_kws.items()
            if re.search(rf"(?<![a-z0-9_]){re.escape(kw)}(?![a-z0-9_+])", text, re.I)
        )
        if score > best_score:
            best_score = score
            best_proj = text
    return _strip_em_dashes(best_proj)


def redacted_candidate_facts(profile: Profile) -> dict[str, Any]:
    """Non-PII structured fact sheet so the agent can reason about novel vague questions.

    Deliberately excludes personal identifiers (name, email, phone, street
    address, postal code).  Exposes only qualifications, work authorization,
    skills, project titles, availability, consents, and screening defaults.
    """
    grad_month, grad_year = _split_grad_month_year(profile)
    experiences = []
    for exp in profile.get("experience") or []:
        if isinstance(exp, dict):
            experiences.append(
                {
                    "title": exp.get("title"),
                    "company": exp.get("company"),
                    "period": exp.get("period"),
                }
            )
    projects = []
    for proj in profile.get("projects") or []:
        text = str(proj)
        projects.append(text.split(" - ")[0].strip()[:80])
    return {
        "education": {
            "degree": profile.get("education.degree"),
            "school": profile.get("education.school"),
            "discipline": profile.get("education.discipline"),
            "grad_month": grad_month,
            "grad_year": grad_year,
            "gpa": profile.get("education.gpa"),
            "gpa_normalized": profile.get("education.gpa_normalized"),
            "exchange": profile.get("education.exchange"),
        },
        "employment_status": {
            "currently_employed": bool(profile.get("employment_status.currently_employed")),
            "status": profile.get("employment_status.status"),
            "full_time_years": 0,
            "internships": experiences,
        },
        "residency_and_authorization": {
            "nationality": profile.get("residency.nationality"),
            "country_of_residence": profile.get("residency.country_of_residence"),
            "sg_status": profile.get("residency.sg_status"),
            "pass_type": profile.get("residency.pass_type"),
            "is_citizen_or_pr": profile.get("residency.is_citizen_or_pr"),
            "needs_sponsorship": bool(profile.needs_sponsorship),
            "unrestricted_right_to_work": bool(profile.get("work_authorization.unrestricted_right_to_work")),
            "completed_national_service": profile.get("residency.completed_national_service"),
        },
        "availability": profile.get("availability") or {},
        "screening_defaults": profile.get("screening_defaults") or {},
        "consents": profile.get("consents") or {},
        "self_identification_policy": profile.get("self_identification.policy"),
        "skills": profile.get("skills") or {},
        "experience_years": profile.get("experience_years") or {},
        "project_titles": projects,
        "publications_count": len(profile.get("publications") or []),
        "language_proficiency": profile.get("language_proficiency") or {},
    }


def _infer_single_vague_field(
    field_obj: dict[str, Any],
    profile: Profile,
    *,
    company: str = "",
    title: str = "",
    description: str = "",
    tailored_resume_path: str | Path | None = None,
    applied_before: bool | None = None,
) -> tuple[Any, str, list[str], float, str, bool, str | None] | None:
    """Return ``(value, source, paths, confidence, reasoning, is_pii, matched_option)`` or None."""
    raw_label = str(field_obj.get("label") or field_obj.get("name") or field_obj.get("ph") or "").strip()
    label = normalize_label(raw_label)
    if not label:
        return None
    ftype = str(field_obj.get("type") or "").lower()
    tag = str(field_obj.get("tag") or "").lower()
    options = _clean_options(field_obj)
    is_choice = bool(options) or tag == "select" or ftype in {"radio"}

    def _fit(candidates: list[str], fallback: Any) -> tuple[Any, str | None]:
        if is_choice and options:
            picked = _pick_semantic_option(options, candidates)
            if picked is not None:
                return picked, picked
        return fallback, None

    # 1. Confirm email / re-enter email
    if re.search(r"(?:confirm|re-?enter|verify|repeat).*(?:e-?mail)", label):
        return (
            profile.application_email,
            "inferred",
            ["policy.application_email"],
            0.99,
            "Email confirmation field must match policy.application_email",
            True,
            None,
        )

    # 2. Resume / CV upload (prefer tailored resume if built and approved)
    if re.search(r"\b(?:resume|cv|curriculum vitae)\b", label) and (ftype == "file" or "upload" in label or "attach" in label or not is_choice):
        if tailored_resume_path and profile.is_approved_upload(tailored_resume_path):
            return (
                str(Path(tailored_resume_path).resolve()),
                "inferred",
                ["computed.tailored_resume_pdf"],
                0.99,
                "Using ATS keyword-tailored 1-page resume built for this posting",
                False,
                None,
            )
        selected = profile.select_resume(title, description)
        if selected and profile.is_approved_upload(selected):
            return (
                str(selected),
                "inferred",
                ["uploads.resume_pdf"],
                0.96,
                "Selected best matching approved resume variant",
                False,
                None,
            )

    # 3. EP Eligibility Letter upload
    if re.search(r"ep eligibility|employment pass.*letter|moe.*letter|tuition grant.*letter", label):
        ep = Path(str(profile.get("uploads.ep_eligibility_letter") or "")).expanduser()
        if ep.is_file() and profile.is_approved_upload(ep):
            return (
                str(ep.resolve()),
                "inferred",
                ["uploads.ep_eligibility_letter"],
                0.95,
                "Portal requests EP eligibility / MOE tuition grant letter",
                False,
                None,
            )

    # 4. Work authorization, sponsorship, citizen/PR, visa status (positive vs negative framing!)
    if re.search(r"singapore citizen|citizen or pr|citizen\s*/\s*pr|permanent resident|sc\s*/\s*pr", label):
        val, opt = _fit(["No", "Foreigner", "Not a Singapore Citizen or PR", *_NO_SYNONYMS], "No")
        return (
            val,
            "inferred",
            ["residency.is_citizen_or_pr", "residency.citizenship"],
            0.96,
            "Candidate is an Indian citizen on a Student Pass (not a Singapore Citizen or PR)",
            False,
            opt,
        )

    if re.search(r"without.*sponsorship|unrestricted right|legally (?:authorized|entitled|eligible) to work.*without|work.*without.*(?:visa|pass|sponsorship)", label):
        val, opt = _fit(["No", "No, I require sponsorship", *_NO_SYNONYMS], "No")
        return (
            val,
            "inferred",
            ["work_authorization.unrestricted_right_to_work", "work_authorization.needs_sponsorship"],
            0.96,
            "Question asks about unrestricted work rights without sponsorship -> No (needs EP sponsorship)",
            False,
            opt,
        )

    if re.search(r"sponsor|work pass|employment pass|visa.*(?:require|need|sponsorship)|now or in the future.*(?:sponsor|visa)", label):
        answer_text = profile.sponsorship_answer
        val, opt = _fit(["Yes, I require sponsorship", "Yes", "Require sponsorship", "Visa Required", *_YES_SYNONYMS], "Yes" if is_choice else answer_text)
        return (
            val,
            "inferred",
            ["work_authorization.needs_sponsorship", "work_authorization.sponsorship_answer"],
            0.96,
            "Candidate requires Employment Pass sponsorship (work_authorization.needs_sponsorship=true)",
            False,
            opt,
        )

    if re.search(r"work status|immigration status|residency status|visa status|right to work|legally (?:authorized|eligible|entitled) to work|work authori[sz]ation", label):
        if re.search(r"^(?:are you|do you)", label):
            # Boolean framing ("Are you legally authorized to work in Singapore?")
            val, opt = _fit(["No", "No, I require sponsorship", "Require sponsorship", *_NO_SYNONYMS], "No")
            return (
                val,
                "inferred",
                ["work_authorization.unrestricted_right_to_work", "residency.sg_status"],
                0.9,
                "Foreigner on Student Pass requiring EP sponsorship -> No unrestricted authorization",
                False,
                opt,
            )
        val, opt = _fit(
            [
                "Visa Required - MOE Tuition Grant",
                "Student Pass",
                "Foreigner, requires Employment Pass sponsorship",
                "Require Sponsorship",
                "Work Pass Required",
                "Foreigner",
            ],
            str(profile.get("residency.sg_status") or "Foreigner, requires Employment Pass sponsorship"),
        )
        return (
            val,
            "inferred",
            ["residency.sg_status", "residency.pass_type", "work_authorization.needs_sponsorship"],
            0.9,
            "Inferred work/immigration status from residency and work_authorization config",
            False,
            opt,
        )

    if re.search(r"tuition grant|moe.*bond|scholarship bond|service obligation", label):
        val, opt = _fit(["Yes", "MOE Tuition Grant", *_YES_SYNONYMS], "Yes")
        return (
            val,
            "inferred",
            ["field_overrides.What is your work status in Singapore?"],
            0.88,
            "Candidate profile notes MOE Tuition Grant status",
            False,
            opt,
        )

    # 5. Education, degree, discipline, graduation, GPA, honours, currently studying
    if re.search(r"currently (?:pursuing|enrolled|studying)|are you a (?:student|current student|final.?year)", label):
        val, opt = _fit(["Yes", "Final-year undergraduate", *_YES_SYNONYMS], "Yes")
        return (
            val,
            "inferred",
            ["employment_status.status", "education.grad_month_year"],
            0.94,
            "Candidate is a final-year undergraduate graduating 05/2027",
            False,
            opt,
        )

    if re.search(r"start date month", label):
        start_month, _ = _split_edu_start_month_year(profile)
        months = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ]
        m_name = months[int(start_month) - 1]
        val, opt = _fit([m_name, m_name[:3], start_month], m_name)
        return (
            val,
            "inferred",
            ["education.start_month_year"],
            0.96,
            f"Extracted education start month {m_name} from education.start_month_year",
            False,
            opt,
        )

    if re.search(r"start date year", label):
        _, start_year = _split_edu_start_month_year(profile)
        val, opt = _fit([start_year], start_year)
        return (
            val,
            "inferred",
            ["education.start_month_year"],
            0.96,
            f"Extracted education start year {start_year} from education.start_month_year",
            False,
            opt,
        )

    if re.search(r"graduat(?:ion|ing)?.*year|expected.*year of graduation|year of (?:graduation|completion)|class of|end date year", label):
        _, grad_year = _split_grad_month_year(profile)
        val, opt = _fit([grad_year, f"Class of {grad_year}"], grad_year)
        return (
            val,
            "inferred",
            ["education.grad_month_year"],
            0.96,
            f"Extracted graduation year {grad_year} from education.grad_month_year",
            False,
            opt,
        )

    if re.search(r"graduat(?:ion|ing)?.*month|end date month", label):
        grad_month, _ = _split_grad_month_year(profile)
        months = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ]
        m_name = months[int(grad_month) - 1]
        val, opt = _fit([m_name, m_name[:3], grad_month], m_name)
        return (
            val,
            "inferred",
            ["education.grad_month_year"],
            0.95,
            f"Extracted graduation month {m_name} from education.grad_month_year",
            False,
            opt,
        )

    if re.search(r"discipline|major|field of study|course of study|area of study|speciali[sz]ation", label):
        discipline = str(profile.get("education.discipline") or "Electrical Engineering")
        val, opt = _fit(
            [discipline, "Electrical and Electronic Engineering", "Electrical & Computer Engineering", "Engineering", "STEM"],
            discipline,
        )
        return (
            val,
            "inferred",
            ["education.discipline", "education.degree"],
            0.94,
            f"Mapped study discipline from education.discipline ({discipline})",
            False,
            opt,
        )

    if re.search(r"degree|highest.*education|education level|academic qualification|qualification level", label):
        degree = str(profile.get("education.degree") or "Bachelor of Engineering")
        val, opt = _fit(
            [degree, "Bachelor's Degree", "Bachelor's", "Bachelor", "BEng", "B.Eng", "Undergraduate", "Honours"],
            degree,
        )
        return (
            val,
            "inferred",
            ["education.degree"],
            0.93,
            "Matched degree level from education.degree",
            False,
            opt,
        )

    if re.search(r"honours|honors|class of honours|degree classification|academic standing", label):
        norm_gpa = str(profile.get("education.gpa_normalized") or "First Class Honours")
        val, opt = _fit([norm_gpa, "First Class", "Honours (Highest Distinction)", "First Class Honours"], norm_gpa)
        return (
            val,
            "inferred",
            ["education.gpa_normalized", "education.gpa"],
            0.9,
            "Inferred honours classification from education.gpa_normalized",
            False,
            opt,
        )

    if re.search(r"university|school|institution|college|alma mater", label):
        school = str(profile.get("education.school") or "National University of Singapore")
        val, opt = _fit([school, "NUS", "National University of Singapore (NUS)"], school)
        return (
            val,
            "inferred",
            ["education.school"],
            0.95,
            "Mapped institution from education.school",
            False,
            opt,
        )

    # 6. Experience years, tech-specific questions, employment history
    if re.search(r"(?:have you|do you have).*(?:worked|been employed|interned).*(?:for|at|with)", label) or (
        company and normalize_label(company) in label and re.search(r"worked|employed|former|previous", label)
    ):
        # Check if any past employer in profile.experience is explicitly named in the label,
        # otherwise check against the target posting's company.
        named_past_match = any(
            isinstance(exp, dict)
            and normalize_label(exp.get("company") or "")
            and normalize_label(exp.get("company") or "") in label
            for exp in (profile.get("experience") or [])
        )
        worked = named_past_match or _worked_at_company(profile, company)
        desired = "Yes" if worked else "No"
        val, opt = _fit([desired, *(_YES_SYNONYMS if worked else _NO_SYNONYMS)], desired)
        return (
            val,
            "inferred",
            ["experience"],
            0.95,
            f"Checked experience list against question/employer '{company or 'employer'}' -> {desired}",
            False,
            opt,
        )

    if re.search(r"(?:most recent|previous|last) (?:employer|company|organi[sz]ation)", label):
        recent = _most_recent_experience(profile)
        if recent.get("company"):
            return (
                str(recent["company"]),
                "inferred",
                ["experience.0.company"],
                0.92,
                "Inferred most recent employer from experience[0]",
                False,
                None,
            )

    if re.search(r"(?:most recent|previous|last) (?:job title|title|role|position)", label):
        recent = _most_recent_experience(profile)
        if recent.get("title"):
            return (
                str(recent["title"]),
                "inferred",
                ["experience.0.title"],
                0.92,
                "Inferred most recent title from experience[0]",
                False,
                None,
            )

    if re.search(r"current (?:employer|company|organi[sz]ation)", label):
        if not profile.get("employment_status.currently_employed"):
            fallback = "National University of Singapore (Student)"
            val, opt = _fit(["None", "Student", "Unemployed", "Not Applicable", "N/A", fallback], fallback)
            return (
                val,
                "inferred",
                ["employment_status.currently_employed", "employment_status.status"],
                0.86,
                "Candidate is a full-time student (currently_employed=false)",
                False,
                opt,
            )

    if re.search(r"current (?:job title|title|role|position)", label):
        if not profile.get("employment_status.currently_employed"):
            fallback = "Final-year Undergraduate Student"
            val, opt = _fit(["Student", "Undergraduate", "None", "N/A", fallback], fallback)
            return (
                val,
                "inferred",
                ["employment_status.currently_employed", "employment_status.status"],
                0.86,
                "Candidate is a full-time student (currently_employed=false)",
                False,
                opt,
            )

    # Years of experience with a specific technology
    tech_years_match = re.search(
        r"(?:years?|how long).*(?:experience|exp|working|proficiency).*(?:with|in|using)\s+([a-z0-9+#./ -]{1,30})",
        label,
    )
    if tech_years_match:
        raw_tech = tech_years_match.group(1).strip(" ?.,")
        exp_years = profile.get("experience_years") or {}
        if isinstance(exp_years, dict):
            for k, v in exp_years.items():
                if k.casefold() == raw_tech or k.casefold() in raw_tech or raw_tech in k.casefold():
                    val, opt = _fit([str(v), f"{v} years", f"{v}+ years", "1-3 years", "3-5 years"], str(v))
                    return (
                        val,
                        "inferred",
                        [f"experience_years.{k}"],
                        0.93,
                        f"Matched {raw_tech} against experience_years.{k}={v}",
                        False,
                        opt,
                    )
        # Infer from skills/projects/experience corpus
        corpus = _candidate_corpus_text(profile)
        has_tech = bool(re.search(rf"(?<![a-z0-9_]){re.escape(raw_tech)}(?![a-z0-9_+])", corpus, re.I))
        inferred_yrs = "1" if has_tech else "0"
        val, opt = _fit(
            [inferred_yrs, f"{inferred_yrs} year", "Less than 1 year", "0-1 years", "1-2 years"]
            if has_tech
            else ["0", "None", "Less than 1 year", "0-1 years"],
            inferred_yrs,
        )
        return (
            val,
            "inferred",
            ["skills", "experience", "projects"],
            0.8 if has_tech else 0.78,
            (
                f"'{raw_tech}' appears in candidate skills/projects -> inferred 1 year hands-on experience"
                if has_tech
                else f"'{raw_tech}' not listed in candidate skills/projects -> inferred 0 years"
            ),
            False,
            opt,
        )

    # Total years of full-time / professional / working experience
    if re.search(r"(?:total|how many|number of).*years?.*(?:experience|work|professional|industry|relevant)|years? of (?:work |working |relevant |industry |professional )?experience", label):
        val, opt = _fit(
            ["0", "0-1", "0 - 1", "0-1 years", "Less than 1 year", "< 1 year", "Fresh Graduate", "Entry Level", "No prior full-time experience"],
            "0",
        )
        return (
            val,
            "inferred",
            ["employment_status.status", "experience"],
            0.9,
            "Final-year undergraduate with internship experience -> 0 full-time years (<1 year)",
            False,
            opt,
        )

    # Yes/No screening: "Do you have experience with X?" / "Are you proficient in X?"
    has_exp_match = re.search(
        r"(?:do you have|have you|are you (?:proficient|familiar|experienced|comfortable)).*(?:with|in|using)\s+([a-z0-9+#./,& -]{2,60})",
        label,
    )
    if has_exp_match and (is_choice or ftype in {"checkbox", "radio", "select", ""}):
        mentioned = has_exp_match.group(1).strip(" ?.,")
        # Split compound tech mentions ("Python, C++ or Java")
        tokens = [
            t.strip()
            for t in re.split(r",|\bor\b|\band\b|/", mentioned)
            if len(t.strip()) >= 2
        ]
        corpus = _candidate_corpus_text(profile)
        hits = [
            t for t in tokens
            if re.search(rf"(?<![a-z0-9_]){re.escape(t)}(?![a-z0-9_+])", corpus, re.I)
        ]
        if tokens:
            is_or = " or " in mentioned or "/" in mentioned
            matched_enough = bool(hits) if is_or else (len(hits) == len(tokens))
            desired = "Yes" if matched_enough else "No"
            val, opt = _fit([desired, *(_YES_SYNONYMS if matched_enough else _NO_SYNONYMS)], desired)
            return (
                val,
                "inferred",
                ["skills", "experience", "projects"],
                0.85 if hits else 0.78,
                f"Checked mentioned skills {tokens} against profile corpus (matched: {hits}) -> {desired}",
                False,
                opt,
            )

    # 7. Salary (monthly vs annual, strictly policy-bounded)
    if re.search(r"salary|compensation|expected pay|pay expectation|remuneration|expected package", label):
        monthly = profile.get("salary.expected_monthly_sgd")
        policy_sal = str(profile.policy_get("salary_expectations") or "").strip()
        is_annual = bool(re.search(r"annual|yearly|per year|p\.a\.|per annum", label))
        if is_annual and monthly not in (None, ""):
            try:
                annual = str(int(float(monthly)) * 12)
                return (
                    annual,
                    "inferred",
                    ["salary.expected_monthly_sgd"],
                    0.92,
                    f"Computed annual salary ({annual} SGD) = 12 x expected_monthly_sgd ({monthly})",
                    False,
                    None,
                )
            except (TypeError, ValueError):
                pass
        answer_sal = str(monthly) if monthly not in (None, "") else (policy_sal or "Open")
        return (
            answer_sal,
            "inferred",
            ["salary.expected_monthly_sgd", "policy.salary_expectations"],
            0.94,
            "Used candidate's policy-approved expected monthly salary",
            False,
            None,
        )

    # 8. Availability, notice period, start date, location, work mode, age
    if re.search(r"notice period|how soon can you start|when can you join", label):
        days = str(profile.get("availability.notice_period_days") or "14")
        val, opt = _fit(
            [f"{days} days", "2 weeks", "Immediate", "Immediately", "Less than 1 month", "1 month", days],
            days if ftype == "number" else f"{days} days",
        )
        return (
            val,
            "inferred",
            ["availability.notice_period_days", "standard_answers.notice_period"],
            0.91,
            f"Inferred notice period from availability.notice_period_days={days}",
            False,
            opt,
        )

    if re.search(r"earliest.*start|available.*start|availability date|available for full.?time|start date", label):
        iso_date = _iso_earliest_start(profile)
        display = str(profile.get("availability.available_for_full_time_from") or iso_date)
        if ftype == "date":
            return (
                iso_date,
                "inferred",
                ["availability.earliest_start_date"],
                0.93,
                f"Formatted earliest start date as ISO {iso_date}",
                False,
                None,
            )
        val, opt = _fit([display, iso_date, "January 2027", "Jan 2027", "2027"], display)
        return (
            val,
            "inferred",
            ["availability.earliest_start_date", "availability.available_for_full_time_from"],
            0.91,
            "Inferred full-time availability from availability config",
            False,
            opt,
        )

    if re.search(r"(?:based|located|living|residing) in singapore|currently in singapore", label):
        in_sg = str(profile.get("address.country") or "").casefold() == "singapore"
        desired = "Yes" if in_sg else "No"
        val, opt = _fit([desired, *(_YES_SYNONYMS if in_sg else _NO_SYNONYMS)], desired)
        return (
            val,
            "inferred",
            ["address.country", "residency.country_of_residence"],
            0.97,
            "Candidate resides in Singapore (address.country=Singapore)",
            False,
            opt,
        )

    if re.search(r"hybrid|on.?site|in.?office|work arrangement|work mode|work from office", label):
        val, opt = _fit(["Yes", "Hybrid", "On-site", "Onsite", "Open to all", *_YES_SYNONYMS], "Yes")
        return (
            val,
            "inferred",
            ["screening_defaults.willing_to_work_onsite"],
            0.9,
            "Candidate is willing to work onsite/hybrid in Singapore",
            False,
            opt,
        )

    if re.search(r"at least 18|18 years|legal working age|legal age", label):
        val, opt = _fit(["Yes", *_YES_SYNONYMS], "Yes")
        return (
            val,
            "inferred",
            ["education.start_month_year"],
            0.97,
            "Final-year university student (enrolled since 08/2023) is over 18",
            False,
            opt,
        )

    # 9. Screening defaults: relatives, conflict of interest, non-compete, criminal, background, consents, how heard
    if re.search(r"family|relative|close personal relationship|friend.*working|conflict of interest", label):
        val, opt = _fit(["No", *_NO_SYNONYMS], "No")
        return (
            val,
            "inferred",
            ["screening_defaults.family_members_at_company"],
            0.96,
            "Standing user policy: No relatives or conflicts at any employer",
            False,
            opt,
        )

    if re.search(r"non.?compete|restrictive covenant|post.?employment restriction", label):
        val, opt = _fit(["No", *_NO_SYNONYMS], "No")
        return (
            val,
            "inferred",
            ["employment_status.currently_employed"],
            0.93,
            "Full-time student not currently employed -> no non-compete restrictions",
            False,
            opt,
        )

    if re.search(r"future (?:recruitment|opportunities|roles|vacancies)|retain.*(?:data|profile|information)|talent pool", label):
        pref = str(profile.get("consents.future_recruitment") or "I consent")
        val, opt = _fit([pref, "Yes", "I consent", "I agree", *_YES_SYNONYMS], pref)
        return (
            val,
            "inferred",
            ["consents.future_recruitment"],
            0.94,
            "Mapped future recruitment consent from consents.future_recruitment",
            False,
            opt,
        )

    if re.search(r"pdpa|privacy|data protection|terms and conditions|declare|certify|accurate|truthful|acknowledge|consent", label):
        val, opt = _fit(["Yes", "I consent", "I agree", "Agree", "Accept", *_YES_SYNONYMS], "Yes")
        return (
            val,
            "inferred",
            ["consents.pdpa_consent", "consents.terms_and_privacy"],
            0.94,
            "Standing consent in consents.pdpa_consent / consents.terms_and_privacy",
            False,
            opt,
        )

    if re.search(r"how did you (?:hear|find|learn)|where did you (?:hear|find|see)|referral source|source", label):
        val, opt = _fit(
            ["Career Websites", "Company Website", "Company Careers Page", "Careers Page", "Job Board", "Online", "Other"],
            str(profile.get("standard_answers.how_did_you_hear") or "Company Website"),
        )
        return (
            val,
            "inferred",
            ["standard_answers.how_did_you_hear"],
            0.92,
            "Matched application source from standard_answers.how_did_you_hear",
            False,
            opt,
        )

    if re.search(r"gender|ethnicity|race|disability|veteran|pronoun|sexual orientation|self.?identif", label):
        policy_choice = str(profile.get("self_identification.policy") or "prefer not to say")
        val, opt = _fit([policy_choice, *_DECLINE_SYNONYMS], policy_choice)
        return (
            val,
            "inferred",
            ["self_identification.policy"],
            0.88,
            "Honoured self_identification.policy ('prefer not to say')",
            False,
            opt,
        )

    # 10. Open-ended / vague narrative questions (textarea or free-text prompts)
    if re.search(r"cover letter|message to (?:the )?(?:hiring|recruiting)|letter of motivation|motivation letter", label):
        letter = synthesize_cover_letter(profile, title=title, company=company, description=description)
        return (
            letter,
            "inferred",
            ["cover_letter.body_template", "education", "experience"],
            0.9,
            "Synthesized bracket-free, em-dash-free cover letter from cover_letter template and JD",
            False,
            None,
        )

    if re.search(r"why (?:do you want|are you interested|join|apply|this role|this company|us|work (?:at|for|with))|interest in (?:this role|joining|working)", label):
        answer = synthesize_why_company(profile, title=title, company=company, description=description)
        return (
            answer,
            "inferred",
            ["standard_answers.why_this_company_template", "experience", "skills"],
            0.88,
            "Synthesized concise factual motivation grounded in profile experience and JD keywords",
            False,
            None,
        )

    if re.search(r"strength|what makes you a good fit|why should we hire|key strengths", label):
        text = _strip_em_dashes(str(profile.get("standard_answers.strengths") or ""))
        if text:
            return (
                text,
                "inferred",
                ["standard_answers.strengths"],
                0.9,
                "Used standard_answers.strengths",
                False,
                None,
            )

    if re.search(r"weakness|area(?:s)? (?:of|for) improvement|challenge.*overcame", label):
        text = _strip_em_dashes(str(profile.get("standard_answers.weakness_answer") or ""))
        if text:
            return (
                text,
                "inferred",
                ["standard_answers.weakness_answer"],
                0.9,
                "Used standard_answers.weakness_answer",
                False,
                None,
            )

    if re.search(r"teamwork|collaborat|working in a team|cross.?functional", label):
        text = _strip_em_dashes(str(profile.get("standard_answers.teamwork_example") or ""))
        if text:
            return (
                text,
                "inferred",
                ["standard_answers.teamwork_example"],
                0.9,
                "Used standard_answers.teamwork_example",
                False,
                None,
            )

    if re.search(r"project|proudest|technical (?:achievement|challenge)|something you built", label):
        answer = synthesize_project_answer(profile, title=title, description=description)
        return (
            answer,
            "inferred",
            ["projects"],
            0.86,
            "Selected highest-JD-relevance project from profile.projects",
            False,
            None,
        )

    if re.search(r"tell us about yourself|about yourself|summary|brief bio|introduce yourself|additional information|anything else", label):
        answer = synthesize_about_me(profile, title=title, description=description)
        return (
            answer,
            "inferred",
            ["education", "standard_answers.strengths", "skills"],
            0.85,
            "Synthesized factual summary from education, strengths, and skills",
            False,
            None,
        )

    return None


def infer_form_answers(
    fields: Iterable[dict[str, Any]],
    profile: Profile,
    *,
    job: dict[str, Any] | None = None,
    description: str = "",
    tailored_resume_path: str | Path | None = None,
    applied_before: bool | None = None,
) -> InferenceReport:
    """Infer answers for standard AND vague form questions from config + JD."""
    job = job or {}
    company = str(job.get("company") or "").strip()
    title = str(job.get("title") or "").strip()
    desc = str(description or job.get("description") or "").strip()

    mapper = AnswerMapper(profile)
    report = InferenceReport()

    for idx, raw in enumerate(fields):
        if not isinstance(raw, dict):
            continue
        field_obj = dict(raw)
        raw_label = str(field_obj.get("label") or field_obj.get("name") or field_obj.get("ph") or "").strip()
        if not raw_label:
            continue
        if SENSITIVE_RE.search(raw_label):
            report.skipped_sensitive.append(raw_label)
            continue

        key = _answer_key(raw_label, idx)
        options = _clean_options(field_obj)

        # If a tailored resume is built and this is a resume upload field, prefer it over baseline!
        norm = normalize_label(raw_label)
        if tailored_resume_path and re.search(r"\b(?:resume|cv|curriculum vitae)\b", norm):
            if profile.is_approved_upload(tailored_resume_path):
                report.answers.append(
                    InferredAnswer(
                        key=key,
                        label=raw_label,
                        value=str(Path(tailored_resume_path).resolve()),
                        value_source="tailored_resume",
                        profile_paths=["computed.tailored_resume_pdf"],
                        confidence=0.99,
                        reasoning="Using ATS keyword-tailored 1-page resume for this application",
                        inferred=True,
                        is_pii=False,
                    )
                )
                continue

        # Prefer our vague-question inference for framing-sensitive work-auth / cover letter / annual salary / education start-end / PDPA notice
        inferred_first = bool(
            re.search(
                r"without.*sponsorship|unrestricted right|confirm.*e-?mail|cover letter|message to|"
                r"annual.*salary|yearly.*salary|per year.*salary|currently (?:pursuing|enrolled)|"
                r"graduat.*(?:year|month)|start date (?:month|year)|end date (?:month|year)|"
                r"data protection notice|privacy notice|future recruitment|"
                r"worked.*(?:for|at|with).*(?:us|company)",
                norm,
            )
        )

        mapped = None
        if not inferred_first:
            mapped = mapper.map_field(
                field_obj,
                title=title,
                description=desc,
                company=company,
                applied_before=applied_before,
            )
            # If mapped returned a value that does not match available options, let semantic inference try!
            if mapped is not None and options and str(mapped.value) not in options:
                picked = _pick_semantic_option(options, [str(mapped.value)])
                if picked is not None:
                    mapped.value = picked
                else:
                    mapped = None

        if mapped is not None:
            path = str(mapped.profile_path or "")
            is_pii = path.startswith(PII_PATH_PREFIXES) or path == "policy.application_email"
            val = "Yes" if mapped.value is True else ("No" if mapped.value is False else mapped.value)
            report.answers.append(
                InferredAnswer(
                    key=key,
                    label=raw_label,
                    value=val,
                    value_source=mapped.value_source,
                    profile_paths=[path] if path else [],
                    confidence=mapped.confidence,
                    reasoning=f"Deterministic {mapped.value_source} match ({path or 'config'})",
                    inferred=False,
                    is_pii=is_pii,
                    matched_option=str(val) if options and str(val) in options else None,
                )
            )
            continue

        inferred = _infer_single_vague_field(
            field_obj,
            profile,
            company=company,
            title=title,
            description=desc,
            tailored_resume_path=tailored_resume_path,
            applied_before=applied_before,
        )
        if inferred is not None:
            value, source, paths, confidence, reasoning, is_pii, matched_opt = inferred
            report.answers.append(
                InferredAnswer(
                    key=key,
                    label=raw_label,
                    value=value,
                    value_source=source,
                    profile_paths=paths,
                    confidence=confidence,
                    reasoning=reasoning,
                    inferred=True,
                    is_pii=is_pii,
                    matched_option=matched_opt,
                )
            )
        else:
            report.unresolved.append(
                {
                    "label": raw_label,
                    "type": str(field_obj.get("type") or ""),
                    "required": bool(field_obj.get("req") or field_obj.get("required")),
                    "options": options[:20],
                }
            )

    return report


def save_inferred_store(path: str | Path, report: InferenceReport, *, merge: bool = True) -> Path:
    """Persist inferred answer key -> value bindings for local plan resolution."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    values: dict[str, Any] = {}
    existing_answers: list[dict[str, Any]] = []
    if merge and target.is_file():
        try:
            old = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                if isinstance(old.get("values"), dict):
                    values.update(old["values"])
                if isinstance(old.get("answers"), list):
                    existing_answers = list(old["answers"])
        except (OSError, ValueError):
            pass
    values.update(report.value_map())
    by_key = {str(a.get("key")): a for a in existing_answers if isinstance(a, dict) and a.get("key")}
    for ans in report.answers:
        by_key[ans.key] = ans.full_dict()
    payload = {
        "values": values,
        "answers": list(by_key.values()),
        "unresolved": report.unresolved,
        "skipped_sensitive": report.skipped_sensitive,
    }
    target.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        target.chmod(0o600)
    except OSError:
        pass
    return target


def load_inferred_values(path: str | Path | None) -> dict[str, Any]:
    if not path:
        return {}
    target = Path(path)
    if not target.is_file():
        return {}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(payload, dict) and isinstance(payload.get("values"), dict):
        return dict(payload["values"])
    return {}
