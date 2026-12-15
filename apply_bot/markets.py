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
