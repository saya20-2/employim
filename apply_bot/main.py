"""CLI entry point: python -m apply_bot.main"""
from __future__ import annotations

import argparse
import logging
import os

from .env_setup import (ENV_VENV, ensure_environment,
                        is_project_venv_active)
from .markets import INDUSTRIES, country, language_for
from .progress import ApplicationProgress
from .public_sector import SECTOR_PUBLIC, classify_employer_sector
from .user_profile import ROOT
from .wizard import run_setup

log = logging.getLogger("apply_bot")

_RUNTIME_IMPORT_ERROR: ImportError | None = None
BOARDS: dict = {}
BOARDS_INDUSTRIES: dict = {}


def _import_runtime(*, raise_on_error: bool = False) -> bool:
    """Import modules that depend on third-party packages.

    Wrapped so `python -m apply_bot.main` can run `ensure_environment()`
    first (e.g. creating `.venv` in a fresh Linux fish terminal) before
    importing `requests` or `python-docx`.
    """
    global _RUNTIME_IMPORT_ERROR
    global prepare_application_folder, rewrite_readme_result, assist_apply
    global classify
    global FALLBACK_DIR, STATE_FILE, Settings, ensure_dirs, get_profile
    global refresh_search_profiles, set_profile, settings_from_profile
    global generate_cover_letter, build_docx
    global LLMClient, LLMError, LLMQuotaExhaustedError, render_usage_bar
    global JobPosting, SeenStore, make_session
    global arbeitsagentur, arbeitnow, career_aero, jobicy, linkedin
    global meine_ausbildung, reliefweb, remoteok, stepstone
    global learn_style, BOARDS, BOARDS_INDUSTRIES

    try:
        from .apply import prepare_application_folder, rewrite_readme_result
        from .browser_apply import assist_apply
        from .classifier import classify
        from .config import (FALLBACK_DIR, STATE_FILE, Settings, ensure_dirs,
                             get_profile, refresh_search_profiles, set_profile,
                             settings_from_profile)
        from .coverletter import generate_cover_letter
        from .docx_builder import build_docx
        from .llm import LLMClient, LLMError, LLMQuotaExhaustedError
        from .scraper import JobPosting, SeenStore, make_session
        from .scraper import (arbeitsagentur, arbeitnow, career_aero, jobicy,
                              linkedin, meine_ausbildung, reliefweb, remoteok,
                              stepstone)
        from .style_learner import learn_style
        from .usage_tracker import render_usage_bar
    except ImportError as exc:
        _RUNTIME_IMPORT_ERROR = exc
        if raise_on_error:
            raise
        return False

    _RUNTIME_IMPORT_ERROR = None
    BOARDS = {
        "linkedin": linkedin.fetch_jobs,
        "stepstone": stepstone.fetch_jobs,
        "arbeitnow": arbeitnow.fetch_jobs,
        "arbeitsagentur": arbeitsagentur.fetch_jobs,
    }
    BOARDS_INDUSTRIES = {
        "career_aero": career_aero.fetch_jobs,
        "remoteok": remoteok.fetch_jobs,
        "jobicy_health": jobicy.fetch_health_jobs,
        "jobicy_accounting": jobicy.fetch_accounting_jobs,
        "jobicy_sales": jobicy.fetch_sales_jobs,
        "jobicy_engineering": jobicy.fetch_engineering_jobs,
        "jobicy_education": jobicy.fetch_education_jobs,
        "jobicy_media": jobicy.fetch_media_jobs,
        "reliefweb": reliefweb.fetch_jobs,
    }
    return True


_import_runtime(raise_on_error=False)


def fallback_letter(job: JobPosting, track: str) -> str:
    """Simple template letter used when no LLM endpoint is configured."""
    company = job.company.strip()
    if language_for(get_profile().country) == "de":
        return (
            f"mit großem Interesse bewerbe ich mich auf die Stelle als "
            f"{job.title} in {company or 'Sie'}.\n\n"
            f"Details zu meinem bisherigen Werdegang und Qualifikationen "
            f"findet Ihr im angehängten Lebenslauf.\n\n"
            f"Über eine Einladung zum näheren Kennenlernen freue "
            f"ich mich sehr."
        )
    return (
        f"I am applying with great interest for the position of {job.title} "
        f"at {company or 'your company'}.\n\n"
        f"Details about my background and qualifications can be found in "
        f"the attached CV.\n\n"
        f"I would be very happy to meet you and discuss how I can "
        f"contribute to your team."
    )


def _prompt_api_exhausted(reason: str, llm: LLMClient | None,
                          progress: ApplicationProgress | None = None) -> bool:
    """Prompt the user when API usage runs out.

    Returns True to continue without AI cover-letter generation (using
    template fallback letters), or False to stop here.
    """
    if progress is not None:
        progress.clear()

    print("\n" + "=" * 72)
    print("API usage / quota exhausted - cannot generate more AI cover letters.")
    if reason:
        print(f"Reason: {reason}")
    if llm is not None and llm.usage.snapshots:
        bar = render_usage_bar(llm.usage.snapshots)
        if bar:
            print(bar)
    print("=" * 72)
    print("Options:")
    print("  1. Continue without AI cover-letter generation (uses template fallback)")
    print("  2. Stop here")

    while True:
        try:
            answer = input(
                "Continue without AI cover letters, or stop here? (c)ontinue / (s)top: "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("")
            return False
        if answer in ("1", "c", "cont", "continue", "y", "yes", "j", "ja"):
            return True
        if answer in ("2", "s", "stop", "n", "no", "q", "quit"):
            return False
        print("  Please enter 'c' (continue) or 's' (stop).")


def collect_jobs(settings: Settings, boards: list[str],
                 profiles: list[str] | None = None,
                 progress: ApplicationProgress | None = None) -> list[JobPosting]:
    session = make_session()
    jobs: list[JobPosting] = []
    user = get_profile()
    public_only = user.sector == SECTOR_PUBLIC
    fetch_done = 0

    def _tick(total: int) -> None:
        nonlocal fetch_done
        fetch_done += 1
        if progress is not None:
            progress.update(fetch_done / total if total else 1.0,
                            note=f"{fetch_done}/{total} boards")

    if user.country == "germany" and \
            user.expertise_level in ("ausbildung", "duales_studium"):
        from .ausbildung import (BERUFSGRUPPEN, extra_by_id, is_duales_studium,
                                 is_excluded_ausbildung,
                                 is_excluded_extra_industry,
                                 is_retail_posting,
                                 resolve_ausbildung_queries,
                                 resolve_ausbildung_track)
        excluded_groups = set(user.ausbildung_excluded_berufsgruppen or ())
        if user.ausbildung_berufsgruppen:
            group_ids = [g for g in user.ausbildung_berufsgruppen
                         if g.isdigit() and g not in excluded_groups]
            extra_keywords = [extra_by_id(g).keyword
                              for g in user.ausbildung_berufsgruppen
                              if not g.isdigit() and g not in excluded_groups
                              and extra_by_id(g)]
        elif excluded_groups:
            group_ids = [g.id for g in BERUFSGRUPPEN
                         if g.id not in excluded_groups]
            extra_keywords = []
        else:
            group_ids = []
            extra_keywords = []

        excluded_occs = list(user.ausbildung_excluded_positions or ())
        occupation_keywords, exclude_retail = resolve_ausbildung_queries(
            user.ausbildung_positions)
        if excluded_occs and occupation_keywords:
            occupation_keywords = [
                kw for kw in occupation_keywords
                if not is_excluded_ausbildung(kw, excluded_occs)
            ]

        level = user.expertise_level
        log.info("%s mode: fetching training postings from "
                 "meine-ausbildung-in-deutschland.de ...", level)
        found: list[JobPosting] = []
        ausbildung_total = sum([
            bool(group_ids or occupation_keywords or not extra_keywords),
            bool(extra_keywords),
        ]) or 1
        try:
            if group_ids or occupation_keywords or not extra_keywords:
                found += meine_ausbildung.fetch_jobs(
                    session, settings.location, occupation_keywords,
                    settings.max_jobs, radius_km=settings.radius_km,
                    berufsgruppen=group_ids)
                _tick(ausbildung_total)
            if extra_keywords:
                found += meine_ausbildung.fetch_jobs(
                    session, settings.location, extra_keywords,
                    settings.max_jobs, radius_km=settings.radius_km)
                _tick(ausbildung_total)
        except Exception as exc:  # noqa: BLE001
            log.warning("meine_ausbildung failed: %s", exc)
        if not found:
            log.info("  no results from meine_ausbildung")
        include_ds = (level == "duales_studium"
                      or user.ausbildung_include_duales_studium)
        kept: list[JobPosting] = []
        dropped_ds = dropped_retail = dropped_excluded = 0
        for job in found:
            if is_duales_studium(job.title) and not include_ds:
                dropped_ds += 1
                continue
            if exclude_retail and is_retail_posting(job.title):
                dropped_retail += 1
                continue
            if excluded_occs and is_excluded_ausbildung(job.title, excluded_occs):
                dropped_excluded += 1
                continue
            if excluded_groups and is_excluded_extra_industry(job.title, excluded_groups):
                dropped_excluded += 1
                continue
            if not job.track:
                job.track = resolve_ausbildung_track(
                    job.title, user.ausbildung_berufsgruppen)
            kept.append(job)
        if dropped_ds:
            log.info("  filtered out %d Duales-Studium posting(s)", dropped_ds)
        if dropped_retail:
            log.info("  filtered out %d retail posting(s)", dropped_retail)
        if dropped_excluded:
            log.info("  filtered out %d excluded occupation/industry posting(s)",
                     dropped_excluded)
        jobs.extend(kept)
    else:
        all_profiles = refresh_search_profiles()
        selected = {name: prof for name, prof in all_profiles.items()
                    if profiles is None or name in profiles}
        if not selected:
            log.warning("no search profiles configured - nothing to search "
                        "for")
            return jobs
        industry_keys = [k for k in (user.industries or []) if k in INDUSTRIES]
        sector_suffix = ("oeffentlicher Dienst"
                         if language_for(user.country) == "de"
                         else "public sector")
        sector_passes = 2 if public_only else 1
        total_fetches = (len(selected) * len(boards) * sector_passes
                         + len(industry_keys))

        for profile_name, profile in selected.items():
            keyword_sets = [profile["keywords"]]
            if public_only:
                keyword_sets.append(
                    [f"{kw} {sector_suffix}" for kw in profile["keywords"]]
                )
            for board in boards:
                fetch = BOARDS[board]
                for kw_set in keyword_sets:
                    log.info("scraping %s for profile '%s' ...", board,
                             profile_name)
                    try:
                        found = fetch(session, settings.location,
                                      kw_set, settings.max_jobs)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("board %s failed: %s", board, exc)
                        found = []
                    _tick(total_fetches)
                    if not found:
                        log.info("  no results from %s (possibly bot-protected)",
                                 board)
                    for job in found:
                        job.track = profile["track"]
                        jobs.append(job)

        if industry_keys:
            from .wizard import vocabulary_for
            tracks_by_title = {
                title: track for title, track, _ind in
                vocabulary_for(language_for(user.country))
            }
            all_keywords: list[str] = []
            for prof in selected.values():
                for kw in prof["keywords"]:
                    if kw not in all_keywords:
                        all_keywords.append(kw)
            for ind_key in industry_keys:
                board = INDUSTRIES[ind_key].board
                fetch = BOARDS_INDUSTRIES.get(board)
                if fetch is None:
                    log.warning("no scraper registered for industry portal "
                                "'%s'", board)
                    continue
                log.info("scraping industry portal %s (%s) ...",
                         board, INDUSTRIES[ind_key].label)
                try:
                    found = fetch(session, settings.location, all_keywords,
                                  settings.max_jobs)
                except Exception as exc:  # noqa: BLE001
                    log.warning("industry portal %s failed: %s", board, exc)
                    found = []
                _tick(total_fetches)
                if not found:
                    log.info("  no results from industry portal %s", board)
                for job in found:
                    if not job.track:
                        job.track = tracks_by_title.get(job.title, "")
                    jobs.append(job)

    if public_only:
        public_kept: list[JobPosting] = []
        dropped_private = 0
        for job in jobs:
            if classify_employer_sector(job) is False:
                dropped_private += 1
                continue
            public_kept.append(job)
        if dropped_private:
            log.info("  filtered out %d private-sector posting(s)",
                     dropped_private)
        jobs = public_kept

    seen_urls = set()
    unique = []
    for job in jobs:
        key = job.url or (job.source + job.title + job.company)
        if key not in seen_urls:
            seen_urls.add(key)
            unique.append(job)
    return unique


def run(settings: Settings, boards: list[str], include_seen: bool,
        limit: int | None, mode: str = "save",
        profiles: list[str] | None = None) -> int:
    ensure_dirs()
    seen = SeenStore(STATE_FILE)
    progress = ApplicationProgress()
    llm = (LLMClient(settings.llm, on_usage=progress.line)
           if settings.llm.configured else None)
    if llm is None:
        log.warning("No LLM configured -> using template fallback letters. "
                    "Set EMPLOYIM_API_KEY (see README) for tailored letters.")

    if llm is not None:
        try:
            learn_style(llm)
        except LLMQuotaExhaustedError as exc:
            if _prompt_api_exhausted(str(exc), llm, progress):
                llm = None
            else:
                progress.line("Stopped before scraping.")
                return 0

    progress.begin("profile")
    progress.advance()

    progress.begin("scraping")
    jobs = collect_jobs(settings, boards, profiles, progress=progress)
    log.info("collected %d unique postings", len(jobs))
    progress.advance()

    if include_seen:
        candidates = jobs
    else:
        candidates = [job for job in jobs if not seen.is_seen(job.job_id)]
    total = len(candidates)

    progress.begin("applications")
    prepared = 0
    try:
        for done, job in enumerate(candidates, start=1):
            progress.update((done - 1) / total if total else 1.0,
                            note=f"{done}/{total}")

            try:
                classified = classify(job, llm)
            except LLMQuotaExhaustedError as exc:
                if _prompt_api_exhausted(str(exc), llm, progress):
                    llm = None
                    classified = classify(job, None)
                else:
                    seen.save()
                    progress.clear()
                    print(f"Stopped. {prepared} application(s) prepared in {FALLBACK_DIR}.")
                    return prepared

            track = (classified if classified is not None
                     else (job.track if job.title else None))
            if track not in ("technical", "service"):
                seen.add(job.job_id)
                log.info("rejecting: %s (%s)", job.title, job.company)
                continue
            log.info("MATCH [%s]: %s @ %s", track, job.title, job.company)

            try:
                if llm is not None:
                    letter = generate_cover_letter(job, track, llm)
                else:
                    letter = fallback_letter(job, track)
            except LLMQuotaExhaustedError as exc:
                if _prompt_api_exhausted(str(exc), llm, progress):
                    llm = None
                    letter = fallback_letter(job, track)
                else:
                    seen.save()
                    progress.clear()
                    print(f"Stopped. {prepared} application(s) prepared in {FALLBACK_DIR}.")
                    return prepared
            except LLMError as exc:
                log.error("letter generation failed (%s), using fallback", exc)
                letter = fallback_letter(job, track)

            seen.add(job.job_id)
            docx_path = build_docx(job, track, letter)
            folder = prepare_application_folder(job, track, docx_path)
            prepared += 1

            if mode == "assist":
                auto_ok, auto_msg = assist_apply(job)
                rewrite_readme_result(folder, auto_ok, auto_msg)
                progress.line(f"  -> assist: {auto_msg}")

            progress.line(f"  -> {docx_path.name}\n     queue folder: {folder}")

            if limit and prepared >= limit:
                break
    except KeyboardInterrupt:
        progress.line("Interrupted - saving state and stopping.")
        seen.save()
        return prepared

    seen.save()
    progress.finish()
    progress.line(f"Done. {prepared} application(s) prepared in {FALLBACK_DIR}.")
    return prepared


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="employim job application bot")
    parser.add_argument("--location", default=None,
                        help="override city/ZIP from the profile for this run")
    parser.add_argument("--radius", type=int, default=None, help="radius in km")
    parser.add_argument("--boards", default=None,
                        help="comma-separated generic board list. Default: "
                             "the boards configured for your country in "
                             "apply_bot/markets.py. Industry portals (e.g. "
                             "career.aero for aviation) are added "
                             "automatically when your positions need them.")
    parser.add_argument("--limit", type=int, default=None,
                        help="stop after N prepared applications")
    parser.add_argument("--include-seen", action="store_true",
                        help="also process jobs seen in previous runs")
    parser.add_argument("--dry-run", action="store_true",
                        help="only collect and classify, do not write files")
    parser.add_argument("--mode", choices=("save", "assist"), default="save",
                        help="save: prepare folders/README only; assist: "
                             "additionally open Chrome, pre-fill the form "
                             "up to the first human check, then hand over")
    parser.add_argument("--profiles", default=None,
                        help="comma-separated track names ('technical', "
                             "'service') - default: all configured tracks")
    parser.add_argument("--setup", action="store_true",
                        help="(re)run the interactive first-time setup")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    ensure_environment()
    _import_runtime(raise_on_error=True)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    profile = run_setup(force=args.setup)
    if (profile.environment_type == ENV_VENV
            and not is_project_venv_active(ROOT)
            and not os.environ.get("EMPLOYIM_VENV_ACTIVE")):
        ensure_environment(profile=profile)
    set_profile(profile)
    if not profile.is_complete():
        print("Profile is incomplete - please finish the setup (python -m apply_bot.main --setup).")
        return 1

    settings = settings_from_profile(profile)
    if args.location:
        settings.location = args.location
    if args.radius:
        settings.radius_km = args.radius
    settings.dry_run = args.dry_run

    if args.boards:
        boards = [b.strip() for b in args.boards.split(",")
                  if b.strip() in BOARDS]
    else:
        boards = [b for b in country(profile.country).boards if b in BOARDS]
    if not boards:
        print("no valid boards selected")
        return 1

    profiles = None
    if args.profiles:
        profiles = [p.strip() for p in args.profiles.split(",") if p.strip()]
        unknown = [p for p in profiles if p not in ("technical", "service")]
        if unknown:
            print(f"unknown track(s): {', '.join(unknown)} "
                  f"(available: technical, service)")
            return 1

    try:
        if args.dry_run:
            jobs = collect_jobs(settings, boards, profiles)
            llm = LLMClient(settings.llm) if settings.llm.configured else None
            for job in jobs:
                try:
                    classified = classify(job, llm)
                except LLMQuotaExhaustedError as exc:
                    if _prompt_api_exhausted(str(exc), llm):
                        llm = None
                        classified = classify(job, None)
                    else:
                        return 0
                track = classified if classified is not None else job.track
                print(f"[{track or 'reject':>9}] {job.title} @ {job.company} "
                      f"({job.source}) {job.url}")
            return 0

        run(settings, boards, args.include_seen, args.limit,
            mode=args.mode, profiles=profiles)
    except KeyboardInterrupt:
        print("\nAborted.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
