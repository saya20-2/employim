"""ReliefWeb - public sector / government & international organisations.

Only queried when the user's requested positions include public-sector or
government roles (gating in apply_bot/markets.py + the setup wizard).
ReliefWeb aggregates job postings from UN agencies, NGOs and government
programmes worldwide and is server-rendered HTML with no bot wall, so it
stands in for national government portals (USAJOBS, UK civil service) that
reject scripted access.

The portal itself is the gate: listings are kept as-is (capped at
max_jobs) because government/NGO titles rarely contain the user's local
position keywords. The LLM classifier makes the final keep/reject call.
"""
from __future__ import annotations

import logging
import re
import time
from typing import List

from .base import JobPosting, clean, http_get

BASE = "https://reliefweb.int"
LIST_URL = BASE + "/jobs?page={page}"
MAX_PAGES = 2
SLEEP_BETWEEN_PAGES = 1.0

_ARTICLE_RE = re.compile(
    r'<article class="rw-river-article--card[^"]*"[^>]*data-id="(\d+)"(.*?)</article>',
    re.S,
)
_TITLE_RE = re.compile(
    r'rw-river-article__title[^>]*>\s*<a href="([^"]+)">([^<]+)</a>', re.S)
_COUNTRY_RE = re.compile(
    r'rw-entity-country-slug__link"[^>]*>([^<]+)</a>')
_ORG_RE = re.compile(
    r'rw-entity-meta__tag-value--taglist.*?rw-entity-meta__tag-link"[^>]*>([^<]+)</a>',
    re.S)
_POSTED_RE = re.compile(
    r'rw-entity-meta__tag-value--posted.*?<time datetime="([^"]+)"', re.S)

log = logging.getLogger(__name__)


def _parse_cards(html_text: str) -> List[dict]:
    cards = []
    for match in _ARTICLE_RE.finditer(html_text):
        job_id, chunk = match.groups()
        title_m = _TITLE_RE.search(chunk)
        if not title_m:
            continue
        url, title = title_m.groups()
        country_m = _COUNTRY_RE.search(chunk)
        org_m = _ORG_RE.search(chunk)
        posted_m = _POSTED_RE.search(chunk)
        cards.append({
            "id": job_id,
            "title": clean(title),
            "url": url if url.startswith("http") else BASE + url,
            "location": clean(country_m.group(1)) if country_m else "",
            "company": clean(org_m.group(1)) if org_m else "",
            "posted": posted_m.group(1) if posted_m else "",
        })
    return cards


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    """Return public-sector / international-organisation postings.

    `location` and `keywords` are not used for hard filtering - see the
    module docstring.
    """
    jobs: List[JobPosting] = []
    seen_ids: set = set()

    for page in range(1, MAX_PAGES + 1):
        resp = http_get(session, LIST_URL.format(page=page))
        if resp is None:
            break
        cards = _parse_cards(resp.text)
        time.sleep(SLEEP_BETWEEN_PAGES)
        new_cards = [c for c in cards if c["id"] not in seen_ids]
        if not new_cards:
            break
        seen_ids.update(c["id"] for c in new_cards)
        for card in new_cards:
            jobs.append(
                JobPosting(
                    source="reliefweb",
                    title=card["title"],
                    company=card["company"],
                    location=card["location"],
                    url=card["url"],
                    posted=card["posted"],
                )
            )
            if len(jobs) >= max_jobs:
                return jobs
    return jobs
