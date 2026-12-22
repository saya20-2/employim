"""Generate a tailored cover letter using an OpenAI-compatible LLM endpoint.

The letter language follows the country chosen during setup (German for
Germany/Austria/Switzerland profiles, English otherwise). All personal facts
come from the interactive user profile (`user_profile.json`) - nothing
personal is hardcoded.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Optional

from .config import get_profile
from .llm import LLMClient, LLMError
from .markets import language_for
from .scraper.base import JobPosting, TRACK_SERVICE, TRACK_TECHNICAL

log = logging.getLogger(__name__)

_MONTHS_EN = ("January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November",
              "December")


def _lang() -> str:
    """Letter language derived from the configured country."""
    return language_for(get_profile().country)


def _fact_sheet() -> str:
    from .umlaute import to_display
    p = get_profile()
    if _lang() == "de":
        lines = [
            "Fakten zum Bewerber (nur verwenden, was zur Stelle passt, "
            "NICHT erfinden):",
            f"- Name: {p.name}",
            f"- Adresse: {p.street}, "
            f"{to_display(f'{p.postal_code} {p.city}'.strip())}",
        ]
        if p.phone:
            lines.append(f"- Telefon: {p.phone}")
        lines.append(f"- E-Mail: {p.email}")
        if p.links:
            lines.append("- Online: " + ", ".join(p.links))
        if p.background:
            lines.append("- Hintergrund (Ausbildung, Erfahrung, Staerken):")
            for bl in p.background.splitlines():
                lines.append(f"  {bl}")
        lines.append(
            "- Sprachstil: echte, direkte Passagen statt Floskel-Overload."
        )
    else:
        lines = [
            "Facts about the applicant (use only what fits the job, "
            "do NOT invent anything):",
            f"- Name: {p.name}",
            f"- Address: {p.street}, "
            f"{(p.postal_code + ' ' + p.city).strip()}",
        ]
        if p.phone:
            lines.append(f"- Phone: {p.phone}")
        lines.append(f"- Email: {p.email}")
        if p.links:
            lines.append("- Online: " + ", ".join(p.links))
        if p.background:
            lines.append("- Background (education, experience, skills):")
            for bl in p.background.splitlines():
                lines.append(f"  {bl}")
        lines.append(
            "- Style: genuine, direct sentences instead of cliches overload."
        )
    return "\n".join(lines)


SYSTEM_TECHNICAL = """Du schreibst Anschreiben fuer deutsche Bewerbungen im Stil des Bewerbers.

Zielposition: technisch (Technik / IT / Support / Field Service).
Beton: passende technische Erfahrung und Lernfreude aus dem Hintergrund des
Bewerbers.

Antworte AUSSCHLIESSLICH mit dem Flie\u00dftext des Anschreibens (ohne Betreff, ohne Briefkopf,
ohne Datum, ohne Gr\u00fc\u00dfe am Ende), in 3-4 Absaetzen, auf Deutsch, maximal 350 Woerter.
Der erste Absatz beginnt direkt nach der Anrede (klein weiter, z.B. "mit grossem Interesse ...").
Sei ehrlich: erfinde keine Stationen oder Qualifikationen, die nicht in den Fakten stehen.
"""


SYSTEM_SERVICE = """Du schreibst Anschreiben fuer deutsche Bewerbungen im Stil des Bewerbers.

Zielposition: Service / Einzelhandel / Gastronomie / Lager
(z.B. Servicekraft, Verkaeufer, Kellner, Aushilfe).
Beton: Zuerlaessigkeit, Freundlichkeit, Einsatzbereitschaft, Kundenkontakt,
schnelle Auffassungsgabe, flexible Verfuegbarkeit.
Ein technischer Hintergrund darf kurz als Bonus erwaehnt werden, das Schreiben
soll aber eindeutig service-orientiert klingen.

Antworte AUSSCHLIESSLICH mit dem Flie\u00dftext des Anschreibens (ohne Betreff, ohne Briefkopf,
ohne Datum, ohne Gr\u00fc\u00dfe am Ende), in 3 Absaetzen, auf Deutsch, maximal 300 Woerter.
Sei ehrlich: erfinde keine Stationen oder Qualifikationen, die nicht in den Fakten stehen.
"""


SYSTEM_COMMON_RULES = """Stilregeln:
- Direkte, persoenliche Ansprache statt Standardfloskeln.
- Konkrete Bezuege zu den Fakten des Bewerbers statt Allgemeinheiten.
- Kein "hiermit bewerbe ich mich"-Floskel-Stacking; variiere den Einstieg.
- Keine Erfindungen (keine fiktiven Jobs, Zertifikate, Sprachkenntnisse).
"""


SYSTEM_TECHNICAL_EN = """You write cover letters for job applications in the applicant's own style.

Target position: technical (engineering / IT / support / field service).
Emphasise matching technical experience and willingness to learn from the
applicant's background.

Respond EXCLUSIVELY with the plain running text of the cover letter (no
subject line, no letterhead, no date, no closing phrase at the end), in
3-4 paragraphs, in English, max 350 words.
Be honest: do not invent positions or qualifications that are not in the
facts.
"""


SYSTEM_SERVICE_EN = """You write cover letters for job applications in the applicant's own style.

Target position: service / retail / gastronomy / warehouse
(e.g. waiter, retail assistant, kitchen assistant).
Emphasise reliability, friendliness, willingness to work hard, customer
contact, quick learning and flexible availability.
A technical background may be mentioned briefly as a bonus, but the letter
should clearly sound service-oriented.

Respond EXCLUSIVELY with the plain running text of the cover letter (no
subject line, no letterhead, no date, no closing phrase at the end), in
3 paragraphs, in English, max 300 words.
Be honest: do not invent positions or qualifications that are not in the
facts.
"""


SYSTEM_COMMON_RULES_EN = """Style rules:
- Direct, personal wording instead of standard phrases.
- Concrete references to the applicant's facts instead of generalities.
- No stacking of "I hereby apply" cliches; vary the opening.
- No inventions (no fictional jobs, certificates, language skills).
"""


def build_salutation(company: str) -> str:
    company = (company or "").strip()
    if _lang() == "de":
        return f"Sehr geehrte Damen und Herren von {company or 'Sie'},"
    return f"Dear Sir or Madam at {company or 'your company'},"


def closing_line() -> str:
    if _lang() == "de":
        return "Mit freundlichen Gr\u00fc\u00dflen"
    return "Yours sincerely,"


def generate_cover_letter(job: JobPosting, track: str, llm: LLMClient) -> str:
    if _lang() == "de":
        system = (SYSTEM_TECHNICAL if track == TRACK_TECHNICAL
                  else SYSTEM_SERVICE)
        system += "\n" + SYSTEM_COMMON_RULES + "\n" + _fact_sheet()
        if get_profile().coverletter_prompt:
            system += "\n\n" + get_profile().coverletter_prompt
        user = (
            f"Stellenanzeige:\n"
            f"Titel: {job.title}\nFirma: {job.company}\n"
            f"Ort: {job.location}\n\n"
            f"Beschreibung:\n{job.description[:3000]}\n\n"
            f"Aufgabe: Schreibe das Anschreiben fuer diese konkrete Stelle. "
            f"Bezug auf Firmenname und Anforderungen der Anzeige herstellen."
        )
    else:
        system = (SYSTEM_TECHNICAL_EN if track == TRACK_TECHNICAL
                  else SYSTEM_SERVICE_EN)
        system += "\n" + SYSTEM_COMMON_RULES_EN + "\n" + _fact_sheet()
        if get_profile().coverletter_prompt:
            system += "\n\n" + get_profile().coverletter_prompt
        user = (
            f"Job posting:\n"
            f"Title: {job.title}\nCompany: {job.company}\n"
            f"Location: {job.location}\n\n"
            f"Description:\n{job.description[:3000]}\n\n"
            f"Task: Write the cover letter for this specific job. Refer to "
            f"the company name and the requirements in the posting."
        )

    text = llm.chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.7,
        max_tokens=1200,
    )
    # basic post-processing: strip markdown/code fences if the model added them
    text = re.sub(r"^```[a-z]*\n|\n```$", "", text.strip(), flags=re.M)
    return text


def today_for(lang: Optional[str] = None) -> str:
    """Date string in the conventional format for the given language."""
    lang = lang or _lang()
    today = date.today()
    if lang == "de":
        return today.strftime("%d.%m.%y")
    return f"{_MONTHS_EN[today.month - 1]} {today.day}, {today.year}"


def today_de() -> str:  # backwards-compatible alias
    return today_for("de")
