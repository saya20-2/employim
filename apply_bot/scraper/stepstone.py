"""StepStone job search via the server-rendered search pages.

StepStone's search URL pattern works over plain HTTP (no JS required):
    https://www.stepstone.de/jobs/{keyword}/in-{location}?radius=30
Each result card exposes stable `data-at` attributes:
    job-item-title (anchor + href), job-item-company-name,
    job-item-location, jobcard-content (description snippet),
    job-item-timeago.
"""
from __future__ import annotations

import logging
import re
from typing import List
from urllib.parse import quote

from .base import JobPosting, clean, http_get

SEARCH_URL = "https://www.stepstone.de/jobs/{kw}/in-{loc}?radius={radius}"

_UMLAUTS = {"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00df": "ss"}
log = logging.getLogger(__name__)


def _slug(text: str) -> str:
    text = text.strip().lower()
    for de, en in _UMLAUTS.items():
        text = text.replace(de, en)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def _plain(fragment: str) -> str:
    fragment = re.sub(r"<style.*?</style>", " ", fragment, flags=re.S)
    fragment = re.sub(r"<svg.*?</svg>", " ", fragment, flags=re.S)
    return clean(fragment)


def _marker_start(chunk: str, name: str) -> int:
    """Start of the opening tag carrying data-at=name (or -1)."""
    m = re.search(r'data-at="' + re.escape(name) + r'"', chunk)
    if not m:
        return -1
    lt = chunk.rfind("<", 0, m.start())
    return lt if lt >= 0 else -1


def _marker_end(chunk: str, name: str) -> int:
    """End of the opening tag carrying data-at=name (or -1)."""
    start = _marker_start(chunk, name)
    if start < 0:
        return -1
    gt = chunk.find(">", start)
    return gt + 1 if gt >= 0 else -1


def _parse_cards(html_text: str) -> List[JobPosting]:
    anchors = list(re.finditer(
        r'<a\b[^>]*data-at="job-item-title"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        html_text, re.S))
    jobs: List[JobPosting] = []
    for idx, m in enumerate(anchors):
        url = m.group(1)
        if not url.startswith("http"):
            url = "https://www.stepstone.de" + url
        title = _plain(m.group(2))
        end = anchors[idx + 1].start() if idx + 1 < len(anchors) else len(html_text)
        chunk = html_text[m.end():end]

        starts = {
            "company": _marker_start(chunk, "job-item-company-name"),
            "location": _marker_start(chunk, "job-item-location"),
            "middle": _marker_start(chunk, "job-item-middle"),
            "content": _marker_start(chunk, "jobcard-content"),
            "timeago": _marker_start(chunk, "job-item-timeago"),
            "save": _marker_start(chunk, "listing-save-icon"),
        }
        content_end = _marker_end(chunk, "jobcard-content")

        def _between(a: str, b: str) -> str:
            start, stop = starts.get(a, -1), starts.get(b, -1)
            if start < 0 or stop < 0 or stop <= start:
                return ""
            return _plain(chunk[start:stop]).strip()

        company = _between("company", "location")
        location = _between("location", "middle").replace("Gehalt anzeigen", "").strip()
        posted = _between("timeago", "save")
        desc = _plain(chunk[content_end:content_end + 1200]) if content_end >= 0 else ""
        if not title:
            continue
        jobs.append(JobPosting(
            source="stepstone",
            title=title,
            company=company,
            location=location,
            url=url,
            description=desc,
            posted=posted,
        ))
    return jobs


def fetch_jobs(session, location: str, keywords: List[str],
               max_jobs: int = 25, radius_km: int = 30) -> List[JobPosting]:
    jobs: List[JobPosting] = []
    loc_slug = _slug(location)
    for kw in keywords:
        url = SEARCH_URL.format(kw=quote(_slug(kw)), loc=quote(loc_slug),
                                radius=radius_km)
        resp = http_get(session, url)
        if resp is None:
            log.info("stepstone: no response for %s (blocked or empty)", kw)
            continue
        found = _parse_cards(resp.text)
        log.info("stepstone '%s': %d cards", kw, len(found))
        jobs.extend(found)
        if len(jobs) >= max_jobs:
            break
    seen = set()
    unique = []
    for j in jobs:
        m = re.search(r"--(\d+)-inline", j.url)
        key = m.group(1) if m else j.url
        if key not in seen:
            seen.add(key)
            unique.append(j)
    return unique[:max_jobs]
