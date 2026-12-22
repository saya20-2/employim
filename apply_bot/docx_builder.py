"""Build the application .docx following the layout of the outbox letters.

Strategy: open an existing letter as a template (keeps fonts/styles), clear
the body, then re-populate it with the letterhead, date, salutation and body.
Letter language and filename follow the configured country (see markets.py).
"""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

from .config import get_profile, OUTBOX_DIR, BEWERBUNGEN_DIR
from .coverletter import build_salutation, closing_line, today_for
from .markets import language_for
from .scraper.base import JobPosting, TRACK_TECHNICAL

log = logging.getLogger(__name__)

TEMPLATE_CANDIDATES = [
    # optional letter template configured in the user profile (see first-run setup)
]

TRACK_LABEL = {
    TRACK_TECHNICAL: "technical (IT Technician)",
    "service": "service / retail (no formal education)",
}


def slugify(text: str) -> str:
    text = text.lower()
    text = (text.replace("\u00e4", "ae").replace("\u00f6", "oe")
                .replace("\u00fc", "ue").replace("\u00df", "ss"))
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")[:40] or "stelle"


def _find_template() -> Path | None:
    profile_template = get_profile().letter_template
    if profile_template:
        path = Path(profile_template)
        if not path.is_absolute():
            path = BEWERBUNGEN_DIR.parent / profile_template
        if path.exists():
            return path
    for cand in TEMPLATE_CANDIDATES:
        if cand.exists():
            return cand
    return None


def _clear_body(doc: Document) -> None:
    body = doc.element.body
    for child in list(body):
        if not child.tag.endswith("}sectPr"):
            body.remove(child)


def _add(doc: Document, text: str, *, bold: bool = False,
         align: str | None = None) -> None:
    para = doc.add_paragraph()
    run = para.add_run(text)
    run.bold = bold
    if align == "right":
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def build_docx(job: JobPosting, track: str, letter_text: str) -> Path:
    applicant = get_profile().applicant_block()
    template = _find_template()
    if template is not None:
        doc = Document(str(template))
        _clear_body(doc)
    else:
        doc = Document()  # plain fallback if no template exists

    # --- letterhead ---------------------------------------------------------
    _add(doc, applicant["name"])
    _add(doc, applicant["street"])
    _add(doc, applicant["city_display"])
    _add(doc, applicant["phone"])
    _add(doc, applicant["email"])
    for link in applicant["links"]:
        _add(doc, link)
    _add(doc, "")

    # --- date / salutation ---------------------------------------------------
    lang = language_for(get_profile().country)
    city = applicant["location_for_date_display"]
    if lang == "de":
        _add(doc, f"{city}, den {today_for('de')}")
    else:
        _add(doc, f"{city}, {today_for('en')}")
    _add(doc, "")
    _add(doc, build_salutation(job.company))
    _add(doc, "")

    # --- body ---------------------------------------------------------------
    paragraphs = [p.strip() for p in letter_text.split("\n") if p.strip()]
    for para in paragraphs:
        _add(doc, para)
        _add(doc, "")

    # --- closing -------------------------------------------------------------
    _add(doc, closing_line())
    _add(doc, applicant["name"])

    # --- save ----------------------------------------------------------------
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    prefix = "bewerbung_" if lang == "de" else "application_"
    filename = f"{prefix}{slugify(job.company)}_{slugify(job.title)}.docx"
    target = OUTBOX_DIR / filename
    counter = 2
    while target.exists():
        target = OUTBOX_DIR / filename.replace(
            ".docx", f"_{counter}.docx")
        counter += 1
    doc.save(str(target))
    log.info("wrote %s", target)
    return target


def copy_cv(track: str, dest_dir: Path) -> Path | None:
    from .config import cv_for_track
    src = cv_for_track(track)
    if src is None:
        log.warning(
            "No usable CV configured for the %s track - put the PDF into "
            "the cvs/ folder and set it via --setup", track)
        return None
    if not src.exists():
        log.warning("CV not found: %s", src)
        return None
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    return dest
