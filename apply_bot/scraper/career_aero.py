"""career.aero - aviation industry portal (gated industry board).

Only queried when the user's requested positions actually include aviation
roles (the gating happens in apply_bot/markets.py + the setup wizard).
The site is server-rendered HTML; no API key is needed. Its own search
filter is unreliable, so listing pages are fetched and filtered locally
against the requested position keywords.
"""
from __future__ import annotations

import logging
import re
import time
from typing import List, Optional

from ..umlaute import fold
from .base import JobPosting, TRACK_SERVICE, TRACK_TECHNICAL, clean, http_get

BASE = "https://www.career.aero"
LIST_URL = BASE + "/site/en/job/list/page/{page}"
DETAIL_URL = BASE + "/site/en/job/show/id/{job_id}"
MAX_PAGES = 6
SLEEP_BETWEEN_PAGES = 1.0
SLEEP_BETWEEN_DETAILS = 0.7

# Domain fragments that decide which CV fits a posting (checked against the
# folded title + category). Pilot/technician roles -> technical CV, cabin and
# ground service -> service CV; anything else is left to the classifier.
_TECH_FRAGMENTS = (
    "pilot", "first officer", "captain", "co-pilot", "copilot",
    "technician", "technik", "mechanic", "mechaniker", "avionics",
    "dispatcher", "disponent", "maintenance", "line maintenance",
    "base maintenance", "type rated", "aircraft", "fluggeraet",
)
_SERVICE_FRAGMENTS = (
    "cabin crew", "flight attendant", "cabin service", "kabin",
    "ground staff", "ground handling", "check-in", "checkin", "ramp",
    "hostess", "steward", "catering", "flugbegleitung", "passenger service",
)

_CARD_RE = re.compile(
    r"<h3>\s*<a href=\"/site/en/job/show/id/(\d+)\">(.*?)</a>\s*</h3>(.*?)</table>",
    re.S,
)
_CATEGORY_RE = re.compile(r"fa-user.*?</td>\s*<td>(.*?)</td>", re.S)
_LOCATION_RE = re.compile(r"fa-map-marker-alt.*?</td>\s*<td>(.*?)</td>", re.S)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)

_DESC_DIV_RE = re.compile(
    r'class="[^"]*(?:job-ad-content|editable_content)[^"]*"[^>]*>', re.S)
_DESC_STOP = (
    "nav nav-tabs show-job-tabs",
    "mandator-logo",
    "row job-layout-header",
    "<footer",
)

log = logging.getLogger(__name__)


def _track_for(blob: str) -> str:
    """technical / service / "" based on aviation domain fragments."""
    for frag in _TECH_FRAGMENTS:
        if frag in blob:
            return TRACK_TECHNICAL
    for frag in _SERVICE_FRAGMENTS:
        if frag in blob:
            return TRACK_SERVICE
    return ""


def _parse_cards(html_text: str) -> List[dict]:
    cards = []
    for match in _CARD_RE.finditer(html_text):
        job_id, raw_title, rest = match.groups()
        category = _CATEGORY_RE.search(rest)
        location = _LOCATION_RE.search(rest)
        cards.append({
            "id": job_id,
            "title": clean(raw_title),
            "category": clean(category.group(1)) if category else "",
            "location": clean(location.group(1)) if location else "",
        })
    return cards


def _company_from_detail(html_text: str) -> str:
    """Detail <title> looks like 'POSITION - COMPANY - Career.aero'."""
    match = _TITLE_RE.search(html_text)
    if not match:
        return ""
    title = clean(match.group(1))
    parts = [p.strip() for p in title.split("\u2013") if p.strip()]
    if len(parts) >= 2 and parts[-1].lower().startswith("career.aero"):
        return parts[-2]
    if len(parts) >= 2:
        return parts[-2] if len(parts) >= 3 else parts[0]
    return ""


def _description_from_detail(html_text: str) -> str:
    match = _DESC_DIV_RE.search(html_text)
    if match is None:
        return ""
    start = match.end()
    stops = [html_text.find(m, start) for m in _DESC_STOP]
    stops = [i for i in stops if i > start]
    end = min(stops) if stops else min(len(html_text), start + 20000)
    return clean(html_text[start:end])[:4000]


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25) -> List[JobPosting]:
    """Scan career.aero listings and keep postings matching the keywords.

    `location` is not used for hard filtering: aviation postings are often
    multi-country or relocation-based, which is exactly why the user opted
    into this industry portal.
    """
    kw_lower = [fold(k) for k in keywords if k and k.strip()]
    jobs: List[JobPosting] = []
    seen_ids: set[str] = set()

    for page in range(1, MAX_PAGES + 1):
        resp = http_get(session, LIST_URL.format(page=page))
        if resp is None:
            break
        cards = _parse_cards(resp.text)
        new_cards = [c for c in cards if c["id"] not in seen_ids]
        if not new_cards:
            break
        seen_ids.update(c["id"] for c in new_cards)

        for card in new_cards:
            blob = fold(f"{card['title']} {card['category']}")
            if kw_lower and not any(k in blob for k in kw_lower):
                continue
            detail = http_get(session, DETAIL_URL.format(job_id=card["id"]))
            company = _company_from_detail(detail.text) if detail else ""
            description = _description_from_detail(detail.text) if detail else ""
            if detail:
                time.sleep(SLEEP_BETWEEN_DETAILS)
            jobs.append(JobPosting(
                source="career_aero",
                title=card["title"],
                company=company,
                location=card["location"],
                url=DETAIL_URL.format(job_id=card["id"]),
                description=description,
                track=_track_for(blob),
            ))
            if len(jobs) >= max_jobs:
                return jobs
        time.sleep(SLEEP_BETWEEN_PAGES)
    return jobs
