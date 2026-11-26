from __future__ import annotations

import xml.etree.ElementTree as ET

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def _text(node, tag: str) -> str:
    found = node.find(tag)
    return clean_text(found.text if found is not None else "")


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://{slug}.jobs.personio.com/xml"
    response = client.get(url, accept="application/xml, text/xml, */*")
    if not response.ok:
        return fail(spec, f"personio {slug}: {response.error or response.status}")
    try:
        root = ET.fromstring(response.text)
    except ET.ParseError as exc:
        return fail(spec, f"personio {slug}: invalid XML: {exc}")
    jobs = []
    for node in root.findall(".//position"):
        jid = _text(node, "id")
        if not jid:
            continue
        desc = " ".join(
            _text(child, "value")
            for child in node.findall("./jobDescriptions/jobDescription")
        )
        jobs.append(Job(
            source="personio",
            board=slug,
            external_id=jid,
            company=spec.company,
            title=_text(node, "name"),
            location=_text(node, "office"),
            url=f"https://{slug}.jobs.personio.com/job/{jid}",
            description=strip_html(desc),
            posted_at=_text(node, "createdAt")[:10],
            employment_type=_text(node, "employmentType"),
            raw={"id": jid, "department": _text(node, "department")},
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
