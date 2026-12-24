"""Interactive first-run setup: asks for all search + personal details and
stores them in user_profile.json (gitignored).

The first question asks for the UI/output language (English by default, with
German selectable). Next you choose which country you are searching in -
position vocabulary, postal-code format, default job boards, and cover-letter
language adapt to that country. Next you choose the employer sector (all
employers or public sector / Oeffentlicher Dienst only), followed by the same
decision tree of expertise level, industries/positions, location, and commute.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .ausbildung import (MATCH_THRESHOLD, SUGGESTION_FLOOR, all_industries,
                         group_label, match_ausbildung_title, match_industry,
                         occupations_for_industries)
from .env_setup import prompt_environment_type
from .i18n import SUPPORTED_LANGUAGES, set_language, t
from .markets import (COUNTRIES, Country, INDUSTRIES, city_for_postal,
                      country, country_label, industry_label,
                      is_valid_postal, language_for, match_country,
                      postal_hint_for)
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


_EXCEPT_PREFIX_RE = re.compile(
    r"^(?:alle\s+(?:außer|ausser|ohne)|all\s+(?:except|but)"
    r"|außer|ausser|except|ohne)\b[\s:,]*(.*)$",
    re.IGNORECASE,
)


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
            print(t("wizard.enter_value"))
            continue
        return raw


def _ask_int(prompt: str, *, lo: int, hi: int, default: int) -> int:
    while True:
        raw = _ask(f"{prompt} ({lo}-{hi})", default=str(default))
        if re.fullmatch(r"\d+", raw):
            value = int(raw)
            if lo <= value <= hi:
                return value
        print(t("wizard.enter_int", lo=lo, hi=hi))


def _similarity(a: str, b: str) -> float:
    fa, fb = fold(a), fold(b)
    if fa == fb:
        return 1.0
    ratio = SequenceMatcher(None, fa, fb).ratio()
    # token containment bonus: "it techniker" inside "junior it techniker"
    if fa and fa in fb:
        ratio = max(ratio, 0.90)
    return ratio


def _split_selection_parts(body: str) -> List[str]:
    """Split a comma-separated selection, also handling space-separated numbers
    like '-5 -6 -9' without splitting multi-word job titles."""
    out: List[str] = []
    for part in body.split(","):
        part = part.strip()
        if not part:
            continue
        tokens = part.split()
        if len(tokens) > 1 and all(
            re.fullmatch(r"-?\d+(?:-\d+)?", tok) for tok in tokens
        ):
            out.extend(tokens)
        else:
            out.append(part)
    return out


def _parse_selection(raw: str) -> Tuple[bool, List[Tuple[bool, str, str]]]:
    """Parse an input string into (except_prefix, [(is_excl, term, orig)])."""
    stripped = raw.strip()
    m = _EXCEPT_PREFIX_RE.match(stripped)
    except_prefix = m is not None
    body = m.group(1).strip() if m is not None else stripped
    if not body:
        return except_prefix, []
    parsed: List[Tuple[bool, str, str]] = []
    for part in _split_selection_parts(body):
        if except_prefix:
            term = part[1:].strip() if part.startswith("-") else part
            parsed.append((True, term, part))
        elif part.startswith("-"):
            parsed.append((True, part[1:].strip(), part))
        else:
            parsed.append((False, part, part))
    return except_prefix, parsed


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
                best, best_score = (key, industry_label(industry)), score
    if best_score >= 0.85:
        return best
    return None


def _ask_language(profile: UserProfile) -> str:
    """Initial language selector (defaults to English, allows German)."""
    default = (
        profile.language if profile.language in SUPPORTED_LANGUAGES else "en"
    )
    print("\nSelect language / Sprache wählen:")
    print("  1. English [default / Standard]")
    print("  2. Deutsch (German)")
    while True:
        raw = input(
            f"Language / Sprache (1/2 or en/de) [{default}]: "
        ).strip().lower()
        if not raw:
            lang = default
            break
        if raw in ("1", "en", "eng", "english", "englisch"):
            lang = "en"
            break
        if raw in ("2", "de", "deu", "ger", "deutsch", "german"):
            lang = "de"
            break
        print(
            "  Please enter 'en' (1) or 'de' (2). / "
            "Bitte 'en' (1) oder 'de' (2) eingeben."
        )
    profile.language = lang
    set_language(lang)
    print("  -> " + ("Deutsch" if lang == "de" else "English"))
    return lang


def _ask_country(profile: UserProfile) -> Country:
    print(t("wizard.country.question"))
    for i, c in enumerate(COUNTRIES.values(), start=1):
        print(f"  {i}. {country_label(c)}")
    print(t("wizard.country.hint"))
    while True:
        raw = _ask(t("wizard.country.prompt"))
        if raw.isdigit() and 1 <= int(raw) <= len(COUNTRIES):
            found = list(COUNTRIES.values())[int(raw) - 1]
            print(f"  -> {country_label(found)}")
            profile.country = found.key
            return found
        found = match_country(raw)
        if found is not None:
            print(f"  -> {country_label(found)}")
            profile.country = found.key
            return found
        print(t("wizard.country.unknown"))


def _ask_sector(profile: UserProfile, country_def: Country) -> str:
    """Ask whether to include all employers or public sector only."""
    print(t("wizard.sector.question"))
    for i, (key, _label, _aliases) in enumerate(SECTORS, start=1):
        print(f"  {i}. {sector_label(key)}")
    if country_def.language == "de":
        print(t("wizard.sector.hint_de"))
    else:
        print(t("wizard.sector.hint_en"))
    while True:
        raw = _ask(t("wizard.sector.prompt"), allow_empty=True, default="1")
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
        print(t("wizard.sector.invalid"))


# ---------------------------------------------------------------------------
# Expertise level: regular qualified jobs, dual vocational training
# (Ausbildung) or a Duales Studium. The training levels are currently only
# supported for Germany (source: meine-ausbildung-in-deutschland.de).
# ---------------------------------------------------------------------------
EXPERTISE_LEVELS: List[Tuple[str, str, Tuple[str, ...]]] = [
    ("qualified", "Qualified hire (regular job positions)",
     ("qualified", "qualifiziert", "fachkraft", "role", "job", "position",
      "beruf", "regulaere arbeitsstellen")),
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
            print(t("wizard.level.de_only_note"))
        profile.expertise_level = "qualified"
        return "qualified"
    print(t("wizard.level.question"))
    for i, (key, _label, _aliases) in enumerate(EXPERTISE_LEVELS, start=1):
        print(f"  {i}. {t(f'wizard.level.{key}')}")
    print(t("wizard.level.hint"))
    while True:
        raw = _ask(t("wizard.level.prompt"))
        if raw.isdigit() and 1 <= int(raw) <= len(EXPERTISE_LEVELS):
            key = EXPERTISE_LEVELS[int(raw) - 1][0]
            profile.expertise_level = key
            print(f"  -> {t(f'wizard.level.short.{key}')}")
            return key
        folded = fold(raw)
        for key, _label, aliases in EXPERTISE_LEVELS:
            candidates = (fold(key), *(fold(alias) for alias in aliases))
            if folded in candidates:
                profile.expertise_level = key
                print(f"  -> {t(f'wizard.level.short.{key}')}")
                return key
        best_key, best_score = "", 0.0
        for key, _label, aliases in EXPERTISE_LEVELS:
            score = max([_similarity(raw, key),
                         *(_similarity(raw, alias) for alias in aliases)])
            if score > best_score:
                best_key, best_score = key, score
        if best_score >= MATCH_THRESHOLD:
            profile.expertise_level = best_key
            print(f"  -> {t(f'wizard.level.short.{best_key}')}")
            return best_key
        print(t("wizard.level.invalid"))


def _ask_fuzzy_list(question: str, prompt: str, *, matcher, name_of,
                    on_public_sector=None,
                    options: Optional[Sequence] = None) -> List:
    """Ask for a comma-separated list of numbers, ranges, names, or exclusions.

    Supports:
      - positive items: "1, 3, Koch" or "1-5"
      - exclusions: "-5, -6, -Koch" or "-5-9"
      - "all except" / "alle außer" lists: "alle außer -5, -6" or "alle außer 5, Koch"
      - mixed include + exclude: "1-10, -5, -6"
    Empty input (or "alle"/"all"/...) returns an empty list, meaning "no filter".
    """
    print(f"\n{question}")
    while True:
        raw = _ask(prompt, allow_empty=True)
        if not raw.strip() or fold(raw).strip() in ("alle", "all", "none",
                                                     "keine"):
            return []
        except_prefix, parsed = _parse_selection(raw)
        if not parsed:
            print(t("wizard.fuzzy.unknown", items=raw))
            print(t("wizard.fuzzy.retry"))
            continue

        included: List = []
        excluded: List = []
        unknown: List[str] = []
        sector_hit = False

        for is_excl, term, orig in parsed:
            if not term:
                unknown.append(orig)
                continue
            if on_public_sector is not None and not is_excl and is_public_sector_term(term):
                on_public_sector()
                sector_hit = True
                continue

            target = excluded if is_excl else included

            if options is not None and re.fullmatch(r"\d+", term):
                idx = int(term)
                if 1 <= idx <= len(options):
                    item = options[idx - 1]
                    if item not in target:
                        target.append(item)
                else:
                    unknown.append(orig)
                continue

            range_match = (
                re.fullmatch(r"(\d+)\s*-\s*(\d+)", term)
                if options is not None
                else None
            )
            if range_match is not None:
                lo, hi = int(range_match.group(1)), int(range_match.group(2))
                if 1 <= lo <= hi <= len(options):
                    for item in options[lo - 1 : hi]:
                        if item not in target:
                            target.append(item)
                else:
                    unknown.append(orig)
                continue

            best, score = matcher(term)
            if best is None or score < SUGGESTION_FLOOR:
                unknown.append(orig)
            elif score >= MATCH_THRESHOLD:
                if best not in target:
                    target.append(best)
            else:
                answer = _ask(
                    t("wizard.fuzzy.suggest", entry=term, match=name_of(best)),
                    default="n",
                ).lower()
                if answer in ("j", "ja", "y", "yes"):
                    if best not in target:
                        target.append(best)
                else:
                    unknown.append(orig)

        if sector_hit:
            print(t("wizard.fuzzy.public_enabled"))
            if not included and not excluded and not unknown:
                return []

        if unknown:
            print(t("wizard.fuzzy.unknown", items=", ".join(unknown)))
            print(t("wizard.fuzzy.retry"))
            continue

        exclude_mode = except_prefix or (not included and bool(excluded))
        if exclude_mode:
            if options is None:
                print(t("wizard.fuzzy.retry"))
                continue
            accepted = [item for item in options if item not in excluded]
        else:
            accepted = [item for item in included if item not in excluded]

        if not accepted:
            print(t("wizard.fuzzy.retry"))
            continue

        print(t("wizard.fuzzy.matched"))
        for item in accepted:
            print(f"    - {name_of(item)}")
        confirm = _ask(
            t("wizard.keep_these"), default=t("wizard.keep_default")
        ).lower()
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
    print(t("wizard.ausbildung.header", label=label))
    print(t("wizard.ausbildung.intro"))
    industries = list(all_industries())
    print(t("wizard.ausbildung.available_industries"))
    for i, industry in enumerate(industries, start=1):
        print(f"  {i:>2}. {industry.label}")

    def _enable_public() -> None:
        profile.sector = SECTOR_PUBLIC

    groups = _ask_fuzzy_list(
        t("wizard.ausbildung.q_industries"),
        t("wizard.ausbildung.p_industries"),
        matcher=match_industry, name_of=lambda g: g.label,
        on_public_sector=_enable_public, options=industries)
    profile.ausbildung_berufsgruppen = [g.id for g in groups]
    print(t(
        "wizard.ausbildung.selected_industries",
        items=", ".join(g.label for g in groups) if groups else t("wizard.all"),
    ))
    if level == "ausbildung":
        occupations = list(
            occupations_for_industries(profile.ausbildung_berufsgruppen)
        )
        if occupations:
            print(t("wizard.ausbildung.available_occupations"))
            for i, occ in enumerate(occupations, start=1):
                print(f"  {i:>2}. {occ.title}")
            entries = _ask_fuzzy_list(
                t("wizard.ausbildung.q_occupations"),
                t("wizard.ausbildung.p_occupations"),
                matcher=lambda text: match_ausbildung_title(text, occupations),
                name_of=lambda e: e.title,
                on_public_sector=_enable_public, options=occupations)
            profile.ausbildung_positions = [e.title for e in entries]
        else:
            profile.ausbildung_positions = []
        print(t(
            "wizard.ausbildung.selected_occupations",
            items=", ".join(profile.ausbildung_positions)
            if profile.ausbildung_positions else t("wizard.all"),
        ))
        answer = _ask(t("wizard.ausbildung.include_ds"), default="n").lower()
        profile.ausbildung_include_duales_studium = \
            answer in ("j", "ja", "y", "yes")
        state = (
            t("wizard.ausbildung.ds_included")
            if profile.ausbildung_include_duales_studium
            else t("wizard.ausbildung.ds_excluded")
        )
        print(t("wizard.ausbildung.ds_status", state=state))



def _ask_positions(profile: UserProfile, lang: str) -> None:
    vocab = vocabulary_for(lang)
    print(t("wizard.positions.question"))
    for i, (title, _track, _ind) in enumerate(vocab, start=1):
        print(f"  {i:>2}. {title}")
    if lang == "de":
        print(t("wizard.positions.example_de"))
    else:
        print(t("wizard.positions.example_en"))
    while True:
        raw = _ask(t("wizard.positions.prompt"))
        if not raw or not re.search(r"[\w\u00c4\u00d6\u00dc\u00e4\u00f6\u00fc\u00df]", raw):
            print(t("wizard.positions.empty_error"))
            continue

        except_prefix, parsed = _parse_selection(raw)
        if not parsed:
            print(t("wizard.fuzzy.unknown", items=raw))
            print(t("wizard.fuzzy.retry"))
            continue

        included: List[Tuple[str, str, str]] = []
        excluded_titles: List[str] = []
        unknown: List[str] = []
        sector_switched = False

        for is_excl, term, orig in parsed:
            if not term:
                unknown.append(orig)
                continue
            if not is_excl and is_public_sector_term(term):
                profile.sector = SECTOR_PUBLIC
                sector_switched = True
                continue

            if re.fullmatch(r"\d+", term):
                idx = int(term)
                if 1 <= idx <= len(vocab):
                    item = vocab[idx - 1]
                    if is_excl:
                        if item[0] not in excluded_titles:
                            excluded_titles.append(item[0])
                    elif all(t_title != item[0] for t_title, _tr, _ind in included):
                        included.append(item)
                else:
                    unknown.append(orig)
                continue

            range_match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", term)
            if range_match is not None:
                lo, hi = int(range_match.group(1)), int(range_match.group(2))
                if 1 <= lo <= hi <= len(vocab):
                    for item in vocab[lo - 1 : hi]:
                        if is_excl:
                            if item[0] not in excluded_titles:
                                excluded_titles.append(item[0])
                        elif all(t_title != item[0] for t_title, _tr, _ind in included):
                            included.append(item)
                else:
                    unknown.append(orig)
                continue

            match = _match_position(term, vocab)
            if match is not None:
                if is_excl:
                    if match not in excluded_titles:
                        excluded_titles.append(match)
                elif all(t_title != match for t_title, _tr, _ind in included):
                    included.append((match, _track_of(vocab, match),
                                     industry_by_title(lang).get(match, "")))
                continue

            if not is_excl:
                industry_match = _match_industry(term)
                if industry_match is not None:
                    # Not in the vocabulary, but clearly belongs to an industry:
                    # keep the free text as the search keyword.
                    if all(t_title != term for t_title, _tr, _ind in included):
                        included.append((term, "", industry_match[0]))
                    continue

            unknown.append(orig)

        if sector_switched:
            print(t("wizard.fuzzy.public_enabled"))
            if not included and not excluded_titles and not unknown:
                print(t("wizard.positions.need_with_public"))
                continue
        if unknown:
            print(t("wizard.fuzzy.unknown", items=", ".join(unknown)))
            print(t("wizard.fuzzy.retry"))
            continue

        exclude_mode = except_prefix or (not included and bool(excluded_titles))
        if exclude_mode:
            resolved = [item for item in vocab if item[0] not in excluded_titles]
        else:
            resolved = [item for item in included if item[0] not in excluded_titles]

        if not resolved:
            print(t("wizard.fuzzy.retry"))
            continue

        print(t("wizard.positions.matched"))
        for title, track, ind in resolved:
            tag = (
                f"  [{track or t('wizard.positions.free_text')}"
                + (f", {ind}]" if ind else "]")
            )
            print(f"    - {title}{tag}")
        confirm = _ask(
            t("wizard.keep_these"), default=t("wizard.keep_default")
        ).lower()
        if confirm in ("j", "ja", "y", "yes", ""):
            profile.positions = [t_title for t_title, _tr, _ind in resolved]
            active = []
            for _t, _tr, ind in resolved:
                if ind and ind not in active:
                    active.append(ind)
            profile.industries = active
            if active:
                labels = ", ".join(
                    industry_label(INDUSTRIES[i])
                    for i in active if i in INDUSTRIES
                )
                print(t("wizard.positions.industry_portals", labels=labels))
            return


def _ask_location(profile: UserProfile, country_def: Country) -> None:
    print(t("wizard.location.question"))
    hint = postal_hint_for(country_def) or t("wizard.location.hint_optional")
    while True:
        raw = _ask(
            t("wizard.location.prompt_zip", hint=hint),
            allow_empty=True,
        )
        plz = ""
        city = ""
        if not raw:
            city = _ask(t("wizard.location.prompt_city"))
        elif (country_def.postal_pattern
              and is_valid_postal(country_def.key, raw)):
            plz = raw
        elif not country_def.postal_pattern and any(ch.isdigit() for ch in raw):
            plz = raw
        elif any(ch.isdigit() for ch in raw):
            print(t(
                "wizard.location.invalid_zip",
                country=country_label(country_def),
                hint=hint,
            ))
            continue
        elif re.search(r"[^\W\d_]", raw):
            city = raw
        else:
            print(t("wizard.location.invalid"))
            continue

        if plz:
            city = city_for_postal(country_def.key, plz) or ""
            if city:
                print(t("wizard.location.autofilled", city=city))
            else:
                city = _ask(
                    t("wizard.location.lookup_failed"),
                    allow_empty=True,
                )

        profile.postal_code = plz
        profile.city = city
        profile.location = profile.location_display()
        break
    print(t("wizard.location.set", location=profile.location_display()))


def _ask_travel(profile: UserProfile) -> None:
    print(t("wizard.travel.question"))
    method = ""
    while True:
        raw = _ask(
            t("wizard.travel.method_prompt"),
            default=t("wizard.travel.method_default"),
        ).lower()
        if raw in ("car", "auto", "pkw", "c", "a"):
            method = "car"
            break
        if raw in ("public", "public transit", "\u00f6pnv", "oepnv",
                   "\u00f6ffentlich", "oeffentlich", "\u00f6", "o",
                   "transit", "train", "bahn", "bus"):
            method = "public"
            break
        print(t("wizard.travel.method_invalid"))
    profile.preferred_transport = method
    profile.commute_minutes = _ask_int(
        t("wizard.travel.minutes_prompt"), lo=5, hi=240, default=45)
    radius = profile.travel_radius_km
    print(t(
        "wizard.travel.summary",
        radius=radius,
        method=t(f"wizard.travel.method.{method}"),
    ))


def _ask_identity(profile: UserProfile) -> None:
    print(t("wizard.identity.intro"))
    while True:
        name = _ask(t("wizard.identity.name"))
        if re.fullmatch(r"[\w\u00c4\u00d6\u00dc\u00e4\u00f6\u00fc\u00df \-.']+", name):
            profile.name = name
            break
        print(t("wizard.identity.name_invalid"))
    profile.street = _ask(t("wizard.identity.street"))
    while True:
        email = _ask(t("wizard.identity.email"))
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            profile.email = email
            break
        print(t("wizard.identity.email_invalid"))
    phone = _ask(t("wizard.identity.phone"), allow_empty=True)
    if phone and not re.fullmatch(r"[\d+()\-\s/]{6,}", phone):
        print(t("wizard.identity.phone_invalid"))
    else:
        profile.phone = phone
    links_raw = _ask(t("wizard.identity.links"), allow_empty=True)
    profile.links = [l.strip() for l in links_raw.split(",") if l.strip()]
    print(t("wizard.identity.bg_1"))
    print(t("wizard.identity.bg_2"))
    lines: List[str] = []
    while True:
        line = input("  > ").strip()
        if not line:
            break
        lines.append(line)
    profile.background = "\n".join(lines)


def _ask_cvs(profile: UserProfile) -> None:
    from .config import CVS_DIR
    print(t("wizard.cvs.intro"))
    available = sorted(p.name for p in CVS_DIR.glob("*.pdf")) if CVS_DIR.exists() else []
    if available:
        print(t("wizard.cvs.available", items=", ".join(available)))
    profile.cv_technical = _ask_cv(t("wizard.cvs.tech_prompt"), available)
    profile.cv_service = _ask_cv(t("wizard.cvs.svc_prompt"), available)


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
        print(t(
            "wizard.cvs.not_found",
            items=", ".join(available) if available else t("wizard.cvs.none"),
        ))


def _ask_environment(profile: UserProfile) -> str:
    profile.environment_type = prompt_environment_type(profile.environment_type)
    return profile.environment_type


def _edit_section(profile: UserProfile, key: str) -> None:
    """Re-ask a single part of an existing profile."""
    if key == "language":
        _ask_language(profile)
        return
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
    ("language", "Language (English / Deutsch)"),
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
    print(t("wizard.edit.header"))
    print(t("wizard.edit.hint"))
    while True:
        for i, (key, _label) in enumerate(PROFILE_SECTIONS, start=1):
            print(f"  {i}. {t(f'wizard.section.{key}')}")
        raw = _ask(t("wizard.edit.prompt"), allow_empty=True).lower()
        if not raw.strip() or fold(raw).strip() in ("done", "fertig",
                                                    "weiter", "next"):
            break
        index: Optional[int] = None
        if raw.isdigit() and 1 <= int(raw) <= len(PROFILE_SECTIONS):
            index = int(raw) - 1
        else:
            needle = fold(raw).strip()
            for i, (key, _label) in enumerate(PROFILE_SECTIONS):
                label_folded = fold(t(f"wizard.section.{key}"))
                if needle and (
                    fold(key).startswith(needle)
                    or needle.startswith(fold(key))
                    or label_folded.startswith(needle)
                ):
                    index = i
                    break
        if index is None:
            print(t("wizard.edit.invalid"))
            continue
        _edit_section(profile, PROFILE_SECTIONS[index][0])
    profile.save()
    print(t("wizard.saved", path=PROFILE_PATH_DISPLAY()))
    return profile


def run_setup(force: bool = False) -> UserProfile:
    profile = UserProfile()
    if not force and PROFILE_EXISTS():
        profile = UserProfile.load()
        set_language(profile.language)
        if profile.is_complete():
            print(t("wizard.summary.header", name=profile.name, email=profile.email))
            print(t("wizard.summary.language", value=t(f"wizard.lang.{profile.language}")))
            print(t(
                "wizard.summary.environment",
                value=profile.environment_type or t("wizard.summary.not_set"),
            ))
            print(t("wizard.summary.country", value=country_label(country(profile.country))))
            print(t("wizard.summary.sector", value=sector_label(profile.sector)))
            print(t("wizard.summary.level", value=t(f"wizard.level.short.{profile.expertise_level}")))
            print(t(
                "wizard.summary.location",
                loc=profile.location_display(),
                radius=profile.travel_radius_km,
            ))
            if profile.expertise_level in ("ausbildung", "duales_studium"):
                inds = ", ".join(
                    group_label(g) for g in profile.ausbildung_berufsgruppen
                ) or t("wizard.all")
                print(t("wizard.summary.industries", value=inds))
                if profile.expertise_level == "ausbildung":
                    occs = ", ".join(profile.ausbildung_positions) or t("wizard.all")
                    print(t("wizard.summary.occupations", value=occs))
            else:
                print(t("wizard.summary.positions", value=", ".join(profile.positions)))
            return _edit_profile(profile)
    if PROFILE_EXISTS():
        existing = UserProfile.load()
        if existing.environment_type:
            profile.environment_type = existing.environment_type
        if existing.language in SUPPORTED_LANGUAGES:
            profile.language = existing.language
    print("=" * 60)
    print("employim setup / Ersteinrichtung")
    print("=" * 60)
    _ask_language(profile)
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
    print(t("wizard.saved", path=PROFILE_PATH_DISPLAY()))
    return profile


def PROFILE_EXISTS() -> bool:
    from .user_profile import PROFILE_FILE
    return PROFILE_FILE.exists()


def PROFILE_PATH_DISPLAY():
    from .user_profile import PROFILE_FILE
    return PROFILE_FILE