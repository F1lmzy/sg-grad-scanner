from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .models import Job
from .seniority import parse_experience, title_band

SG_RE = re.compile(r"singapore|\bsgp\b|\bsg\b|\(sg\)", re.I)

NON_FULL_TIME = re.compile(
    r"\bintern(?:ship)?\b|\bco[- ]?op\b|\battachment\b|\bpart[- ]?time\b|"
    r"\bcontract(?:or)?\b|\btemporary\b|\btemp\b|\bapprentice(?:ship)?\b|"
    r"\bcasual\b|\bfixed[- ]term\b|\bfreelance\b|"
    r"attach(?:ment)?\s*(?:and|&)\s*train|train\s*(?:and|&)\s*place",
    re.I,
)

ENTRY_BAND = re.compile(
    r"\bgraduate\b|\bentry[- ]level\b|\bjunior\b|\bfresh(?:er)?\b|"
    r"\btrainee\b|\bassociate\b|\banalyst\b|\bintern(?:ship)?\b|"
    r"\bearly[- ]career\b|\bcampus\b|\buniversity\b|\b0[- ]?2\s*years?\b|"
    r"\bno\s+(?:prior\s+)?experience\b|\bnew\s+grad(?:uate)?\b",
    re.I,
)

CLOSED = re.compile(
    r"application(?:s)?\s+(?:is\s+|are\s+)?closed|"
    r"no\s+longer\s+accepting|position\s+(?:is\s+)?closed|"
    r"applications?\s+(?:have\s+)?closed|"
    r"not\s+open\s+for\s+applications|position\s+(?:has\s+)?been\s+filled",
    re.I,
)

NON_TARGET = re.compile(
    r"\b(sales|pre[- ]?sales|account\s+executive|business\s+development|"
    r"marketing|recruit(?:er|ment|ing)|talent\s+acquisition|finance|accounting|"
    r"audit|tax|legal|compliance|procurement|buyer|human\s+resources|"
    r"customer\s+success|support|research\s+associate|research\s+assistant|"
    r"postdoc(?:toral)?|research\s+fellow|professor|lecturer|private\s+bank|"
    r"banker|banking|relationship\s+manager|treasury\s+product|trading\s+operations|"
    r"operations\s+analyst|client\s+service|project\s+controls|portfolio\s+reporting|"
    r"credit\s+portfolio|consumer\s+banking|investments?)\b",
    re.I,
)

SENIOR = re.compile(
    r"\b(senior|sr\.?|principal|staff|director|head\s+of|vp|avp|svp|evp|"
    r"vice\s+president|mgr|manager|lead|architect|chief|distinguished|fellowship)\b",
    re.I,
)
SENIOR_ESCAPE = re.compile(r"\b(junior|graduate|entry|trainee|intern)\b", re.I)

MARKETS = (
    r"\btrad(?:ing|er|ers)\b|"
    r"\bcurrenc(?:y|ies)\b|\bcommodit(?:y|ies)\b|"
    r"\bequit(?:y|ies)\b|fixed\s+income|\btreasury\b"
)
DOMAIN = re.compile(
    r"software|engineer|developer|machine\s+learning|\bml\b|\bai\b|"
    r"data\s+scien|quant|robotic|electrical|embedded|firmware|"
    r"full\s*-?\s*stack|backend|platform|infrastructure|devops|reliability|"
    r"analytics|research\s+scientist|computer\s+vision|cloud|network|security|"
    r"systems?|" + MARKETS,
    re.I,
)


@dataclass(frozen=True)
class Verdict:
    eligible: bool
    reason: str
    singapore: bool
    full_time: bool
    entry_band: bool
    target_domain: bool
    confidence: str = ""
    evidence_quote: str = ""
    evidence_hash: str = ""
    experience_min_years: float | None = None
    experience_max_years: float | None = None


def _evidence_hash(quote: str) -> str:
    return hashlib.sha256((quote or "").encode("utf-8", "replace")).hexdigest()


def _verdict(
    eligible: bool,
    reason: str,
    singapore: bool,
    full_time: bool,
    entry_band: bool,
    target: bool,
    *,
    confidence: str = "",
    evidence_quote: str = "",
    experience_min: float | None = None,
    experience_max: float | None = None,
) -> Verdict:
    return Verdict(
        eligible=eligible,
        reason=reason,
        singapore=singapore,
        full_time=full_time,
        entry_band=entry_band,
        target_domain=target,
        confidence=confidence,
        evidence_quote=evidence_quote,
        evidence_hash=_evidence_hash(evidence_quote),
        experience_min_years=experience_min,
        experience_max_years=experience_max,
    )


def evaluate(job: Job) -> Verdict:
    """Evaluate a posting against the user's hard gates and entry evidence.

    Hard gates are title/location/type decided.  A job description can then
    *admit* a role that carries no entry-band word, but only when it states an
    entry-level band and no floor of three or more years.  Refusal is the
    default; the evidence quote and its hash are stored for audit.
    """
    hay = f"{job.title} {job.location} {job.employment_type}"
    singapore = bool(SG_RE.search(job.location) or SG_RE.search(job.title))
    full_time = not bool(NON_FULL_TIME.search(hay))
    target = bool(DOMAIN.search(job.title))
    band, _band_match = title_band(job.title)
    experience = parse_experience(job.description)
    senior = bool(SENIOR.search(job.title)) and not bool(SENIOR_ESCAPE.search(job.title))

    if CLOSED.search(job.title):
        return _verdict(False, "closed_listing", bool(SG_RE.search(job.location)),
                        not bool(NON_FULL_TIME.search(hay)), band != "none", target,
                        confidence="closed")
    if not singapore:
        return _verdict(False, "not_singapore", False, full_time, band != "none", target,
                        confidence="not_singapore")
    if NON_TARGET.search(job.title):
        return _verdict(False, "non_target_title", singapore, full_time, band != "none",
                        target, confidence="non_target_title")
    if not full_time:
        return _verdict(False, "non_full_time", singapore, False, band != "none", target,
                        confidence="non_full_time")
    if senior:
        return _verdict(False, "senior", singapore, full_time, band != "none", target,
                        confidence="senior")
    if not target:
        return _verdict(False, "non_target_domain", singapore, full_time, band != "none",
                        False, confidence="non_target_domain")

    if experience.is_rejected:
        return _verdict(
            False, "experience_floor", singapore, full_time, band != "none", target,
            confidence="rejected_experience",
            evidence_quote=experience.quote,
            experience_min=experience.min_years,
            experience_max=experience.max_years,
        )

    if band == "explicit":
        return _verdict(True, "eligible", singapore, full_time, True, target,
                        confidence="confirmed_title",
                        experience_min=experience.min_years,
                        experience_max=experience.max_years)
    if experience.confidence == "confirmed":
        return _verdict(True, "eligible", singapore, full_time, True, target,
                        confidence="confirmed_jd",
                        evidence_quote=experience.quote,
                        experience_min=experience.min_years,
                        experience_max=experience.max_years)
    if experience.confidence == "likely":
        return _verdict(False, "entry_band_likely", singapore, full_time, True, target,
                        confidence="likely_jd",
                        evidence_quote=experience.quote,
                        experience_min=experience.min_years,
                        experience_max=experience.max_years)
    if band == "likely":
        return _verdict(False, "entry_band_likely", singapore, full_time, True, target,
                        confidence="likely_title")
    return _verdict(False, "entry_band_unconfirmed", singapore, full_time, False, target,
                    confidence="unconfirmed")

def looks_target(job: Job) -> bool:
    """Cheap pre-detail filter: keep SG or domain-relevant postings."""
    return bool(SG_RE.search(job.location) or SG_RE.search(job.title)) and bool(
        DOMAIN.search(job.title)
    )
