"""Generate a tailored German cover letter using an OpenAI-compatible LLM
endpoint. All personal facts come from the interactive user profile
(`user_profile.json`) - nothing personal is hardcoded.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Optional

from .config import get_profile
from .llm import LLMClient, LLMError
from .scraper.base import JobPosting, TRACK_SERVICE, TRACK_TECHNICAL

log = logging.getLogger(__name__)


def _fact_sheet() -> str:
    from .umlaute import to_display
    p = get_profile()
    lines = [
        "Fakten zum Bewerber (nur verwenden, was zur Stelle passt, NICHT erfinden):",
        f"- Name: {p.name}",
        f"- Adresse: {p.street}, {to_display(f'{p.postal_code} {p.city}'.strip())}",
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
    return "\n".join(lines)


SYSTEM_TECHNICAL = """Du schreibst Anschreiben fuer deutsche Bewerbungen im Stil des Bewerbers.

Zielposition: technisch (Technik / IT / Support / Field Service).
Beton: passende technische Erfahrung und Lernfreude aus dem Hintergrund des
Bewerbers.

Antworte AUSSCHLIESSLICH mit dem Fließftext des Anschreibens (ohne Betreff, ohne Briefkopf,
ohne Datum, ohne Gruÿe am Ende), in 3-4 Absaetzen, auf Deutsch, maximal 350 Woerter.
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

Antworte AUSSCHLIESSLICH mit dem Fließftext des Anschreibens (ohne Betreff, ohne Briefkopf,
ohne Datum, ohne Gruÿe am Ende), in 3 Absaetzen, auf Deutsch, maximal 300 Woerter.
Sei ehrlich: erfinde keine Stationen oder Qualifikationen, die nicht in den Fakten stehen.
"""


SYSTEM_COMMON_RULES = """Stilregeln:
- Direkte, persoenliche Ansprache statt Standardfloskeln.
- Konkrete Bezuege zu den Fakten des Bewerbers statt Allgemeinheiten.
- Kein "hiermit bewerbe ich mich"-Floskel-Stacking; variiere den Einstieg.
- Keine Erfindungen (keine fiktiven Jobs, Zertifikate, Sprachkenntnisse).
"""


def build_salutation(company: str) -> str:
    company = (company or "").strip() or "Sie"
    return f"Sehr geehrte Damen und Herren von {company},"


def generate_cover_letter(job: JobPosting, track: str, llm: LLMClient) -> str:
    system = SYSTEM_TECHNICAL if track == TRACK_TECHNICAL else SYSTEM_SERVICE
    system += "\n" + SYSTEM_COMMON_RULES + "\n" + _fact_sheet()

    user = (
        f"Stellenanzeige:\n"
        f"Titel: {job.title}\nFirma: {job.company}\nOrt: {job.location}\n\n"
        f"Beschreibung:\n{job.description[:3000]}\n\n"
        f"Aufgabe: Schreibe das Anschreiben fuer diese konkrete Stelle. "
        f"Bezug auf Firmenname und Anforderungen der Anzeige herstellen."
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


def today_de() -> str:
    return date.today().strftime("%d.%m.%y")
