from __future__ import annotations

from . import (
    ashby, bamboohr, breezy, bytedance, custom_html, eightfold, greenhouse,
    icims, jazzhr, jobvite, lever, oracle, personio, phenom, recruitee,
    smartrecruiters, successfactors, teamtailor, workable, workatsea, workday,
)

ADAPTERS = {
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "workable": workable.fetch,
    "smartrecruiters": smartrecruiters.fetch,
    "workday": workday.fetch,
    "successfactors": successfactors.fetch,
    "phenom": phenom.fetch,
    "eightfold": eightfold.fetch,
    "oracle": oracle.fetch,
    "icims": icims.fetch,
    "ashby": ashby.fetch,
    "breezy": breezy.fetch,
    "jobvite": jobvite.fetch,
    "personio": personio.fetch,
    "recruitee": recruitee.fetch,
    "teamtailor": teamtailor.fetch,
    "bamboohr": bamboohr.fetch,
    "jazzhr": jazzhr.fetch,
    "workatsea": workatsea.fetch,
    "bytedance": bytedance.fetch,
    "custom_html": custom_html.fetch,
}
