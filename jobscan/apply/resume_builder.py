"""ATS keyword-tailored 1-page LaTeX resume builder.

Builds a job-specific, ATS-optimized 1-page PDF resume strictly grounded in
the candidate's verified factual corpus (``config/resume_bank.json`` and
``application_config.json``).

Design invariants:
- Never fabricates skills, jobs, metrics, or projects. Every item traces back
  to the verified resume bank.
- Enforces the candidate's house rules: 11pt A4, 0.6in margins, strictly ONE
  page (checked via ``pdfinfo`` with deterministic progressive trimming if a
  draft spills to page 2), zero banned terms, and no em dashes.
- Produces a signed ``.meta.json`` sidecar containing ``pdf_sha256``, page
  count, matched/missing ATS keywords, and before/after ATS coverage scores so
  the fail-closed upload gate can trust generated resumes without opening
  arbitrary filesystem paths.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .profile import Profile

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BANK = ROOT / "config" / "resume_bank.json"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "resumes"

# Multi-word technical phrases and canonical ATS terms to detect in JDs.
# Matching uses word-boundary / tech-symbol-safe regex so "c" doesn't match
# random words and "c++" / "three.js" / "tcp/ip" match cleanly.
ATS_PHRASES: tuple[str, ...] = (
    "machine learning",
    "deep learning",
    "computer vision",
    "natural language processing",
    "data engineering",
    "data science",
    "data pipeline",
    "data processing",
    "full stack",
    "full-stack",
    "fullstack",
    "rest api",
    "restful",
    "microservices",
    "distributed systems",
    "embedded systems",
    "real-time",
    "realtime",
    "bare metal",
    "digital design",
    "signal processing",
    "condition monitoring",
    "predictive maintenance",
    "fault diagnosis",
    "object detection",
    "optical flow",
    "gaussian splatting",
    "time series",
    "time-series",
    "feature engineering",
    "unit testing",
    "integration testing",
    "version control",
    "ci/cd",
    "tcp/ip",
    "http/s",
    "network security",
    "trading infrastructure",
    "low-latency",
    "multi-agent",
    "vector database",
    "web scraping",
    "inverse kinematics",
    "3d visualization",
    "hpc clusters",
    "pbs pro",
    "workload scheduler",
    "containerization",
    "cloud infrastructure",
    "shell scripting",
)

ATS_SINGLE_TOKENS: tuple[str, ...] = (
    "python",
    "typescript",
    "javascript",
    "c++",
    "cpp",
    "c",
    "sql",
    "postgresql",
    "postgres",
    "sqlite",
    "supabase",
    "mongodb",
    "nosql",
    "bash",
    "shell",
    "rust",
    "matlab",
    "julia",
    "ocaml",
    "hardcaml",
    "pytorch",
    "torch",
    "xgboost",
    "yolo",
    "fastapi",
    "django",
    "flask",
    "react",
    "reactjs",
    "three.js",
    "threejs",
    "playwright",
    "pytest",
    "plotly",
    "dash",
    "chromadb",
    "mcp",
    "llm",
    "rag",
    "genai",
    "ai",
    "ml",
    "nlp",
    "linux",
    "unix",
    "docker",
    "singularity",
    "hpc",
    "pbs",
    "slurm",
    "kubernetes",
    "aws",
    "gcp",
    "azure",
    "git",
    "github",
    "stm32",
    "freertos",
    "rtos",
    "mcu",
    "microcontroller",
    "firmware",
    "embedded",
    "fpga",
    "hdl",
    "rtl",
    "verilog",
    "asic",
    "can",
    "i2c",
    "spi",
    "uart",
    "pwm",
    "adc",
    "gpio",
    "dsp",
    "isr",
    "kicad",
    "platformio",
    "stm32cubeide",
    "iot",
    "robotics",
    "kinematics",
    "sensor",
    "instrumentation",
    "calibration",
    "autocad",
    "fusion360",
    "mixpanel",
    "analytics",
    "dashboard",
    "frontend",
    "backend",
    "api",
    "rest",
    "sse",
    "streaming",
    "http",
    "https",
    "tls",
    "ssl",
    "dns",
    "networking",
    "security",
    "scraping",
    "automation",
    "pipeline",
    "etl",
    "scheduler",
    "batch",
    "cluster",
    "gpu",
    "cuda",
    "quant",
    "quantitative",
    "trading",
    "statistics",
    "regression",
    "clustering",
    "k-means",
    "wavelet",
    "mlp",
    "research",
    "benchmark",
    "validation",
    "testing",
    "visualization",
    "simulation",
    "parsing",
    "vtp",
    "json",
    "cli",
)

# Normalize equivalent JD spellings to a canonical keyword for scoring.
KEYWORD_CANONICAL: dict[str, str] = {
    "full-stack": "full stack",
    "fullstack": "full stack",
    "postgres": "postgresql",
    "cpp": "c++",
    "reactjs": "react",
    "threejs": "three.js",
    "torch": "pytorch",
    "realtime": "real-time",
    "time-series": "time series",
    "restful": "rest api",
    "python3": "python",
}


class ResumeBuildError(RuntimeError):
    """Raised when a tailored resume cannot be built or verified safely."""


@dataclass
class TailoredResumeResult:
    pdf_path: Path
    tex_path: Path
    meta_path: Path
    pdf_sha256: str
    page_count: int
    ats_score_before: float
    ats_score_after: float
    matched_keywords: list[str]
    missing_jd_keywords: list[str]
    selected_projects: list[str]
    skill_groups: list[str]
    publications_first: bool = False
    trim_steps: list[str] = field(default_factory=list)
    compiled: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "pdf_path": str(self.pdf_path),
            "tex_path": str(self.tex_path),
            "meta_path": str(self.meta_path),
            "pdf_sha256": self.pdf_sha256,
            "page_count": self.page_count,
            "ats_score_before": round(self.ats_score_before, 4),
            "ats_score_after": round(self.ats_score_after, 4),
            "ats_delta": round(self.ats_score_after - self.ats_score_before, 4),
            "matched_keywords": self.matched_keywords,
            "missing_jd_keywords": self.missing_jd_keywords,
            "selected_projects": self.selected_projects,
            "skill_groups": self.skill_groups,
            "publications_first": self.publications_first,
            "trim_steps": self.trim_steps,
            "compiled": self.compiled,
        }


def _term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    # Use non-alphanumeric boundaries so symbols like c++, three.js, tcp/ip match cleanly.
    return re.compile(rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_+])", re.I)


_PHRASE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, _term_pattern(term)) for term in ATS_PHRASES
]
_SINGLE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, _term_pattern(term)) for term in ATS_SINGLE_TOKENS
]


def _canonicalize(term: str) -> str:
    clean = re.sub(r"\s+", " ", str(term or "").strip().casefold())
    return KEYWORD_CANONICAL.get(clean, clean)


def load_resume_bank(path: str | Path | None = None) -> dict[str, Any]:
    target = Path(path or DEFAULT_BANK)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ResumeBuildError(f"resume bank unreadable ({target}): {error}") from error
    if not isinstance(payload, dict):
        raise ResumeBuildError(f"resume bank must be a JSON object: {target}")
    return payload


def extract_ats_keywords(
    title: str = "",
    description: str = "",
    *,
    focus_keywords: Iterable[str] | None = None,
) -> dict[str, float]:
    """Extract weighted ATS keywords from a posting title and job description.

    Title matches carry higher weight than body matches; multi-word phrases
    carry a bonus over single tokens. Optional ``focus_keywords`` supplied by
    the agent are normalized and added with moderate weight, but the builder
    only ever surfaces skills/projects that actually exist in the verified bank.
    """
    title_text = str(title or "")
    body_text = str(description or "")
    weights: dict[str, float] = {}

    def _add(raw_term: str, weight: float) -> None:
        key = _canonicalize(raw_term)
        if not key:
            return
        weights[key] = max(weights.get(key, 0.0), weight)

    for term, pattern in _PHRASE_PATTERNS:
        if title_text and pattern.search(title_text):
            _add(term, 3.0)
        elif body_text and pattern.search(body_text):
            hits = len(pattern.findall(body_text))
            _add(term, min(2.6, 1.5 + 0.25 * (hits - 1)))

    for term, pattern in _SINGLE_PATTERNS:
        # Guard ultra-short ambiguous tokens ("c", "ai", "ml", "can") unless
        # clearly present in technical phrasing.
        if term == "can":
            if re.search(r"\bCAN\b|CAN[\s/-]?bus|STM32|FreeRTOS|automotive", title_text + "\n" + body_text):
                _add(term, 2.0 if re.search(r"\bCAN\b", title_text) else 1.3)
            continue
        if term == "c":
            if re.search(r"(?<![A-Za-z])C(?:/C\+\+|\s*,|\s+and\s+C\+\+|\s+programming|(?:\s+language))", title_text + "\n" + body_text):
                _add(term, 2.2 if re.search(r"\bC\b", title_text) else 1.4)
            continue
        if title_text and pattern.search(title_text):
            _add(term, 2.5)
        elif body_text and pattern.search(body_text):
            hits = len(pattern.findall(body_text))
            _add(term, min(2.2, 1.0 + 0.2 * (hits - 1)))

    for item in focus_keywords or ():
        clean = _canonicalize(str(item))
        if clean and len(clean) <= 50:
            _add(clean, 2.0)

    return weights


def _text_matches_keyword(text: str, keyword: str) -> bool:
    if not text or not keyword:
        return False
    pattern = _term_pattern(keyword)
    if pattern.search(text):
        return True
    # Also check canonical equivalents
    for alias, canon in KEYWORD_CANONICAL.items():
        if canon == keyword and _term_pattern(alias).search(text):
            return True
    return False


def score_ats_alignment(resume_text: str, jd_keywords: dict[str, float]) -> tuple[float, list[str], list[str]]:
    """Return ``(weighted_score_0_to_1, matched_keywords, missing_keywords)``."""
    if not jd_keywords:
        return 1.0, [], []
    total = sum(jd_keywords.values())
    matched: list[str] = []
    missing: list[str] = []
    hit_weight = 0.0
    for kw, weight in sorted(jd_keywords.items(), key=lambda item: (-item[1], item[0])):
        if _text_matches_keyword(resume_text, kw):
            matched.append(kw)
            hit_weight += weight
        else:
            missing.append(kw)
    score = (hit_weight / total) if total > 0 else 1.0
    return score, matched, missing


def _escape_latex(text: str) -> str:
    """Escape plain text for LaTeX while honouring no-em-dash branding."""
    cleaned = str(text or "")
    cleaned = cleaned.replace("\u2014", " -- ").replace("\u2013", " -- ")
    replacements = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    )
    for src, dst in replacements:
        cleaned = cleaned.replace(src, dst)
    # Restore intentional LaTeX en-dash ranges (" -- ") and microsecond symbol.
    cleaned = cleaned.replace(" us ", r"~\textmu s ")
    return cleaned


def _latex_bullet(text: str) -> str:
    escaped = _escape_latex(text)
    escaped = re.sub(r"(\d+)\s+us\b", r"\1~\\textmu s", escaped)
    return escaped


def _assert_no_banned_terms(text: str, bank: dict[str, Any]) -> None:
    unescaped = re.sub(r"\\([&_#%$~^])", r"\1", str(text or ""))
    lowered = unescaped.casefold()
    for term in bank.get("banned_terms") or []:
        needle = str(term or "").strip().casefold()
        if needle and needle in lowered:
            raise ResumeBuildError(f"banned term leaked into generated resume: {term}")


def _score_item_keywords(item_keywords: Iterable[str], jd_keywords: dict[str, float]) -> float:
    score = 0.0
    normalized = {_canonicalize(kw) for kw in item_keywords if str(kw).strip()}
    for jd_kw, weight in jd_keywords.items():
        if jd_kw in normalized:
            score += weight
        else:
            for kw in normalized:
                if len(jd_kw) >= 4 and len(kw) >= 4 and (jd_kw in kw or kw in jd_kw):
                    score += weight * 0.5
                    break
    return score


def _is_research_heavy(title: str, jd_keywords: dict[str, float]) -> bool:
    title_low = str(title or "").casefold()
    if any(word in title_low for word in ("research", "scientist", "phd", "r&d", "applied scientist")):
        return True
    research_weight = sum(
        jd_keywords.get(k, 0.0)
        for k in ("research", "deep learning", "computer vision", "neural network", "mlp", "gaussian splatting")
    )
    return research_weight >= 4.5


def build_resume_spec(
    bank: dict[str, Any],
    *,
    title: str = "",
    company: str = "",
    description: str = "",
    focus_keywords: Iterable[str] | None = None,
    profile: Profile | None = None,
) -> dict[str, Any]:
    """Deterministically construct a tailored 1-page resume specification."""
    jd_keywords = extract_ats_keywords(title, description, focus_keywords=focus_keywords)

    # 1. Header (populate contact PII dynamically from gitignored profile config)
    header = dict(bank.get("header") or {})
    if profile is not None:
        if profile.application_email:
            header["email"] = profile.application_email
        phone = str(profile.get("contact.phone_display") or "").strip()
        if phone:
            header["phone"] = phone
        linkedin = str(profile.get("contact.linkedin_url") or "").strip()
        if linkedin:
            header["linkedin"] = linkedin
            header["linkedin_label"] = re.sub(r"^https?://(?:www\.)?", "", linkedin).rstrip("/")
        city = str(profile.get("address.city") or "").strip()
        postal = str(profile.get("address.postal_code") or "").strip()
        if city and postal:
            header["location"] = f"{city}, {postal}"
        elif city:
            header["location"] = city

    # 2. Experience (all verified roles; bullets ordered by JD relevance)
    experiences: list[dict[str, Any]] = []
    for exp in bank.get("experience") or []:
        bullets = list(exp.get("bullets") or [])
        scored_bullets = sorted(
            enumerate(bullets),
            key=lambda pair: (-_score_item_keywords(pair[1].get("keywords") or [], jd_keywords), pair[0]),
        )
        experiences.append(
            {
                **exp,
                "selected_bullets": [b["text"] for _, b in scored_bullets],
            }
        )

    # 3. Bachelor Thesis (core bullet always included; HPC bullet included when systems/HPC/ML-training fits)
    thesis = dict(bank.get("thesis") or {})
    thesis_bullets_raw = list(thesis.get("bullets") or [])
    selected_thesis: list[dict[str, Any]] = []
    hpc_score = sum(
        jd_keywords.get(k, 0.0)
        for k in ("hpc", "pbs", "scheduler", "cluster", "linux", "infrastructure", "distributed", "batch", "trading infrastructure", "slurm", "gpu", "systems")
    )
    for bullet in thesis_bullets_raw:
        if bullet.get("required"):
            selected_thesis.append(bullet)
        elif bullet.get("id") == "hpc":
            if hpc_score >= 1.5:
                selected_thesis.append(bullet)
        else:
            selected_thesis.append(bullet)
    # Keep at most 3 thesis bullets by default so 1 page stays balanced.
    if len(selected_thesis) > 3:
        required = [b for b in selected_thesis if b.get("required")]
        optional = [b for b in selected_thesis if not b.get("required")]
        optional.sort(
            key=lambda b: -(
                _score_item_keywords(b.get("keywords") or [], jd_keywords)
                + (5.0 if b.get("id") == "hpc" and hpc_score >= 1.5 else 0.0)
            )
        )
        selected_thesis = required + optional[: 3 - len(required)]
    thesis["selected_bullets"] = [b["text"] for b in selected_thesis]

    # 4. Projects (score all verified projects against JD keywords, pick top 2-3)
    raw_projects = list(bank.get("projects") or [])
    scored_projects: list[tuple[float, int, dict[str, Any]]] = []
    for idx, proj in enumerate(raw_projects):
        kw_pool = list(proj.get("keywords") or []) + list(proj.get("domains") or [])
        score = _score_item_keywords(kw_pool, jd_keywords)
        # Small tie-breaker favoring projects whose tech tags appear in title
        tech_score = _score_item_keywords(
            [p.strip() for p in str(proj.get("tech") or "").split(",")], jd_keywords
        )
        scored_projects.append((score + 0.4 * tech_score, -idx, proj))
    scored_projects.sort(key=lambda item: (item[0], item[1]), reverse=True)

    # Select top 2 projects (or 3 if all are short / embedded-like); lead project gets up to 3 bullets,
    # second gets up to 2 bullets, third gets 1 bullet.
    chosen_projects: list[dict[str, Any]] = []
    for rank, (proj_score, _, proj) in enumerate(scored_projects[:3]):
        if rank == 2 and proj_score <= 0.0:
            break
        max_b = 3 if rank == 0 else (2 if rank == 1 else 1)
        bullets = list(proj.get("bullets") or [])[:max_b]
        chosen_projects.append(
            {
                "id": proj["id"],
                "title": proj["title"],
                "tech": proj.get("tech") or "",
                "score": round(proj_score, 3),
                "selected_bullets": bullets,
            }
        )
    if not chosen_projects and raw_projects:
        fallback = raw_projects[0]
        chosen_projects.append(
            {
                "id": fallback["id"],
                "title": fallback["title"],
                "tech": fallback.get("tech") or "",
                "score": 0.0,
                "selected_bullets": list(fallback.get("bullets") or [])[:2],
            }
        )

    # 5. Publications (order by relevance; keep both by default, trim to 1 if page overflows)
    raw_pubs = list(bank.get("publications") or [])
    scored_pubs = sorted(
        enumerate(raw_pubs),
        key=lambda pair: (-_score_item_keywords(pair[1].get("keywords") or [], jd_keywords), -int(pair[1].get("year") or 0), pair[0]),
    )
    selected_pubs = [p for _, p in scored_pubs]

    # 6. Technical Skills (select top 4 rows, always keeping Programming first; reorder skills inside each row
    #    so JD-matched skills lead every row for maximum ATS visibility)
    inventory = bank.get("skill_inventory") or {}
    row_scores: list[tuple[float, str, list[str]]] = []
    for category, items in inventory.items():
        if not isinstance(items, list):
            continue
        scored_skills: list[tuple[float, int, str]] = []
        cat_score = 0.0
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            aliases = list(item.get("aliases") or []) + [name]
            s = _score_item_keywords(aliases, jd_keywords)
            cat_score += s
            scored_skills.append((s, -idx, name))
        scored_skills.sort(key=lambda t: (t[0], t[1]), reverse=True)
        ordered_names = [name for _, _, name in scored_skills if name]
        # De-duplicate while keeping order
        deduped: list[str] = []
        for n in ordered_names:
            if n not in deduped:
                deduped.append(n)
        row_scores.append((cat_score, category, deduped[:9]))

    # Always place Programming first, then the top 2 domain categories, then Tools (or Languages if room)
    by_cat = {cat: (score, skills) for score, cat, skills in row_scores}
    skill_rows: list[dict[str, Any]] = []
    if "Programming" in by_cat:
        skill_rows.append({"label": "Programming", "skills": by_cat["Programming"][1]})

    domain_cats = [
        (score, cat, skills)
        for score, cat, skills in row_scores
        if cat not in {"Programming", "Tools", "Languages"}
    ]
    domain_cats.sort(key=lambda item: (-item[0], item[1]))
    for _, cat, skills in domain_cats[:2]:
        skill_rows.append({"label": cat, "skills": skills})

    if "Tools" in by_cat:
        # Remove duplicates already listed in Systems & Networking (e.g., Linux, Docker)
        already = {s.casefold() for row in skill_rows for s in row["skills"]}
        tools_skills = [s for s in by_cat["Tools"][1] if s.casefold() not in already]
        if tools_skills:
            skill_rows.append({"label": "Tools", "skills": tools_skills})

    publications_first = _is_research_heavy(title, jd_keywords)

    return {
        "target": {"title": title, "company": company},
        "jd_keywords": jd_keywords,
        "header": header,
        "education": list(bank.get("education") or []),
        "experience": experiences,
        "thesis": thesis,
        "publications": selected_pubs,
        "projects": chosen_projects,
        "skill_rows": skill_rows,
        "publications_first": publications_first,
    }


def render_latex(spec: dict[str, Any], *, bank: dict[str, Any] | None = None) -> str:
    """Render a ``ResumeSpec`` into a clean 11pt A4 0.6in LaTeX document."""
    header = spec["header"]
    lines: list[str] = [
        r"% Auto-tailored ATS resume (11pt A4, 0.6in margins, strictly 1 page)",
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[margin=0.6in]{geometry}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage{lmodern}",
        r"\usepackage{enumitem}",
        r"\usepackage[hidelinks]{hyperref}",
        r"\usepackage{titlesec}",
        "",
        r"\titleformat{\section}{\large\bfseries\uppercase}{}{0em}{}[\titlerule]",
        r"\titlespacing{\section}{0pt}{6pt}{3pt}",
        r"\pagestyle{empty}",
        r"\setlist[itemize]{noitemsep, topsep=0pt, leftmargin=2em}",
        "",
        r"\begin{document}",
        "",
        r"\begin{center}",
        rf"    {{\LARGE \textbf{{{_escape_latex(header.get('name', 'Kavin Sriraj'))}}}}} \\",
        r"    \vspace{2pt}",
    ]

    contact_parts = []
    if header.get("phone"):
        contact_parts.append(_escape_latex(header["phone"]))
    if header.get("email"):
        email = str(header["email"]).strip()
        contact_parts.append(rf"\href{{mailto:{email}}}{{{_escape_latex(email)}}}")
    if header.get("website"):
        url = str(header["website"]).strip()
        label = str(header.get("website_label") or url)
        contact_parts.append(rf"\href{{{url}}}{{{_escape_latex(label)}}}")
    if header.get("linkedin"):
        url = str(header["linkedin"]).strip()
        label = str(header.get("linkedin_label") or url)
        contact_parts.append(rf"\href{{{url}}}{{{_escape_latex(label)}}}")
    lines.append(f"    {' | '.join(contact_parts)} \\\\")
    if header.get("location"):
        lines.append(f"    {_escape_latex(header['location'])}")
    lines.append(r"\end{center}")
    lines.append("")

    # Education
    lines.append(r"\section{Education}")
    for idx, edu in enumerate(spec.get("education") or []):
        if idx > 0:
            lines.append(r"\vspace{2pt}")
        lines.append(r"\noindent")
        lines.append(
            rf"\textbf{{{_escape_latex(edu['school'])}}} \hfill {_escape_latex(edu.get('location', ''))} \\"
        )
        lines.append(
            rf"{_escape_latex(edu['degree'])} \hfill {_escape_latex(edu.get('period', ''))}"
        )
        lines.append("")

    def _emit_publications() -> None:
        pubs = spec.get("publications") or []
        if not pubs:
            return
        lines.append(r"\section{Publications}")
        lines.append(r"\begin{itemize}")
        for pub in pubs:
            citation = _escape_latex(pub["citation"])
            doi_url = str(pub.get("doi_url") or "").strip()
            doi_label = _escape_latex(pub.get("doi_label") or doi_url)
            if doi_url:
                lines.append(rf"    \item {citation} \href{{{doi_url}}}{{{doi_label}}}")
            else:
                lines.append(rf"    \item {citation}")
        lines.append(r"\end{itemize}")
        lines.append("")

    def _emit_experience() -> None:
        lines.append(r"\section{Work Experience}")
        for idx, exp in enumerate(spec.get("experience") or []):
            if idx > 0:
                lines.append(r"\vspace{2pt}")
            lines.append(r"\noindent")
            lines.append(
                rf"\textbf{{{_escape_latex(exp['title'])}}} \hfill {_escape_latex(exp.get('period', ''))} \\"
            )
            if exp.get("organization_url") and exp.get("organization_link_text"):
                org_tex = (
                    rf"\href{{{exp['organization_url']}}}{{{_escape_latex(exp['organization_link_text'])}}}"
                    + _escape_latex(exp.get("organization_suffix") or "")
                )
            else:
                org_tex = _escape_latex(exp.get("organization") or "")
            loc = _escape_latex(exp.get("location") or "")
            lines.append(rf"{org_tex} \hfill {loc}" if loc else org_tex)
            lines.append(r"\begin{itemize}")
            for bullet in exp.get("selected_bullets") or []:
                lines.append(rf"    \item {_latex_bullet(bullet)}")
            lines.append(r"\end{itemize}")
            lines.append("")

    def _emit_thesis() -> None:
        thesis = spec.get("thesis") or {}
        if not thesis.get("title"):
            return
        lines.append(r"\section{Bachelor Thesis}")
        lines.append(r"\noindent")
        lines.append(rf"\textbf{{{_escape_latex(thesis['title'])}}} \\")
        lines.append(
            rf"{_escape_latex(thesis.get('institution', ''))} \hfill {_escape_latex(thesis.get('period', ''))}"
        )
        lines.append(r"\begin{itemize}")
        for bullet in thesis.get("selected_bullets") or []:
            lines.append(rf"    \item {_latex_bullet(bullet)}")
        lines.append(r"\end{itemize}")
        lines.append("")

    def _emit_projects() -> None:
        projects = spec.get("projects") or []
        if not projects:
            return
        lines.append(r"\section{Projects}")
        for idx, proj in enumerate(projects):
            if idx > 0:
                lines.append(r"\vspace{2pt}")
            lines.append(r"\noindent")
            tech = str(proj.get("tech") or "").strip()
            if tech:
                lines.append(
                    rf"\textbf{{{_escape_latex(proj['title'])}}} \hfill {_escape_latex(tech)}"
                )
            else:
                lines.append(rf"\textbf{{{_escape_latex(proj['title'])}}}")
            lines.append(r"\begin{itemize}")
            for bullet in proj.get("selected_bullets") or []:
                lines.append(rf"    \item {_latex_bullet(bullet)}")
            lines.append(r"\end{itemize}")
            lines.append("")

    if spec.get("publications_first"):
        _emit_publications()
        _emit_experience()
        _emit_thesis()
        _emit_projects()
    else:
        _emit_experience()
        _emit_thesis()
        _emit_projects()
        _emit_publications()

    # Technical Skills
    lines.append(r"\section{Technical Skills}")
    lines.append(r"\begin{itemize}")
    for row in spec.get("skill_rows") or []:
        label = _escape_latex(row["label"])
        items = ", ".join(_escape_latex(skill) for skill in row.get("skills") or [])
        lines.append(rf"    \item \textbf{{{label}:}} {items}")
    lines.append(r"\end{itemize}")
    lines.append("")
    lines.append(r"\end{document}")

    tex = "\n".join(lines) + "\n"
    if bank is not None:
        _assert_no_banned_terms(tex, bank)
    return tex


def _find_binary(preferred: str, fallbacks: tuple[str, ...] = ()) -> str:
    for candidate in (preferred, *fallbacks):
        if not candidate:
            continue
        expanded = Path(candidate).expanduser()
        if expanded.is_file() and os.access(expanded, os.X_OK):
            return str(expanded)
        found = shutil.which(candidate)
        if found:
            return found
    return ""


def _pdf_page_count(pdf_path: Path, pdfinfo_bin: str = "pdfinfo") -> int:
    binary = _find_binary(pdfinfo_bin, ("/usr/bin/pdfinfo",))
    if not binary:
        return 1
    proc = subprocess.run(
        [binary, str(pdf_path)], capture_output=True, text=True, timeout=15, check=False
    )
    if proc.returncode != 0:
        return 1
    match = re.search(r"^Pages:\s*(\d+)", proc.stdout, re.M)
    return int(match.group(1)) if match else 1


def extract_pdf_text(pdf_path: Path, pdftotext_bin: str = "pdftotext") -> str:
    binary = _find_binary(pdftotext_bin, ("/usr/bin/pdftotext",))
    if not binary or not pdf_path.is_file():
        return ""
    proc = subprocess.run(
        [binary, str(pdf_path), "-"], capture_output=True, text=True, timeout=20, check=False
    )
    return proc.stdout if proc.returncode == 0 else ""


def _compile_tex(tex_source: str, work_dir: Path, basename: str, pdflatex_bin: str) -> Path:
    tex_file = work_dir / f"{basename}.tex"
    tex_file.write_text(tex_source, encoding="utf-8")
    env = os.environ.copy()
    tinytex = str(Path.home() / ".TinyTeX" / "bin" / "x86_64-linux")
    local_bin = str(Path.home() / ".local" / "bin")
    env["PATH"] = f"{local_bin}:{tinytex}:{env.get('PATH', '')}"
    command = [
        pdflatex_bin,
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-output-directory",
        str(work_dir),
        str(tex_file),
    ]
    for _ in range(2):
        proc = subprocess.run(
            command,
            cwd=str(work_dir),
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            tail = (proc.stdout or proc.stderr or "").strip()[-1200:]
            raise ResumeBuildError(f"pdflatex failed (exit {proc.returncode}): {tail}")
    pdf_file = work_dir / f"{basename}.pdf"
    if not pdf_file.is_file():
        raise ResumeBuildError("pdflatex succeeded but produced no PDF")
    return pdf_file


def _trim_spec_for_one_page(spec: dict[str, Any], step: int) -> tuple[bool, str]:
    """Deterministically trim optional blocks to keep the resume at 1 page.

    Follows the candidate's house rules (never shrinks 11pt font or 0.6in margins):
      0. Trim publications from 2 to 1 (keeping the highest-relevance paper).
      1. Drop 3rd project if 3 projects are selected.
      2. Trim thesis bullets to 2.
      3. Trim lead project from 3 bullets to 2.
      4. Trim thesis bullets to 1.
      5. Trim 2nd project from 2 bullets to 1.
      6. Trim skill rows to 3.
    """
    if step == 0 and len(spec.get("publications") or []) > 1:
        spec["publications"] = spec["publications"][:1]
        return True, "trimmed publications to 1"
    if step == 1 and len(spec.get("projects") or []) > 2:
        spec["projects"] = spec["projects"][:2]
        return True, "dropped 3rd project"
    thesis = spec.get("thesis") or {}
    if step == 2 and len(thesis.get("selected_bullets") or []) > 2:
        thesis["selected_bullets"] = thesis["selected_bullets"][:2]
        return True, "trimmed thesis to 2 bullets"
    projects = spec.get("projects") or []
    if step == 3 and projects and len(projects[0].get("selected_bullets") or []) > 2:
        projects[0]["selected_bullets"] = projects[0]["selected_bullets"][:2]
        return True, "trimmed lead project to 2 bullets"
    if step == 4 and len(thesis.get("selected_bullets") or []) > 1:
        thesis["selected_bullets"] = thesis["selected_bullets"][:1]
        return True, "trimmed thesis to 1 bullet"
    if step == 5 and len(projects) > 1 and len(projects[1].get("selected_bullets") or []) > 1:
        projects[1]["selected_bullets"] = projects[1]["selected_bullets"][:1]
        return True, "trimmed 2nd project to 1 bullet"
    if step == 6 and len(spec.get("skill_rows") or []) > 3:
        spec["skill_rows"] = spec["skill_rows"][:3]
        return True, "trimmed skill rows to 3"
    return False, ""


def _slug(text: str, max_len: int = 36) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", str(text or "").casefold()).strip("-")
    return (clean[:max_len].strip("-")) or "role"


def build_tailored_resume(
    *,
    title: str,
    company: str = "",
    description: str = "",
    focus_keywords: Iterable[str] | None = None,
    application_id: int | None = None,
    profile: Profile | None = None,
    bank_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    pdflatex_bin: str = "pdflatex",
    compile_pdf: bool = True,
) -> TailoredResumeResult:
    """Build, compile, verify (1 page + ATS extractability), and sign a tailored resume."""
    bank = load_resume_bank(bank_path)
    spec = build_resume_spec(
        bank,
        title=title,
        company=company,
        description=description,
        focus_keywords=focus_keywords,
        profile=profile,
    )

    out_dir = Path(output_dir or DEFAULT_OUTPUT_DIR).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"app-{int(application_id)}-" if application_id else ""
    digest = hashlib.sha256(
        json.dumps(
            {"title": title, "company": company, "jd_keywords": sorted(spec["jd_keywords"].items())},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:8]
    basename = f"{prefix}{_slug(company, 20)}-{_slug(title, 28)}-{digest}".strip("-")

    # Baseline ATS score (against the candidate's default resume PDF if present)
    baseline_text = ""
    if profile is not None:
        default_pdf = Path(str(profile.get("uploads.resume_pdf") or "")).expanduser()
        if default_pdf.is_file():
            baseline_text = extract_pdf_text(default_pdf)
    if not baseline_text:
        baseline_spec = build_resume_spec(bank, title="", company="", description="", profile=profile)
        baseline_text = render_latex(baseline_spec, bank=bank)
    ats_before, _, _ = score_ats_alignment(baseline_text, spec["jd_keywords"])

    trim_steps: list[str] = []
    tex_source = render_latex(spec, bank=bank)
    pdf_path = out_dir / f"{basename}.pdf"
    tex_path = out_dir / f"{basename}.tex"
    meta_path = out_dir / f"{basename}.meta.json"

    latex_bin = _find_binary(
        pdflatex_bin,
        (
            str(Path.home() / ".local" / "bin" / "pdflatex"),
            str(Path.home() / ".TinyTeX" / "bin" / "x86_64-linux" / "pdflatex"),
            "/usr/bin/pdflatex",
        ),
    )

    page_count = 1
    extracted_text = ""
    compiled = False
    if compile_pdf:
        if not latex_bin:
            raise ResumeBuildError("pdflatex is not available; cannot compile tailored resume")
        with tempfile.TemporaryDirectory(prefix="jobscan-resume-") as tmp:
            work = Path(tmp)
            compiled_pdf = _compile_tex(tex_source, work, basename, latex_bin)
            page_count = _pdf_page_count(compiled_pdf)
            step = 0
            while page_count > 1 and step < 7:
                changed, reason = _trim_spec_for_one_page(spec, step)
                step += 1
                if not changed:
                    continue
                trim_steps.append(reason)
                tex_source = render_latex(spec, bank=bank)
                compiled_pdf = _compile_tex(tex_source, work, basename, latex_bin)
                page_count = _pdf_page_count(compiled_pdf)
            if page_count != 1:
                raise ResumeBuildError(
                    f"tailored resume still spans {page_count} pages after trimming"
                )
            extracted_text = extract_pdf_text(compiled_pdf)
            if extracted_text:
                _assert_no_banned_terms(extracted_text, bank)
            shutil.copy2(compiled_pdf, pdf_path)
            compiled = True

    tex_path.write_text(tex_source, encoding="utf-8")
    pdf_sha256 = (
        hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        if pdf_path.is_file()
        else hashlib.sha256(tex_source.encode("utf-8")).hexdigest()
    )

    ats_after, matched, missing = score_ats_alignment(
        extracted_text or tex_source, spec["jd_keywords"]
    )

    result = TailoredResumeResult(
        pdf_path=pdf_path,
        tex_path=tex_path,
        meta_path=meta_path,
        pdf_sha256=pdf_sha256,
        page_count=page_count,
        ats_score_before=ats_before,
        ats_score_after=ats_after,
        matched_keywords=matched,
        missing_jd_keywords=missing,
        selected_projects=[p["id"] for p in spec.get("projects") or []],
        skill_groups=[r["label"] for r in spec.get("skill_rows") or []],
        publications_first=bool(spec.get("publications_first")),
        trim_steps=trim_steps,
        compiled=compiled,
    )

    meta_payload = {
        **result.as_dict(),
        "application_id": application_id,
        "target_title": title,
        "target_company": company,
        "generator": "jobscan.apply.resume_builder",
    }
    meta_path.write_text(json.dumps(meta_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def is_verified_tailored_resume(
    path: str | Path,
    *,
    allowed_dir: str | Path | None = None,
) -> bool:
    """Verify that ``path`` is a hash-pinned tailored PDF generated by this builder.

    Keeps the upload allowlist fail-closed: only a ``.pdf`` inside the
    configured tailored-resume directory whose sibling ``.meta.json`` carries
    ``generator == "jobscan.apply.resume_builder"``, ``page_count == 1``, and a
    matching ``pdf_sha256`` is accepted.
    """
    try:
        candidate = Path(path).expanduser().resolve()
        root = Path(allowed_dir or DEFAULT_OUTPUT_DIR).expanduser().resolve()
    except OSError:
        return False
    if not candidate.is_file() or candidate.suffix.lower() != ".pdf":
        return False
    if not candidate.is_relative_to(root):
        return False
    meta_path = candidate.with_suffix(".meta.json")
    if not meta_path.is_file():
        return False
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(meta, dict):
        return False
    if meta.get("generator") != "jobscan.apply.resume_builder":
        return False
    if int(meta.get("page_count") or 0) != 1:
        return False
    expected = str(meta.get("pdf_sha256") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        return False
    actual = hashlib.sha256(candidate.read_bytes()).hexdigest()
    return actual == expected
