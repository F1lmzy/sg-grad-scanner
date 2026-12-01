#!/usr/bin/env python3
"""Convert careers_registry.json into the typed config/companies.json.

The old registry stored a freeform ``portal`` string.  This tool maps every
entry to (adapter, board, params).  Entries whose adapter does not exist yet stay
in the config as disabled, with an explicit reason, so coverage is auditable.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "careers_registry.json"
OUT = ROOT / "config" / "companies.json"

WORKDAY_KNOWN = {
    # host -> (site, reason/alias)
    "accenture.wd103.myworkdayjobs.com": "AccentureCareers",
    "alcon.wd5.myworkdayjobs.com": "careers_alcon",
    "asml.wd3.myworkdayjobs.com": "ASML",
    "ghr.wd1.myworkdayjobs.com": "lateral-apac",
    "citi.wd5.myworkdayjobs.com": "2",
    "globalhr.wd5.myworkdayjobs.com": "REC_RTX_Ext_Gateway",
    "dbs.wd3.myworkdayjobs.com": "DBS_Careers",
    "db.wd3.myworkdayjobs.com": "DBWebsite",
    "dxctechnology.wd1.myworkdayjobs.com": "DXCJobs",
    "equinix.wd1.myworkdayjobs.com": "External",
    "flextronics.wd1.myworkdayjobs.com": "Careers",
    "gsk.wd5.myworkdayjobs.com": "GSKCareers",
    "gunvor.wd3.myworkdayjobs.com": "Gunvor_Careers",
    "harbourvest.wd5.myworkdayjobs.com": "HVP",
    "jci.wd5.myworkdayjobs.com": "JCI",
    "keppel.wd3.myworkdayjobs.com": "KeppelCareers",
    "kla.wd1.myworkdayjobs.com": "Search",
    "lonza.wd3.myworkdayjobs.com": "Lonza_Careers",
    "marinabaysands.wd102.myworkdayjobs.com": "External",
    "ntu.wd3.myworkdayjobs.com": "Careers",
    "ocbc.wd102.myworkdayjobs.com": "External",
    "paypal.wd1.myworkdayjobs.com": "jobs",
    "proofpoint.wd5.myworkdayjobs.com": "proofpointcareers",
    "pwc.wd3.myworkdayjobs.com": "Global_Campus_Careers",
    "rakuten.wd1.myworkdayjobs.com": "RakutenVikiSingapore",
    "resmed.wd3.myworkdayjobs.com": "ResMed_External_Careers",
    "rockwellautomation.wd1.myworkdayjobs.com": "External_Rockwell_Automation",
    "seatrium.wd3.myworkdayjobs.com": "SeatriumCareers",
    "synechron.wd1.myworkdayjobs.com": "SynechronCareers",
    "citicclsa.wd3.myworkdayjobs.com": "External",
    "aia.wd3.myworkdayjobs.com": "External",
    "danaher.wd1.myworkdayjobs.com": "DanaherJobs",
    "ig.wd103.myworkdayjobs.com": "EXT_IG",
}

WORKDAY_HOST_ALIASES = {
    "accenture.wd103": "accenture.wd103.myworkdayjobs.com",
    "alcon": "alcon.wd5.myworkdayjobs.com",
    "equinix": "equinix.wd1.myworkdayjobs.com",
    "kla": "kla.wd1.myworkdayjobs.com",
    "proofpoint": "proofpoint.wd5.myworkdayjobs.com",
    "rockwellautomation": "rockwellautomation.wd1.myworkdayjobs.com",
    "Global_Campus_Careers": "pwc.wd3.myworkdayjobs.com",
}

EIGHTFOLD_DOMAINS = {
    "careers.appliedmaterials.com": "appliedmaterials.com",
    "careers.gf.com": "globalfoundries.com",
    "jobs.infineon.com": "infineon.com",
    "morganstanley.eightfold.ai": "morganstanley.com",
}

SUCCESSFACTORS_HOSTS = {
    "careers.hcltech.com", "jobs.tuvsud.com", "jobs.halliburton.com",
}

PHENOM_PARAMS = {
    "careers.franklintempleton.com": {"lang": "en_us", "site_country": "us", "locale": "us/en"},
    "careers.cisco.com": {"lang": "en_us", "site_country": "us", "locale": "global/en"},
    "careers.merckgroup.com": {"lang": "en_global", "site_country": "global", "locale": "global/en"},
    "careers.rtx.com": {"lang": "en_global", "site_country": "global", "locale": "global/en"},
    "careers.thalesgroup.com": {"lang": "en_global", "site_country": "global", "locale": "global/en"},
}

DISABLED_BOARDS = {
    ("workday", "asml.wd3.myworkdayjobs.com/ASML"):
        "Workday site ASML returns HTTP 404; ASML renamed/moved its career site",
}

DISABLED = {
    "avature": "Avature adapter not implemented yet",
    "csod": "Cornerstone adapter not implemented yet",
    "umantis": "Umantis adapter not implemented yet",
    "cacib": "CA-CIB custom portal not implemented yet",
    "gs": "Goldman Sachs custom portal not implemented yet",
    "br": "BlackRock custom portal not implemented yet",
    "applyourjobs": "ApplyOurJobs adapter not implemented yet",
    "custom": "Custom portal requires a per-company adapter",
}

GOOGLE_SITE_TITLES = None  # documentation only


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def parse_workday(portal_value: str, url: str) -> tuple[str, str] | None:
    raw = portal_value.strip()
    if raw in WORKDAY_HOST_ALIASES:
        host = WORKDAY_HOST_ALIASES[raw]
    elif ".myworkdayjobs.com" in raw or ".myworkdaysite.com" in raw:
        host = raw
    elif "." in raw and not raw.startswith("www."):
        host = raw
    else:
        host = raw + ".myworkdayjobs.com" if raw else ""

    if not host:
        return None
    if ".myworkdaysite.com" in host:
        path = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
        if len(path) >= 2:
            return f"{host}/{path[0]}/{path[1]}", "workday"
        return None

    site = WORKDAY_KNOWN.get(host, "")
    if not site:
        segs = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
        if "job" in segs:
            index = segs.index("job")
            site = segs[index - 1] if index >= 1 else ""
        elif segs:
            site = segs[-1]
    if not site:
        return None
    return f"{host}/{site}", "workday"


def parse_sf(portal_value: str) -> str:
    return portal_value.strip().strip("/")


def parse_oracle(portal_value: str, url: str) -> tuple[str, str] | None:
    host = portal_value.strip()
    segs = [p for p in urllib.parse.urlsplit(url).path.split("/") if p]
    site = ""
    for index, part in enumerate(segs):
        if part.lower() == "sites" and index + 1 < len(segs):
            site = segs[index + 1]
            break
    if not site:
        match = re.search(r"/sites/([^/]+)", url)
        site = match.group(1) if match else ""
    if not site:
        return None
    return f"{host}/{site}", "oracle"


def parse_smartrecruiters(portal_value: str) -> str:
    value = portal_value.strip()
    if value in {"NCS3", "ncs3"}:
        return "NCS3"
    # Values such as careers.abbvie.com are careers-page hosts, not board slugs.
    if "." in value:
        return value.split(".")[-2] if value.count(".") >= 2 else value.split(".")[0]
    return value


def map_entry(key: str, entry: dict) -> dict:
    portal = str(entry.get("portal") or "")
    prefix, _, value = portal.partition(":")
    url = str(entry.get("url") or "")
    company = key
    if prefix == "greenhouse":
        return {"company": company, "adapter": "greenhouse", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "lever":
        return {"company": company, "adapter": "lever", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "workable":
        return {"company": company, "adapter": "workable", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "breezy":
        return {"company": company, "adapter": "breezy", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix in {"smartrecruiters", "sr"}:
        if value == "careers.roche.com":
            return {"company": company, "adapter": "phenom", "board": value,
                    "enabled": True, "required": True, "careers_url": url, "params": {}}
        return {"company": company, "adapter": "smartrecruiters",
                "board": parse_smartrecruiters(value),
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "workday":
        parsed = parse_workday(value, url)
        if parsed:
            board, _ = parsed
            host, site = board.split("/", 1)
            return {"company": company, "adapter": "workday", "board": board,
                    "enabled": True, "required": True, "careers_url": url,
                    "params": {"host": host, "site": site}}
        return {"company": company, "adapter": "workday", "board": value,
                "enabled": False, "required": True, "careers_url": url, "params": {},
                "notes": "Workday site could not be derived from the registry URL"}
    if prefix == "sf":
        return {"company": company, "adapter": "successfactors", "board": parse_sf(value),
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "phenom":
        adapter = "successfactors" if value in SUCCESSFACTORS_HOSTS else "phenom"
        if adapter == "successfactors":
            return {"company": company, "adapter": adapter, "board": value,
                    "enabled": True, "required": True, "careers_url": url, "params": {}}
        return {"company": company, "adapter": "phenom", "board": value,
                "enabled": True, "required": True, "careers_url": url,
                "params": PHENOM_PARAMS.get(value, {})}
    if prefix == "eightfold":
        host = value
        domain = EIGHTFOLD_DOMAINS.get(host, "")
        if not domain:
            domain = host
            for p in ("careers.", "jobs.", "apply.", "www."):
                if domain.startswith(p):
                    domain = domain[len(p):]
        return {"company": company, "adapter": "eightfold",
                "board": f"{host}/{domain}", "enabled": True, "required": True,
                "careers_url": url, "params": {"host": host, "domain": domain}}
    if prefix == "icims":
        return {"company": company, "adapter": "icims", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix in {"oracle", "oraclecloud"}:
        parsed = parse_oracle(value, url)
        if parsed:
            board, _ = parsed
            host, site = board.split("/", 1)
            return {"company": company, "adapter": "oracle", "board": board,
                    "enabled": True, "required": True, "careers_url": url,
                    "params": {"host": host, "site": site, "close_after": 5}}
        return {"company": company, "adapter": "oracle", "board": value,
                "enabled": False, "required": True, "careers_url": url, "params": {},
                "notes": "Oracle site could not be derived from the registry URL"}
    if prefix == "applytojob":
        return {"company": company, "adapter": "jazzhr", "board": value,
                "enabled": True, "required": True, "careers_url": url,
                "params": {"default_location": "Singapore"}}
    if prefix == "workatsea":
        return {"company": company, "adapter": "workatsea", "board": value,
                "enabled": True, "required": True, "careers_url": url, "params": {}}
    if prefix == "tiktok":
        return {"company": company, "adapter": "bytedance", "board": "careers.tiktok.com",
                "enabled": True, "required": False, "careers_url": url, "params": {}}
    if prefix == "bd":
        return {"company": company, "adapter": "bytedance", "board": "jobs.bytedance.com",
                "enabled": True, "required": False, "careers_url": url, "params": {}}
    if prefix in {"web", "custom"}:
        return {"company": company, "adapter": "custom_html", "board": url,
                "enabled": True, "required": False, "careers_url": url, "params": {}}
    reason = DISABLED.get(prefix, f"no adapter for portal prefix {prefix!r}")
    return {"company": company, "adapter": "custom_html", "board": url,
            "enabled": False, "required": False, "careers_url": url, "params": {},
            "notes": reason}


def main() -> int:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    mapped = [map_entry(key, entry) for key, entry in registry.items()]
    mapped.sort(key=lambda row: (not row["enabled"], row["adapter"], row["board"], row["company"]))

    deduped = []
    seen: dict[tuple[str, str], int] = {}
    for row in mapped:
        marker = (row["adapter"], row["board"])
        if marker in seen:
            existing = deduped[seen[marker]]
            if not existing["enabled"] and row["enabled"]:
                deduped[seen[marker]] = row
            elif row["company"] not in existing.get("notes", ""):
                existing["notes"] = (
                    existing.get("notes", "")
                    + ("; " if existing.get("notes") else "")
                    + f"alias: {row['company']}"
                )
            continue
        seen[marker] = len(deduped)
        deduped.append(row)

    payload = {
        "version": 2,
        "generated_from": "careers_registry.json",
        "notes": (
            "adapter/board/params are the deterministic contract. Enabled entries "
            "are scanned every run; required=false entries are reported but do not "
            "fail the run. Disabled entries stay here with a reason."
        ),
        "sources": deduped,
    }
    for row in deduped:
        reason = DISABLED_BOARDS.get((row["adapter"], row["board"]))
        if reason:
            row["enabled"] = False
            row["notes"] = reason

    # Preserve boards added by scan.py discover --apply. The registry is a
    # legacy seed, not the only source of truth.
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
            existing = {(r["adapter"], r["board"]) for r in deduped}
            for row in previous.get("sources", []):
                marker = (row.get("adapter"), row.get("board"))
                if marker not in existing and str(row.get("notes", "")).startswith("discovered by"):
                    deduped.append(row)
                    existing.add(marker)
        except (json.JSONDecodeError, KeyError, TypeError):
            pass

    payload["sources"] = deduped
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    enabled = [r for r in deduped if r["enabled"]]
    required = [r for r in enabled if r["required"]]
    print(f"wrote {OUT}: {len(deduped)} sources, {len(enabled)} enabled, {len(required)} required")
    by_adapter = {}
    for row in enabled:
        by_adapter[row["adapter"]] = by_adapter.get(row["adapter"], 0) + 1
    for adapter, count in sorted(by_adapter.items()):
        print(f"  {adapter:16} {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
