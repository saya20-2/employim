"""Interactive first-run setup: asks for all search + personal details and
stores them in user_profile.json (gitignored).

The first question is which country you are searching in - everything else
(position vocabulary, postal-code format, default job boards, cover-letter
language) adapts to it. Position input is validated and fuzzy-matched
against a vocabulary of common job titles, so typos like "IT Technikerr"
or "Kellrene" still land on the closest known position. Positions that
belong to an industry (e.g. aviation) activate that industry's job portal.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

from .markets import COUNTRIES, Country, INDUSTRIES, is_valid_postal, match_country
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
        raw = _ask(f"{prompt} ({lo}-{hi}) [={default}]", default=str(default))
        if re.fullmatch(r"\d+", raw):
            value = int(raw)
            if lo <= value <= hi:
                return value
        print(f"  Please enter a whole number between {lo} and {hi}.")


def _similarity(a: str, b: str) -> float:
    from .umlaute import fold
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


def _ask_country(profile: UserProfile) -> Country:
    print("\nWhich country are you searching for jobs in?")
    for i, c in enumerate(COUNTRIES.values(), start=1):
        print(f"  {i}. {c.label}")
    print("  (type the name - typos are matched automatically)")
    while True:
        raw = _ask("Country")
        found = match_country(raw)
        if found is not None:
            print(f"  -> {found.label}")
            profile.country = found.key
            return found
        print("  Sorry, I did not catch that. Please pick one of the listed countries.")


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
        for entry in entries:
            match = _match_position(entry, vocab)
            if match is None:
                unknown.append(entry)
            else:
                resolved.append((match, _track_of(vocab, match),
                                 industry_by_title(lang).get(match, "")))
        if unknown:
            print(f"  Could not match: {', '.join(unknown)}")
            print("  Try again, or rephrase (typos are matched automatically).")
            continue
        print("  Matched positions:")
        for title, track, ind in resolved:
            tag = f"  [{track}" + (f", {ind}]" if ind else "]")
            print(f"    - {title}{tag}")
        confirm = _ask("Keep these? (j/n) [j]", default="j").lower()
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
        plz = _ask(f"ZIP / postal code ({hint}, or press Enter to skip)")
        city = _ask("City")
        if plz and not is_valid_postal(country_def.key, plz):
            print(f"  That does not look like a valid postal code "
                  f"({country_def.label}: {hint}) - or leave it empty.")
            continue
        if not city:
            print("  Please enter a city name.")
            continue
        profile.postal_code = plz
        profile.city = city
        profile.location = profile.location_display()
        break
    print(f"  Location set to: {profile.location_display()}")


def _ask_travel(profile: UserProfile) -> None:
    print("\nHow far are you willing to commute (typical rush hour)?")
    method = ""
    while True:
        raw = _ask("Preferred way to get there (car / public) [car]", default="car").lower()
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
    profile.cv_technical = _ask("CV for technical/IT positions", allow_empty=True)
    profile.cv_service = _ask("CV for service/retail positions", allow_empty=True)


def run_setup(force: bool = False) -> UserProfile:
    profile = UserProfile()
    if not force and PROFILE_EXISTS():
        profile = UserProfile.load()
        if profile.is_complete():
            print(f"Loaded existing profile: {profile.name} <{profile.email}>")
            print(f"  country   : {profile.country}")
            print(f"  positions : {', '.join(profile.positions)}")
            if profile.industries:
                print(f"  industries: {', '.join(profile.industries)}")
            print(f"  location  : {profile.location_display()}")
            print(f"  commute   : {profile.commute_minutes} min "
                  f"({profile.preferred_transport})")
            reconfig = _ask("Change anything? (j/n) [n]", default="n").lower()
            if reconfig not in ("j", "ja", "y", "yes", ""):
                return profile
    print("=" * 60)
    print("employim first-run setup")
    print("=" * 60)
    country_def = _ask_country(profile)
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
