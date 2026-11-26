"""Portal registry: classify a posting, derive its apply URL, and describe
how its confirmation page should look.

Profiles are data in ``config/portals.json``.  Adding a new ATS is normally a
config change, not a new code path.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .urls import url_origin

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PORTALS = ROOT / "config" / "portals.json"

GENERIC = {
    "name": "generic",
    "match": [],
    "sources": ["custom_html"],
    "family": "generic",
    "strategy": "generic_form",
    "apply_url": "{url}",
    "fingerprints": [],
    "requires_account": False,
    "iframe": False,
    "submit_labels": ["Submit application", "Submit", "Apply"],
    "confirmation": {
        "text_patterns": [
            "thank you for applying",
            "application (?:has been |was )?(?:received|submitted)",
            "we have received your application",
        ],
        "url_patterns": ["confirmation", "thank", "success"],
    },
    "quirks": [],
}


@dataclass(frozen=True)
class PortalProfile:
    name: str
    match: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    family: str = "generic"
    strategy: str = "generic_form"
    apply_url_template: str = "{url}"
    fingerprints: tuple[str, ...] = ()
    requires_account: bool = False
    iframe: bool = False
    submit_labels: tuple[str, ...] = ()
    confirmation_text: tuple[str, ...] = ()
    confirmation_urls: tuple[str, ...] = ()
    confirmation_hosts: tuple[str, ...] = ()
    quirks: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def apply_url(self, url: str) -> str:
        template = self.apply_url_template or "{url}"
        target = template.replace("{url}", str(url or "").rstrip("/"))
        # Do not append a suffix twice (e.g. a URL that already ends in /apply).
        if target != url and target.endswith("/apply") and str(url).rstrip("/").endswith("/apply"):
            target = str(url)
        return target

    def confirmation_matches(self, final_url: str, text: str) -> bool:
        text_value = str(text or "")
        url_value = str(final_url or "")
        if self.confirmation_text:
            if not any(re.search(pattern, text_value, re.I) for pattern in self.confirmation_text):
                return False
        if self.confirmation_urls:
            if not any(re.search(pattern, url_value, re.I) for pattern in self.confirmation_urls):
                # URL patterns are advisory when explicit confirmation text exists.
                if not self.confirmation_text:
                    return False
        if self.confirmation_hosts:
            host = urllib.parse.urlsplit(url_value).hostname or ""
            if not any(
                host == allowed or host.endswith("." + allowed)
                for allowed in self.confirmation_hosts
            ):
                return False
        return True


def _profile_from_dict(payload: dict[str, Any]) -> PortalProfile:
    confirmation = payload.get("confirmation") or {}
    if not isinstance(confirmation, dict):
        confirmation = {}
    return PortalProfile(
        name=str(payload.get("name") or "generic"),
        match=tuple(str(item) for item in payload.get("match") or []),
        sources=tuple(str(item).lower() for item in payload.get("sources") or []),
        family=str(payload.get("family") or "generic"),
        strategy=str(payload.get("strategy") or "generic_form"),
        apply_url_template=str(payload.get("apply_url") or "{url}"),
        fingerprints=tuple(str(item) for item in payload.get("fingerprints") or []),
        requires_account=bool(payload.get("requires_account")),
        iframe=bool(payload.get("iframe")),
        submit_labels=tuple(str(item) for item in payload.get("submit_labels") or []),
        confirmation_text=tuple(
            str(item) for item in confirmation.get("text_patterns") or []
        ),
        confirmation_urls=tuple(
            str(item) for item in confirmation.get("url_patterns") or []
        ),
        confirmation_hosts=tuple(
            str(item) for item in confirmation.get("allowed_hosts") or []
        ),
        quirks=tuple(str(item) for item in payload.get("quirks") or []),
        raw=payload,
    )


class PortalRegistry:
    def __init__(self, profiles: Iterable[PortalProfile]):
        self.profiles = list(profiles)
        self.generic = _profile_from_dict(GENERIC)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "PortalRegistry":
        target = Path(path or DEFAULT_PORTALS)
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            payload = {}
        rows = payload.get("portals") if isinstance(payload, dict) else payload
        profiles = []
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    profiles.append(_profile_from_dict(row))
        return cls(profiles)

    def match(self, url: str, source: str = "") -> PortalProfile:
        host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
        source_key = str(source or "").strip().lower()
        for profile in self.profiles:
            if source_key and source_key in profile.sources:
                return profile
        for profile in self.profiles:
            for pattern in profile.match:
                try:
                    if host and re.search(pattern, host, re.I):
                        return profile
                except re.error:
                    continue
        return self.generic

    def by_name(self, name: str) -> PortalProfile | None:
        for profile in self.profiles:
            if profile.name == name:
                return profile
        return None

    def confirmation_allowed_origin(
        self, profile: PortalProfile, job_url: str, final_url: str,
    ) -> bool:
        if not profile.confirmation_hosts:
            return url_origin(job_url) == url_origin(final_url)
        host = urllib.parse.urlsplit(str(final_url or "")).hostname or ""
        return any(
            host == allowed or host.endswith("." + allowed)
            for allowed in profile.confirmation_hosts
        )


def default_registry() -> PortalRegistry:
    return PortalRegistry.load()
