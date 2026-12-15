"""Arbeitnow - free, keyless job board API aggregating German openings."""
from __future__ import annotations

import logging
import time
from typing import List

from .base import JobPosting, http_get

API_URL = "https://www.arbeitnow.com/api/job-board-api?page={page}"
MAX_PAGES = 10

def region_tokens(location: str) -> list[str]:
    """Location filter tokens derived from the user's configured location."""
    tokens = [t for t in location.lower().replace("-", " ").split() if len(t) >= 3]
    return tokens or [location.lower()]

log = logging.getLogger(__name__)


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    kw_lower = [k.lower() for k in keywords]
    loc_tokens = region_tokens(location)
    jobs: List[JobPosting] = []

    for page in range(1, MAX_PAGES + 1):
        resp = http_get(session, API_URL.format(page=page))
        if resp is None:
            break
        try:
            data = resp.json()
        except ValueError:
            break
        items = data.get("data", [])
        if not items:
            break
        time.sleep(1.0)
        for item in items:
            title = item.get("title", "")
            desc = item.get("description", "")
            tags = " ".join(item.get("tags", []))
            blob = f"{title} {desc} {tags}".lower()
            if not any(k in blob for k in kw_lower):
                continue
            item_loc = item.get("location", "")
            loc_ok = any(tok in item_loc.lower() for tok in loc_tokens)
            remote_ok = "home office" in blob or "remote" in blob
            title_ok = any(k in title.lower() for k in kw_lower)
            # keep if near the target location, or the title matches and the
            # role is remote / location unknown
            if not (loc_ok or (title_ok and (remote_ok or not item_loc))):
                continue
            jobs.append(
                JobPosting(
                    source="arbeitnow",
                    title=title,
                    company=item.get("company_name", ""),
                    location=item_loc,
                    url=item.get("url", ""),
                    description=desc[:4000],
                    posted=item.get("created_at", ""),
                )
            )
            if len(jobs) >= max_jobs:
                return jobs
    return jobs

