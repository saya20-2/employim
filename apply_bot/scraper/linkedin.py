"""LinkedIn guest job search (no login required, best-effort scraping).

The guest endpoint rate-limits aggressively (HTTP 429); we therefore retry
with exponential backoff instead of giving up on the first 429.
"""
from __future__ import annotations

import json
import re
import time
from typing import List, Optional
from urllib.parse import quote_plus

import requests

from .base import JobPosting, http_get, make_session, USER_AGENT

GUEST_URL = (
    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
    "?keywords={kw}&location={loc}&start={start}&f_TPR=r604800"
)


def _get(session: requests.Session, url: str, *, retries: int = 5,
         timeout: int = 30) -> Optional[requests.Response]:
    """GET with backoff; LinkedIn answers 429 for bursts, then recovers."""
    for attempt in range(retries):
        try:
            resp = session.get(url, timeout=timeout)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (429, 503):
                time.sleep(4 * (attempt + 1))
                continue
            return None
        except requests.RequestException:
            time.sleep(3 * (attempt + 1))
    return None


def _parse_cards(html_text: str) -> List[JobPosting]:
    jobs: List[JobPosting] = []
    # split on card boundaries; each card contains a jobs/view link
    cards = html_text.split("<li>")[1:]
    if len(cards) < 2:
        cards = html_text.split("base-card")[1:]
    for card in cards:
        url_m = re.search(r'href="(https://[^\"]*linkedin\.com/jobs/view/[^"?]+)', card)
        title_m = re.search(
            r'base-search-card__title[^>]*>\s*(.*?)\s*</', card, re.S
        )
        company_m = re.search(
            r'hidden-nested-link[^>]*>\s*(.*?)\s*</', card, re.S
        )
        loc_m = re.search(r'job-search-card__location[^>]*>\s*(.*?)\s*</', card, re.S)
        date_m = re.search(r'datetime="([^"]+)"', card)
        if not (url_m and title_m):
            continue
        jobs.append(
            JobPosting(
                source="linkedin",
                title=title_m.group(1),
                company=company_m.group(1) if company_m else "",
                location=loc_m.group(1) if loc_m else "",
                url=url_m.group(1),
                posted=date_m.group(1) if date_m else "",
            )
        )
    return jobs


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    jobs: List[JobPosting] = []
    for kw in keywords:
        for start in (0, 25):
            url = GUEST_URL.format(kw=quote_plus(kw), loc=quote_plus(location), start=start)
            resp = _get(session, url)
            if resp is None:
                break
            found = _parse_cards(resp.text)
            if not found:
                break
            jobs.extend(found)
            time.sleep(2)  # be gentle between pages
        if len(jobs) >= max_jobs:
            break
    # dedupe by url
    seen = set()
    unique = []
    for j in jobs:
        if j.url not in seen:
            seen.add(j.url)
            unique.append(j)
    return unique[:max_jobs]
