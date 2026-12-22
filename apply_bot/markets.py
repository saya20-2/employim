"""Country and industry registry.

The bot is country-agnostic: the interactive setup asks which country the
user is searching in, and everything downstream (position vocabulary,
postal-code validation, default job boards, cover-letter language) adapts
to it.

Industry portals (e.g. aviation -> career.aero) are only queried when the
user's requested positions actually belong to that industry.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# Countries
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Country:
    key: str                      # canonical id stored in the profile
    label: str                    # shown in the wizard
    language: str                 # "de" | "en" - vocabulary + letter language
    aliases: tuple = ()           # alternative spellings accepted as input
    postal_pattern: str = ""      # regex for the ZIP/postal code ("" = free)
    postal_hint: str = ""         # shown in the wizard
    boards: tuple = ()            # default job boards for this country


COUNTRIES: Dict[str, Country] = {
    "germany": Country(
        key="germany", label="Germany / Deutschland", language="de",
        aliases=("de", "deutschland", "d"),
        postal_pattern=r"\d{5}", postal_hint="5 digits",
        boards=("linkedin", "stepstone", "arbeitnow", "arbeitsagentur"),
    ),
    "austria": Country(
        key="austria", label="Austria / Oesterreich", language="de",
        aliases=("at", "oesterreich", "oe"),
        postal_pattern=r"\d{4}", postal_hint="4 digits",
        boards=("linkedin", "arbeitnow"),
    ),
    "switzerland": Country(
        key="switzerland", label="Switzerland / Schweiz", language="de",
        aliases=("ch", "schweiz", "suisse", "sv"),
        postal_pattern=r"\d{4}", postal_hint="4 digits",
        boards=("linkedin", "arbeitnow"),
    ),
    "usa": Country(
        key="usa", label="USA / United States", language="en",
        aliases=("us", "united states", "america"),
        postal_pattern=r"\d{5}(-\d{4})?", postal_hint="5-digit ZIP",
        boards=("linkedin",),
    ),
    "uk": Country(
        key="uk", label="United Kingdom", language="en",
        aliases=("united kingdom", "england", "grobritannien", "gb"),
        postal_pattern=r"[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}",
        postal_hint="e.g. SW1A 1AA",
        boards=("linkedin",),
    ),
    "international": Country(
        key="international", label="International / remote", language="en",
        aliases=("worldwide", "remote", "global", "all"),
        postal_pattern="", postal_hint="any (optional)",
        boards=("linkedin", "arbeitnow"),
    ),
}


def country(key: str) -> Country:
    return COUNTRIES.get(key, COUNTRIES["international"])


def language_for(key: str) -> str:
    return country(key).language


def _fold(text: str) -> str:
    from .umlaute import fold
    return fold(text)


def match_country(text: str) -> Optional[Country]:
    """Best fuzzy match against country keys/labels/aliases, or None."""
    t = _fold(text)
    if not t:
        return None
    best, best_score = None, 0.0
    for c in COUNTRIES.values():
        candidates = (c.key, c.label) + c.aliases
        for cand in candidates:
            f = _fold(cand)
            score = 1.0 if f == t else SequenceMatcher(None, t, f).ratio()
            if f and (f in t or t in f) and min(len(t), len(f)) >= 3:
                score = max(score, 0.90)
            if score > best_score:
                best, best_score = c, score
    if best_score >= 0.60:
        return best
    return None


# ---------------------------------------------------------------------------
# Industry portals - fetched ONLY when a requested position belongs to the
# industry (the position vocabulary tags entries with an industry key).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Industry:
    key: str
    label: str
    # trigger words used as a safety net when matching free-text positions
    keywords: tuple = ()
    board: str = ""               # board name in main.BOARDS_INDUSTRIES
    countries: tuple = ()         # empty = any country


INDUSTRIES: Dict[str, Industry] = {
    "aviation": Industry(
        key="aviation",
        label="Aviation (career.aero)",
        keywords=(
            "pilot", "first officer", "cabin crew", "flight attendant",
            "aircraft", "avionics", "aviation", "flug", "flughafen",
            "airport", "cabin", "kabin crew", "flugbegleitung",
            "luftfahrt", "disponent",
        ),
        board="career_aero",
    ),
    "it": Industry(
        key="it",
        label="IT & software (RemoteOK)",
        keywords=(
            "it support", "it-techniker", "helpdesk", "help desk",
            "software", "developer", "devops", "informatik",
            "systemtechniker", "systemadministrator", "it systemhaus",
            "programmier", "webentwickler", "qa engineer", "testmanager",
        ),
        board="remoteok",
    ),
    "medical": Industry(
        key="medical",
        label="Medical & healthcare (Jobicy)",
        keywords=(
            "pflege", "krankenschwester", "arzthelfer", "medizin",
            "gesundheit", "nurse", "nursing", "medical", "physician",
            "clinical", "healthcare", "therapeut", "mfa", "mtra",
        ),
        board="jobicy_health",
    ),
    "accounting": Industry(
        key="accounting",
        label="Accounting & finance (Jobicy)",
        keywords=(
            "buchhaltung", "buchhalter", "controlling", "finanz",
            "steuer", "accounting", "accountant", "bookkeep", "finance",
            "financial", "tax", "audit", "payroll",
        ),
        board="jobicy_accounting",
    ),
    "sales": Industry(
        key="sales",
        label="Sales (Jobicy)",
        keywords=(
            "vertrieb", "aussendienst", "handelsvertreter", "sales",
            "account executive", "business development", "key account",
        ),
        board="jobicy_sales",
    ),
    "engineering": Industry(
        key="engineering",
        label="Engineering (Jobicy)",
        keywords=(
            "ingenieur", "maschinenbau", "elektrotechnik", "construct",
            "engineer", "mechanical", "electrical", "civil",
        ),
        board="jobicy_engineering",
    ),
    "education": Industry(
        key="education",
        label="Education (Jobicy)",
        keywords=(
            "lehrer", "erzieher", "schule", "unterricht", "teacher",
            "tutor", "professor", "docent", "education",
        ),
        board="jobicy_education",
    ),
    "media": Industry(
        key="media",
        label="Media & creative (Jobicy)",
        keywords=(
            "medien", "media", "journalist", "redaktion", "video",
            "content", "creative", "brand", "press", "multimedia",
            "mediengestalter", "publizistik",
        ),
        board="jobicy_media",
    ),
    "government": Industry(
        key="government",
        label="Public sector & government (ReliefWeb)",
        keywords=(
            "verwaltung", "beamte", "oeffentliche", "public sector",
            "government", "municipal", "civic", "policy", "public administration",
        ),
        board="reliefweb",
    ),
}


def industries_for_positions(titles: List[str], industry_by_title: Dict[str, str],
                             country_key: str = "") -> List[str]:
    """Industry keys active for the given (canonical) position titles."""
    active: List[str] = []
    for title in titles:
        ind = industry_by_title.get(title, "")
        if not ind:
            folded = _fold(title)
            for industry in INDUSTRIES.values():
                if country_key and industry.countries \
                        and country_key not in industry.countries:
                    continue
                if any(k in folded for k in industry.keywords):
                    ind = industry.key
                    break
        if ind and ind not in active:
            active.append(ind)
    return active


def is_valid_postal(country_key: str, text: str) -> bool:
    pattern = country(country_key).postal_pattern
    if not pattern:
        return True
    return bool(re.fullmatch(pattern, text.strip(), flags=re.IGNORECASE))


# ---------------------------------------------------------------------------
# Postal code -> city lookup (free, keyless zippopotam.us service)
# ---------------------------------------------------------------------------
ZIP_CITY_ENDPOINT = "https://api.zippopotam.us"

# country key -> zippopotam.us country path ("international" has none)
ZIP_CITY_PATHS = {
    "germany": "de",
    "austria": "at",
    "switzerland": "ch",
    "usa": "us",
    "uk": "gb",
}


def city_for_postal(country_key: str, postal_code: str) -> Optional[str]:
    """Resolve a postal code to its city name (e.g. 72622 -> Nuertingen).

    Returns None when the country is not supported, the postal code is
    unknown to the service, or the lookup fails (offline, timeout) - callers
    should then fall back to asking the user for the city.
    """
    code = ZIP_CITY_PATHS.get(country_key)
    postal = (postal_code or "").strip()
    if not code or not postal:
        return None
    if code == "gb":
        # zippopotam.us only knows UK outward codes ("SW1A" from "SW1A 1AA")
        postal = postal.split()[0]
    elif code == "us":
        # zippopotam.us only knows 5-digit ZIPs (not the +4 extension)
        postal = postal.split("-")[0]
    try:
        import requests
        resp = requests.get(
            f"{ZIP_CITY_ENDPOINT}/{code}/{postal.replace(' ', '')}",
            timeout=5)
        if resp.status_code != 200:
            return None
        places = resp.json().get("places") or []
    except Exception:
        return None
    names = [str(p.get("place name", "")).strip() for p in places]
    names = [n for n in names if n]
    if not names:
        return None
    # some countries (e.g. Switzerland) list many delivery areas of the
    # same town - the plain town name is the shortest entry
    return min(names, key=len)
