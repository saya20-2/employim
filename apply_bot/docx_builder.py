"""Build the application .docx following the layout of bewerbungen/*.docx.

Strategy: open an existing letter as a template (keeps fonts/styles), clear the
body, then re-populate it with the letterhead, date, salutation and body.
"""
from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

from .config import get_profile, OUTBOX_DIR, BEWERBUNGEN_DIR
from .coverletter import today_de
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
    text = (text.replace("ä", "ae").replace("ö", "oe")
                .replace("ü", "ue").replace("ß", "ss"))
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
    _add(doc, f"{applicant['location_for_date_display']}, den {today_de()}")
    _add(doc, "")

    company = job.company.strip() or "Sie"
    salutation = f"Sehr geehrte Damen und Herren von {company},"
    _add(doc, salutation)
    _add(doc, "")

    # --- body ---------------------------------------------------------------
    paragraphs = [p.strip() for p in letter_text.split("\n") if p.strip()]
    for para in paragraphs:
        _add(doc, para)
        _add(doc, "")

    # --- closing -------------------------------------------------------------
    _add(doc, "Mit freundlichen Grüßen")
    _add(doc, applicant["name"])

    # --- save ----------------------------------------------------------------
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"bewerbung_{slugify(job.company)}_{slugify(job.title)}.docx"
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
    if src is None or not src.exists():
        log.warning("CV not found: %s", src)
        return None
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    return dest
