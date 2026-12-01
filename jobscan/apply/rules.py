"""Deterministic label-to-profile mapping.

The LLM is a fallback, not the source of truth.  This module resolves the
common application fields from ``application_config.json`` and records where
each answer came from so a reviewer can audit it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .profile import Profile, ProfileError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RULES = ROOT / "config" / "answer_rules.json"

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^a-z0-9+#./ -]+")
_REQUIRED = re.compile(r"\b(?:required|mandatory)\b|\*", re.I)
_YES = {"yes", "y", "true", "1", "i do", "i have", "agree", "accept"}
_NO = {"no", "n", "false", "0", "i do not", "i have not", "disagree", "decline"}

SENSITIVE_RE = re.compile(
    r"password|passwd|social security|ssn|national id|nric|passport|"
    r"bank account|routing|credit card|security code|verification code",
    re.I,
)


def normalize_label(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = _REQUIRED.sub(" ", text)
    text = text.casefold()
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip(" .:-")


def _normalize_choice(value: Any) -> str:
    return _WS.sub(" ", str(value or "").casefold().strip(" .:-"))


def choose_option(options: Iterable[Any], desired: Any) -> str | None:
    """Pick one option from a select/dropdown, or None when ambiguous."""
    desired_text = _normalize_choice(desired)
    if not desired_text:
        return None
    cleaned = [str(option).strip() for option in options if str(option).strip()]
    if not cleaned:
        return str(desired)
    normalized = [(_normalize_choice(option), option) for option in cleaned]
    for norm, original in normalized:
        if norm == desired_text:
            return original
    # yes/no aliases
    if desired_text in _YES:
        for norm, original in normalized:
            if norm in _YES:
                return original
    if desired_text in _NO:
        for norm, original in normalized:
            if norm in _NO:
                return original
    # unique containment, e.g. "Singapore" -> "Singapore (SG)"
    contains = [original for norm, original in normalized if desired_text in norm or norm in desired_text]
    if len(contains) == 1:
        return contains[0]
    # token overlap, ignoring stopwords so "Bachelor of ..." never matches "Doctor of Philosophy"
    stopwords = {"of", "in", "the", "and", "for", "a", "an", "to", "or", "with", "at", "by"}
    desired_tokens = {tok for tok in desired_text.split() if tok not in stopwords}
    scored: list[tuple[int, str]] = []
    for norm, original in normalized:
        tokens = {tok for tok in norm.split() if tok not in stopwords}
        score = len(desired_tokens & tokens)
        if score:
            scored.append((score, original))
    if scored:
        top = max(score for score, _ in scored)
        winners = [original for score, original in scored if score == top]
        if len(winners) == 1:
            return winners[0]
    return None


@dataclass
class MappedAnswer:
    field: dict[str, Any]
    value: Any
    value_source: str
    confidence: float
    profile_path: str = ""
    sensitive: bool = False

    @property
    def label(self) -> str:
        return str(self.field.get("label") or self.field.get("name") or "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "field_id": self.field.get("id") or self.field.get("name"),
            "value": self.value,
            "value_source": self.value_source,
            "confidence": self.confidence,
            "profile_path": self.profile_path,
            "sensitive": self.sensitive,
        }


@dataclass
class MappingResult:
    answers: list[MappedAnswer] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def readiness(self) -> float:
        total = len(self.answers) + len(self.missing)
        if total == 0:
            return 1.0
        return round(len(self.answers) / total, 4)

    def as_dict(self) -> dict[str, Any]:
        return {
            "answers": [answer.as_dict() for answer in self.answers],
            "missing": self.missing,
            "unresolved": self.unresolved,
            "skipped": self.skipped,
            "readiness": self.readiness,
        }


def _load_rule_file(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or DEFAULT_RULES
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rules = payload.get("rules") if isinstance(payload, dict) else payload
    if not isinstance(rules, list):
        return []
    out = []
    for rule in rules:
        if not isinstance(rule, dict) or not rule.get("match") or not rule.get("value"):
            continue
        try:
            pattern = re.compile(str(rule["match"]), re.I)
        except re.error:
            continue
        out.append({**rule, "_regex": pattern})
    return out


class AnswerMapper:
    def __init__(self, profile: Profile, rules_path: str | Path | None = None):
        self.profile = profile
        self.rules_path = Path(rules_path) if rules_path else DEFAULT_RULES
        self.rules = _load_rule_file(self.rules_path)

    # -- public --------------------------------------------------------
    def map_form(
        self,
        fields: Iterable[dict[str, Any]],
        *,
        title: str = "",
        description: str = "",
        company: str = "",
        applied_before: bool | None = None,
    ) -> MappingResult:
        result = MappingResult()
        for raw in fields:
            if not isinstance(raw, dict):
                continue
            field = dict(raw)
            label = str(field.get("label") or field.get("name") or field.get("ph") or "").strip()
            if not label:
                if field.get("req"):
                    result.missing.append(str(field.get("id") or field.get("name") or "unlabelled"))
                continue
            if SENSITIVE_RE.search(label):
                result.skipped.append(label)
                if field.get("req"):
                    result.missing.append(label)
                continue
            answer = self.map_field(
                field,
                title=title,
                description=description,
                company=company,
                applied_before=applied_before,
            )
            if answer is None:
                result.unresolved.append(label)
                if field.get("req"):
                    result.missing.append(label)
            else:
                result.answers.append(answer)
        return result

    def map_field(
        self,
        field: dict[str, Any],
        *,
        title: str = "",
        description: str = "",
        company: str = "",
        applied_before: bool | None = None,
    ) -> MappedAnswer | None:
        label = str(field.get("label") or field.get("name") or field.get("ph") or "").strip()
        normalized = normalize_label(label)
        if not normalized:
            return None

        override = self._override(field, normalized)
        if override is not None:
            value = override[0]
            if field.get("options") or str(field.get("tag") or "").lower() == "select":
                value = choose_option(field.get("options") or [], value)
            return self._answer(field, value, "override", 1.0, override[1])

        special = self._special(
            field, normalized, title, description, company, applied_before,
        )
        if special is not None:
            return special

        for rule in self.rules:
            if not rule["_regex"].search(normalized):
                continue
            value = self.profile.get(str(rule["value"]))
            if value in (None, "", [], {}):
                continue
            answer = self._coerce(field, value, rule.get("kind") or "text")
            if answer is not None:
                return self._answer(
                    field, answer, "rule", float(rule.get("confidence", 0.9)),
                    str(rule["value"]),
                )

        return self._fallback(field, normalized)

    # -- overrides -----------------------------------------------------
    def _override(self, field: dict[str, Any], normalized: str) -> tuple[Any, str] | None:
        matches = [
            (key, value)
            for key, value in self.profile.field_overrides.items()
            if normalize_label(key) == normalized
        ]
        if not matches:
            return None
        if field.get("options") or str(field.get("tag") or "").lower() == "select":
            for key, value in matches:
                if choose_option(field.get("options") or [], value) is not None:
                    return value, f"field_overrides.{key}"
        key, value = matches[0]
        return value, f"field_overrides.{key}"

    # -- special dynamic rules ----------------------------------------
    def _special(
        self,
        field: dict[str, Any],
        label: str,
        title: str,
        description: str,
        company: str,
        applied_before: bool | None,
    ) -> MappedAnswer | None:
        profile = self.profile

        if re.search(r"\b(?:resume|cv|curriculum vitae)\b", label):
            path = profile.select_resume(title, description)
            if path and profile.is_approved_upload(path):
                return self._answer(field, str(path), "derived", 0.98, "uploads.resume_pdf")
            return None

        if re.search(r"\btranscript\b", label):
            path = profile.transcript_path()
            if path and profile.is_approved_upload(path):
                return self._answer(field, str(path), "derived", 0.98, "uploads.transcript_pdf")
            return None

        if re.search(r"\bcover letter\b", label):
            text = build_cover_letter(profile, title, description, company)
            if text:
                return self._answer(field, text, "derived", 0.9, "cover_letter.body_template")
            return None

        if re.search(r"salary|compensation|expected pay|pay expectation|remuneration", label):
            policy = str(profile.get("salary.expectations_policy") or "").strip()
            if policy and policy.casefold() not in {"open", "negotiable"}:
                value = profile.get("salary.expected_monthly_sgd")
                if value not in (None, ""):
                    return self._answer(field, value, "derived", 0.8, "salary.expected_monthly_sgd")
            # "Open" is an acceptable text answer, but never a numeric salary.
            answer = self._coerce(field, "Open", "text")
            if answer is not None and not _looks_numeric_field(field):
                return self._answer(field, answer, "derived", 0.7, "salary.expectations_policy")
            return None

        if re.search(r"years?.*(?:experience|exp).*?(?:with|in|using)\s+([a-z0-9+#.]+)", label):
            match = re.search(r"(?:with|in|using)\s+([a-z0-9+#.]+)", label)
            if match:
                tech = match.group(1)
                years = _years_for(profile, tech)
                if years:
                    return self._answer(field, years, "derived", 0.9, f"experience_years.{tech}")

        if re.search(r"applied (?:to|for|with) (?:us|this company|our company) before", label):
            if applied_before is not None:
                return self._answer(field, "Yes" if applied_before else "No", "derived", 0.95, "application history")
            default = profile.get("screening_defaults.applied_before")
            if default:
                return self._answer(field, default, "rule", 0.8, "screening_defaults.applied_before")

        if re.search(r"how did you (?:hear|find out)|source of (?:this )?application", label):
            value = profile.get("standard_answers.how_did_you_hear")
            if value:
                return self._answer(field, value, "rule", 0.8, "standard_answers.how_did_you_hear")

        if re.search(r"family|relative", label) and re.search(r"work|employ|company", label):
            value = profile.get("screening_defaults.family_members_at_company")
            if value:
                return self._answer(field, value, "rule", 0.95, "screening_defaults.family_members_at_company")

        if re.search(r"\b(?:pdpa|data protection notice|privacy notice|consent|privacy|terms|declaration|agree)\b", label):
            value = profile.get("consents.terms_and_privacy")
            if value is not None:
                return self._answer(field, "Yes" if value else "No", "rule", 0.9, "consents.terms_and_privacy")

        if re.search(r"notice period|\bnotice\b(?!.*(?:data protection|privacy|pdpa))", label):
            value = profile.get("availability.notice_period_days") or profile.get("standard_answers.notice_period")
            if value:
                return self._answer(field, value, "rule", 0.85, "availability.notice_period_days")

        if re.search(r"earliest (?:start|availability)|available (?:to )?start", label):
            value = profile.get("availability.earliest_start_date")
            if value:
                return self._answer(field, value, "rule", 0.85, "availability.earliest_start_date")

        if re.search(r"gender|ethnicity|race|disability|veteran|self.identif", label):
            value = profile.get("self_identification.policy")
            if value:
                return self._answer(field, value, "rule", 0.75, "self_identification.policy")

        if re.search(r"background check|background screening", label):
            value = profile.get("consents.background_check")
            if value is not None:
                return self._answer(field, "Yes" if value else "No", "rule", 0.9, "consents.background_check")

        if re.search(r"criminal|conviction|offence|offense", label):
            value = profile.get("consents.criminal_record_declaration")
            if value:
                return self._answer(field, value, "rule", 0.9, "consents.criminal_record_declaration")

        return None

    # -- coercion / fallback ------------------------------------------
    def _coerce(self, field: dict[str, Any], value: Any, kind: str) -> Any | None:
        options = field.get("options") or []
        tag = str(field.get("tag") or "").lower()
        ftype = str(field.get("type") or "").lower()
        if kind == "choice" or options or tag == "select":
            return choose_option(options, value)
        if kind == "bool" or ftype in {"checkbox", "radio"}:
            text = _normalize_choice(value)
            if text in _YES:
                return True
            if text in _NO:
                return False
            return choose_option(options, value)
        if isinstance(value, (list, tuple)):
            return ", ".join(str(item) for item in value if str(item).strip())
        return str(value)

    def _fallback(self, field: dict[str, Any], label: str) -> MappedAnswer | None:
        # Generic fields that are safe to derive without a specific rule.
        if re.fullmatch(r"(?:full |legal )?name", label):
            return self._answer(field, self.profile.get("identity.legal_name"), "rule", 0.85, "identity.legal_name")
        if re.fullmatch(r"(?:given|first) name", label):
            return self._answer(field, self.profile.get("identity.first_name"), "rule", 0.95, "identity.first_name")
        if re.fullmatch(r"(?:family|last|surname) name", label):
            return self._answer(field, self.profile.get("identity.last_name"), "rule", 0.95, "identity.last_name")
        if "email" in label:
            path = "contact.alt_email" if re.search(r"alternate|other|secondary", label) else "contact.email"
            return self._answer(field, self.profile.get(path), "rule", 0.9, path)
        if re.search(r"phone|mobile|contact number", label):
            return self._answer(field, self.profile.get("contact.phone_digits_only"), "rule", 0.9, "contact.phone_digits_only")
        if re.search(r"country", label):
            return self._answer(field, self.profile.get("address.country"), "rule", 0.8, "address.country")
        if re.search(r"city|town", label):
            return self._answer(field, self.profile.get("address.city"), "rule", 0.8, "address.city")
        if re.search(r"postal|zip", label):
            return self._answer(field, self.profile.get("address.postal_code"), "rule", 0.85, "address.postal_code")
        if re.search(r"linkedin", label):
            return self._answer(field, self.profile.get("contact.linkedin_url") or self.profile.get("links.linkedin"), "rule", 0.9, "contact.linkedin_url")
        if re.search(r"github", label):
            return self._answer(field, self.profile.get("contact.github_url") or self.profile.get("links.github"), "rule", 0.9, "contact.github_url")
        if re.search(r"portfolio|website|personal site", label):
            return self._answer(field, self.profile.get("links.portfolio"), "rule", 0.7, "links.portfolio")
        return None

    def _answer(
        self,
        field: dict[str, Any],
        value: Any,
        source: str,
        confidence: float,
        path: str = "",
    ) -> MappedAnswer | None:
        if value in (None, "", [], {}):
            return None
        if isinstance(value, str) and "[" in value and "]" in value:
            return None
        return MappedAnswer(
            field=field,
            value=value,
            value_source=source,
            confidence=confidence,
            profile_path=path,
            sensitive=bool(SENSITIVE_RE.search(str(field.get("label") or ""))),
        )


def _years_for(profile: Profile, technology: str) -> str | None:
    tech = technology.strip().casefold()
    raw = profile.get("experience_years") or {}
    if not isinstance(raw, dict):
        return None
    for key, value in raw.items():
        if str(key).casefold() == tech:
            return str(value)
    for key, value in raw.items():
        if tech in str(key).casefold() or str(key).casefold() in tech:
            return str(value)
    return None


def _looks_numeric_field(field: dict[str, Any]) -> bool:
    ftype = str(field.get("type") or "").lower()
    return ftype in {"number", "tel"} or bool(re.search(r"salary|amount|number", str(field.get("name") or ""), re.I))


def build_cover_letter(
    profile: Profile, title: str = "", description: str = "", company: str = "",
) -> str | None:
    """Fill the role/company placeholders and drop unresolved optional hooks.

    The optional company-hook paragraph is removed rather than sent with a
    bracket placeholder.  A letter that still contains brackets is refused.
    """
    template = str(profile.get("cover_letter.body_template") or "").strip()
    if not template:
        return None
    company = str(company or profile.get("company") or profile.get("company_name") or "").strip()
    role = str(title or "").strip()
    text = template.replace("[Role]", role or "the advertised role")
    text = text.replace("[Company]", company or "your organisation")
    # Drop any paragraph that still contains an unresolved bracket (the hook).
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    kept = [part for part in paragraphs if "[" not in part and "]" not in part]
    text = "\n\n".join(kept).strip()
    if not text or "[" in text or "]" in text:
        return None
    if "—" in text or "–" in text:
        text = text.replace("—", "-").replace("–", "-")
    max_words = int(profile.get("cover_letter.max_words") or 0) if str(profile.get("cover_letter.max_words") or "").isdigit() else 0
    if max_words and len(text.split()) > max_words:
        return None
    return text
