"""Classify a job posting into 'technical' or 'service' (or reject it).

The two tracks map to the two CVs configured in the user profile. A fast
keyword pre-filter runs first; unclear postings are handed to the LLM.
When the profile restricts searches to the public sector ("Oeffentlicher
Dienst"), private companies are rejected deterministically where clear and
by the LLM otherwise.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

from .llm import LLMClient, LLMError, LLMQuotaExhaustedError
from .markets import language_for
from .public_sector import SECTOR_PUBLIC, classify_employer_sector
from .scraper.base import JobPosting, TRACK_SERVICE, TRACK_TECHNICAL, prefilter

log = logging.getLogger(__name__)


def _extract_json(raw: str) -> dict:
    """Parse JSON from an LLM response, tolerating prose/code-fence padding."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _lang() -> str:
    from .config import get_profile
    return language_for(get_profile().country)


def _training_mode() -> str:
    """The German training level of the profile: "ausbildung",
    "duales_studium" or "" (qualified). The training data source is
    Germany-only, so the German classifier prompts apply."""
    from .config import get_profile
    profile = get_profile()
    if profile.country != "germany":
        return ""
    level = profile.expertise_level
    return level if level in ("ausbildung", "duales_studium") else ""


def _tech_titles() -> str:
    from .config import get_profile
    from .umlaute import to_display
    profile = get_profile()
    return ", ".join(to_display(p) for p in profile.positions) or "(none)"


def _classifier_system_de() -> str:
    tech_titles = _tech_titles()
    return f"""Du bist ein Assistent, der Stellenanzeigen fuer einen Bewerber einordnet.

Der Bewerber sucht zwei Zielprofile:

1. "technical": praktisch-technische und IT-Support-Stellen rund um die
  Positionen: {tech_titles}
   Hierfuer wird der technische Lebenslauf verwendet.

2. "service": Stellen in Service, Einzelhandel, Gastronomie oder Lager,
   die KEIN abgeschlossenes Studium und keine formale Ausbildung erfordern
   (Quereinsteiger- und Hilfsjobs, Aushilfen, Verkauf, Gastronomie,
   Empfang, Lager).
   Hierfuer wird der Service-/Nicht-technische Lebenslauf verwendet.

Ablehnen (Rueckgabe "reject"), wenn:
- ein abgeschlossenes Studium oder ein Abschluss vorausgesetzt wird, der
  nicht bewiesen werden kann ("idealerweise" / "von Vorteil" ist erlaubt), ODER
- es sich um einen Ausbildungsvertrag, ein Praktikum oder eine
  Werkstudenten-Stelle handelt, ODER
- die Stelle sachlich nicht zu einem der beiden Profile passt.

Antworte NUR mit JSON: {{"track": "technical" | "service" | "reject", "reason": "<kurze Begruendung>"}}"""


def _classifier_system_de_ausbildung(include_ds: bool) -> str:
    rejects = [
        "- die Anzeige KEINE Ausbildung ist (z.B. eine Vollzeit- oder "
        "Teilzeitstelle ohne Ausbildungsbezug, ein Praktikum ohne "
        "Ausbildungsbezug oder eine Werkstudenten-Stelle), ODER",
    ]
    if not include_ds:
        rejects.append(
            "- es sich um ein Duales-Studium-Programm handelt (gesucht wird "
            "nur eine klassische duale Ausbildung), ODER")
    rejects.append(
        "- die Ausbildung sachlich nicht zu einem der beiden Profile passt.")
    reject_block = "\n".join(rejects)
    return f"""Du bist ein Assistent, der Ausbildungsstellen fuer einen
Bewerber einordnet.

Der Bewerber sucht einen Ausbildungsplatz (duale Ausbildung) in Deutschland.

1. "technical": technische, handwerkliche, informatische oder natur-
   wissenschaftliche Ausbildungen (z.B. Fachinformatiker, Kfz-Mechatroniker,
   Mechatroniker, Elektroniker, Pflegeberufe, Bauwesen).
   Hierfuer wird der technische Lebenslauf verwendet.

2. "service": kaufmaennische, service-, gastronomie-, hotel-/touristik-,
   handels-, logistics- oder soziale Ausbildungen (z.B. Kellner, Koch,
   Einzelhandelskaufmann, Hotelfachmann, Fachkraft im Gastgewerbe).
   Hierfuer wird der Service-/Nicht-technische Lebenslauf verwendet.

Ablehnen (Rueckgabe "reject"), wenn:
{reject_block}

Antworte NUR mit JSON: {{"track": "technical" | "service" | "reject", "reason": "<kurze Begruendung>"}}"""


def _classifier_system_de_duales_studium() -> str:
    return """Du bist ein Assistent, der Anzeigen fuer ein Duales Studium
fuer einen Bewerber einordnet.

Der Bewerber sucht ein Duales Studium (duales Studienprogramm) in
Deutschland.

1. "technical": duale Studienprogramme mit technischem Schwerpunkt (z.B.
   Informatik, Maschinenbau, Elektro- und Informationstechnik,
   Luft- und Fahrzeugtechnik).
   Hierfuer wird der technische Lebenslauf verwendet.

2. "service": duale Studienprogramme mit kaufmaennischem, sozialem,
   kommunikations- oder medienbezogenem Schwerpunkt (z.B.
   Business Administration, BWL, Sozialwesen, Kommunikation, Medien,
   Journalistik).
   Hierfuer wird der Service-/Nicht-technische Lebenslauf verwendet.

Ablehnen (Rueckgabe "reject"), wenn:
- die Anzeige KEIN Duales-Studium-Programm ist (z.B. eine klassische duale
  Ausbildung ohne Studienabschluss, ein Vollzeit- oder Teilzeitstudium an
  einer Hochschule ohne Betriebspartnerschaft, ein Praktikum oder eine
  Werkstudenten-Stelle), ODER
- das Studium sachlich nicht zu einem der beiden Profile passt.

Antworte NUR mit JSON: {"track": "technical" | "service" | "reject", "reason": "<kurze Begruendung>"}"""


def _classifier_system_en() -> str:
    tech_titles = _tech_titles()
    return f"""You are an assistant that classifies job postings for a job applicant.

The applicant is looking for two target profiles:

1. "technical": hands-on technical and IT support roles around the
   positions: {tech_titles}
   The technical CV is used for these.

2. "service": jobs in service, retail, gastronomy or warehousing that do
   NOT require a completed degree and no formal apprenticeship training
   (career changers and unskilled jobs, temp work, sales, gastronomy,
   reception, warehouse).
   The service / non-technical CV is used for these.

Reject (return "reject") if:
- a completed degree or a formal qualification that cannot be evidenced is
  required ("nice to have" / "a plus" is acceptable), OR
- the posting is an apprenticeship contract, an internship or a
  working-student position, OR
- the job does not objectively fit either profile.

Answer with JSON ONLY: {{"track": "technical" | "service" | "reject", "reason": "<short reason>"}}"""


def _public_sector_rule() -> str:
    from .config import get_profile
    if get_profile().sector != SECTOR_PUBLIC:
        return ""
    if _lang() == "en":
        return (
            "\n\nEMPLOYER REQUIREMENT (Public sector only): "
            "Accept ONLY jobs where the employer itself is in the public sector "
            "(government, federal/state/municipal agency, public authority, "
            "public university/school, public hospital, state-owned utility). "
            "Return \"reject\" for ALL private companies (including private IT "
            "consultancies/contractors working for public-sector clients and "
            "private staffing/temp agencies)."
        )
    return (
        "\n\nARBEITGEBER-VORGABE (Nur Oeffentlicher Dienst): "
        "Akzeptiere AUSSCHLIESSLICH Stellen direkt im oeffentlichen Dienst "
        "(Bund, Laender, Kommunen, Staedte, Gemeinden, Landkreise, Behoerden, "
        "Aemter, Ministerien, Gerichte, Polizei, Feuerwehr, oeffentliche "
        "Hochschulen/Schulen, Unikliniken, KdOeR/AoER, Stadtwerke/kommunale "
        "Betriebe). Gib \"reject\" zurueck fuer ALLE privaten Unternehmen "
        "(auch private Berater/IT-Dienstleister mit Projekten fuer den "
        "oeffentlichen Dienst sowie private Zeitarbeitsfirmen/Personalvermittler)."
    )


def _classifier_system() -> str:
    from .config import get_profile
    mode = _training_mode()
    if mode == "duales_studium":
        base = _classifier_system_de_duales_studium()
    elif mode == "ausbildung":
        base = _classifier_system_de_ausbildung(
            include_ds=get_profile().ausbildung_include_duales_studium)
    elif _lang() == "en":
        base = _classifier_system_en()
    else:
        base = _classifier_system_de()
    return base + _public_sector_rule()


def _classify_user_message(job: JobPosting) -> str:
    if _lang() == "en":
        return (
            f"Classify this job posting.\n\n"
            f"Title: {job.title}\n"
            f"Company: {job.company}\n"
            f"Location: {job.location}\n"
            f"Description (truncated):\n{job.description[:2500]}"
        )
    return (
        f"Stellenanzeige einordnen.\n\n"
        f"Titel: {job.title}\n"
        f"Firma: {job.company}\n"
        f"Ort: {job.location}\n"
        f"Beschreibung (gekuerzt):\n{job.description[:2500]}"
    )


def classify(job: JobPosting, llm: Optional[LLMClient] = None) -> Optional[str]:
    from .config import get_profile
    public_only = get_profile().sector == SECTOR_PUBLIC
    sector_match = classify_employer_sector(job) if public_only else None

    if public_only and sector_match is False:
        log.info("rejecting private company: %s (%s)", job.title, job.company)
        return "reject"

    quick = prefilter(job)
    if quick == "reject":
        return "reject"
    # In public-only mode, only short-circuit if the employer is already
    # confirmed public sector; otherwise let the LLM verify the employer.
    if quick is not None and (not public_only or sector_match is True):
        return quick

    if llm is None:
        if public_only and sector_match is not True:
            log.info("rejecting unverified employer in public-only mode: %s (%s)",
                     job.title, job.company)
            return "reject"
        return None

    user = _classify_user_message(job)
    try:
        raw = llm.chat(
            [
                {"role": "system", "content": _classifier_system()},
                {"role": "user", "content": user},
            ],
            temperature=0.1,
            max_tokens=200,
            json_mode=True,
        )
        data = _extract_json(raw)
        track = str(data.get("track", "reject")).lower()
        if track in (TRACK_TECHNICAL, TRACK_SERVICE):
            log.info("LLM classified %s as %s (%s)", job.title, track,
                     data.get("reason", ""))
            return track
        log.info("LLM rejected %s (%s)", job.title, data.get("reason", ""))
        return "reject"
    except LLMQuotaExhaustedError:
        raise
    except (LLMError, json.JSONDecodeError) as exc:
        log.warning("classification failed for %s: %s", job.title, exc)
    if public_only and sector_match is not True:
        return "reject"
    return None