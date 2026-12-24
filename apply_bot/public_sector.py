"""Public-sector ("Oeffentlicher Dienst") decision-tree data and employer filter.

"Public sector" / "Oeffentlicher Dienst" is an employer-sector constraint,
not a job field: users get the exact same level, industry, and position
filters as usual, and private companies are excluded during collection and
classification.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Optional, Tuple

from .i18n import get_language, t
from .umlaute import fold

SECTOR_ALL = "all"
SECTOR_PUBLIC = "public"

SECTORS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    (
        SECTOR_ALL,
        "All employers (private & public)",
        ("all", "alle", "both", "beide", "private", "privat", "egal", "any"),
    ),
    (
        SECTOR_PUBLIC,
        "Public sector only / Oeffentlicher Dienst",
        (
            "public", "public sector", "public service", "civil service",
            "government", "state", "municipal", "oeffentlich",
            "oeffentlicher dienst", "oeffentlichen dienst", "oeffentlicher",
            "oeffentliche verwaltung", "oeffentlicher sektor", "oed", "od",
            "staatsdienst", "behoerde", "behoerden", "kommunaler dienst",
        ),
    ),
)

_PUBLIC_TERM_ALIASES = SECTORS[1][2]


def sector_label(sector: str, lang: Optional[str] = None) -> str:
    lang = lang or get_language()
    if sector == SECTOR_PUBLIC:
        return (
            "Nur Öffentlicher Dienst" if lang == "de"
            else "Public sector only / Oeffentlicher Dienst"
        )
    if sector == SECTOR_ALL:
        return (
            "Alle Arbeitgeber (privat & öffentlich)" if lang == "de"
            else "All employers (private & public)"
        )
    return t("sector.all")


def _similarity(a: str, b: str) -> float:
    fa, fb = fold(a), fold(b)
    if fa == fb:
        return 1.0
    ratio = SequenceMatcher(None, fa, fb).ratio()
    if fa and fb and (fa in fb or fb in fa) and min(len(fa), len(fb)) >= 4:
        ratio = max(ratio, 0.90)
    return ratio


def match_sector(text: str) -> Optional[str]:
    """Match user input to SECTOR_ALL or SECTOR_PUBLIC, or None."""
    folded = fold(text)
    if not folded:
        return None
    best_key: Optional[str] = None
    best_score = 0.0
    for key, label, aliases in SECTORS:
        for cand in (key, label, *aliases):
            score = _similarity(folded, cand)
            if score > best_score:
                best_key, best_score = key, score
    return best_key if best_score >= 0.65 else None


def is_public_sector_term(text: str) -> bool:
    """True when text refers to the public sector itself rather than a role."""
    folded = fold(text)
    if not folded:
        return False
    for cand in _PUBLIC_TERM_ALIASES:
        if _similarity(folded, cand) >= 0.78:
            return True
    return False


# ---------------------------------------------------------------------------
# Deterministic employer-sector classification (True = public, False = private,
# None = ambiguous -> defer to LLM).
# ---------------------------------------------------------------------------
_STAFFING_RE = re.compile(
    r"\b(zeitarbeit|arbeitnehmerueberlassung|personaldienstleist\w*|"
    r"personalvermittl\w*|leiharbeit|temp agency|staffing|recruiting|"
    r"randstad|adecco|hays|manpower|robert half|brunel|ferchau|"
    r"amadeus fire|dis ag|timepartner|persona service|orizon)\b",
    re.I,
)

_PUBLIC_URL_RE = re.compile(
    r"https?://[^/]*("
    r"\.bund\.de|interamt\.de|oeffentlicher-dienst\.de|"
    r"\.gov(?:\.[a-z]{2})?|\.gouv\.[a-z]{2}|"
    r"\.(?:nrw|bayern|baden-wuerttemberg|berlin|hamburg|bremen|hessen|"
    r"niedersachsen|sachsen|thueringen|brandenburg|saarland)\.de"
    r")(?:/|$)",
    re.I,
)

# Public-owned legal forms / entities that often end in GmbH/gGmbH
_PUBLIC_COMPANY_RE = re.compile(
    r"\b(stadt|stadtverwaltung|gemeinde|gemeindeverwaltung|landkreis|"
    r"landratsamt|bezirksamt|bezirksregierung|magistrat|rathaus|kommune|"
    r"bundesamt|bundesministerium|bundesagentur|bundeswehr|bundespolizei|"
    r"bundesanstalt|bundesbank|bundesrechnungshof|bundestag|bundesrat|"
    r"landesamt|landesministerium|landesbetrieb|landespolizei|landtag|"
    r"staatsministerium|staatskanzlei|senatsverwaltung|finanzamt|"
    r"arbeitsgericht|amtsgericht|landgericht|oberlandesgericht|"
    r"verwaltungsgericht|polizeipraesidium|berufsfeuerwehr|feuerwehr|"
    r"koerperschaft des oeffentlichen rechts|kdoer|"
    r"anstalt des oeffentlichen rechts|aoer|"
    r"stiftung des oeffentlichen rechts|"
    r"universitaet|hochschule|fachhochschule|universitaetsklinikum|uniklinik|"
    r"schulamt|grundschule|gesamtschule|gymnasium|berufsschule|"
    r"max planck|fraunhofer|helmholtz|leibniz institut|"
    r"deutsche rentenversicherung|aok|ihk|industrie und handelskammer|"
    r"handwerkskammer|aerztekammer|rechtsanwaltskammer|"
    r"stadtwerke|verkehrsbetriebe|baederbetriebe|entsorgungsbetriebe|"
    r"dataport|itdz|ggmbh|"
    r"city of|state of|county of|borough of|municipality|ministry of|"
    r"department of|public school|public university|nhs|"
    r"police department|fire department|civil service)\b",
    re.I,
)

_PRIVATE_LEGAL_FORM_RE = re.compile(
    r"\b(gmbh\s*&\s*co\.?\s*kg|gmbh|mbh|ag|se|kg|ohg|ug|gbr|"
    r"inc\.?|llc|ltd\.?|plc|corp\.?|limited|s\.a\.|b\.v\.)\b",
    re.I,
)

_PRIVATE_EMPLOYER_RE = re.compile(
    r"\b(baeckerei|metzgerei|restaurant|hotel|autohaus|friseur|"
    r"steuerberater|rechtsanwalt|kanzlei|einzelhandel|supermarkt|"
    r"rewe|edeka|aldi|lidl|kaufland|dm drogerie|rossmann|"
    r"amazon|bosch|siemens|bmw|mercedes|volkswagen|sap|telekom|"
    r"vodafone|allianz|deutsche bank|commerzbank|accenture|capgemini|"
    r"bechtle|computacenter|materna)\b",
    re.I,
)

_PUBLIC_CONTRACT_RE = re.compile(
    r"\b(tvoed|tv l|tv v|tv n|tv h|tv ba|"
    r"tarifvertrag fuer den oeffentlichen dienst|"
    r"besoldungsgruppe|besoldung|verbeamtung|beamtenverhaeltnis|"
    r"anstellung im oeffentlichen dienst)\b",
    re.I,
)

_PUBLIC_DESC_RE = re.compile(
    r"\b(oeffentlicher dienst|oeffentlichen dienst|im oeffentlichen dienst|"
    r"behoerde|koerperschaft des oeffentlichen rechts|"
    r"anstalt des oeffentlichen rechts|public sector|civil service|"
    r"government agency|municipal)\b",
    re.I,
)


def classify_employer_sector(job) -> Optional[bool]:
    """Classify whether a JobPosting is from a public-sector employer.

    Returns:
        True  - clearly public-sector employer
        False - clearly private company or staffing agency
        None  - ambiguous (hand off to the LLM classifier)
    """
    company_folded = fold(getattr(job, "company", "") or "")
    title_folded = fold(getattr(job, "title", "") or "")
    desc_folded = fold((getattr(job, "description", "") or "")[:3000])
    url = getattr(job, "url", "") or ""

    # 1. Private temp/staffing/recruiting agencies are private employers.
    if _STAFFING_RE.search(company_folded) or _STAFFING_RE.search(title_folded):
        return False

    # 2. Explicit public-sector URLs or employer names.
    if _PUBLIC_URL_RE.search(url):
        return True
    if _PUBLIC_COMPANY_RE.search(company_folded):
        return True

    # 3. Private legal forms (GmbH, AG, Inc., ...) or well-known private brands.
    #    Note: consultancies often mention "Kunden im oeffentlichen Dienst" in
    #    descriptions, so only defer to the LLM if public-sector pay scales
    #    (TVoeD / TV-L / Besoldung) also appear (e.g. a municipal GmbH).
    has_private_form = bool(_PRIVATE_LEGAL_FORM_RE.search(company_folded))
    has_private_brand = bool(_PRIVATE_EMPLOYER_RE.search(company_folded))
    if has_private_brand:
        return False
    if has_private_form:
        if _PUBLIC_CONTRACT_RE.search(desc_folded):
            return None
        return False

    # 4. No private legal form in company name: check description signals.
    if _PUBLIC_CONTRACT_RE.search(desc_folded) or _PUBLIC_DESC_RE.search(desc_folded):
        return True

    return None
