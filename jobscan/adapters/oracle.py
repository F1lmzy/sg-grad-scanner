from __future__ import annotations

import concurrent.futures as cf
import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import detail_candidates, fail, result


def _parts(spec: SourceSpec) -> tuple[str, str]:
    raw = spec.board.strip().strip("/")
    if "/" in raw:
        host, site = raw.split("/", 1)
    else:
        host, site = raw, str(spec.param("site") or "")
    site = str(spec.param("site") or site)
    return host, site


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host, site = _parts(spec)
    if not site:
        return fail(spec, f"oracle {spec.board}: no site configured")
    base = f"https://{host}/hcmRestApi/resources/latest"
    max_pages = int(spec.param("max_pages", 100))
    page_size = 100

    def list_page(offset: int):
        url = (
            f"{base}/recruitingCEJobRequisitions?onlyData=true"
            "&expand=requisitionList.secondaryLocations,requisitionList.workLocation"
            f"&finder=findReqs;siteNumber={urllib.parse.quote(site)},"
            f"limit={page_size},offset={offset},sortBy=POSTING_DATES_DESC"
        )
        data, error = client.get_json(url)
        if error:
            return offset, [], None, error
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list) or not items:
            return offset, [], None, "response is missing items"
        node = items[0]
        batch = node.get("requisitionList") or []
        count = node.get("TotalJobsCount")
        return offset, batch, count if isinstance(count, int) else None, ""

    first_offset, first_batch, total, error = list_page(0)
    if error:
        return fail(spec, f"oracle {host}/{site}: {error}")

    pages = [first_batch]
    page_count = 1
    if total is not None and total > len(first_batch):
        max_rows = max_pages * page_size
        offsets = list(range(page_size, min(total, max_rows), page_size))
        with cf.ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(list_page, offset): offset for offset in offsets}
            for future in cf.as_completed(futures):
                offset, batch, _count, err = future.result()
                if err:
                    return fail(spec, f"oracle {host}/{site}: page {offset}: {err}")
                pages.append(batch)
                page_count += 1
    elif total is None:
        # No total from this tenant: walk sequentially until an empty page.
        offset = len(first_batch)
        while first_batch and page_count < max_pages:
            offset, batch, _count, err = list_page(offset)
            if err:
                return fail(spec, f"oracle {host}/{site}: page {offset}: {err}")
            if not batch:
                break
            pages.append(batch)
            page_count += 1
            offset += len(batch)

    rows = [row for batch in pages for row in batch if isinstance(row, dict)]
    # Oracle's TotalJobsCount can drift by a few rows as requisitions open and
    # close between pages. Allow a small tolerance; a failed page still raises
    # above, so this cannot hide a truncated listing.
    tolerance = max(2, (total or 0) // 200)
    exhausted = total is not None and len(rows) >= max(0, total - tolerance)
    if total is None:
        exhausted = True
    if total is not None and len(rows) < total - tolerance:
        exhausted = False

    jobs: list[Job] = []
    for row in rows:
        if not row.get("Id"):
            continue
        jid = str(row["Id"])
        jobs.append(Job(
            source="oracle",
            board=spec.board,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("Title")),
            location=clean_text(row.get("PrimaryLocation")),
            url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{jid}",
            posted_at=str(row.get("PostedDate") or "")[:10],
            employment_type=clean_text(row.get("WorkplaceTypeCode")),
            raw=row,
        ))

    notes: list[str] = []

    def detail(job: Job):
        url = (
            f"{base}/recruitingCEJobRequisitionDetails?onlyData=true&expand=all"
            f"&finder=ById;Id=%22{job.external_id}%22,siteNumber={urllib.parse.quote(site)}"
        )
        data, error = client.get_json(url)
        if error or not isinstance(data, dict):
            notes.append(f"detail {job.external_id}: {error or 'no payload'}")
            return job
        items = data.get("items") or []
        if not items:
            notes.append(f"detail {job.external_id}: empty items")
            return job
        row = items[0]
        external = (
            str(row.get("ExternalDescriptionStr") or "")
            + str(row.get("ExternalResponsibilitiesStr") or "")
            + str(row.get("ExternalQualificationsStr") or "")
        )
        if not external.strip():
            external = (
                str(row.get("CorporateDescriptionStr") or "")
                + str(row.get("OrganizationDescriptionStr") or "")
            )
        job.description = strip_html(external)
        job.employment_type = clean_text(row.get("JobSchedule")) or job.employment_type
        job.raw = {**job.raw, "detail": row}
        return job

    candidates = detail_candidates(spec, jobs, known)
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(detail, candidates))

    return result(spec, jobs, total=total, pages=page_count,
                  exhausted=exhausted, notes=notes)
