"""Interactive first-run setup: asks for all search + personal details and
stores them in user_profile.json (gitignored).

The first question is which country you are searching in - everything else
(position vocabulary, postal-code format, default job boards, cover-letter
language) adapts to it. Next you choose the employer sector (all employers
or public sector / Oeffentlicher Dienst only), followed by the same decision
tree of expertise level, industries/positions, location, and commute.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .ausbildung import (MATCH_THRESHOLD, SUGGESTION_FLOOR, all_industries,
                         group_label, match_ausbildung_title, match_industry)
from .env_setup import prompt_environment_type
from .markets import (COUNTRIES, Country, INDUSTRIES, country,
                      city_for_postal, is_valid_postal, language_for,
                      match_country)
from .public_sector import (SECTOR_PUBLIC, SECTORS, is_public_sector_term,
                            match_sector, sector_label)
from .umlaute import fold
from .user_profile import TRACK_SERVICE, TRACK_TECHNICAL, UserProfile

# ---------------------------------------------------------------------------
# Position vocabularies per language. Each entry is
# (canonical title, track, industry) - the track decides which CV the bot
# attaches, the industry ("" = none) can activate an industry portal.
# Kept intentionally generic.
# ---------------------------------------------------------------------------
POSITION_VOCABULARY_DE: List[Tuple[str, str, str]] = [
    # technical / IT
    ("IT-Techniker", TRACK_TECHNICAL, "it"),
    ("IT-Servicetechniker", TRACK_TECHNICAL, "it"),
    ("IT-Supportmitarbeiter", TRACK_TECHNICAL, "it"),
    ("Helpdesk-Mitarbeiter", TRACK_TECHNICAL, "it"),
    ("1st Level Support", TRACK_TECHNICAL, "it"),
    ("2nd Level Support", TRACK_TECHNICAL, "it"),
    ("Desktop-Support", TRACK_TECHNICAL, "it"),
    ("Field Service Technician", TRACK_TECHNICAL, "it"),
    ("Systemtechniker", TRACK_TECHNICAL, "it"),
    ("IT-Systemelektroniker", TRACK_TECHNICAL, "it"),
    ("Fachinformatiker", TRACK_TECHNICAL, "it"),
    ("Anwendungsdeveloper", TRACK_TECHNICAL, "it"),
    ("Testmanager IT", TRACK_TECHNICAL, "it"),
    ("DevOps Engineer", TRACK_TECHNICAL, "it"),
    # aviation (activates the career.aero portal)
    ("Pilot", TRACK_TECHNICAL, "aviation"),
    ("Fluggeraetemechaniker", TRACK_TECHNICAL, "aviation"),
    ("Luftfahrttechniker", TRACK_TECHNICAL, "aviation"),
    ("Avionikelektroniker", TRACK_TECHNICAL, "aviation"),
    ("Flugdisponent", TRACK_TECHNICAL, "aviation"),
    ("Cabin Crew", TRACK_SERVICE, "aviation"),
    ("Flugbegleiter", TRACK_SERVICE, "aviation"),
    # service / retail / gastronomy
    ("Bartender", TRACK_SERVICE, ""),
    ("Barkeeper", TRACK_SERVICE, ""),
    ("Barista", TRACK_SERVICE, ""),
    ("Kellner", TRACK_SERVICE, ""),
    ("Servicekraft", TRACK_SERVICE, ""),
    ("Koch", TRACK_SERVICE, ""),
    ("Kellereifachverkaufer", TRACK_SERVICE, ""),
    ("Verkaufsmitarbeiter", TRACK_SERVICE, ""),
    ("Verkaeufer", TRACK_SERVICE, ""),
    ("Verkaufshelfer", TRACK_SERVICE, ""),
    ("Regalpflege", TRACK_SERVICE, ""),
    ("Lagerhelfer", TRACK_SERVICE, ""),
    ("Kassierer", TRACK_SERVICE, ""),
    ("Filialmitarbeiter", TRACK_SERVICE, ""),
    ("Aushilfe", TRACK_SERVICE, ""),
    ("Empfangsmitarbeiter", TRACK_SERVICE, ""),
    ("Hotelfachmann", TRACK_SERVICE, ""),
    # medical (activates the Jobicy healthcare board)
    ("Pflegefachkraft", TRACK_TECHNICAL, "medical"),
    ("Gesundheits- und Krankenpfleger", TRACK_TECHNICAL, "medical"),
    ("Altenpfleger", TRACK_TECHNICAL, "medical"),
    ("Arzt", TRACK_TECHNICAL, "medical"),
    ("Physiotherapeut", TRACK_TECHNICAL, "medical"),
    ("Medizinische Fachangestellte", TRACK_SERVICE, "medical"),
    # accounting / finance (activates the Jobicy accounting board)
    ("Buchhalter", TRACK_TECHNICAL, "accounting"),
    ("Bilanzbuchhalter", TRACK_TECHNICAL, "accounting"),
    ("Steuerfachangestellter", TRACK_TECHNICAL, "accounting"),
    ("Sachbearbeiter Buchhaltung", TRACK_TECHNICAL, "accounting"),
    ("Finanzassistent", TRACK_TECHNICAL, "accounting"),
    # sales (activates the Jobicy sales board)
    ("Vertriebsmitarbeiter", TRACK_SERVICE, "sales"),
    ("Aussenverkaeufer", TRACK_SERVICE, "sales"),
    ("Handelsvertreter", TRACK_SERVICE, "sales"),
    ("Sales Manager", TRACK_TECHNICAL, "sales"),
    ("Key Account Manager", TRACK_TECHNICAL, "sales"),
    # engineering (activates the Jobicy engineering board)
    ("Ingenieur", TRACK_TECHNICAL, "engineering"),
    ("Elektroingenieur", TRACK_TECHNICAL, "engineering"),
    ("Mechatroniker", TRACK_TECHNICAL, "engineering"),
    # media (activates the Jobicy media board)
    ("Mediengestalter", TRACK_TECHNICAL, "media"),
    ("Medientechniker", TRACK_TECHNICAL, "media"),
    ("Redakteur", TRACK_SERVICE, "media"),
    ("Journalist", TRACK_SERVICE, "media"),
    ("Videoeditor", TRACK_SERVICE, "media"),
    # education (activates the Jobicy education board)
    ("Lehrer", TRACK_SERVICE, "education"),
    ("Grundschullehrer", TRACK_SERVICE, "education"),
    ("Erzieher", TRACK_SERVICE, "education"),
    # government / public sector (activates the ReliefWeb board)
    ("Verwaltungsmitarbeiter", TRACK_SERVICE, "government"),
    ("Verwaltungsfachangestellter", TRACK_TECHNICAL, "government"),
    ("Sachbearbeiter oeffentliche Verwaltung", TRACK_TECHNICAL, "government"),
]

POSITION_VOCABULARY_EN: List[Tuple[str, str, str]] = [
    # technical / IT
    ("IT Technician", TRACK_TECHNICAL, "it"),
    ("IT Support Specialist", TRACK_TECHNICAL, "it"),
    ("Helpdesk Agent", TRACK_TECHNICAL, "it"),
    ("1st Level Support", TRACK_TECHNICAL, "it"),
    ("2nd Level Support", TRACK_TECHNICAL, "it"),
    ("Desktop Support", TRACK_TECHNICAL, "it"),
    ("Field Service Technician", TRACK_TECHNICAL, "it"),
    ("Systems Administrator", TRACK_TECHNICAL, "it"),
    ("Network Administrator", TRACK_TECHNICAL, "it"),
    ("Software Developer", TRACK_TECHNICAL, "it"),
    ("QA Engineer", TRACK_TECHNICAL, "it"),
    ("DevOps Engineer", TRACK_TECHNICAL, "it"),
    # aviation (activates the career.aero portal)
    ("Pilot", TRACK_TECHNICAL, "aviation"),
    ("First Officer", TRACK_TECHNICAL, "aviation"),
    ("Aircraft Maintenance Technician", TRACK_TECHNICAL, "aviation"),
    ("Avionics Technician", TRACK_TECHNICAL, "aviation"),
    ("Flight Dispatcher", TRACK_TECHNICAL, "aviation"),
    ("Cabin Crew", TRACK_SERVICE, "aviation"),
    ("Flight Attendant", TRACK_SERVICE, "aviation"),
    ("Airport Ground Staff", TRACK_SERVICE, "aviation"),
    # service / retail / hospitality
    ("Bartender", TRACK_SERVICE, ""),
    ("Barista", TRACK_SERVICE, ""),
    ("Waiter", TRACK_SERVICE, ""),
    ("Server", TRACK_SERVICE, ""),
    ("Cook", TRACK_SERVICE, ""),
    ("Kitchen Assistant", TRACK_SERVICE, ""),
    ("Retail Assistant", TRACK_SERVICE, ""),
    ("Sales Assistant", TRACK_SERVICE, ""),
    ("Shop Assistant", TRACK_SERVICE, ""),
    ("Stock Assistant", TRACK_SERVICE, ""),
    ("Warehouse Worker", TRACK_SERVICE, ""),
    ("Cashier", TRACK_SERVICE, ""),
    ("Receptionist", TRACK_SERVICE, ""),
    ("Hotel Staff", TRACK_SERVICE, ""),
    # medical (activates the Jobicy healthcare board)
    ("Registered Nurse", TRACK_TECHNICAL, "medical"),
    ("Nurse Practitioner", TRACK_TECHNICAL, "medical"),
    ("Physician", TRACK_TECHNICAL, "medical"),
    ("Medical Assistant", TRACK_SERVICE, "medical"),
    ("Radiologic Technologist", TRACK_TECHNICAL, "medical"),
    ("Physical Therapist", TRACK_TECHNICAL, "medical"),
    # accounting / finance (activates the Jobicy accounting board)
    ("Accountant", TRACK_TECHNICAL, "accounting"),
    ("Bookkeeper", TRACK_TECHNICAL, "accounting"),
    ("Tax Assistant", TRACK_TECHNICAL, "accounting"),
    ("Financial Analyst", TRACK_TECHNICAL, "accounting"),
    # sales (activates the Jobicy sales board)
    ("Sales Manager", TRACK_TECHNICAL, "sales"),
    ("Account Executive", TRACK_TECHNICAL, "sales"),
    ("Sales Representative", TRACK_SERVICE, "sales"),
    ("Business Development Manager", TRACK_TECHNICAL, "sales"),
    # engineering (activates the Jobicy engineering board)
    ("Mechanical Engineer", TRACK_TECHNICAL, "engineering"),
    ("Electrical Engineer", TRACK_TECHNICAL, "engineering"),
    ("Civil Engineer", TRACK_TECHNICAL, "engineering"),
    # media (activates the Jobicy media board)
    ("Media Specialist", TRACK_SERVICE, "media"),
    ("Journalist", TRACK_SERVICE, "media"),
    ("Video Editor", TRACK_SERVICE, "media"),
    ("Content Creator", TRACK_SERVICE, "media"),
    # education (activates the Jobicy education board)
    ("Teacher", TRACK_SERVICE, "education"),
    ("Professor", TRACK_SERVICE, "education"),
    ("Tutor", TRACK_SERVICE, "education"),
    # government / public sector (activates the ReliefWeb board)
    ("Public Administrator", TRACK_TECHNICAL, "government"),
    ("Policy Analyst", TRACK_TECHNICAL, "government"),
    ("Program Officer", TRACK_SERVICE, "government"),
]


def vocabulary_for(language: str) -> List[Tuple[str, str, str]]:
    return POSITION_VOCABULARY_DE if language == "de" else POSITION_VOCABULARY_EN


def industry_by_title(language: str) -> Dict[str, str]:
    return {title: ind for title, _track, ind in vocabulary_for(language)}


# ---------------------------------------------------------------------------
# Low-level input helpers
# ---------------------------------------------------------------------------
def _ask(prompt: str, *, allow_empty: bool = False, default: str = "") -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default:
            return default
        if not raw and not allow_empty:
            print("  Please enter a value.")
            continue
        return raw


def _ask_int(prompt: str, *, lo: int, hi: int, default: int) -> int:
    while True:
        raw = _ask(f"{prompt} ({lo}-{hi})", default=str(default))
        if re.fullmatch(r"\d+", raw):
            value = int(raw)
            if lo <= value <= hi:
                return value
        print(f"  Please enter a whole number between {lo} and {hi}.")


def _similarity(a: str, b: str) -> float:
    fa, fb = fold(a), fold(b)
    if fa == fb:
        return 1.0
    ratio = SequenceMatcher(None, fa, fb).ratio()
    # token containment bonus: "it techniker" inside "junior it techniker"
    if fa and fa in fb:
        ratio = max(ratio, 0.90)
    return ratio


def _match_position(text: str, vocab: List[Tuple[str, str, str]]) -> Optional[str]:
    """Best fuzzy match in the vocabulary, or None if nothing is close."""
    best, best_score = None, 0.0
    for title, _track, _ind in vocab:
        score = _similarity(text, title)
        if score > best_score:
            best, best_score = title, score
    if best_score >= 0.60:
        return best
    return None


def _track_of(vocab: List[Tuple[str, str, str]], title: str) -> str:
    return next(tr for t, tr, _ind in vocab if t == title)


def _match_industry(text: str) -> Optional[Tuple[str, str]]:
    """(key, label) of the industry portal closest to a free-text position,
    or None if nothing is close. Used as a fallback when the position is not
    in the vocabulary, so entries like "Medienmanager" still activate the
    matching industry portal."""
    best, best_score = None, 0.0
    for key, industry in INDUSTRIES.items():
        for cand in (key, industry.label, *industry.keywords):
            score = _similarity(text, cand)
            if score > best_score:
                best, best_score = (key, industry.label), score
    if best_score >= 0.85:
        return best
    return None


def _ask_country(profile: UserProfile) -> Country:
    print("\nWhich country are you searching for jobs in?")
    for i, c in enumerate(COUNTRIES.values(), start=1):
        print(f"  {i}. {c.label}")
    print("  (type a number, or the name - typos are matched automatically)")
    while True:
        raw = _ask("Country")
        if raw.isdigit() and 1 <= int(raw) <= len(COUNTRIES):
            found = list(COUNTRIES.values())[int(raw) - 1]
            print(f"  -> {found.label}")
            profile.country = found.key
            return found
        found = match_country(raw)
        if found is not None:
            print(f"  -> {found.label}")
            profile.country = found.key
            return found
        print("  Sorry, I did not catch that. Please pick one of the listed countries.")


def _ask_sector(profile: UserProfile, country_def: Country) -> str:
    """Ask whether to include all employers or public sector only."""
    print("\nWhich employer sector are you looking for?")
    for i, (_key, label, _aliases) in enumerate(SECTORS, start=1):
        print(f"  {i}. {label}")
    if country_def.language == "de":
        print("  (press Enter for 'All employers', or type 'Oeffentlicher Dienst' / 'public')")
    else:
        print("  (press Enter for 'All employers', or type 'public sector')")
    while True:
        raw = _ask("Sector", allow_empty=True, default="1")
        if raw.isdigit() and 1 <= int(raw) <= len(SECTORS):
            key = SECTORS[int(raw) - 1][0]
            profile.sector = key
            print(f"  -> {sector_label(key)}")
            return key
        found = match_sector(raw)
        if found is not None:
            profile.sector = found
            print(f"  -> {sector_label(found)}")
            return found
        print("  Please enter 1 (all), 2 / 'Oeffentlicher Dienst' / 'public'.")


# ---------------------------------------------------------------------------
# Expertise level: regular qualified jobs, dual vocational training
# (Ausbildung) or a Duales Studium. The training levels are currently only
# supported for Germany (source: meine-ausbildung-in-deutschland.de).
# ---------------------------------------------------------------------------
EXPERTISE_LEVELS: List[Tuple[str, str, Tuple[str, ...]]] = [
    ("qualified", "Qualified hire (regular job positions)",
     ("qualified", "qualifiziert", "fachkraft", "role", "job", "position",
      "beruf")),
    ("ausbildung", "Ausbildung (dual vocational training)",
     ("ausbildung", "ausbildungplatz", "ausbildungsstelle", "ausbildung",
      "lehre", "duale ausbildung", "azubi", "apprenticeship",
      "vocational training")),
    ("duales_studium", "Duales Studium (dual study programme)",
     ("duales studium", "dual study", "dual studies", "studium",
      "studienplatz", "duales studienprogramm")),
]


def _ask_expertise(profile: UserProfile, country_def: Country) -> str:
    """Ask whether the user wants a qualified role or an Ausbildung.

    Only Germany currently has an Ausbildung data source; Austria and
    Switzerland get a note and fall back to the regular positions flow. The
    Duales-Studium level is treated as a separate programme, not part of the
    Ausbildung level.
    """
    if country_def.key != "germany":
        if country_def.key in ("austria", "switzerland"):
            print("\nNote: Ausbildung search is currently Germany-only "
                  "(source: meine-ausbildung-in-deutschland.de).")
        profile.expertise_level = "qualified"
        return "qualified"
    print("\nWhat kind of opportunity are you looking for?")
    for i, (_key, label, _aliases) in enumerate(EXPERTISE_LEVELS, start=1):
        print(f"  {i}. {label}")
    print("  (type a number, or the name - typos are matched automatically)")
    while True:
        raw = _ask("Expertise level")
        if raw.isdigit() and 1 <= int(raw) <= len(EXPERTISE_LEVELS):
            key = EXPERTISE_LEVELS[int(raw) - 1][0]
            profile.expertise_level = key
            print(f"  -> {key}")
            return key
        folded = fold(raw)
        for key, _label, aliases in EXPERTISE_LEVELS:
            candidates = (fold(key), *(fold(alias) for alias in aliases))
            if folded in candidates:
                profile.expertise_level = key
                print(f"  -> {key}")
                return key
        best_key, best_score = "", 0.0
        for key, _label, aliases in EXPERTISE_LEVELS:
            score = max([_similarity(raw, key),
                         *(_similarity(raw, alias) for alias in aliases)])
            if score > best_score:
                best_key, best_score = key, score
        if best_score >= MATCH_THRESHOLD:
            profile.expertise_level = best_key
            print(f"  -> {best_key}")
            return best_key
        print("  Please answer 1, 2 or 3.")


def _ask_fuzzy_list(question: str, prompt: str, *, matcher, name_of,
                    on_public_sector=None) -> List:
    """Ask for a comma-separated list and fuzzy-match every entry.

    matcher(text) -> (best, score); entries scoring below SUGGESTION_FLOOR
    are rejected, entries in [SUGGESTION_FLOOR, MATCH_THRESHOLD) are offered
    as "did you mean ...?" suggestions. Empty input (or "alle"/"all"/...)
    returns an empty list, meaning "no filter".
    """
    print(f"\n{question}")
    while True:
        raw = _ask(prompt, allow_empty=True)
        if not raw.strip() or fold(raw).strip() in ("alle", "all", "none",
                                                     "keine"):
            return []
        entries = [e.strip() for e in raw.split(",") if e.strip()]
        if on_public_sector is not None:
            filtered: List[str] = []
            sector_hit = False
            for entry in entries:
                if is_public_sector_term(entry):
                    on_public_sector()
                    sector_hit = True
                else:
                    filtered.append(entry)
            if sector_hit:
                print("  -> Public-sector filter enabled "
                      "(private companies will be excluded).")
                if not filtered:
                    return []
                entries = filtered
        accepted: List = []
        unknown: List[str] = []
        for entry in entries:
            best, score = matcher(entry)
            if best is None or score < SUGGESTION_FLOOR:
                unknown.append(entry)
            elif score >= MATCH_THRESHOLD:
                if best not in accepted:
                    accepted.append(best)
            else:
                answer = _ask(
                    f"Closest match for '{entry}': {name_of(best)} - "
                    f"use that? (j/n)").lower()
                if answer in ("j", "ja", "y", "yes"):
                    if best not in accepted:
                        accepted.append(best)
                else:
                    unknown.append(entry)
        if unknown:
            print(f"  Could not match: {', '.join(unknown)}")
            print("  Try again, or rephrase (typos are matched automatically).")
            continue
        print("  Matched:")
        for item in accepted:
            print(f"    - {name_of(item)}")
        confirm = _ask("Keep these? (j/n)", default="j").lower()
        if confirm in ("j", "ja", "y", "yes", ""):
            return accepted


def _ask_ausbildung(profile: UserProfile, level: str = "ausbildung") -> None:
    """Optional industry (+ occupation) filters for the training search.

    level is "ausbildung" or "duales_studium". Duales-Studium programmes are
    a separate thing from an Ausbildung: the duales_studium level keeps only
    dual-study postings, while the ausbildung level can opt in to also
    include them. Training occupations are only asked for the ausbildung
    level - the vocabulary holds apprenticeship titles, which would wrongly
    intersect with dual-study postings.
    """
    label = ("Duales Studium" if level == "duales_studium" else "Ausbildung")
    print(f"\n{label} search (source: meine-ausbildung-in-deutschland.de).")
    print("You can narrow the search by industry and/or concrete training")
    print("occupation - leave empty to fetch ALL matching postings within")
    print("your commute radius.")
    print("\nAvailable industries:")
    for industry in all_industries():
        print(f"  - {industry.label}")

    def _enable_public() -> None:
        profile.sector = SECTOR_PUBLIC

    groups = _ask_fuzzy_list(
        "Which industries? (comma-separated, e.g.: IT, finance, gastronomy)",
        "Industries", matcher=match_industry, name_of=lambda g: g.label,
        on_public_sector=_enable_public)
    profile.ausbildung_berufsgruppen = [g.id for g in groups]
    print("  -> Industries: "
          + (", ".join(g.label for g in groups) if groups else "all"))
    if level == "ausbildung":
        entries = _ask_fuzzy_list(
            "Which training occupations? (comma-separated, e.g.: "
            "Fachinformatiker, Kellner)",
            "Occupations", matcher=match_ausbildung_title,
            name_of=lambda e: e.title,
            on_public_sector=_enable_public)
        profile.ausbildung_positions = [e.title for e in entries]
        print("  -> Occupations: "
              + (", ".join(e.title for e in entries) if entries else "all"))
        answer = _ask("Also include Duales-Studium programmes? (j/n)",
                      default="n").lower()
        profile.ausbildung_include_duales_studium = \
            answer in ("j", "ja", "y", "yes")
        print("  -> Duales Studium: "
              + ("included" if profile.ausbildung_include_duales_studium
                 else "excluded"))


def _ask_positions(profile: UserProfile, lang: str) -> None:
    vocab = vocabulary_for(lang)
    print("\nWhich positions are you looking for?")
    if lang == "de":
        print("Type job titles separated by commas, e.g.: IT-Techniker, Helpdesk, Kellner")
    else:
        print("Type job titles separated by commas, e.g.: IT Technician, Helpdesk, Waiter")
    while True:
        raw = _ask("Positions")
        if not raw or not re.search(r"[\w\u00c4\u00d6\u00dc\u00e4\u00f6\u00fc\u00df]", raw):
            print("  Please enter at least one position (letters only).")
            continue
        entries = [p.strip() for p in raw.split(",") if p.strip()]
        resolved: List[Tuple[str, str, str]] = []
        unknown: List[str] = []
        sector_switched = False
        for entry in entries:
            if is_public_sector_term(entry):
                profile.sector = SECTOR_PUBLIC
                sector_switched = True
                continue
            match = _match_position(entry, vocab)
            if match is not None:
                resolved.append((match, _track_of(vocab, match),
                                 industry_by_title(lang).get(match, "")))
                continue
            industry_match = _match_industry(entry)
            if industry_match is not None:
                # Not in the vocabulary, but clearly belongs to an industry:
                # keep the free text as the search keyword.
                resolved.append((entry, "", industry_match[0]))
            else:
                unknown.append(entry)
        if sector_switched:
            print("  -> Public-sector filter enabled "
                  "(private companies will be excluded).")
            if not resolved and not unknown:
                print("  Please also specify the job fields/positions you "
                      "are looking for within the public sector.")
                continue
        if unknown:
            print(f"  Could not match: {', '.join(unknown)}")
            print("  Try again, or rephrase (typos are matched automatically).")
            continue
        print("  Matched positions:")
        for title, track, ind in resolved:
            tag = f"  [{track or 'free text'}" + (f", {ind}]" if ind else "]")
            print(f"    - {title}{tag}")
        confirm = _ask("Keep these? (j/n)", default="j").lower()
        if confirm in ("j", "ja", "y", "yes", ""):
            profile.positions = [t for t, _tr, _ind in resolved]
            active = []
            for _t, _tr, ind in resolved:
                if ind and ind not in active:
                    active.append(ind)
            profile.industries = active
            if active:
                labels = ", ".join(INDUSTRIES[i].label for i in active if i in INDUSTRIES)
                print(f"  Industry portals will be searched: {labels}")
            return


def _ask_location(profile: UserProfile, country_def: Country) -> None:
    print("\nWhere do you live / where should the jobs be?")
    hint = country_def.postal_hint or "optional"
    while True:
        raw = _ask(
            f"ZIP / postal code ({hint}) or city/town (or press Enter to skip)",
            allow_empty=True,
        )
        plz = ""
        city = ""
        if not raw:
            city = _ask("City / town")
        elif (country_def.postal_pattern
              and is_valid_postal(country_def.key, raw)):
            plz = raw
        elif not country_def.postal_pattern and any(ch.isdigit() for ch in raw):
            plz = raw
        elif any(ch.isdigit() for ch in raw):
            print(f"  That does not look like a valid postal code "
                  f"({country_def.label}: {hint}) - or enter a city/town name.")
            continue
        elif re.search(r"[^\W\d_]", raw):
            city = raw
        else:
            print("  Please enter a valid postal code or city/town name.")
            continue

        if plz:
            city = city_for_postal(country_def.key, plz) or ""
            if city:
                print(f"  -> {city} (auto-filled from the postal code)")
            else:
                city = _ask("City (lookup failed - or press Enter to skip)",
                            allow_empty=True)

        profile.postal_code = plz
        profile.city = city
        profile.location = profile.location_display()
        break
    print(f"  Location set to: {profile.location_display()}")


def _ask_travel(profile: UserProfile) -> None:
    print("\nHow far are you willing to commute (typical rush hour)?")
    method = ""
    while True:
        raw = _ask("Preferred way to get there (car / public)", default="car").lower()
        if raw in ("car", "auto", "pkw", "c"):
            method = "car"
            break
        if raw in ("public", "public transit", "\u00f6pnv", "\u00f6ffentlich",
                   "o", "transit", "train", "bahn", "bus"):
            method = "public"
            break
        print("  Please answer 'car' or 'public'.")
    profile.preferred_transport = method
    profile.commute_minutes = _ask_int(
        "Maximum commute time in minutes", lo=5, hi=240, default=45)
    radius = profile.travel_radius_km
    print(f"  -> That gives an approximate search radius of {radius} km "
          f"({method}, rush-hour estimate).")


def _ask_identity(profile: UserProfile) -> None:
    print("\nYour details for the cover letters (stored locally, never pushed).")
    while True:
        name = _ask("Full name")
        if re.fullmatch(r"[\w\u00c4\u00d6\u00dc\u00e4\u00f6\u00fc\u00df \-.']+", name):
            profile.name = name
            break
        print("  Letters and spaces only, please.")
    profile.street = _ask("Street + house number")
    while True:
        email = _ask("E-Mail")
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            profile.email = email
            break
        print("  That does not look like a valid e-mail address.")
    phone = _ask("Phone (optional)", allow_empty=True)
    if phone and not re.fullmatch(r"[\d+()\-\s/]{6,}", phone):
        print("  Ignoring phone: digits, +, -, spaces and () only.")
    else:
        profile.phone = phone
    links_raw = _ask("Links (comma-separated, optional, e.g. github.com/you)",
                     allow_empty=True)
    profile.links = [l.strip() for l in links_raw.split(",") if l.strip()]
    print("\nShort description of your background for the cover letters")
    print("(education, experience, skills - free text, or empty to skip):")
    lines: List[str] = []
    while True:
        line = input("  > ").strip()
        if not line:
            break
        lines.append(line)
    profile.background = "\n".join(lines)


def _ask_cvs(profile: UserProfile) -> None:
    from .config import CVS_DIR
    print("\nCV files (PDF) in the 'cvs/' folder - leave empty to skip.")
    available = sorted(p.name for p in CVS_DIR.glob("*.pdf")) if CVS_DIR.exists() else []
    if available:
        print("  Available:", ", ".join(available))
    profile.cv_technical = _ask_cv(
        "CV for technical/IT positions", available)
    profile.cv_service = _ask_cv(
        "CV for service/retail positions", available)


def _ask_cv(prompt: str, available: List[str]) -> str:
    """Ask for one CV file name; validate it against the cvs/ folder."""
    while True:
        answer = _ask(prompt, allow_empty=True).strip()
        if not answer:
            return ""
        # Accept a bare file name even when the user typed a path or the
        # wrong folder, as long as it matches a PDF in cvs/.
        match = next((name for name in available
                      if name.lower() == Path(answer).name.lower()), None)
        if match is not None:
            return match
        candidate = Path(answer)
        if not candidate.is_absolute():
            candidate = candidate if candidate.exists() else \
                Path("cvs") / candidate.name
        if candidate.exists():
            return answer
        print(f"  No such file - available in cvs/: "
              f"{', '.join(available) if available else '(none)'}")


def _ask_environment(profile: UserProfile) -> str:
    profile.environment_type = prompt_environment_type(profile.environment_type)
    return profile.environment_type


def _edit_section(profile: UserProfile, key: str) -> None:
    """Re-ask a single part of an existing profile."""
    try:
        country_def = country(profile.country)
    except Exception:
        country_def = next(iter(COUNTRIES.values()))
    if key == "environment":
        _ask_environment(profile)
        return
    if key == "country":
        _ask_country(profile)
        return
    if key == "sector":
        _ask_sector(profile, country_def)
        return
    if key == "level":
        level = _ask_expertise(profile, country_def)
        if level in ("ausbildung", "duales_studium"):
            profile.positions = []
            profile.industries = []
            _ask_ausbildung(profile, level)
        else:
            profile.ausbildung_berufsgruppen = []
            profile.ausbildung_positions = []
            profile.ausbildung_include_duales_studium = False
            _ask_positions(profile, country_def.language)
        return
    if key == "positions":
        if profile.expertise_level in ("ausbildung", "duales_studium"):
            _ask_ausbildung(profile, profile.expertise_level)
        else:
            _ask_positions(profile, language_for(profile.country))
        return
    if key == "location":
        _ask_location(profile, country_def)
    elif key == "commute":
        _ask_travel(profile)
    elif key == "identity":
        _ask_identity(profile)
    elif key == "cvs":
        _ask_cvs(profile)


PROFILE_SECTIONS: List[Tuple[str, str]] = [
    ("environment", "Python environment (venv / system)"),
    ("country", "Search country"),
    ("sector", "Employer sector (all / Oeffentlicher Dienst)"),
    ("level", "Expertise level (qualified / Ausbildung / Duales Studium)"),
    ("positions", "Positions / training occupations"),
    ("location", "Location (ZIP + city)"),
    ("commute", "Commute / search radius"),
    ("identity", "Personal details for the cover letters"),
    ("cvs", "CV files"),
]


def _edit_profile(profile: UserProfile) -> UserProfile:
    """Let the user pick which parts of an existing profile to change.

    The full first-run setup is NOT restarted: each section is re-asked
    on its own, and pressing Enter at the menu keeps the profile exactly
    as it is and continues with the run.
    """
    print("\nWhich part of the profile would you like to change?")
    print("Press Enter to keep the profile as it is and continue.")
    while True:
        for i, (_key, label) in enumerate(PROFILE_SECTIONS, start=1):
            print(f"  {i}. {label}")
        raw = _ask("Change (number or name)", allow_empty=True).lower()
        if not raw.strip() or fold(raw).strip() in ("done", "fertig",
                                                    "weiter", "next"):
            break
        index: Optional[int] = None
        if raw.isdigit() and 1 <= int(raw) <= len(PROFILE_SECTIONS):
            index = int(raw) - 1
        else:
            needle = fold(raw).strip()
            for i, (key, _label) in enumerate(PROFILE_SECTIONS):
                if needle and (fold(key).startswith(needle)
                               or needle.startswith(fold(key))):
                    index = i
                    break
        if index is None:
            print("  Please enter one of the numbers above, "
                  "or press Enter to continue.")
            continue
        _edit_section(profile, PROFILE_SECTIONS[index][0])
    profile.save()
    print(f"\nProfile saved to {PROFILE_PATH_DISPLAY()}")
    return profile


def run_setup(force: bool = False) -> UserProfile:
    profile = UserProfile()
    if not force and PROFILE_EXISTS():
        profile = UserProfile.load()
        if profile.is_complete():
            print(f"Loaded existing profile: {profile.name} <{profile.email}>")
            print(f"  environment: {profile.environment_type or 'not set'}")
            print(f"  country    : {profile.country}")
            print(f"  sector     : {sector_label(profile.sector)}")
            print(f"  level      : {profile.expertise_level}")
            print(f"  location   : {profile.location_display()} "
                  f"(~{profile.travel_radius_km} km)")
            if profile.expertise_level in ("ausbildung", "duales_studium"):
                inds = ", ".join(
                    group_label(g) for g in profile.ausbildung_berufsgruppen
                ) or "all"
                print(f"  industries : {inds}")
                if profile.expertise_level == "ausbildung":
                    occs = ", ".join(profile.ausbildung_positions) or "all"
                    print(f"  occupations: {occs}")
            else:
                print(f"  positions  : {', '.join(profile.positions)}")
            return _edit_profile(profile)
    if PROFILE_EXISTS():
        existing_env = UserProfile.load().environment_type
        if existing_env:
            profile.environment_type = existing_env
    print("=" * 60)
    print("employim first-run setup")
    print("=" * 60)
    if force or not profile.environment_type:
        _ask_environment(profile)
    country_def = _ask_country(profile)
    _ask_sector(profile, country_def)
    level = _ask_expertise(profile, country_def)
    if level in ("ausbildung", "duales_studium"):
        _ask_ausbildung(profile, level)
    else:
        _ask_positions(profile, country_def.language)
    _ask_location(profile, country_def)
    _ask_travel(profile)
    _ask_identity(profile)
    _ask_cvs(profile)
    profile.save()
    print(f"\nProfile saved to {PROFILE_PATH_DISPLAY()}")
    return profile


def PROFILE_EXISTS() -> bool:
    from .user_profile import PROFILE_FILE
    return PROFILE_FILE.exists()


def PROFILE_PATH_DISPLAY():
    from .user_profile import PROFILE_FILE
    return PROFILE_FILE