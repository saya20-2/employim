"""Jobicy - keyless JSON job API with per-industry filters (gated boards).

Only queried when the user's requested positions belong to the matching
industry (gating in apply_bot/markets.py + the setup wizard). Each
industry gets its own fetch function so main.BOARDS_INDUSTRIES can wire
them individually:

    sales        -> fetch_sales_jobs        (?industry=seller)
    medical      -> fetch_health_jobs       (?industry=healthcare)
    accounting   -> fetch_accounting_jobs   (?industry=accounting-finance)
    engineering  -> fetch_engineering_jobs  (?industry=engineering)
    education    -> fetch_education_jobs    (?industry=education)
    media        -> fetch_media_jobs        (?industry=media)

Jobicy skews towards remote openings (mostly US/UK/EU-remote). Like the
career.aero portal, location is therefore not hard-filtered - the industry
choice itself is the reason the user opted in. Postings matching the
requested position keywords are returned first.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, List

from ..umlaute import fold
from .base import JobPosting, clean, http_get

API_URL = "https://jobicy.com/api/jobs?count={count}&industry={slug}"
API_MAX = 50                 # API caps a single response at 50 jobs
SLEEP_BETWEEN_CALLS = 1.0

log = logging.getLogger(__name__)


def _fetch_industry(session, slug: str, source: str, keywords: List[str],
                    max_jobs: int) -> List[JobPosting]:
    kw_lower = [fold(k) for k in keywords if k and k.strip()]
    count = max(1, min(API_MAX, max(max_jobs, 25)))
    resp = http_get(session, API_URL.format(count=count, slug=slug))
    if resp is None:
        return []
    time.sleep(SLEEP_BETWEEN_CALLS)
    try:
        data = resp.json()
    except ValueError:
        log.warning("Jobicy (%s) returned invalid JSON", slug)
        return []
    raw_jobs = data.get("jobs", []) if isinstance(data, dict) else []

    matched: List[JobPosting] = []
    others: List[JobPosting] = []
    for item in raw_jobs:
        if not isinstance(item, dict) or not item.get("jobSlug"):
            continue
        title = clean(str(item.get("jobTitle", ""))).rstrip(" -")
        if not title:
            title = str(item.get("jobSlug", ""))
        excerpt = clean(str(item.get("jobExcerpt", "")))
        desc = clean(str(item.get("jobDescription", "")))
        blob = fold(f"{title} {excerpt}")
        job = JobPosting(
            source=source,
            title=title,
            company=str(item.get("companyName", "")),
            location=str(item.get("jobGeo", "")),
            url=str(item.get("url", "")),
            description=(desc or excerpt)[:4000],
            salary=str(item.get("jobSalary", "") or ""),
            posted=str(item.get("pubDate", "")),
        )
        if kw_lower and any(k in blob for k in kw_lower):
            matched.append(job)
        else:
            others.append(job)

    jobs = matched + others
    return jobs[:max_jobs]


def _make_fetch(slug: str, source: str) -> Callable:
    def fetch_jobs(session, location: str, keywords: List[str],
                   max_jobs: int = 25) -> List[JobPosting]:
        return _fetch_industry(session, slug, source, keywords, max_jobs)
    return fetch_jobs


fetch_sales_jobs = _make_fetch("seller", "jobicy_sales")
fetch_health_jobs = _make_fetch("healthcare", "jobicy_health")
fetch_accounting_jobs = _make_fetch("accounting-finance", "jobicy_accounting")
fetch_engineering_jobs = _make_fetch("engineering", "jobicy_engineering")
fetch_education_jobs = _make_fetch("education", "jobicy_education")
fetch_media_jobs = _make_fetch("media", "jobicy_media")
