"""Scraper for the IHK-Azubi-Stellenmarkt behind
https://meine-ausbildung-in-deutschland.de.

Used when the user's expertise level is "Ausbildung" (Germany only): it
fetches apprenticeship openings around the user's location. The portal
offers three filter axes that are mapped onto the user's profile:

- umkreis_eo    : radius in km (nearest option to the commute radius)
- berufsgruppe[]: occupational groups (industry filter)
- jobs          : free-text keyword (concrete training occupations)

Results are plain JobPosting objects; the CV track is assigned later from
the matched occupational group / occupation (see apply_bot.ausbildung).
"""
from __future__ import annotations

import logging
import re
import time
from typing import List, Optional, Sequence, Tuple

import requests

from .base import JobPosting, clean, http_get

log = logging.getLogger(__name__)

BASE = "https://ihk-azubi-stellenmarkt.indexinternet.de"
GEO_URL = BASE + "/ajax.php"
LIST_URL = BASE + "/index.php"

PAGE_SIZE = 20          # the portal always renders 20 cards per page
MAX_PAGES = 10          # safety valve against endless pagination
RADIUS_OPTIONS = (5, 10, 20, 50, 100)   # umkreis_eo choices of the portal

JOB_CARD = re.compile(
    r'<h3 class="job_title">\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
COMPANY = re.compile(r'<p class="firma">\s*<a[^>]*>(.*?)</a>', re.S)
REGION = re.compile(r'<p class="job-region">(.*?)</p>', re.S)
TOTAL = re.compile(r'(\d[\d.]*)\s*(?:Ausbildungsstellen|Treffer|Ergebnisse)')
GEO_OPTION = re.compile(r'<option value="([^"]+)">([^<]+)</option>')


def pick_umkreis(radius_km: Optional[int]) -> Optional[str]:
    """Map a commute radius onto the portal's umkreis_eo options.

    The portal only accepts 5/10/20/50/100 km, so the nearest option is
    used (ties prefer the smaller radius). None/<=0 -> no radius filter.
    """
    if not radius_km or radius_km <= 0:
        return None
    return str(min(RADIUS_OPTIONS,
                   key=lambda option: (abs(option - radius_km), option)))


def _geocode(session: requests.Session,
             location: str) -> Optional[Tuple[str, str]]:
    """Resolve a location ("72622 Nuertingen") to the portal's geo id.

    Tries the postal code first, then the full text, then the city part.
    Returns (id_geopost_eo, id_geopost_name) or None when unresolvable.
    """
    text = (location or "").strip()
    candidates: List[str] = []
    postal = re.search(r"\b\d{5}\b", text)
    if postal:
        candidates.append(postal.group(0))
    if text and text not in candidates:
        candidates.append(text)
    city = re.split(r"[,\s]+", text)[0] if text else ""
    if city and city not in candidates:
        candidates.append(city)
    for cand in candidates:
        try:
            resp = session.post(
                GEO_URL,
                data={"action": "geopost", "stellenmarkt": "D", "text": cand},
                headers={"X-Requested-With": "XMLHttpRequest"},
                timeout=20,
            )
            if resp.status_code != 200:
                continue
            match = GEO_OPTION.search(resp.text)
        except requests.RequestException as exc:
            log.debug("geocode request failed for %r: %s", cand, exc)
            continue
        if match:
            return match.group(1), match.group(2)
    return None


def _parse_page(html_text: str) -> Tuple[List[JobPosting], Optional[int]]:
    """Parse one results page into JobPosting objects + total count."""
    total = None
    match = TOTAL.search(html_text)
    if match:
        total = int(match.group(1).replace(".", ""))
    jobs: List[JobPosting] = []
    for chunk in html_text.split('<section class="job"')[1:]:
        title_match = JOB_CARD.search(chunk)
        if not title_match:
            continue
        url = title_match.group(1).strip()
        title = clean(title_match.group(2))
        if not url or not title:
            continue
        company_match = COMPANY.search(chunk)
        company = clean(company_match.group(1)) if company_match else ""
        region_match = REGION.search(chunk)
        region = clean(region_match.group(1)) if region_match else ""
        ad_id = re.search(r"anzeige=(\d+)", url)
        summary = "Ausbildung: " + title
        if company:
            summary += f" bei {company}"
        if region:
            summary += f" in {region}"
        jobs.append(JobPosting(
            source="meine_ausbildung",
            title=title,
            company=company,
            location=region,
            url=url,
            description=summary,
            job_id=f"mae-{ad_id.group(1)}" if ad_id else "",
        ))
    return jobs, total


def fetch_jobs(session: requests.Session, location: str,
               keywords: Sequence[str] = (), max_jobs: int = 25,
               radius_km: Optional[int] = None,
               berufsgruppen: Sequence[str] = ()) -> List[JobPosting]:
    """Fetch Ausbildung openings around `location`.

    keywords     : concrete training occupations ("Fachinformatiker", ...);
                   empty -> fetch everything within the radius.
    berufsgruppen: occupational group ids ("8" = IT) used as industry
                   filter; empty -> all groups.
    radius_km    : commute radius, mapped onto the portal's umkreis options.
    """
    umkreis = pick_umkreis(radius_km)
    geo = _geocode(session, location)
    if geo is None:
        log.warning("meine_ausbildung: could not geocode %r - searching "
                    "without location filter", location)

    jobs: List[JobPosting] = []
    seen_urls: set = set()
    queries = [kw.strip() for kw in (keywords or ()) if kw.strip()] or [""]
    for query in queries:
        page = 1
        total: Optional[int] = None
        while page <= MAX_PAGES and len(jobs) < max_jobs:
            params = {"jobs": query, "page": str(page)}
            for group_id in berufsgruppen or ():
                params.setdefault("berufsgruppe[]", [])
                params["berufsgruppe[]"].append(group_id)
            if geo:
                params["id_geopost_eo"] = geo[0]
                params["id_geopost_name"] = geo[1]
            if umkreis:
                params["umkreis_eo"] = umkreis
            resp = http_get(session, LIST_URL, params=params)
            if resp is None:
                log.warning("meine_ausbildung: page %d of %r failed",
                            page, query or "<all>")
                break
            page_jobs, page_total = _parse_page(resp.text)
            total = page_total or total
            fresh = 0
            for job in page_jobs:
                if job.url in seen_urls:
                    continue
                seen_urls.add(job.url)
                jobs.append(job)
                fresh += 1
            if not page_jobs or fresh == 0:
                break
            if total is not None and page * PAGE_SIZE >= total:
                break
            page += 1
            time.sleep(0.5)
    return jobs[:max_jobs]