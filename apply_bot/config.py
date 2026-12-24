"""Central configuration: paths, dynamic search profiles, LLM endpoint presets.

Search profiles and the applicant letterhead are built from the interactive
user profile (`user_profile.json`, created on first run) - nothing personal
or search-specific is hardcoded here.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import set_language, t
from .user_profile import UserProfile, PROFILE_FILE, TRACK_SERVICE, TRACK_TECHNICAL

ROOT = Path(__file__).resolve().parent.parent

log = logging.getLogger(__name__)

BEWERBUNGEN_DIR = ROOT / "bewerbungen"
CVS_DIR = ROOT / "cvs"
OUTBOX_DIR = ROOT / "bewerbungen"          # final docx files land here
ZEUGNISSE_DIR = ROOT / "zeugnisse"         # reference letters / certificates
FALLBACK_DIR = ROOT / "application_queue"  # per-application folders for manual finishing
STATE_FILE = ROOT / ".apply_bot_state.json"


def _load_env_file() -> None:
    """Load KEY=VALUE pairs from the repo-root .env into os.environ.

    Real environment variables win; the file only fills in what is missing.
    """
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("\"'")
        if key:
            os.environ.setdefault(key, value)


_load_env_file()

MAX_JOBS_PER_BOARD = int(os.environ.get("EMPLOYIM_MAX_JOBS", "25"))

# ---------------------------------------------------------------------------
# Dynamic profiles derived from the user profile.
# ---------------------------------------------------------------------------
_profile_cache: UserProfile | None = None


def get_profile() -> UserProfile:
    """Load (and cache) the user profile from disk."""
    global _profile_cache
    if _profile_cache is None:
        _profile_cache = UserProfile.load()
        set_language(_profile_cache.language)
    return _profile_cache


def set_profile(profile: UserProfile) -> None:
    global _profile_cache
    _profile_cache = profile
    set_language(profile.language)


def cv_for_track(track: str) -> Path | None:
    """CV path for a track based on the user profile (None if not configured)."""
    profile = get_profile()
    rel = profile.cv_technical if track == TRACK_TECHNICAL else profile.cv_service
    if not rel:
        return None
    path = Path(rel)
    if not path.is_absolute():
        # The setup lists plain file names from cvs/, so check there first,
        # then allow sub-paths and repo-root-relative paths as fallbacks.
        candidates = [CVS_DIR / path.name, CVS_DIR / path, ROOT / path]
        for cand in candidates:
            if cand.exists():
                return cand
        log.warning(
            t("config.cv_not_found", rel=rel, track=track,
              cvs_dir=CVS_DIR, root=ROOT)
        )
        return None
    return path


def search_profiles() -> dict[str, dict]:
    """One profile per track; keywords come from the user's position list."""
    profile = get_profile()
    tech: list[str] = []
    svc: list[str] = []
    tracks_by_title = {
        title: track for title, track, _industry in _vocabulary_tracks()
    }
    for position in profile.positions:
        track = tracks_by_title.get(position, TRACK_SERVICE)
        (tech if track == TRACK_TECHNICAL else svc).append(position)

    profiles: dict[str, dict] = {}
    if tech:
        profiles["technical"] = {"keywords": tech, "track": TRACK_TECHNICAL}
    if svc:
        profiles["service"] = {"keywords": svc, "track": TRACK_SERVICE}
    return profiles


def _vocabulary_tracks() -> list[tuple[str, str, str]]:
    """(title, track, industry) triples in the profile's country language."""
    from .markets import language_for
    from .wizard import vocabulary_for
    return vocabulary_for(language_for(get_profile().country))


def boards_for_profile() -> list[str]:
    """Default job boards for the country chosen during setup."""
    from .markets import country
    return list(country(get_profile().country).boards)


# Backwards-compat alias (empty until a profile exists)
SEARCH_PROFILES: dict[str, dict] = {}


def refresh_search_profiles() -> dict[str, dict]:
    SEARCH_PROFILES.clear()
    SEARCH_PROFILES.update(search_profiles())
    return SEARCH_PROFILES


# ---------------------------------------------------------------------------
# LLM endpoint presets. All are OpenAI-compatible chat completions APIs.
# Pick with EMPLOYIM_LLM_PRESET, override with EMPLOYIM_BASE_URL / EMPLOYIM_API_KEY /
# EMPLOYIM_MODEL. See https://github.com/mnfst/awesome-free-llm-apis
# ---------------------------------------------------------------------------
LLM_PRESETS = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "note": "free API key at openrouter.ai",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "note": "free API key at console.groq.com",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.6-flash",
        "note": "free API key at aistudio.google.com",
    },
    "cerebras": {
        "base_url": "https://api.cerebras.ai/v1",
        "model": "llama-3.3-70b",
        "note": "free API key at cloud.cerebras.ai",
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.1",
        "note": "local, no key needed (ollama serve)",
    },
    "pollinations": {
        "base_url": "https://text.pollinations.ai",
        "model": "openai",
        "note": "free, no key and no signup required",
        "plain_text": True,
    },
}


def _preset_or_default(name: str) -> dict:
    preset = LLM_PRESETS.get(name)
    if preset is None:
        log.warning(t("config.unknown_preset", name=name))
        preset = LLM_PRESETS["pollinations"]
    return preset


@dataclass
class LLMConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    plain_text: bool = False
    # Chain of endpoints to try (in order) whenever the previous one runs
    # out of quota / credits or goes down.
    fallbacks: list["LLMConfig"] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> "LLMConfig":
        preset_name = os.environ.get("EMPLOYIM_LLM_PRESET", "pollinations").lower()
        preset = _preset_or_default(preset_name)
        return cls(
            base_url=os.environ.get("EMPLOYIM_BASE_URL", preset["base_url"]),
            api_key=os.environ.get("EMPLOYIM_API_KEY", ""),
            model=os.environ.get("EMPLOYIM_MODEL", preset["model"]),
            plain_text=bool(preset.get("plain_text", False)),
            fallbacks=_fallbacks_from_env(),
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.model)


def _fallbacks_from_env() -> "list[LLMConfig]":
    """Fallback endpoints from EMPLOYIM_FALLBACK{,2,3}_* vars, in order.

    Tier 1 uses EMPLOYIM_FALLBACK_PRESET/_BASE_URL/_API_KEY/_MODEL, tier 2
    uses EMPLOYIM_FALLBACK2_*, tier 3 uses EMPLOYIM_FALLBACK3_*. A tier is
    skipped unless its *_PRESET is set.
    """
    result: list[LLMConfig] = []
    for suffix in ("", "2", "3"):
        preset_name = os.environ.get(
            f"EMPLOYIM_FALLBACK{suffix}_PRESET", "").strip().lower()
        if not preset_name:
            continue
        preset = _preset_or_default(preset_name)
        result.append(LLMConfig(
            base_url=os.environ.get(
                f"EMPLOYIM_FALLBACK{suffix}_BASE_URL", preset["base_url"]),
            api_key=os.environ.get(f"EMPLOYIM_FALLBACK{suffix}_API_KEY", ""),
            model=os.environ.get(
                f"EMPLOYIM_FALLBACK{suffix}_MODEL", preset["model"]),
            plain_text=bool(preset.get("plain_text", False)),
        ))
    return result


@dataclass
class Settings:
    llm: LLMConfig = field(default_factory=LLMConfig.from_env)
    location: str = ""
    radius_km: int = 30
    max_jobs: int = MAX_JOBS_PER_BOARD
    dry_run: bool = False


def settings_from_profile(profile: UserProfile) -> Settings:
    return Settings(
        llm=LLMConfig.from_env(),
        location=profile.location_display(),
        radius_km=profile.travel_radius_km,
        max_jobs=MAX_JOBS_PER_BOARD,
    )


def ensure_dirs() -> None:
    for d in (OUTBOX_DIR, FALLBACK_DIR, CVS_DIR):
        d.mkdir(parents=True, exist_ok=True)
