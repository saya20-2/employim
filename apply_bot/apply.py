"""Best-effort automatic application + fallback queue with README.

Fully anonymous auto-submission is not possible on LinkedIn/StepStone/etc.
(login walls, captchas, account requirements - and automating those would
violate their ToS). This module therefore:

  1. tries board-specific "easy apply" handlers where a legitimate,
     account-free submission path exists (currently none - extension point
     in _AUTO_APPLY_HANDLERS),
  2. otherwise marks the application as MANUAL and prepares a complete
     folder (cover letter, matching CV, README with link + instructions)
     so the user can finalize the application with one click.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from .config import FALLBACK_DIR, ZEUGNISSE_DIR
from .docx_builder import TRACK_LABEL, copy_cv, slugify
from .scraper.base import JobPosting

log = logging.getLogger(__name__)

# board -> optional handler(job) -> True if submission succeeded
_AUTO_APPLY_HANDLERS: dict[str, Optional[Callable[[JobPosting], bool]]] = {}

# Where unattended submission stops, per board (documented in the README).
_APPLY_BLOCKERS = {
    "arbeitnow": (
        "the ATS behind the posting (e.g. join.com) shows a Cloudflare "
        "Turnstile human check ('Sicherheitspruefung') right after the "
        "name/e-mail step - it cannot be passed programmatically"
    ),
    "linkedin": "LinkedIn requires a logged-in account and blocks guests",
    "stepstone": "StepStone requires a login/account and blocks guests",
    "arbeitsagentur": "the application manager requires an account/login",
}
_DEFAULT_BLOCKER = "login, account or human verification required"


def try_auto_apply(job: JobPosting) -> tuple[bool, str]:
    """Attempt automatic submission. Returns (success, message)."""
    handler = _AUTO_APPLY_HANDLERS.get(job.source)
    if handler is not None:
        try:
            if handler(job):
                return True, "auto-applied"
        except Exception as exc:  # noqa: BLE001
            log.warning("auto-apply failed for %s: %s", job.url, exc)
    return False, (
        "Automated submission stopped before the final submit: "
        f"{_APPLY_BLOCKERS.get(job.source, _DEFAULT_BLOCKER)}.\n"
        "Use `--mode assist` to have the form pre-filled in Chrome up to "
        "that point, or finalize manually via the job link above."
    )


def prepare_application_folder(job: JobPosting, track: str,
                               docx_path: Path) -> Path:
    """Create application_queue/<date>_<company>_<title>/ with CV + README."""
    folder_name = (
        f"{date.today().isoformat()}_{slugify(job.company)}_{slugify(job.title)}"
    )
    dest = FALLBACK_DIR / folder_name
    counter = 2
    while dest.exists():
        dest = FALLBACK_DIR / f"{folder_name}_{counter}"
        counter += 1
    dest.mkdir(parents=True, exist_ok=True)

    # copy the cover letter next to the README as well
    import shutil
    shutil.copy2(docx_path, dest / docx_path.name)

    cv_path = copy_cv(track, dest)

    # Copy all files from the zeugnisse/ directory into the application folder
    zeugnisse_files: list[str] = []
    if ZEUGNISSE_DIR.is_dir():
        zeugnisse_dest = dest / "zeugnisse"
        zeugnisse_dest.mkdir(parents=True, exist_ok=True)
        for zf in sorted(ZEUGNISSE_DIR.iterdir()):
            if zf.is_file():
                shutil.copy2(zf, zeugnisse_dest / zf.name)
                zeugnisse_files.append(zf.name)
        if not zeugnisse_files:
            # remove empty dir if no files were found
            zeugnisse_dest.rmdir()

    auto_ok, auto_msg = try_auto_apply(job)

    readme = _build_readme(job, track, docx_path.name, cv_path,
                           auto_ok, auto_msg, zeugnisse_files)
    (dest / "README.md").write_text(readme, encoding="utf-8")
    log.info("prepared %s", dest)
    return dest


def rewrite_readme_result(folder: Path, auto_ok: bool, auto_msg: str) -> None:
    """Update the Status row and 'Auto-apply result' section of a README."""
    readme_path = folder / "README.md"
    if not readme_path.exists():
        return
    text = readme_path.read_text(encoding="utf-8")
    status = "AUTO-APPLIED" if auto_ok else "MANUAL - READY TO SUBMIT"
    text = re.sub(r"\| \*\*Status\*\* \|[^\n]*\|",
                  f"| **Status** | {status} |", text, count=1)
    text = re.sub(r"## Auto-apply result\n.*?(?=\n## )",
                  f"## Auto-apply result\n\n{auto_msg}\n", text, count=1,
                  flags=re.S)
    readme_path.write_text(text, encoding="utf-8")


def _build_readme(job: JobPosting, track: str, docx_name: str,
                  cv_path: Optional[Path], auto_ok: bool,
                  auto_msg: str,
                  zeugnisse_files: Optional[list[str]] = None) -> str:
    track_label = TRACK_LABEL.get(track, track)
    status = "AUTO-APPLIED" if auto_ok else "MANUAL - READY TO SUBMIT"
    return f"""# Application: {job.title}

| | |
|---|---|
| **Status** | {status} |
| **Position type** | {track_label} |
| **Company** | {job.company or "unknown"} |
| **Location** | {job.location or "n/a"} |
| **Source** | {job.source} |
| **Job link** | {job.url} |
| **Cover letter** | `{docx_name}` (also in `bewerbungen/`) |
| **CV attached** | `{cv_path.name if cv_path else "MISSING - check cvs/ folder"}` |
| **Zeugnisse** | `{("zeugnisse/ (" + str(len(zeugnisse_files)) + " file" + ("s" if len(zeugnisse_files) > 1 else "") + ")") if zeugnisse_files else "none"}` |

## Auto-apply result

{auto_msg}

## To finalize manually

1. Open the job link above.
2. Upload `{docx_name}` as the cover letter / Anschreiben.
3. Upload `{cv_path.name if cv_path else "the matching CV"}` as the CV / Lebenslauf.
4. Submit and note the date here: _{date.today().isoformat()}_
"""
