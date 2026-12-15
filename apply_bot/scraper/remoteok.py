"""RemoteOK - IT / software industry portal (gated industry board).

Only queried when the user's requested positions actually include IT
roles (the gating happens in apply_bot/markets.py + the setup wizard).
RemoteOK publishes a keyless JSON feed with roughly 100 fresh remote
openings. The feed is tech-focused, so postings are kept when they carry
one of the IT tags below or when a requested position keyword matches the
title/tags. Location is not hard-filtered: remote work is the point of
this board.
"""
from __future__ import annotations

import logging
import time
from typing import List

from ..umlaute import fold
from .base import JobPosting, http_get

API_URL = "https://remoteok.com/api"
MAX_PAGES = 1          # single feed with ~100 jobs; enough for one run
SLEEP_BETWEEN_PAGES = 1.0

# Tags that mark a RemoteOK posting as an IT / software role.
IT_TAGS = frozenset((
    "dev", "devops", "programming", "web dev", "back end", "front end",
    "full stack", "mobile", "api", "engineer", "technical", "sys admin",
    "it", "infosec", "security", "data", "database", "qa", "testing",
    "cloud", "ml", "ai", "automation", "support", "site reliability",
))

log = logging.getLogger(__name__)


def _is_it(item: dict) -> bool:
    tags = [fold(str(t)) for t in item.get("tags", [])]
    return any(t in IT_TAGS for t in tags)


def _matches_keywords(item: dict, kw_lower: List[str]) -> bool:
    if not kw_lower:
        return False
    tags = " ".join(str(t) for t in item.get("tags", []))
    blob = fold(f"{item.get('position', '')} {tags}")
    return any(k in blob for k in kw_lower)


def _salary(item: dict) -> str:
    lo, hi = item.get("salary_min") or 0, item.get("salary_max") or 0
    if lo > 0 and hi > 0:
        return f"{lo:,} - {hi:,}".replace(",", " ")
    if lo > 0:
        return f"{lo:,}+".replace(",", " ")
    if hi > 0:
        return f"up to {hi:,}".replace(",", " ")
    return ""


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    """Return IT postings from the RemoteOK feed.

    `location` is intentionally unused: RemoteOK listings are remote-first
    (region strings like 'Europe' or 'Anywhere'), which is exactly why the
    user opted into this industry portal.
    """
    kw_lower = [fold(k) for k in keywords if k and k.strip()]
    jobs: List[JobPosting] = []

    for page in range(MAX_PAGES):
        resp = http_get(session, API_URL)
        if resp is None:
            break
        try:
            data = resp.json()
        except ValueError:
            log.warning("RemoteOK returned invalid JSON")
            break
        if not isinstance(data, list):
            break
        time.sleep(SLEEP_BETWEEN_PAGES)

        for item in data[1:]:          # element 0 is the site legal notice
            if not isinstance(item, dict) or not item.get("position"):
                continue
            if not (_is_it(item) or _matches_keywords(item, kw_lower)):
                continue
            raw_loc = item.get("location")
            if isinstance(raw_loc, (list, tuple)):
                loc = ", ".join(str(p) for p in raw_loc if p)
            else:
                loc = str(raw_loc or "")
            jobs.append(
                JobPosting(
                    source="remoteok",
                    title=str(item.get("position", "")),
                    company=str(item.get("company", "")),
                    location=loc,
                    url=str(item.get("url", "")),
                    description=str(item.get("description", ""))[:4000],
                    salary=_salary(item),
                    posted=str(item.get("date", "")),
                )
            )
            if len(jobs) >= max_jobs:
                return jobs
    return jobs
