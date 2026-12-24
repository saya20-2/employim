"""Ausbildung (dual vocational training) domain data and fuzzy matchers.

Source of postings: https://meine-ausbildung-in-deutschland.de (backed by the
IHK-Azubi-Stellenmarkt). The setup offers an "Ausbildung" expertise level for
Germany: selecting it fetches apprenticeship openings within the user's
commute radius, optionally narrowed by industry (Berufsgruppe) and/or by
concrete training occupations.

This module holds neutral data only (groups, occupations, matchers). The
wizard and the scraper import it, but it imports neither of them, which keeps
the import graph acyclic.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Optional, Sequence, Tuple

from .user_profile import TRACK_SERVICE, TRACK_TECHNICAL

# Input scoring below this is rejected; input in [SUGGESTION_FLOOR,
# MATCH_THRESHOLD) is offered as a "did you mean ...?" suggestion.
MATCH_THRESHOLD = 0.60
SUGGESTION_FLOOR = 0.35


@dataclass(frozen=True)
class Berufsgruppe:
    """One occupational group (berufsgruppe[]) of the IHK-Azubi-Stellenmarkt."""
    id: str
    label: str
    aliases: Tuple[str, ...]
    track: str  # default CV track for jobs from this group


@dataclass(frozen=True)
class Ausbildungsberuf:
    """A concrete dual-training occupation used as a search keyword."""
    title: str
    track: str
    aliases: Tuple[str, ...] = ()
    industries: Tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Occupational groups as offered by the backend (the checkbox list; id 0 =
# "Alle" is deliberately NOT registered as a selectable option - no filter is
# represented by an empty selection).
# ---------------------------------------------------------------------------
BERUFSGRUPPEN: Tuple[Berufsgruppe, ...] = (
    Berufsgruppe("23", "Arztberufe",
                 ("arzt", "aerztin", "mediziner", "medicine"), TRACK_TECHNICAL),
    Berufsgruppe("6", "Bauwesen, Handwerk, Umwelt",
                 ("bauwesen", "handwerk", "umwelt", "bau", "construction"),
                 TRACK_TECHNICAL),
    Berufsgruppe("13", "Consulting, Beratung",
                 ("consulting", "beratung"), TRACK_TECHNICAL),
    Berufsgruppe("11", "Einkauf, Materialwirtschaft",
                 ("einkauf", "materialwirtschaft", "procurement", "buying"),
                 TRACK_SERVICE),
    Berufsgruppe("1", "Finanz- u. Rechnungswesen, Controlling, Versicherung",
                 ("finanz", "rechnungswesen", "controlling", "versicherung",
                  "finance", "accounting", "bank"), TRACK_TECHNICAL),
    Berufsgruppe("16", "Forschung/Entwicklung, High-tech/nat.-wiss. Berufe",
                 ("forschung", "entwicklung", "high tech", "hochtech",
                  "naturwissenschaft", "rnd", "research"), TRACK_TECHNICAL),
    Berufsgruppe("2", "Gesundheit, Medizin, Soziales",
                 ("gesundheit", "medizin", "soziales", "health"),
                 TRACK_TECHNICAL),
    Berufsgruppe("3", "Hotel-/Gastgewerbe, Tourismus, Empfang",
                 ("hotel", "gastgewerbe", "tourismus", "empfang",
                  "gastronomie", "hospitality"), TRACK_SERVICE),
    Berufsgruppe("8", "IT/Telekommunikation",
                 ("it", "informatik", "telekommunikation", "ict", "software"),
                 TRACK_TECHNICAL),
    Berufsgruppe("12", "Marketing, PR, Werbung, Design/Multimedia",
                 ("marketing", "pr", "werbung", "design", "multimedia",
                  "public relations"), TRACK_TECHNICAL),
    Berufsgruppe("10", "Organisation/Projektmanagement",
                 ("organisation", "projektmanagement", "organization"),
                 TRACK_TECHNICAL),
    Berufsgruppe("14", "Personalwesen",
                 ("personalwesen", "personal", "hr", "human resources"),
                 TRACK_TECHNICAL),
    Berufsgruppe("27", "Pflege-/Arzthelferberufe",
                 ("pflege", "arzthelfer", "pflegehelfer", "care"),
                 TRACK_TECHNICAL),
    Berufsgruppe("15", "Rechts- und Steuerwesen",
                 ("recht", "steuer", "rechtswesen", "law", "tax"),
                 TRACK_TECHNICAL),
    Berufsgruppe("7", "Sekretariat/Office Management/Verwaltung",
                 ("sekretariat", "office management", "verwaltung",
                  "administration", "secretary"), TRACK_SERVICE),
    Berufsgruppe("9", "Technische Berufe (Ingenieure, Konstrukteure, Architekten)",
                 ("technische berufe", "ingenieur", "konstruktion",
                  "architekt", "engineering"), TRACK_TECHNICAL),
    Berufsgruppe("5", "Transport, Verkehr, Logistik, Lager",
                 ("transport", "verkehr", "logistik", "lager", "logistics"),
                 TRACK_SERVICE),
    Berufsgruppe("18", "Unternehmensfuehrung/Management",
                 ("unternehmensfuehrung", "management"), TRACK_TECHNICAL),
    Berufsgruppe("4", "Vertrieb, Verkauf",
                 ("vertrieb", "verkauf", "sales", "retail"), TRACK_SERVICE),
    Berufsgruppe("17", "Wissenschaft, Aus-/Weiterbildung",
                 ("wissenschaft", "aus und weiterbildung", "science"),
                 TRACK_SERVICE),
)


# ---------------------------------------------------------------------------
# Extra industries the IHK portal has no Berufsgruppe checkbox for. They are
# fetched as free-text keywords instead of a numeric group filter.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ExtraIndustry:
    """A training industry not covered by an IHK Berufsgruppe checkbox."""
    id: str
    label: str
    aliases: Tuple[str, ...]
    keyword: str
    track: str  # default CV track for jobs from this industry


EXTRA_INDUSTRIES: Tuple[ExtraIndustry, ...] = (
    ExtraIndustry("aviation", "Luft- und Flugverkehr / Aviation",
                  ("aviation", "luftfahrt", "flug", "flughafen", "airport",
                   "aircraft", "avionics", "cabin crew", "airline"),
                  "luftfahrt", TRACK_TECHNICAL),
    ExtraIndustry("media", "Medien / Journalismus",
                  ("medien", "media", "journalismus", "medientechnik",
                   "medientechnologie", "redaktion", "presse", "news",
                   "mediengestaltung", "medieninformatik",
                   "medienmanagement"),
                  "medien", TRACK_TECHNICAL),
)


# ---------------------------------------------------------------------------
# Concrete training occupations (search keywords). The track decides which CV
# the bot attaches; it is only a tentative hint - the LLM classifier may
# override it per posting.
# ---------------------------------------------------------------------------
AUSBILDUNG_VOCABULARY: Tuple[Ausbildungsberuf, ...] = (
    # technical / IT / engineering / health
    Ausbildungsberuf("Fachinformatiker", TRACK_TECHNICAL,
                     ("it", "informatik", "informatiker", "software",
                      "softwareentwicklung"),
                     ("8",)),
    Ausbildungsberuf("IT-Systemelektroniker", TRACK_TECHNICAL,
                     ("it systemelektronik", "systemelektroniker",
                      "it techniker"),
                     ("8", "9")),
    Ausbildungsberuf("Informationselektroniker", TRACK_TECHNICAL,
                     ("informationselektronik",),
                     ("8", "9", "6")),
    Ausbildungsberuf("Kfz-Mechatroniker", TRACK_TECHNICAL,
                     ("kfz", "kfz mechatronik", "automotive",
                      "kraftfahrzeug"),
                     ("6", "9")),
    Ausbildungsberuf("Mechatroniker", TRACK_TECHNICAL, ("mechatronik",),
                     ("6", "9")),
    Ausbildungsberuf("Elektroniker", TRACK_TECHNICAL,
                     ("elektro", "elektrotechnik"),
                     ("6", "9")),
    Ausbildungsberuf("Industriemechaniker", TRACK_TECHNICAL,
                     ("industriemechanik",),
                     ("6", "9")),
    Ausbildungsberuf("Zerspanungsmechaniker", TRACK_TECHNICAL,
                     ("zerspanung",),
                     ("6", "9")),
    Ausbildungsberuf("Tischler", TRACK_TECHNICAL,
                     ("tischlerei", "carpenter"),
                     ("6",)),
    Ausbildungsberuf("Fluggeraetemechaniker", TRACK_TECHNICAL,
                     ("fluggeraetemechatroniker", "aviation", "aircraft",
                      "flugmechaniker"),
                     ("aviation", "9", "6")),
    Ausbildungsberuf("Mediengestalter", TRACK_TECHNICAL,
                     ("medien", "mediengestaltung", "media designer"),
                     ("media", "12")),
    Ausbildungsberuf("Bankkaufmann", TRACK_TECHNICAL, ("bank", "banking"),
                     ("1",)),
    Ausbildungsberuf("Steuerfachangestellter", TRACK_TECHNICAL,
                     ("steuer", "steuerfach", "tax"),
                     ("15", "1")),
    Ausbildungsberuf("Rechtsanwaltsfachangestellter", TRACK_TECHNICAL,
                     ("rechtsanwalt", "legal"),
                     ("15",)),
    Ausbildungsberuf("Pflegefachmann", TRACK_TECHNICAL,
                     ("pflege", "nursing", "pflegefachkraft"),
                     ("2", "27")),
    Ausbildungsberuf("Gesundheits- und Krankenpfleger", TRACK_TECHNICAL,
                     ("krankenpfleger", "krankenpflege", "nurse"),
                     ("2", "27")),
    Ausbildungsberuf("Altenpfleger", TRACK_TECHNICAL, ("altenpflege",),
                     ("2", "27")),
    Ausbildungsberuf("Pharmazeutisch-technischer Assistent", TRACK_TECHNICAL,
                     ("pta", "pharmazie"),
                     ("2", "23", "16")),
    Ausbildungsberuf("Zahnmedizinischer Fachangestellter", TRACK_TECHNICAL,
                     ("zmf", "zahnmedizin", "dental"),
                     ("23", "27", "2")),
    Ausbildungsberuf("Notfallsanitaeter", TRACK_TECHNICAL,
                     ("rettungsdienst", "rettungssanitaeter", "paramedic"),
                     ("2", "27")),
    Ausbildungsberuf("Medizinische Fachangestellte", TRACK_TECHNICAL,
                     ("mfa", "arztpraxis", "medical assistant"),
                     ("23", "27", "2")),
    # service / retail / gastronomy / logistics / administration
    Ausbildungsberuf("Kellner", TRACK_SERVICE,
                     ("waiter", "kellnerin", "servicekraft"),
                     ("3",)),
    Ausbildungsberuf("Fachkraft im Gastgewerbe", TRACK_SERVICE,
                     ("gastgewerbe", "gastronomie", "gastro"),
                     ("3",)),
    Ausbildungsberuf("Restaurantfachmann", TRACK_SERVICE,
                     ("restaurant", "restaurantfachkraft"),
                     ("3",)),
    Ausbildungsberuf("Hotelfachmann", TRACK_SERVICE,
                     ("hotel", "hotellerie"),
                     ("3",)),
    Ausbildungsberuf("Systemgastronom", TRACK_SERVICE,
                     ("systemgastronomie",),
                     ("3",)),
    Ausbildungsberuf("Koch", TRACK_SERVICE, ("cook", "cuisine"),
                     ("3",)),
    Ausbildungsberuf("Baecker", TRACK_SERVICE,
                     ("baeckerei", "baking", "baker"),
                     ("6", "3")),
    Ausbildungsberuf("Konditor", TRACK_SERVICE, ("konditorei", "pastry"),
                     ("6", "3")),
    Ausbildungsberuf("Industriekaufmann", TRACK_SERVICE, ("industrie",),
                     ("4", "7", "11", "1", "10", "18")),
    Ausbildungsberuf("Einzelhandelskaufmann", TRACK_SERVICE,
                     ("einzelhandel", "retail", "handel"),
                     ("4",)),
    Ausbildungsberuf("Gross- und Aussenhandelskaufmann", TRACK_SERVICE,
                     ("grosshandel", "wholesale", "aussenhandel"),
                     ("4", "11", "5")),
    Ausbildungsberuf("Fachlagerist", TRACK_SERVICE,
                     ("lager", "lagerwirtschaft", "warehouse"),
                     ("5", "11")),
    Ausbildungsberuf("Berufskraftfahrer", TRACK_SERVICE,
                     ("lkw", "fahrer", "truck driver"),
                     ("5",)),
    Ausbildungsberuf("Kaufmann fuer Spedition und Logistikdienstleistung",
                     TRACK_SERVICE,
                     ("spedition", "logistik", "freight forwarding"),
                     ("5",)),
    Ausbildungsberuf("Kaufmann fuer Bueromanagement", TRACK_SERVICE,
                     ("bueromanagement", "office management", "buero",
                      "office"),
                     ("7", "10", "13", "14", "18")),
    Ausbildungsberuf("Erzieher", TRACK_SERVICE,
                     ("erziehung", "kita", "educator"),
                     ("2", "17")),
    # Broad commercial request, not a concrete occupation: sent to the
    # portal as-is it mostly matches retail postings, so it is expanded to
    # SALES_COMMERCIAL_OCCUPATIONS at fetch time and retail hits are opted
    # out (see resolve_ausbildung_queries / is_retail_posting).
    Ausbildungsberuf("Kaufmaennische Ausbildung", TRACK_SERVICE,
                     ("kaufmaennisch", "commercial"),
                     ("1", "4", "7", "10", "11", "13", "14", "18")),
)


def occupations_for_industries(
    group_ids: Sequence[str],
) -> Tuple[Ausbildungsberuf, ...]:
    """Return training occupations matching any of the selected industry IDs.

    An empty selection means no industry filter, returning the full vocabulary.
    """
    if not group_ids:
        return AUSBILDUNG_VOCABULARY
    selected = set(group_ids)
    return tuple(
        occ for occ in AUSBILDUNG_VOCABULARY
        if any(gid in selected for gid in occ.industries)
    )


def _similarity(a: str, b: str) -> float:
    """Same fuzzy scoring as the wizard: umlaut folding + containment bonus."""
    from .umlaute import fold
    fa, fb = fold(a), fold(b)
    if fa == fb:
        return 1.0
    ratio = SequenceMatcher(None, fa, fb).ratio()
    if fa and fa in fb:
        ratio = max(ratio, 0.90)
    return ratio


def match_ausbildung_title(
    text: str,
    candidates: Optional[Sequence[Ausbildungsberuf]] = None,
) -> Tuple[Optional[Ausbildungsberuf], float]:
    """Best fuzzy match among training occupations, with score."""
    pool = AUSBILDUNG_VOCABULARY if candidates is None else candidates
    best, best_score = None, 0.0
    for entry in pool:
        for cand in (entry.title, *entry.aliases):
            score = _similarity(text, cand)
            if score > best_score:
                best, best_score = entry, score
    return best, best_score


# ---------------------------------------------------------------------------
# Broad commercial requests ("Kaufmaennische Ausbildung") are expanded to
# the concrete, sales-oriented commercial occupations below, and retail
# postings are filtered out of the results.
# ---------------------------------------------------------------------------
BROAD_COMMERCIAL_TITLE = "Kaufmaennische Ausbildung"

SALES_COMMERCIAL_OCCUPATIONS: Tuple[str, ...] = (
    "Industriekaufmann",
    "Gross- und Aussenhandelskaufmann",
)

RETAIL_TITLE_FRAGMENTS: Tuple[str, ...] = (
    "einzelhandel", "einzelhaendl", "retail",
)

_OCCUPATION_EXCLUDE_PATTERNS: dict[str, str] = {
    "Fachinformatiker": r"\bfachinformatiker\w*\b",
    "IT-Systemelektroniker": r"\bit\s*system\s*elektroniker\w*\b",
    "Informationselektroniker": r"\binformationselektroniker\w*\b",
    "Kfz-Mechatroniker": r"\b(?:kfz|kraftfahrzeug)\s*mechatroniker\w*\b",
    "Mechatroniker": r"(?<!kfz )(?<!kraftfahrzeug )\bmechatroniker\w*\b",
    "Elektroniker": r"(?<!it system )\belektroniker\w*\b",
    "Industriemechaniker": r"\bindustriemechaniker\w*\b",
    "Zerspanungsmechaniker": r"\bzerspanungsmechaniker\w*\b",
    "Tischler": r"\b(?:tischler|schreiner)\w*\b",
    "Fluggeraetemechaniker": r"\bfluggeraetemecha\w*\b",
    "Mediengestalter": r"\bmediengestalter\w*\b",
    "Bankkaufmann": r"\bbankkauf\w+\b",
    "Steuerfachangestellter": r"\bsteuerfachangestellt\w*\b",
    "Rechtsanwaltsfachangestellter": r"\brechtsanwaltsfachangestellt\w*\b",
    "Pflegefachmann": r"\bpflegefach(?:mann|frau|kraft|kraefte)\b",
    "Gesundheits- und Krankenpfleger": r"\b(?:gesundheits und )?krankenpfleg\w*\b",
    "Altenpfleger": r"\baltenpfleg\w*\b",
    "Pharmazeutisch-technischer Assistent": r"\b(?:pharmazeutisch technisch\w* assistent\w*|pta)\b",
    "Zahnmedizinischer Fachangestellter": r"\b(?:zahnmedizinisch\w* fachangestellt\w*|zfa|zmf)\b",
    "Notfallsanitaeter": r"\bnotfallsanitaeter\w*\b",
    "Medizinische Fachangestellte": r"\b(?:medizinisch\w* fachangestellt\w*|mfa)\b",
    "Kellner": r"\bkellner\w*\b",
    "Fachkraft im Gastgewerbe": r"\b(?:fachkraft im )?gastgewerbe\w*\b",
    "Restaurantfachmann": r"\brestaurantfach\w*\b",
    "Hotelfachmann": r"\bhotelfach\w*\b",
    "Systemgastronom": r"\bsystemgastronom\w*\b",
    "Koch": r"\b(?:koch|koechin|koechinnen)\b",
    "Baecker": r"\bbaecker\w*\b",
    "Konditor": r"\bkonditor\w*\b",
    "Industriekaufmann": r"\bindustriekauf\w+\b",
    "Einzelhandelskaufmann": r"\beinzelhandel\w*\b",
    "Gross- und Aussenhandelskaufmann": r"\b(?:gross und )?aussenhandel\w*\b",
    "Fachlagerist": r"\b(?:fach)?lagerist\w*\b",
    "Berufskraftfahrer": r"\bberufskraftfahrer\w*\b",
    "Kaufmann fuer Spedition und Logistikdienstleistung": r"\b(?:spedition und logistik\w*|speditionskauf\w*)\b",
    "Kaufmann fuer Bueromanagement": r"\b(?:bueromanagement|buerokauf\w+)\b",
    "Erzieher": r"\berzieher\w*\b",
    "Kaufmaennische Ausbildung": r"\b(?:kaufmann\w*|kauffrau\w*|kaufleute|kaufmaennisch\w*|einzelhandel\w*)\b",
}


def is_retail_posting(title: str) -> bool:
    """True for retail-flavoured training postings (Kaufmann/-frau im
    Einzelhandel, Einzelhandelskaufmann, Retail, ...)."""
    from .umlaute import fold
    folded = fold(title or "")
    return any(frag in folded for frag in RETAIL_TITLE_FRAGMENTS)


def is_excluded_ausbildung(title: str, excluded: Sequence[str]) -> bool:
    """True when a posting title matches any excluded training occupation."""
    if not excluded or not title:
        return False
    from .umlaute import fold
    folded = fold(title)
    for exc in excluded:
        if not exc:
            continue
        pattern = _OCCUPATION_EXCLUDE_PATTERNS.get(exc)
        if pattern:
            if re.search(pattern, folded):
                return True
        else:
            fe = fold(exc)
            if fe and re.search(rf"\b{re.escape(fe)}\w*\b", folded):
                return True
    return False


def is_excluded_extra_industry(title: str,
                               excluded_ids: Sequence[str]) -> bool:
    """True when a posting title belongs to an excluded ExtraIndustry."""
    if not excluded_ids or not title:
        return False
    from .umlaute import fold
    folded = fold(title)
    for gid in excluded_ids:
        extra = extra_by_id(gid)
        if extra is None:
            continue
        for kw in (extra.keyword, *extra.aliases):
            fk = fold(kw)
            if fk and re.search(rf"\b{re.escape(fk)}\w*\b", folded):
                return True
    return False


def resolve_ausbildung_queries(
        keywords: Sequence[str]) -> Tuple[List[str], bool]:
    """Map requested training occupations onto portal search queries.

    A broad commercial request ("Kaufmaennische Ausbildung") is replaced by
    the concrete sales-oriented commercial occupations and flags retail
    postings for exclusion; any other keyword passes through unchanged.
    Returns (queries, exclude_retail). An explicitly requested retail
    occupation disables the exclusion so it keeps working.
    """
    queries: List[str] = []
    broad_requested = False
    for kw in keywords or ():
        text = (kw or "").strip()
        if not text:
            continue
        match, score = match_ausbildung_title(text)
        if (match is not None and match.title == BROAD_COMMERCIAL_TITLE
                and score >= MATCH_THRESHOLD):
            broad_requested = True
            continue
        if text not in queries:
            queries.append(text)
    exclude_retail = broad_requested and not any(
        is_retail_posting(kw) for kw in queries)
    if broad_requested:
        for occupation in SALES_COMMERCIAL_OCCUPATIONS:
            if occupation not in queries:
                queries.append(occupation)
    return queries, exclude_retail


def group_by_id(group_id: str) -> Optional[Berufsgruppe]:
    return next((g for g in BERUFSGRUPPEN if g.id == group_id), None)


def extra_by_id(group_id: str) -> Optional[ExtraIndustry]:
    return next((g for g in EXTRA_INDUSTRIES if g.id == group_id), None)


def all_industries():
    """Selectable training industries: IHK groups first, then extra industries."""
    return tuple(BERUFSGRUPPEN) + tuple(EXTRA_INDUSTRIES)


def group_label(group_id: str) -> str:
    group = group_by_id(group_id)
    if group is not None:
        return group.label
    extra = extra_by_id(group_id)
    return extra.label if extra else group_id


def match_industry(text: str):
    """Best fuzzy match among all training industries (IHK groups + extras)."""
    best, best_score = None, 0.0
    for group in all_industries():
        for cand in (group.label, *group.aliases):
            score = _similarity(text, cand)
            if score > best_score:
                best, best_score = group, score
    return best, best_score


def is_duales_studium(title: str) -> bool:
    """True when a posting title refers to a Duales-Studium programme."""
    from .umlaute import fold
    folded = fold(title)
    return "studium" in folded or "studien" in folded


def resolve_ausbildung_track(title: str,
                             group_ids: Sequence[str] = ()) -> str:
    """Tentative track for a fetched Ausbildung posting (LLM may override)."""
    best, score = match_ausbildung_title(title)
    if best is not None and score >= MATCH_THRESHOLD:
        return best.track
    ids = set(group_ids or ())
    hints = {g.track for g in all_industries() if g.id in ids}
    if len(hints) == 1:
        return hints.pop()
    return TRACK_SERVICE