from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from .models import canonical_url, clean_text


@dataclass
class Lead:
    channel: str
    company: str
    title: str
    location: str = ""
    url: str = ""
    posted_at: str = ""
    ats_source: str = ""
    board_source: str = ""
    board: str = ""
    confidence: str = ""
    status: str = "new"
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.channel = clean_text(self.channel).lower()
        self.company = clean_text(self.company)
        self.title = clean_text(self.title)
        self.location = clean_text(self.location)
        self.url = canonical_url(self.url)
        self.posted_at = clean_text(self.posted_at)
        self.ats_source = clean_text(self.ats_source).lower()
        self.board_source = clean_text(self.board_source).lower()
        self.board = clean_text(self.board)
        self.confidence = clean_text(self.confidence)
        self.status = clean_text(self.status) or "new"

    @property
    def lead_key(self) -> str:
        raw = "|".join((self.channel, self.url, self.company.casefold(), self.title.casefold()))
        return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:24]

    def to_record(self, now: str) -> dict[str, Any]:
        return {
            "lead_key": self.lead_key,
            "channel": self.channel,
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "url": self.url,
            "posted_at": self.posted_at,
            "ats_source": self.ats_source,
            "board_source": self.board_source,
            "board": self.board,
            "status": self.status,
            "confidence": self.confidence,
            "first_seen_at": now,
            "last_seen_at": now,
            "notified_at": None,
            "raw_json": json.dumps(self.raw, ensure_ascii=False)[:20000],
        }
