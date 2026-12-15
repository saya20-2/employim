"""Assist mode: pre-fill application forms in a visible Chrome window.

Interacting with captchas or human-verification widgets is deliberately
NOT implemented (ToS and ethics). Assist mode instead:

  1. opens the posting in a regular (headed) Chrome window,
  2. follows the apply link and pre-fills name / e-mail / phone,
  3. clicks the first submit/continue button, then waits (cooldown) for
     the next gate - typically the Cloudflare Turnstile widget on join.com
     ATS pages,
  4. hands the window over to the user: the script pauses until the user
     finishes, then records whether the page reports a successful
     application.

The user solves any captcha / login / extra steps personally; the script
only detects that a verification widget appeared so it knows when to hand
over - it never touches the widget itself.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Optional
from urllib.parse import urljoin

from .config import get_profile
from .scraper.base import JobPosting

log = logging.getLogger(__name__)

HEADLESS = False          # regular Chrome with a visible window
CAPTCHA_WAIT_S = 30       # cooldown after submit while waiting for the gate

_SUBMIT_TEXTS = ("bewerben", "weiter", "absenden", "apply", "submit",
                 "continue", "fortfahren")
_SUCCESS_HINTS = ("danke", "thank you", "eingegangen", "abgesendet",
                  "vielen dank")
_CAPTCHA_SELECTORS = (
    "[data-testid='CaptchaHost']",
    ".cf-turnstile",
    "iframe[src*='challenges.cloudflare.com']",
    "iframe[src*='recaptcha']",
    ".h-captcha",
)


def _goto_apply_form(page):
    """Try to land on the actual application form.

    Returns (form_page, url): the page hosting the form - the job page
    itself (direct-apply postings), a navigated tab, or a popup.
    """
    selectors = (
        "a[href*='apply']",
        "a[href*='bewerbung']",
        "a:has-text('Jetzt bewerben')",
        "button:has-text('Jetzt bewerben')",
    )
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() == 0:
                continue
            href = loc.get_attribute("href")
            if href:
                page.goto(urljoin(page.url, href),
                          wait_until="domcontentloaded", timeout=45000)
                return page, page.url
            with page.context.expect_page(timeout=6000) as popup_info:
                loc.click()
            popup = popup_info.value
            popup.wait_for_load_state("domcontentloaded", timeout=30000)
            return popup, popup.url
        except Exception:  # noqa: BLE001
            continue
    return page, page.url


def _fill_fields(page) -> int:
    """Best-effort pre-fill of the common identity fields."""
    _applicant = get_profile().applicant_block()
    first, _, last = _applicant["name"].partition(" ")
    patterns = (
        (re.compile(r"e-?mail", re.I), _applicant["email"]),
        (re.compile(r"vorname|first ?name|given", re.I), first),
        (re.compile(r"nachname|last ?name|family", re.I), last),
        (re.compile(r"telefon|phone|handy|mobile", re.I), _applicant["phone"]),
        (re.compile(r"name", re.I), _applicant["name"]),
    )
    filled = 0
    try:
        fields = page.locator("input:visible").all()
    except Exception:  # noqa: BLE001
        return 0
    for el in fields:
        try:
            typ = (el.get_attribute("type") or "text").lower()
            if typ == "checkbox":
                try:
                    if not el.is_checked():
                        el.check()
                except Exception:  # noqa: BLE001
                    pass
                continue
            if el.input_value():
                continue
            attrs = " ".join(
                filter(None, [
                    typ,
                    el.get_attribute("name"),
                    el.get_attribute("id"),
                    el.get_attribute("placeholder"),
                    el.get_attribute("aria-label"),
                ])
            ).lower()
            if not attrs:
                continue
            for pattern, value in patterns:
                if pattern.search(attrs):
                    el.fill(value)
                    filled += 1
                    break
        except Exception:  # noqa: BLE001
            continue
    return filled


def _click_submit(page) -> bool:
    """Click the first submit/continue button (may be a multi-step wizard)."""
    try:
        btn = page.locator("button[type='submit']").first
        if btn.count() > 0 and btn.is_visible():
            btn.click()
            return True
    except Exception:  # noqa: BLE001
        pass
    for text in _SUBMIT_TEXTS:
        try:
            loc = page.locator(f"button:has-text('{text}')").first
            if loc.count() > 0 and loc.is_visible():
                loc.click()
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _captcha_present(page) -> bool:
    """Detect a human-check widget WITHOUT interacting with it."""
    try:
        for frame in page.frames:
            if "challenges.cloudflare.com" in (frame.url or ""):
                return True
    except Exception:  # noqa: BLE001
        pass
    for sel in _CAPTCHA_SELECTORS:
        try:
            if page.locator(sel).count() > 0:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _body_text(page) -> str:
    try:
        return page.locator("body").inner_text(timeout=3000).lower()
    except Exception:  # noqa: BLE001
        return ""


def _wait_for_gate(page, timeout_s: int = CAPTCHA_WAIT_S) -> str:
    """Cooldown after submit: poll until the next gate shows up.

    Returns 'captcha', 'success' or 'unknown'. The captcha itself is
    never touched - it is only detected so the user can take over.
    """
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if _captcha_present(page):
            return "captcha"
        body = _body_text(page)
        if any(hint in body for hint in _SUCCESS_HINTS):
            return "success"
        time.sleep(1.0)
    return "unknown"


def assist_apply(job: JobPosting) -> tuple[bool, str]:
    """Open the posting in headed Chrome, pre-fill the form, hand over.

    Returns (looks_submitted, message). Never interacts with captchas.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False, "assist mode needs playwright (pip install playwright)"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=HEADLESS)
            page = browser.new_page()
            page.goto(job.url, wait_until="domcontentloaded", timeout=45000)

            form, form_url = _goto_apply_form(page)
            filled = _fill_fields(form)
            log.info("assist: pre-filled %d field(s) on %s", filled, form_url)

            if _click_submit(form):
                gate = _wait_for_gate(form)
            else:
                gate = "no-submit-button"

            if gate == "success":
                browser.close()
                return True, ("assist mode: form submitted and the page "
                              "reports a successful application.")

            print("")
            print("=" * 72)
            print("HANDOVER - the Chrome window is yours now.")
            print("The script will NOT touch any captcha/verification widget.")
            print("Please finish the application yourself (captcha, login,")
            print("extra forms), then press Enter here.")
            print(f"Current page: {form.url}")
            print("=" * 72)
            try:
                input("Press Enter when you are done ... ")
            except (EOFError, KeyboardInterrupt):
                pass
            ok = any(hint in _body_text(form) for hint in _SUCCESS_HINTS)
            browser.close()
            if ok:
                return True, ("assist mode: form pre-filled, user finished "
                              "it; page reports success.")
            return False, ("assist mode: form pre-filled and handed over, "
                           "but no success confirmation detected on the page.")
    except Exception as exc:  # noqa: BLE001
        log.warning("assist mode failed for %s: %s", job.url, exc)
        return False, f"assist mode failed: {exc}"
