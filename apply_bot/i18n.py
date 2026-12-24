"""Lightweight English / German localization for script outputs and setup.

Uses standard-library modules only so it can be imported before .venv
bootstrap in `main.py` / `env_setup.py`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional, Tuple

SUPPORTED_LANGUAGES = ("en", "de")
DEFAULT_LANGUAGE = "en"

_PROFILE_FILE = Path(__file__).resolve().parent.parent / "user_profile.json"
_current_lang: Optional[str] = None

# key -> (English, German)
_MESSAGES: Dict[str, Tuple[str, str]] = {
    # --- CLI & main ---------------------------------------------------------
    "cli.description": (
        "employim job application bot",
        "employim Bewerbungs-Bot",
    ),
    "cli.help.location": (
        "override city/ZIP from the profile for this run",
        "Stadt/PLZ aus dem Profil für diesen Lauf überschreiben",
    ),
    "cli.help.radius": (
        "radius in km",
        "Suchradius in km",
    ),
    "cli.help.boards": (
        "comma-separated generic board list. Default: the boards configured "
        "for your country in apply_bot/markets.py. Industry portals (e.g. "
        "career.aero for aviation) are added automatically when your "
        "positions need them.",
        "kommagetrennte Liste allgemeiner Jobportale. Standard: die für dein "
        "Land in apply_bot/markets.py konfigurierten Portale. Branchenportale "
        "(z.B. career.aero für Luftfahrt) werden bei passenden Positionen "
        "automatisch ergänzt.",
    ),
    "cli.help.limit": (
        "stop after N prepared applications",
        "nach N vorbereiteten Bewerbungen anhalten",
    ),
    "cli.help.include_seen": (
        "also process jobs seen in previous runs",
        "auch Stellen aus früheren Läufen erneut verarbeiten",
    ),
    "cli.help.dry_run": (
        "only collect and classify, do not write files",
        "nur sammeln und einordnen, keine Dateien schreiben",
    ),
    "cli.help.mode": (
        "save: prepare folders/README only; assist: additionally open Chrome, "
        "pre-fill the form up to the first human check, then hand over",
        "save: nur Ordner/README vorbereiten; assist: zusätzlich Chrome öffnen, "
        "Formular bis zur ersten Sicherheitsprüfung vorausfüllen und übergeben",
    ),
    "cli.help.profiles": (
        "comma-separated track names ('technical', 'service') - default: "
        "all configured tracks",
        "kommagetrennte Bereichsnamen ('technical', 'service') - Standard: "
        "alle konfigurierten Bereiche",
    ),
    "cli.help.setup": (
        "(re)run the interactive first-time setup",
        "interaktive Einrichtung (erneut) ausführen",
    ),
    "cli.profile_incomplete": (
        "Profile is incomplete - please finish the setup "
        "(python -m apply_bot.main --setup).",
        "Profil ist unvollständig - bitte zuerst die Einrichtung abschließen "
        "(python -m apply_bot.main --setup).",
    ),
    "cli.no_valid_boards": (
        "no valid boards selected",
        "Keine gültigen Jobportale ausgewählt",
    ),
    "cli.unknown_tracks": (
        "unknown track(s): {tracks} (available: technical, service)",
        "Unbekannte(r) Bereich(e): {tracks} (verfügbar: technical, service)",
    ),
    "cli.reject_label": ("reject", "abgelehnt"),
    "cli.aborted": ("\nAborted.", "\nAbgebrochen."),

    "main.api_exhausted_title": (
        "API usage / quota exhausted - cannot generate more AI cover letters.",
        "API-Kontingent erschöpft - es können keine weiteren KI-Anschreiben "
        "erstellt werden.",
    ),
    "main.api_exhausted_reason": ("Reason: {reason}", "Grund: {reason}"),
    "main.api_exhausted_options": ("Options:", "Optionen:"),
    "main.api_exhausted_opt1": (
        "  1. Continue without AI cover-letter generation (uses template fallback)",
        "  1. Ohne KI-Anschreiben-Generierung fortfahren (nutzt Vorlagen-Text)",
    ),
    "main.api_exhausted_opt2": ("  2. Stop here", "  2. Hier anhalten"),
    "main.api_exhausted_prompt": (
        "Continue without AI cover letters, or stop here? (c)ontinue / (s)top: ",
        "Ohne KI-Anschreiben fortfahren oder hier anhalten? (w)eiter / (s)topp: ",
    ),
    "main.api_exhausted_invalid": (
        "  Please enter 'c' (continue) or 's' (stop).",
        "  Bitte 'w' (weiter) oder 's' (stopp) eingeben.",
    ),
    "main.progress_boards": ("{done}/{total} boards", "{done}/{total} Portale"),
    "main.no_llm_warning": (
        "No LLM configured -> using template fallback letters. "
        "Set EMPLOYIM_API_KEY (see README) for tailored letters.",
        "Kein LLM konfiguriert -> nutze Vorlagen-Anschreiben. "
        "Setze EMPLOYIM_API_KEY (siehe README) für individuelle Anschreiben.",
    ),
    "main.stopped_before_scraping": (
        "Stopped before scraping.",
        "Vor der Stellensuche gestoppt.",
    ),
    "main.collected_postings": (
        "collected {count} unique postings",
        "{count} eindeutige Stellenanzeigen gesammelt",
    ),
    "main.stopped_summary": (
        "Stopped. {prepared} application(s) prepared in {folder}.",
        "Gestoppt. {prepared} Bewerbung(en) vorbereitet in {folder}.",
    ),
    "main.rejecting_job": (
        "rejecting: {title} ({company})",
        "abgelehnt: {title} ({company})",
    ),
    "main.match_job": (
        "MATCH [{track}]: {title} @ {company}",
        "TREFFER [{track}]: {title} @ {company}",
    ),
    "main.letter_failed_fallback": (
        "letter generation failed ({exc}), using fallback",
        "Anschreiben-Generierung fehlgeschlagen ({exc}), nutze Vorlage",
    ),
    "main.assist_result": ("  -> assist: {msg}", "  -> Assist: {msg}"),
    "main.prepared_item": (
        "  -> {docx}\n     queue folder: {folder}",
        "  -> {docx}\n     Bewerbungsordner: {folder}",
    ),
    "main.interrupted": (
        "Interrupted - saving state and stopping.",
        "Unterbrochen - Status wird gespeichert und beendet.",
    ),
    "main.done_summary": (
        "Done. {prepared} application(s) prepared in {folder}.",
        "Fertig. {prepared} Bewerbung(en) vorbereitet in {folder}.",
    ),
    "main.log.ausbildung_fetch": (
        "{level} mode: fetching training postings from "
        "meine-ausbildung-in-deutschland.de ...",
        "{level}-Modus: rufe Ausbildungsanzeigen von "
        "meine-ausbildung-in-deutschland.de ab ...",
    ),
    "main.log.ausbildung_failed": (
        "meine_ausbildung failed: {exc}",
        "meine_ausbildung fehlgeschlagen: {exc}",
    ),
    "main.log.ausbildung_none": (
        "  no results from meine_ausbildung",
        "  keine Ergebnisse von meine_ausbildung",
    ),
    "main.log.filtered_ds": (
        "  filtered out {count} Duales-Studium posting(s)",
        "  {count} Duales-Studium-Anzeige(n) herausgefiltert",
    ),
    "main.log.filtered_retail": (
        "  filtered out {count} retail posting(s)",
        "  {count} Einzelhandels-Anzeige(n) herausgefiltert",
    ),
    "main.log.no_profiles": (
        "no search profiles configured - nothing to search for",
        "keine Suchprofile konfiguriert - nichts zu suchen",
    ),
    "main.log.scraping_board": (
        "scraping {board} for profile '{profile}' ...",
        "durchsuche {board} für Profil '{profile}' ...",
    ),
    "main.log.board_failed": (
        "board {board} failed: {exc}",
        "Portal {board} fehlgeschlagen: {exc}",
    ),
    "main.log.board_none": (
        "  no results from {board} (possibly bot-protected)",
        "  keine Ergebnisse von {board} (möglicherweise Bot-Schutz)",
    ),
    "main.log.no_industry_scraper": (
        "no scraper registered for industry portal '{board}'",
        "kein Scraper für Branchenportal '{board}' registriert",
    ),
    "main.log.scraping_industry": (
        "scraping industry portal {board} ({label}) ...",
        "durchsuche Branchenportal {board} ({label}) ...",
    ),
    "main.log.industry_failed": (
        "industry portal {board} failed: {exc}",
        "Branchenportal {board} fehlgeschlagen: {exc}",
    ),
    "main.log.industry_none": (
        "  no results from industry portal {board}",
        "  keine Ergebnisse von Branchenportal {board}",
    ),
    "main.log.filtered_private": (
        "  filtered out {count} private-sector posting(s)",
        "  {count} Anzeige(n) aus der Privatwirtschaft herausgefiltert",
    ),

    # --- progress -----------------------------------------------------------
    "progress.stage.profile": ("Loading profile", "Profil wird geladen"),
    "progress.stage.scraping": (
        "Collecting job postings",
        "Stellenanzeigen sammeln",
    ),
    "progress.stage.applications": (
        "Preparing applications",
        "Bewerbungen vorbereiten",
    ),

    # --- usage tracker ------------------------------------------------------
    "usage.no_limit": (
        "no limit info available",
        "keine Limit-Informationen verfügbar",
    ),
    "usage.exhausted": ("EXHAUSTED", "ERSCHÖPFT"),
    "usage.resets_in": ("  resets in {time}", "  Zurücksetzung in {time}"),
    "usage.unit.d": ("d", "T"),
    "usage.unit.h": ("h", "Std."),
    "usage.unit.m": ("m", "Min."),
    "usage.unit.s": ("s", "Sek."),

    # --- env setup ----------------------------------------------------------
    "env.question": (
        "\nWhich Python environment should employim use?",
        "\nWelche Python-Umgebung soll employim verwenden?",
    ),
    "env.opt_venv": (
        "  1. Project virtual environment (.venv) [recommended]",
        "  1. Virtuelle Projektumgebung (.venv) [empfohlen]",
    ),
    "env.opt_system": (
        "  2. System / active Python environment",
        "  2. System- / aktive Python-Umgebung",
    ),
    "env.prompt": (
        "Environment (1/2 or venv/system) [{default}]: ",
        "Umgebung (1/2 oder venv/system) [{default}]: ",
    ),
    "env.invalid": (
        "  Please enter 'venv' (1) or 'system' (2).",
        "  Bitte 'venv' (1) oder 'system' (2) eingeben.",
    ),
    "env.creating_venv": (
        "Creating virtual environment in {venv_dir} ...",
        "Erstelle virtuelle Umgebung in {venv_dir} ...",
    ),
    "env.installing_deps": (
        "Installing dependencies from requirements.txt ...",
        "Installiere Abhängigkeiten aus requirements.txt ...",
    ),

    # --- apply / README -----------------------------------------------------
    "apply.blocker.arbeitnow": (
        "the ATS behind the posting (e.g. join.com) shows a Cloudflare "
        "Turnstile human check ('Sicherheitspruefung') right after the "
        "name/e-mail step - it cannot be passed programmatically",
        "das Bewerbungssystem hinter der Anzeige (z.B. join.com) zeigt "
        "direkt nach Name/E-Mail eine Cloudflare-Turnstile-Sicherheitsprüfung "
        "– diese kann nicht programmatisch bestanden werden",
    ),
    "apply.blocker.linkedin": (
        "LinkedIn requires a logged-in account and blocks guests",
        "LinkedIn erfordert ein angemeldetes Konto und blockiert Gäste",
    ),
    "apply.blocker.stepstone": (
        "StepStone requires a login/account and blocks guests",
        "StepStone erfordert ein Konto/eine Anmeldung und blockiert Gäste",
    ),
    "apply.blocker.arbeitsagentur": (
        "the application manager requires an account/login",
        "der Bewerbungsmanager erfordert ein Konto/eine Anmeldung",
    ),
    "apply.blocker.default": (
        "login, account or human verification required",
        "Anmeldung, Konto oder menschliche Überprüfung erforderlich",
    ),
    "apply.auto_applied": ("auto-applied", "automatisch beworben"),
    "apply.auto_failed_log": (
        "auto-apply failed for {url}: {exc}",
        "Automatische Bewerbung fehlgeschlagen für {url}: {exc}",
    ),
    "apply.manual_msg": (
        "Automated submission stopped before the final submit: {blocker}.\n"
        "Use `--mode assist` to have the form pre-filled in Chrome up to "
        "that point, or finalize manually via the job link above.",
        "Automatischer Versand vor dem endgültigen Absenden gestoppt: "
        "{blocker}.\nNutze `--mode assist`, um das Formular in Chrome bis zu "
        "diesem Punkt vorausfüllen zu lassen, oder schließe die Bewerbung "
        "manuell über den obigen Link ab.",
    ),
    "apply.prepared_log": ("prepared {dest}", "vorbereitet: {dest}"),
    "apply.status_auto": ("AUTO-APPLIED", "AUTOMATISCH BEWORBEN"),
    "apply.status_manual": (
        "MANUAL - READY TO SUBMIT",
        "MANUELL - VERSANDBEREIT",
    ),
    "apply.readme.title": (
        "# Application: {title}",
        "# Bewerbung: {title}",
    ),
    "apply.readme.status": ("Status", "Status"),
    "apply.readme.position_type": ("Position type", "Stellentyp"),
    "apply.readme.company": ("Company", "Unternehmen"),
    "apply.readme.company_unknown": ("unknown", "unbekannt"),
    "apply.readme.location": ("Location", "Standort"),
    "apply.readme.location_na": ("n/a", "k. A."),
    "apply.readme.source": ("Source", "Quelle"),
    "apply.readme.job_link": ("Job link", "Stellenlink"),
    "apply.readme.cover_letter": ("Cover letter", "Anschreiben"),
    "apply.readme.also_in": (
        "(also in `bewerbungen/`)",
        "(auch in `bewerbungen/`)",
    ),
    "apply.readme.cv_attached": ("CV attached", "Lebenslauf"),
    "apply.readme.cv_missing": (
        "MISSING - check cvs/ folder",
        "FEHLT - Ordner cvs/ prüfen",
    ),
    "apply.readme.zeugnisse": ("Zeugnisse", "Zeugnisse"),
    "apply.readme.zeugnisse_files": (
        "zeugnisse/ ({count} {word})",
        "zeugnisse/ ({count} {word})",
    ),
    "apply.readme.file_sg": ("file", "Datei"),
    "apply.readme.file_pl": ("files", "Dateien"),
    "apply.readme.none": ("none", "keine"),
    "apply.readme.auto_heading": (
        "Auto-apply result",
        "Ergebnis der automatischen Bewerbung",
    ),
    "apply.readme.manual_heading": (
        "To finalize manually",
        "Manuell abschließen",
    ),
    "apply.readme.step1": (
        "1. Open the job link above.",
        "1. Öffne den obigen Stellenlink.",
    ),
    "apply.readme.step2": (
        "2. Upload `{docx_name}` as the cover letter / Anschreiben.",
        "2. Lade `{docx_name}` als Anschreiben hoch.",
    ),
    "apply.readme.step3": (
        "3. Upload `{cv_name}` as the CV / Lebenslauf.",
        "3. Lade `{cv_name}` als Lebenslauf hoch.",
    ),
    "apply.readme.matching_cv": ("the matching CV", "den passenden Lebenslauf"),
    "apply.readme.step4": (
        "4. Submit and note the date here: _{today}_",
        "4. Sende die Bewerbung ab und notiere hier das Datum: _{today}_",
    ),

    # --- docx_builder -------------------------------------------------------
    "docx.track.technical": (
        "technical (IT Technician)",
        "Technik (IT / Fachkraft)",
    ),
    "docx.track.service": (
        "service / retail (no formal education)",
        "Service / Einzelhandel (ohne formale Ausbildung)",
    ),
    "docx.wrote": ("wrote {target}", "geschrieben: {target}"),
    "docx.no_cv": (
        "No usable CV configured for the {track} track - put the PDF into "
        "the cvs/ folder and set it via --setup",
        "Kein gültiger Lebenslauf für den Bereich '{track}' konfiguriert - "
        "lege die PDF in den Ordner cvs/ und wähle sie über --setup aus",
    ),
    "docx.cv_not_found": (
        "CV not found: {src}",
        "Lebenslauf nicht gefunden: {src}",
    ),

    # --- browser_apply ------------------------------------------------------
    "browser.needs_playwright": (
        "assist mode needs playwright (pip install playwright)",
        "Assist-Modus benötigt Playwright (pip install playwright)",
    ),
    "browser.prefilled_log": (
        "assist: pre-filled {filled} field(s) on {url}",
        "Assist: {filled} Feld(er) auf {url} vorausgefüllt",
    ),
    "browser.submitted_ok": (
        "assist mode: form submitted and the page reports a successful "
        "application.",
        "Assist-Modus: Formular abgesendet und die Seite meldet eine "
        "erfolgreiche Bewerbung.",
    ),
    "browser.handover_1": (
        "HANDOVER - the Chrome window is yours now.",
        "ÜBERGABE - das Chrome-Fenster gehört jetzt dir.",
    ),
    "browser.handover_2": (
        "The script will NOT touch any captcha/verification widget.",
        "Das Skript fasst keine Captcha-/Verifizierungs-Widgets an.",
    ),
    "browser.handover_3": (
        "Please finish the application yourself (captcha, login,",
        "Bitte schließe die Bewerbung selbst ab (Captcha, Anmeldung,",
    ),
    "browser.handover_4": (
        "extra forms), then press Enter here.",
        "weitere Formulare) und drücke dann hier Enter.",
    ),
    "browser.current_page": (
        "Current page: {url}",
        "Aktuelle Seite: {url}",
    ),
    "browser.press_enter": (
        "Press Enter when you are done ... ",
        "Drücke Enter, wenn du fertig bist ... ",
    ),
    "browser.user_ok": (
        "assist mode: form pre-filled, user finished it; page reports success.",
        "Assist-Modus: Formular vorausgefüllt, vom Nutzer abgeschlossen; "
        "Seite meldet Erfolg.",
    ),
    "browser.user_unknown": (
        "assist mode: form pre-filled and handed over, but no success "
        "confirmation detected on the page.",
        "Assist-Modus: Formular vorausgefüllt und übergeben, aber keine "
        "Erfolgsbestätigung auf der Seite erkannt.",
    ),
    "browser.failed_log": (
        "assist mode failed for {url}: {exc}",
        "Assist-Modus fehlgeschlagen für {url}: {exc}",
    ),
    "browser.failed_msg": (
        "assist mode failed: {exc}",
        "Assist-Modus fehlgeschlagen: {exc}",
    ),

    # --- config -------------------------------------------------------------
    "config.cv_not_found": (
        "configured CV {rel!r} for the {track} track was not found "
        "(looked in {cvs_dir} and {root})",
        "Konfigurierter Lebenslauf {rel!r} für den Bereich '{track}' wurde "
        "nicht gefunden (gesucht in {cvs_dir} und {root})",
    ),
    "config.unknown_preset": (
        "Unknown LLM preset {name!r} - using pollinations defaults",
        "Unbekanntes LLM-Preset {name!r} - verwende Pollinations-Standardwerte",
    ),

    # --- llm ----------------------------------------------------------------

    "llm.no_endpoints_available": (
        "No LLM endpoints available",
        "Keine LLM-Endpunkte verfügbar",
    ),
    "llm.not_configured": (
        "LLM not configured (set EMPLOYIM_BASE_URL / EMPLOYIM_MODEL)",
        "LLM nicht konfiguriert (EMPLOYIM_BASE_URL / EMPLOYIM_MODEL setzen)",
    ),
    "llm.quota_fallback": (
        "LLM endpoint quota exhausted ({exc}) - trying fallback endpoint",
        "Kontingent des LLM-Endpunkts erschöpft ({exc}) - versuche "
        "Ausweich-Endpunkt",
    ),
    "llm.failed_fallback": (
        "LLM endpoint failed ({exc}) - trying fallback endpoint",
        "LLM-Endpunkt fehlgeschlagen ({exc}) - versuche Ausweich-Endpunkt",
    ),
    "llm.budget_exceeded": (
        "no LLM answer within the {budget:.0f}s budget",
        "keine LLM-Antwort innerhalb des {budget:.0f}s-Zeitbudgets",
    ),
    "llm.ep_budget_exceeded": (
        "no answer within endpoint budget (last error: {err}) - giving up "
        "on this endpoint",
        "keine Antwort innerhalb des Endpunkt-Budgets (letzter Fehler: {err}) "
        "- Endpunkt wird übersprungen",
    ),
    "llm.credits_402": (
        "LLM credits exhausted (HTTP 402): {hint}",
        "LLM-Guthaben erschöpft (HTTP 402): {hint}",
    ),
    "llm.bad_request_400": (
        "LLM bad request (400): {hint}",
        "Ungültige LLM-Anfrage (400): {hint}",
    ),
    "llm.auth_failed": (
        "LLM auth/credit failed ({code}) - check the API key and credits "
        "for this endpoint",
        "LLM-Authentifizierung/Guthaben fehlgeschlagen ({code}) - "
        "API-Schlüssel und Guthaben für diesen Endpunkt prüfen",
    ),
    "llm.rate_limit_429": (
        "HTTP 429 (rate limit): {hint}",
        "HTTP 429 (Ratenlimit): {hint}",
    ),
    "llm.req_failed": (
        "LLM request failed: {exc}",
        "LLM-Anfrage fehlgeschlagen: {exc}",
    ),
    "llm.plain_400": (
        "HTTP 400 - prompt too long or unsupported model; set a proper LLM "
        "preset (see README)",
        "HTTP 400 - Prompt zu lang oder nicht unterstütztes Modell; geeignetes "
        "LLM-Preset setzen (siehe README)",
    ),

    # --- classifier ---------------------------------------------------------
    "classifier.reject_private": (
        "rejecting private company: {title} ({company})",
        "lehne privates Unternehmen ab: {title} ({company})",
    ),
    "classifier.reject_unverified": (
        "rejecting unverified employer in public-only mode: "
        "{title} ({company})",
        "lehne nicht bestätigten Arbeitgeber im ÖD-Modus ab: "
        "{title} ({company})",
    ),
    "classifier.llm_classified": (
        "LLM classified {title} as {track} ({reason})",
        "LLM ordnet {title} als '{track}' ein ({reason})",
    ),
    "classifier.llm_rejected": (
        "LLM rejected {title} ({reason})",
        "LLM lehnt {title} ab ({reason})",
    ),
    "classifier.failed": (
        "classification failed for {title}: {exc}",
        "Einordnung fehlgeschlagen für {title}: {exc}",
    ),

    # --- style_learner ------------------------------------------------------
    "style.read_failed": (
        "Could not read {name}: {exc}",
        "Konnte {name} nicht lesen: {exc}",
    ),
    "style.already_set": (
        "coverletter_prompt already set - skipping style learning",
        "coverletter_prompt bereits gesetzt - Stil-Analyse übersprungen",
    ),
    "style.no_llm": (
        "No LLM client available - skipping cover-letter style learning",
        "Kein LLM-Client verfügbar - Stil-Analyse übersprungen",
    ),
    "style.no_docs": (
        "No .docx files found in bewerbungen/ - cannot learn style",
        "Keine .docx-Dateien in bewerbungen/ gefunden - "
        "Stil-Analyse nicht möglich",
    ),
    "style.learning": (
        "Learning cover-letter style from {count} document(s)...",
        "Lerne Schreibstil aus {count} Dokument(en)...",
    ),
    "style.too_short": (
        "LLM returned too short a style analysis - skipping",
        "LLM-Stilanalyse zu kurz - übersprungen",
    ),
    "style.saved": (
        "Cover-letter style learned and saved ({chars} chars)",
        "Schreibstil gelernt und gespeichert ({chars} Zeichen)",
    ),
    "style.failed": (
        "Style learning LLM call failed: {exc}",
        "LLM-Aufruf zur Stilanalyse fehlgeschlagen: {exc}",
    ),
    "style.unexpected": (
        "Unexpected error during style learning: {exc}",
        "Unerwarteter Fehler bei der Stilanalyse: {exc}",
    ),

    # --- public sector ------------------------------------------------------
    "sector.all": (
        "All employers (private & public)",
        "Alle Arbeitgeber (privat & öffentlich)",
    ),
    "sector.public": (
        "Public sector only / Oeffentlicher Dienst",
        "Nur Öffentlicher Dienst",
    ),

    # --- wizard -------------------------------------------------------------
    "wizard.lang.en": ("English", "Englisch"),
    "wizard.lang.de": ("German", "Deutsch"),
    "wizard.enter_value": (
        "  Please enter a value.",
        "  Bitte einen Wert eingeben.",
    ),
    "wizard.enter_int": (
        "  Please enter a whole number between {lo} and {hi}.",
        "  Bitte eine ganze Zahl zwischen {lo} und {hi} eingeben.",
    ),
    "wizard.country.question": (
        "\nWhich country are you searching for jobs in?",
        "\nIn welchem Land suchst du nach Stellen?",
    ),
    "wizard.country.hint": (
        "  (type a number, or the name - typos are matched automatically)",
        "  (Zahl oder Namen eingeben - Tippfehler werden automatisch erkannt)",
    ),
    "wizard.country.prompt": ("Country", "Land"),
    "wizard.country.unknown": (
        "  Sorry, I did not catch that. Please pick one of the listed countries.",
        "  Das habe ich leider nicht erkannt. Bitte eines der aufgeführten "
        "Länder wählen.",
    ),
    "wizard.sector.question": (
        "\nWhich employer sector are you looking for?",
        "\nWelchen Arbeitgeber-Sektor suchst du?",
    ),
    "wizard.sector.hint_de": (
        "  (press Enter for 'All employers', or type 'Oeffentlicher Dienst' "
        "/ 'public')",
        "  (Enter für 'Alle Arbeitgeber', oder 'Öffentlicher Dienst' / "
        "'öffentlich' eingeben)",
    ),
    "wizard.sector.hint_en": (
        "  (press Enter for 'All employers', or type 'public sector')",
        "  (Enter für 'Alle Arbeitgeber', oder 'Öffentlicher Dienst' / "
        "'öffentlich' eingeben)",
    ),
    "wizard.sector.prompt": ("Sector", "Sektor"),
    "wizard.sector.invalid": (
        "  Please enter 1 (all), 2 / 'Oeffentlicher Dienst' / 'public'.",
        "  Bitte 1 (alle), 2 / 'Öffentlicher Dienst' / 'öffentlich' eingeben.",
    ),
    "wizard.level.de_only_note": (
        "\nNote: Ausbildung search is currently Germany-only "
        "(source: meine-ausbildung-in-deutschland.de).",
        "\nHinweis: Die Ausbildungssuche ist derzeit nur für Deutschland "
        "verfügbar (Quelle: meine-ausbildung-in-deutschland.de).",
    ),
    "wizard.level.question": (
        "\nWhat kind of opportunity are you looking for?",
        "\nWelche Art von Stelle suchst du?",
    ),
    "wizard.level.qualified": (
        "Qualified hire (regular job positions)",
        "Fachkraft (reguläre Arbeitsstellen)",
    ),
    "wizard.level.ausbildung": (
        "Ausbildung (dual vocational training)",
        "Ausbildung (duale Berufsausbildung)",
    ),
    "wizard.level.duales_studium": (
        "Duales Studium (dual study programme)",
        "Duales Studium (duales Studienprogramm)",
    ),
    "wizard.level.short.qualified": ("qualified", "Fachkraft"),
    "wizard.level.short.ausbildung": ("ausbildung", "Ausbildung"),
    "wizard.level.short.duales_studium": ("duales_studium", "Duales Studium"),
    "wizard.level.hint": (
        "  (type a number, or the name - typos are matched automatically)",
        "  (Zahl oder Namen eingeben - Tippfehler werden automatisch erkannt)",
    ),
    "wizard.level.prompt": ("Expertise level", "Einstiegslevel"),
    "wizard.level.invalid": (
        "  Please answer 1, 2 or 3.",
        "  Bitte 1, 2 oder 3 eingeben.",
    ),
    "wizard.fuzzy.public_enabled": (
        "  -> Public-sector filter enabled (private companies will be excluded).",
        "  -> Filter für den öffentlichen Dienst aktiviert "
        "(private Unternehmen werden ausgeschlossen).",
    ),
    "wizard.fuzzy.suggest": (
        "Closest match for '{entry}': {match} - use that? (y/n)",
        "Nächster Treffer für '{entry}': {match} - übernehmen? (j/n)",
    ),
    "wizard.fuzzy.unknown": (
        "  Could not match: {items}",
        "  Konnte nicht zugeordnet werden: {items}",
    ),
    "wizard.fuzzy.retry": (
        "  Try again, or rephrase (typos are matched automatically).",
        "  Bitte erneut versuchen oder anders formulieren "
        "(Tippfehler werden automatisch erkannt).",
    ),
    "wizard.fuzzy.matched": ("  Matched:", "  Zugeordnet:"),
    "wizard.fuzzy.matched_all": ("  Matched: all", "  Zugeordnet: alle"),
    "wizard.fuzzy.excluded": ("  Excluded:", "  Ausgeschlossen:"),
    "wizard.fuzzy.exclude_prompt": (
        "Exclude which items? (comma-separated)",
        "Welche Einträge ausschließen? (kommagetrennt)",
    ),
    "wizard.fuzzy.nothing_left": (
        "  Nothing left after exclusions - please adjust your selection.",
        "  Nach den Ausschlüssen bleibt nichts übrig – bitte Auswahl anpassen.",
    ),
    "wizard.keep_these": ("Keep these? (y/n)", "Auswahl behalten? (j/n)"),
    "wizard.keep_default": ("y", "j"),
    "wizard.ausbildung.header": (
        "\n{label} search (source: meine-ausbildung-in-deutschland.de).",
        "\n{label}-Suche (Quelle: meine-ausbildung-in-deutschland.de).",
    ),
    "wizard.ausbildung.intro": (
        "You can narrow the search by industry and/or concrete training\n"
        "occupation - leave empty to fetch ALL matching postings within\n"
        "your commute radius.",
        "Du kannst die Suche nach Branche und/oder konkretem Ausbildungsberuf\n"
        "eingrenzen - leer lassen, um ALLE passenden Angebote in deinem\n"
        "Pendelradius abzurufen.",
    ),
    "wizard.ausbildung.available_industries": (
        "\nAvailable industries:",
        "\nVerfügbare Branchen:",
    ),
    "wizard.ausbildung.available_occupations": (
        "\nAvailable training occupations:",
        "\nVerfügbare Ausbildungsberufe:",
    ),
    "wizard.ausbildung.q_industries": (
        "Which industries? (comma-separated, e.g.: IT, finance, gastronomy;\n"
        "prefix '-' to exclude, e.g.: -3, -hotel, or 'all except ...'; empty = all)",
        "Welche Branchen? (kommagetrennt, z.B.: IT, Finanzen, Gastronomie;\n"
        "mit '-' ausschließen, z.B.: -3, -Hotel, oder 'alle außer ...'; leer = alle)",
    ),
    "wizard.ausbildung.p_industries": ("Industries", "Branchen"),
    "wizard.ausbildung.selected_industries": (
        "  -> Industries: {items}",
        "  -> Branchen: {items}",
    ),
    "wizard.ausbildung.q_occupations": (
        "Which training occupations? (comma-separated, e.g.: "
        "Fachinformatiker, Kellner;\n"
        "prefix '-' to exclude, e.g.: -31, -Koch, or 'all except ...'; empty = all)",
        "Welche Ausbildungsberufe? (kommagetrennt, z.B.: "
        "Fachinformatiker, Kellner;\n"
        "mit '-' ausschließen, z.B.: -31, -Koch, oder 'alle außer ...'; leer = alle)",
    ),
    "wizard.ausbildung.p_occupations": ("Occupations", "Berufe"),
    "wizard.ausbildung.selected_occupations": (
        "  -> Occupations: {items}",
        "  -> Berufe: {items}",
    ),
    "wizard.ausbildung.except_fmt": (
        "{base} (except: {items})",
        "{base} (außer: {items})",
    ),
    "wizard.ausbildung.include_ds": (
        "Also include Duales-Studium programmes? (y/n)",
        "Auch Duales-Studium-Angebote einbeziehen? (j/n)",
    ),
    "wizard.ausbildung.ds_status": (
        "  -> Duales Studium: {state}",
        "  -> Duales Studium: {state}",
    ),
    "wizard.ausbildung.ds_included": ("included", "einbezogen"),
    "wizard.ausbildung.ds_excluded": ("excluded", "ausgeschlossen"),
    "wizard.all": ("all", "alle"),
    "wizard.positions.question": (
        "\nWhich positions are you looking for?",
        "\nWelche Positionen suchst du?",
    ),
    "wizard.positions.example_de": (
        "Type job titles separated by commas, e.g.: IT-Techniker, Helpdesk, Kellner "
        "(ranges like 1-5 and '-Item' exclusions work too)",
        "Jobtitel kommagetrennt eingeben, z.B.: IT-Techniker, Helpdesk, Kellner "
        "(Bereiche wie 1-5 und Ausschlüsse wie '-Pilot' funktionieren ebenfalls)",
    ),
    "wizard.positions.example_en": (
        "Type job titles separated by commas, e.g.: IT Technician, Helpdesk, Waiter "
        "(ranges like 1-5 and '-Item' exclusions work too)",
        "Jobtitel kommagetrennt eingeben, z.B.: IT Technician, Helpdesk, Waiter "
        "(Bereiche wie 1-5 und Ausschlüsse wie '-Pilot' funktionieren ebenfalls)",
    ),
    "wizard.positions.prompt": ("Positions", "Positionen"),
    "wizard.positions.empty_error": (
        "  Please enter at least one position (letters only).",
        "  Bitte mindestens eine Position eingeben (nur Buchstaben).",
    ),
    "wizard.positions.no_positions_left": (
        "  No positions left after exclusions - please adjust your selection.",
        "  Nach den Ausschlüssen bleiben keine Positionen übrig – bitte Auswahl anpassen.",
    ),
    "wizard.positions.need_with_public": (
        "  Please also specify the job fields/positions you are looking for "
        "within the public sector.",
        "  Bitte gib zusätzlich die gesuchten Tätigkeitsfelder/Positionen "
        "im öffentlichen Dienst an.",
    ),
    "wizard.positions.matched": (
        "  Matched positions:",
        "  Zugeordnete Positionen:",
    ),
    "wizard.positions.free_text": ("free text", "Freitext"),
    "wizard.positions.industry_portals": (
        "  Industry portals will be searched: {labels}",
        "  Branchenportale werden mitdurchsucht: {labels}",
    ),
    "wizard.location.question": (
        "\nWhere do you live / where should the jobs be?",
        "\nWo wohnst du bzw. wo sollen die Stellen sein?",
    ),
    "wizard.location.hint_optional": ("optional", "optional"),
    "wizard.location.prompt_zip": (
        "ZIP / postal code ({hint}) or city/town (or press Enter to skip)",
        "PLZ ({hint}) oder Stadt/Ort (oder Enter zum Überspringen)",
    ),
    "wizard.location.prompt_city": ("City / town", "Stadt / Ort"),
    "wizard.location.invalid_zip": (
        "  That does not look like a valid postal code "
        "({country}: {hint}) - or enter a city/town name.",
        "  Das sieht nicht nach einer gültigen PLZ aus "
        "({country}: {hint}) - oder gib einen Ortsnamen ein.",
    ),
    "wizard.location.invalid": (
        "  Please enter a valid postal code or city/town name.",
        "  Bitte eine gültige PLZ oder einen Ortsnamen eingeben.",
    ),
    "wizard.location.autofilled": (
        "  -> {city} (auto-filled from the postal code)",
        "  -> {city} (automatisch aus der PLZ ermittelt)",
    ),
    "wizard.location.lookup_failed": (
        "City (lookup failed - or press Enter to skip)",
        "Ort (Suche fehlgeschlagen - oder Enter zum Überspringen)",
    ),
    "wizard.location.set": (
        "  Location set to: {location}",
        "  Standort gesetzt auf: {location}",
    ),
    "wizard.travel.question": (
        "\nHow far are you willing to commute (typical rush hour)?",
        "\nWie weit bist du bereit zu pendeln (typischer Berufsverkehr)?",
    ),
    "wizard.travel.method_prompt": (
        "Preferred way to get there (car / public)",
        "Bevorzugtes Verkehrsmittel (Auto / ÖPNV)",
    ),
    "wizard.travel.method_default": ("car", "Auto"),
    "wizard.travel.method_invalid": (
        "  Please answer 'car' or 'public'.",
        "  Bitte 'Auto' ('car') oder 'ÖPNV' ('public') eingeben.",
    ),
    "wizard.travel.method.car": ("car", "Auto"),
    "wizard.travel.method.public": ("public", "ÖPNV"),
    "wizard.travel.minutes_prompt": (
        "Maximum commute time in minutes",
        "Maximale Pendelzeit in Minuten",
    ),
    "wizard.travel.summary": (
        "  -> That gives an approximate search radius of {radius} km "
        "({method}, rush-hour estimate).",
        "  -> Das ergibt einen ungefähren Suchradius von {radius} km "
        "({method}, Berufsverkehr-Schätzung).",
    ),
    "wizard.identity.intro": (
        "\nYour details for the cover letters (stored locally, never pushed).",
        "\nDeine Angaben für die Anschreiben (nur lokal gespeichert, "
        "niemals hochgeladen).",
    ),
    "wizard.identity.name": ("Full name", "Vollständiger Name"),
    "wizard.identity.name_invalid": (
        "  Letters and spaces only, please.",
        "  Bitte nur Buchstaben und Leerzeichen eingeben.",
    ),
    "wizard.identity.street": (
        "Street + house number",
        "Straße + Hausnummer",
    ),
    "wizard.identity.email": ("E-Mail", "E-Mail"),
    "wizard.identity.email_invalid": (
        "  That does not look like a valid e-mail address.",
        "  Das sieht nicht nach einer gültigen E-Mail-Adresse aus.",
    ),
    "wizard.identity.phone": ("Phone (optional)", "Telefon (optional)"),
    "wizard.identity.phone_invalid": (
        "  Ignoring phone: digits, +, -, spaces and () only.",
        "  Telefonnummer ignoriert: nur Ziffern, +, -, Leerzeichen und () erlaubt.",
    ),
    "wizard.identity.links": (
        "Links (comma-separated, optional, e.g. github.com/you)",
        "Links (kommagetrennt, optional, z.B. github.com/du)",
    ),
    "wizard.identity.bg_1": (
        "\nShort description of your background for the cover letters",
        "\nKurze Beschreibung deines Werdegangs für die Anschreiben",
    ),
    "wizard.identity.bg_2": (
        "(education, experience, skills - free text, or empty to skip):",
        "(Ausbildung, Erfahrung, Stärken - Freitext, oder leer zum Überspringen):",
    ),
    "wizard.cvs.intro": (
        "\nCV files (PDF) in the 'cvs/' folder - leave empty to skip.",
        "\nLebenslauf-Dateien (PDF) im Ordner 'cvs/' - leer lassen zum Überspringen.",
    ),
    "wizard.cvs.available": ("  Available: {items}", "  Verfügbar: {items}"),
    "wizard.cvs.tech_prompt": (
        "CV for technical/IT positions",
        "Lebenslauf für technische/IT-Stellen",
    ),
    "wizard.cvs.svc_prompt": (
        "CV for service/retail positions",
        "Lebenslauf für Service-/Einzelhandelsstellen",
    ),
    "wizard.cvs.not_found": (
        "  No such file - available in cvs/: {items}",
        "  Datei nicht gefunden - verfügbar in cvs/: {items}",
    ),
    "wizard.cvs.none": ("(none)", "(keine)"),
    "wizard.section.language": (
        "Language (English / Deutsch)",
        "Sprache (English / Deutsch)",
    ),
    "wizard.section.environment": (
        "Python environment (venv / system)",
        "Python-Umgebung (venv / system)",
    ),
    "wizard.section.country": ("Search country", "Suchland"),
    "wizard.section.sector": (
        "Employer sector (all / Oeffentlicher Dienst)",
        "Arbeitgeber-Sektor (alle / Öffentlicher Dienst)",
    ),
    "wizard.section.level": (
        "Expertise level (qualified / Ausbildung / Duales Studium)",
        "Einstiegslevel (Fachkraft / Ausbildung / Duales Studium)",
    ),
    "wizard.section.positions": (
        "Positions / training occupations",
        "Positionen / Ausbildungsberufe",
    ),
    "wizard.section.location": (
        "Location (ZIP + city)",
        "Standort (PLZ + Ort)",
    ),
    "wizard.section.commute": (
        "Commute / search radius",
        "Pendelzeit / Suchradius",
    ),
    "wizard.section.identity": (
        "Personal details for the cover letters",
        "Persönliche Angaben für die Anschreiben",
    ),
    "wizard.section.cvs": ("CV files", "Lebenslauf-Dateien"),
    "wizard.edit.header": (
        "\nWhich part of the profile would you like to change?",
        "\nWelchen Teil des Profils möchtest du ändern?",
    ),
    "wizard.edit.hint": (
        "Press Enter to keep the profile as it is and continue.",
        "Enter drücken, um das Profil unverändert zu übernehmen und fortzufahren.",
    ),
    "wizard.edit.prompt": (
        "Change (number or name)",
        "Ändern (Nummer oder Name)",
    ),
    "wizard.edit.invalid": (
        "  Please enter one of the numbers above, or press Enter to continue.",
        "  Bitte eine der obigen Nummern eingeben oder Enter drücken zum Fortfahren.",
    ),
    "wizard.saved": (
        "\nProfile saved to {path}",
        "\nProfil gespeichert unter {path}",
    ),
    "wizard.summary.header": (
        "Loaded existing profile: {name} <{email}>",
        "Vorhandenes Profil geladen: {name} <{email}>",
    ),
    "wizard.summary.language": ("  language   : {value}", "  Sprache    : {value}"),
    "wizard.summary.environment": ("  environment: {value}", "  Umgebung   : {value}"),
    "wizard.summary.not_set": ("not set", "nicht gesetzt"),
    "wizard.summary.country": ("  country    : {value}", "  Land       : {value}"),
    "wizard.summary.sector": ("  sector     : {value}", "  Sektor     : {value}"),
    "wizard.summary.level": ("  level      : {value}", "  Level      : {value}"),
    "wizard.summary.location": (
        "  location   : {loc} (~{radius} km)",
        "  Standort   : {loc} (~{radius} km)",
    ),
    "wizard.summary.industries": ("  industries : {value}", "  Branchen   : {value}"),
    "wizard.summary.occupations": ("  occupations: {value}", "  Berufe     : {value}"),
    "wizard.summary.positions": ("  positions  : {value}", "  Positionen : {value}"),
}


def set_language(lang: str) -> str:
    """Set the active UI/output language ('en' or 'de')."""
    global _current_lang
    _current_lang = lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
    return _current_lang


def get_language() -> str:
    """Return the active language, reading user_profile.json if not yet set."""
    if _current_lang in SUPPORTED_LANGUAGES:
        return _current_lang
    if _PROFILE_FILE.exists():
        try:
            data = json.loads(_PROFILE_FILE.read_text(encoding="utf-8"))
            lang = str(data.get("language", "")).strip().lower()
            if lang in SUPPORTED_LANGUAGES:
                return lang
        except (OSError, json.JSONDecodeError):
            pass
    return DEFAULT_LANGUAGE


def is_german() -> bool:
    return get_language() == "de"


def tr(en: str, de: str) -> str:
    """Inline English / German helper."""
    return de if get_language() == "de" else en


def t(key: str, **kwargs) -> str:
    """Look up and format a localized string."""
    pair = _MESSAGES.get(key)
    if pair is None:
        return key
    text = pair[1] if get_language() == "de" else pair[0]
    if kwargs:
        return text.format(**kwargs)
    return text