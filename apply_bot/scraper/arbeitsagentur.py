"""Bundesagentur fuer Arbeit - scrapes the server-rendered search page and
parses the embedded ng-state JSON (stable, no key required)."""
from __future__ import annotations

import json
import logging
import re
from typing import List
from urllib.parse import quote_plus

from .base import JobPosting, http_get

SEARCH_URL = "https://www.arbeitsagentur.de/jobsuche/suche?was={kw}&wo={loc}&page={page}"
DETAIL_URL = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}"

log = logging.getLogger(__name__)


def _parse_state(html_text: str) -> List[JobPosting]:
    m = re.search(
        r'<script id="ng-state" type="application/json">(.*?)</script>',
        html_text, re.S,
    )
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []

    results = data.get("suchergebnis", {}).get("ergebnisliste", []) or []
    jobs: List[JobPosting] = []
    for item in results:
        if not isinstance(item, dict):
            continue
        ref = item.get("referenznummer", "")
        title = item.get("stellenangebotsTitel", "")
        company = item.get("firma", "")
        loc = ""
        locs = item.get("stellenlokationen") or []
        if locs and isinstance(locs[0], dict):
            addr = locs[0].get("adresse", {})
            loc = f"{addr.get('plz', '')} {addr.get('ort', '')}".strip()
        professions = ", ".join(item.get("alleBerufe") or [])
        desc = f"Berufe: {professions}. Verguetung: {item.get('verguetungsangabe', '')}"
        jobs.append(
            JobPosting(
                source="arbeitsagentur",
                title=title,
                company=company,
                location=loc,
                url=DETAIL_URL.format(ref=ref) if ref else "",
                description=desc,
                posted=item.get("datumErsteVeroeffentlichung", ""),
            )
        )
    return jobs


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    jobs: List[JobPosting] = []
    for kw in keywords:
        for page in (1, 2):
            url = SEARCH_URL.format(kw=quote_plus(kw),
                                    loc=quote_plus(location), page=page)
            resp = http_get(session, url)
            if resp is None:
                break
            found = _parse_state(resp.text)
            if not found:
                break
            jobs.extend(found)
        if len(jobs) >= max_jobs:
            break
    seen = set()
    unique = []
    for j in jobs:
        key = j.url or (j.title + j.company)
        if key and key not in seen:
            seen.add(key)
            unique.append(j)
    return unique[:max_jobs]
