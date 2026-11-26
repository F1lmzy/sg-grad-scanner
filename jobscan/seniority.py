from __future__ import annotations

import re
from dataclasses import dataclass

from .normalize import strip_html

_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")

_REQUIREMENT_HEADING = re.compile(
    r"^\s*(?:requirements?|qualifications?|who\s+you\s+are|what\s+you(?:'|’)ll\s+bring|"
    r"what\s+you\s+bring|minimum(?:\s+requirements?)?|must[\s-]+have|about\s+you|"
    r"your\s+experience|experience\s+required|skills?\s+(?:and|&)\s+experience)\s*:?\s*$",
    re.I,
)
_PREFERRED_HEADING = re.compile(
    r"^\s*(?:preferred(?:\s+qualifications?)?|nice[\s-]+to[\s-]+have|bonus|plus|"
    r"desirable|good[\s-]+to[\s-]+have|added\s+advantage)\s*:?\s*$",
    re.I,
)
_OTHER_HEADING = re.compile(
    r"^\s*(?:about\s+(?:us|the\s+team|the\s+company)|benefits?|what\s+we\s+offer|"
    r"responsibilities|what\s+you(?:'|’)ll\s+do|the\s+role|role\s+overview|"
    r"why\s+join|perks|compensation)\s*:?\s*$",
    re.I,
)

_RANGE = re.compile(
    r"(?<!\d)(\d{1,2})\s*(?:-|–|—|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)",
    re.I,
)
_PLUS = re.compile(r"(?<!\d)(\d{1,2})\s*\+\s*(?:years?|yrs?)", re.I)
_AT_LEAST = re.compile(
    r"(?:at\s+least|minimum(?:\s+of)?|min\.?|more\s+than)\s*(\d{1,2})\s*"
    r"(?:years?|yrs?)",
    re.I,
)
_BARE = re.compile(
    r"(?<!\d)(\d{1,2})\s*(?:years?|yrs?)\s+(?:of\s+)?"
    r"(?:relevant\s+|professional\s+|working\s+|industry\s+|hands[\s-]+on\s+)?"
    r"(?:experience|exp\b)",
    re.I,
)
_NO_EXPERIENCE = re.compile(
    r"\b(?:no|without)\s+(?:prior\s+|relevant\s+|professional\s+)?"
    r"(?:work\s+)?experience(?:\s+(?:is\s+)?(?:required|necessary))?",
    re.I,
)
_FRESH_GRAD = re.compile(
    r"\b(?:fresh|new|recent)\s+grad(?:uate)?s?\b|"
    r"\bentry[\s-]?level\b|"
    r"\b(?:final\s+year|penultimate)\s+(?:student|undergraduate)s?\b",
    re.I,
)
_YEARS_CONTEXT = re.compile(r"experience|exp\b|working|professional|relevant|industry", re.I)


@dataclass(frozen=True)
class ExperienceEvidence:
    min_years: float | None = None
    max_years: float | None = None
    quote: str = ""
    kind: str = "unknown"
    confidence: str = "unknown"  # confirmed | likely | rejected | unknown

    @property
    def is_entry(self) -> bool:
        return self.confidence in {"confirmed", "likely"}

    @property
    def is_rejected(self) -> bool:
        return self.confidence == "rejected"


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind(".", 0, start), text.rfind("\n", 0, start))
    right_candidates = [i for i in (text.find(".", end), text.find("\n", end)) if i >= 0]
    right = min(right_candidates) if right_candidates else len(text)
    quote = text[left + 1:right + 1].strip()
    return re.sub(r"\s+", " ", quote)[:240]


def _requirement_text(description: str) -> str:
    """Keep requirement-like sections and drop preferred/benefits sections.

    Job descriptions vary wildly, so if no headings are found we keep the first
    ~70% of the body: requirements almost always precede the preferred list.
    """
    lines = (description or "").splitlines()
    relevant: list[str] = []
    mode = "unknown"
    saw_heading = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if _PREFERRED_HEADING.match(stripped):
            mode = "preferred"
            saw_heading = True
            continue
        if _REQUIREMENT_HEADING.match(stripped):
            mode = "requirements"
            saw_heading = True
            continue
        if _OTHER_HEADING.match(stripped):
            mode = "other"
            saw_heading = True
            continue
        if mode in {"requirements", "unknown"}:
            relevant.append(stripped)
    text = "\n".join(relevant)
    if not saw_heading:
        text = text[: max(200, int(len(text) * 0.7))]
    return text


def parse_experience(description: str) -> ExperienceEvidence:
    """Extract the strongest years-of-experience evidence from a JD.

    Refusal is the default: only text in requirement-like sections counts, and
    a stated floor of three or more years always wins over a graduate keyword.
    """
    text = _requirement_text(strip_html(description or ""))
    if not text:
        return ExperienceEvidence()

    candidates: list[tuple[float, float | None, str, str]] = []
    spans: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(start < other_end and end > other_start for other_start, other_end in spans)

    for match in _RANGE.finditer(text):
        low, high = int(match.group(1)), int(match.group(2))
        if low <= high <= 20:
            spans.append((match.start(), match.end()))
            candidates.append((float(low), float(high), "range",
                               _sentence_around(text, match.start(), match.end())))
    for match in _PLUS.finditer(text):
        low = int(match.group(1))
        if low <= 20:
            spans.append((match.start(), match.end()))
            candidates.append((float(low), None, "plus",
                               _sentence_around(text, match.start(), match.end())))
    for match in _AT_LEAST.finditer(text):
        low = int(match.group(1))
        if low <= 20:
            spans.append((match.start(), match.end()))
            candidates.append((float(low), None, "at_least",
                               _sentence_around(text, match.start(), match.end())))
    for match in _BARE.finditer(text):
        low = int(match.group(1))
        if low <= 20 and not overlaps(match.start(), match.end()):
            candidates.append((float(low), float(low), "bare",
                               _sentence_around(text, match.start(), match.end())))

    filtered: list[tuple[float, float | None, str, str]] = []
    for low, high, kind, quote in candidates:
        if kind == "bare" and not _YEARS_CONTEXT.search(quote):
            continue
        filtered.append((low, high, kind, quote))

    no_experience = _NO_EXPERIENCE.search(text)
    fresh_grad = _FRESH_GRAD.search(text)

    if filtered:
        # A stated floor is authoritative. Use the highest floor found: a JD
        # that says "2 years" in one bullet and "5+ years" in another is not an
        # entry-level role.
        floor = max(low for low, _, _, _ in filtered)
        floors = [item for item in filtered if item[0] == floor]
        low, high, kind, quote = floors[0]
        if floor >= 3:
            return ExperienceEvidence(low, high, quote, kind, "rejected")
        if floor == 0:
            if high is None or high <= 2:
                return ExperienceEvidence(low, high, quote, kind, "confirmed")
            return ExperienceEvidence(low, high, quote, kind, "likely")
        if high is not None and high <= 2:
            return ExperienceEvidence(low, high, quote, kind, "confirmed")
        # 1-3, 1-5, 2+ etc. are not safe to admit automatically; they are
        # review-tier leads, not confirmed entry-level roles.
        return ExperienceEvidence(low, high, quote, kind, "likely")

    if no_experience:
        quote = _sentence_around(text, no_experience.start(), no_experience.end())
        return ExperienceEvidence(0.0, None, quote, "no_experience", "confirmed")
    if fresh_grad:
        quote = _sentence_around(text, fresh_grad.start(), fresh_grad.end())
        return ExperienceEvidence(0.0, 2.0, quote, "fresh_grad", "confirmed")
    return ExperienceEvidence()


_TITLE_EXPLICIT = re.compile(
    r"\b(?:fresh|new|recent)\s+grad(?:uate)?s?\b|"
    r"\bgraduate(?:\s+(?:programme?|scheme|talent|associate|engineer|developer|analyst))?\b|"
    r"\bjunior\b|\bentry[\s-]?level\b|\btrainee\b|\bfresher\b|"
    r"\bearly[\s-]?career\b|\bcampus\b|\buniversity\s+grad(?:uate)?\b|"
    r"\bmanagement\s+associate\b|\bgraduate\s+associate\b|"
    r"\bassociate\s+(?:software|data|ml|ai|engineer|developer|technology)\b|"
    r"\btechnology\s+analyst\b|\banalyst\s+programmer\b|\bprogrammer\s+analyst\b|"
    r"\bcareer\s+start\b|\baspire\b|\bhealthtech\s+associate\b|"
    r"\bnucleus\s+graduate\b|"
    r"\bengineer\s*(?:i|1)\b|\b(?:software|data|ml|ai|cloud|backend|frontend)\s+engineer\s*(?:i|1)\b|"
    r"#\s*eg\b|"
    r"\b0\s*(?:-|–|—|to)\s*[1-3]\s*years?\b",
    re.I,
)
_TITLE_LIKELY = re.compile(
    r"\b(?:analyst|associate|programmer|developer)\b", re.I
)


_TITLE_LATER_LEVEL = re.compile(
    r"\b(?:associate\s+)?engineer\s*(?:ii|iii|iv|2|3|4|5)\b", re.I
)


def title_band(title: str) -> tuple[str, str]:
    """Return (band, matched_text) where band is explicit/likely/none."""
    text = title or ""
    later = _TITLE_LATER_LEVEL.search(text)
    if later:
        return "likely", later.group(0)
    match = _TITLE_EXPLICIT.search(text)
    if match:
        return "explicit", match.group(0)
    match = _TITLE_LIKELY.search(text)
    if match:
        return "likely", match.group(0)
    return "none", ""
