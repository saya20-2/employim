"""Learn cover-letter writing style from past applications in bewerbungen/.

When `coverletter_prompt` in the user profile is empty, this module reads
all .docx files from the bewerbungen/ directory, sends them to an LLM to
extract the applicant's writing style and factual information, and stores
the resulting condensed prompt for future cover-letter generation.

If `coverletter_prompt` is already non-empty, the learning step is skipped.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from docx import Document

from .config import BEWERBUNGEN_DIR, get_profile
from .llm import LLMClient, LLMError, LLMQuotaExhaustedError

log = logging.getLogger(__name__)

# How many characters of text to include per document (keep total manageable)
_MAX_CHARS_PER_DOC = 3000
# Maximum number of documents to process (most recent first)
_MAX_DOCS = 30
# Maximum total prompt size to fit in LLM context
_MAX_TOTAL_CHARS = 60000


def _extract_text_from_docx(path: Path) -> str:
    """Extract plain text from a .docx file."""
    try:
        doc = Document(str(path))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n".join(paragraphs)
    except Exception as exc:
        log.warning("Could not read %s: %s", path.name, exc)
        return ""


def _collect_sample_docs() -> list[tuple[str, str]]:
    """Collect (filename, text) pairs from bewerbungen/, most recent first.

    Returns at most _MAX_DOCS documents, each truncated to _MAX_CHARS_PER_DOC.
    """
    if not BEWERBUNGEN_DIR.is_dir():
        return []

    docx_files = sorted(
        BEWERBUNGEN_DIR.glob("*.docx"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[:_MAX_DOCS]

    results: list[tuple[str, str]] = []
    for f in docx_files:
        text = _extract_text_from_docx(f)
        if text:
            # Truncate to keep context manageable
            results.append((f.name, text[:_MAX_CHARS_PER_DOC]))
        if sum(len(t) for _, t in results) >= _MAX_TOTAL_CHARS:
            break
    return results


def _build_analysis_prompt(docs: list[tuple[str, str]]) -> str:
    """Build the user message for the LLM style-analysis request."""
    combined = "\n\n---\n\n".join(
        f"[Document: {name}]\n{text}" for name, text in docs
    )
    return f"""Analyze the following cover letters from a job applicant. Extract:

1. WRITING STYLE: sentence structure, tone, formality level, common phrases,
   paragraph structure, how openings and closings are phrased.

2. FACTS ABOUT THE APPLICANT: work experience, skills, education, personal
   traits, and any other biographical details mentioned. These are the TRUE
   facts that should NEVER be contradicted or hallucinated about.

Output a condensed prompt (max 2000 characters) that captures the applicant's
writing style and lists their verified factual background. Write it in the
same language as the cover letters. This prompt will be injected into future
cover-letter generation requests.

COVER LETTERS:
{combined}"""


def learn_style(llm: Optional[LLMClient] = None, *, force: bool = False) -> bool:
    """Learn cover-letter style from past applications.

    Returns True if the style prompt was learned (or already exists),
    False if learning was skipped or failed.

    If `force=True`, re-learns even if coverletter_prompt is already set.
    """
    profile = get_profile()

    if profile.coverletter_prompt and not force:
        log.debug("coverletter_prompt already set - skipping style learning")
        return True

    if llm is None:
        log.info("No LLM client available - skipping cover-letter style learning")
        return False

    docs = _collect_sample_docs()
    if not docs:
        log.info("No .docx files found in bewerbungen/ - cannot learn style")
        return False

    log.info("Learning cover-letter style from %d document(s)...", len(docs))

    # Build the analysis prompt
    prompt = _build_analysis_prompt(docs)

    # Truncate if needed to fit within context
    if len(prompt) > _MAX_TOTAL_CHARS:
        prompt = prompt[:_MAX_TOTAL_CHARS] + "\n\n[... truncated]"

    system_msg = (
        "You are a writing analyst. Analyze the provided cover letters and "
        "produce a concise, factual summary of the applicant's writing style "
        "and verified biographical facts. Output ONLY the condensed prompt, "
        "nothing else."
    )

    try:
        result = llm.chat(
            [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=1500,
        )
        if not result or len(result.strip()) < 50:
            log.warning("LLM returned too short a style analysis - skipping")
            return False

        profile.coverletter_prompt = result.strip()
        profile.save()
        log.info("Cover-letter style learned and saved (%d chars)", len(profile.coverletter_prompt))
        return True

    except LLMQuotaExhaustedError:
        raise
    except LLMError as exc:
        log.warning("Style learning LLM call failed: %s", exc)
        return False
    except Exception as exc:
        log.error("Unexpected error during style learning: %s", exc)
        return False