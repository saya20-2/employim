"""Track LLM API usage/limits and display a progress bar after each call.

Parses rate-limit headers and response bodies from OpenAI-compatible APIs
(OpenRouter, Groq, Gemini, etc.) to show how much of the daily free-tier
quota has been used and when it resets.

Supported sources of limit information:
  - OpenRouter: GET /api/v1/key -> free_model_daily_requests {used, limit, remaining}
  - OpenRouter 429: X-RateLimit-{Limit,Remaining,Reset} headers
  - Groq: x-ratelimit-{limit,remaining,reset}-requests headers + retry-after
  - Gemini: parsed from 429 error body text (no headers)
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Optional

import requests

from .i18n import t

log = logging.getLogger(__name__)

_WIDTH = 20


@dataclass
class UsageSnapshot:
    """A single snapshot of API usage for one endpoint."""
    provider: str = ""
    used: int = 0
    limit: int = 0
    remaining: int = 0
    reset_seconds: Optional[float] = None  # seconds until reset (None = unknown)
    last_error: bool = False               # True if this was a 429/error response
    updated_at: float = field(default_factory=time.monotonic)

    @property
    def fraction_used(self) -> float:
        if self.limit <= 0:
            return 0.0
        return min(1.0, self.used / self.limit)

    @property
    def exhausted(self) -> bool:
        return self.limit > 0 and self.remaining <= 0

    def remaining_reset_seconds(self, now: Optional[float] = None) -> Optional[float]:
        if self.reset_seconds is None:
            return None
        now = time.monotonic() if now is None else now
        return max(0.0, self.reset_seconds - (now - self.updated_at))

    def is_hard_exhausted(self, now: Optional[float] = None) -> bool:
        """True when daily/credit quota is exhausted (not just a <=60s RPM window)."""
        if not self.exhausted:
            return False
        rem = self.remaining_reset_seconds(now)
        return rem is None or rem > 60


def format_reset_time(seconds: Optional[float]) -> str:
    """Format seconds into a human-readable string like '3h 24m' or '3Std. 24Min.'."""
    if seconds is None or seconds <= 0:
        return ""
    u_d = t("usage.unit.d")
    u_h = t("usage.unit.h")
    u_m = t("usage.unit.m")
    u_s = t("usage.unit.s")
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}{u_s}"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}{u_m}"
    hours = minutes // 60
    minutes = minutes % 60
    if hours < 24:
        return f"{hours}{u_h} {minutes}{u_m}" if minutes else f"{hours}{u_h}"
    days = hours // 24
    hours = hours % 24
    return f"{days}{u_d} {hours}{u_h}" if hours else f"{days}{u_d}"


def render_usage_bar(snapshots: list[UsageSnapshot], *,
                     show_exhausted: bool = True) -> str:
    """Render a multi-line usage bar string for display."""
    lines: list[str] = []
    for snap in snapshots:
        if not snap.provider:
            continue
        if snap.limit <= 0:
            lines.append(f"  {snap.provider}: {t('usage.no_limit')}")
            continue

        pct = snap.fraction_used * 100
        filled = int(round(snap.fraction_used * _WIDTH))
        bar = "#" * filled + "-" * (_WIDTH - filled)

        if snap.exhausted and not show_exhausted:
            continue

        status = t("usage.exhausted") if snap.exhausted else f"{pct:.0f}%"
        reset_str = ""
        if snap.reset_seconds and snap.reset_seconds > 0:
            reset_str = t("usage.resets_in",
                          time=format_reset_time(snap.reset_seconds))

        lines.append(
            f"  {snap.provider}: [{bar}] {snap.used}/{snap.limit} ({status}){reset_str}"
        )
    return "\n".join(lines)


class UsageTracker:
    """Collects usage snapshots from LLM API responses."""

    def __init__(self) -> None:
        self._snapshots: dict[str, UsageSnapshot] = {}

    @property
    def snapshots(self) -> list[UsageSnapshot]:
        return list(self._snapshots.values())

    def get(self, provider: str) -> Optional[UsageSnapshot]:
        return self._snapshots.get(provider)

    def record_from_headers(self, base_url: str, headers: dict,
                            status_code: int) -> None:
        """Parse rate-limit headers from a response."""
        provider = _provider_from_url(base_url)
        if provider == "openrouter":
            self._record_openrouter(headers, status_code)
        elif provider == "groq":
            self._record_groq(headers, status_code)

    def record_from_body(self, base_url: str, body: str,
                         status_code: int) -> None:
        """Parse usage info from a response body (mainly for Gemini)."""
        if _provider_from_url(base_url) == "gemini":
            self._record_gemini(body, status_code)

    def record_success(self, base_url: str, headers: dict) -> None:
        """Increment OpenRouter daily counter on 200 when no daily header was sent."""
        provider = _provider_from_url(base_url)
        if provider != "openrouter":
            return
        if (headers.get("X-RateLimit-Limit") or headers.get("x-ratelimit-limit")):
            return
        snap = self._snapshots.get("openrouter")
        if snap is not None and snap.limit > 0 and snap.remaining > 0:
            snap.used = min(snap.limit, snap.used + 1)
            snap.remaining = max(0, snap.limit - snap.used)
            snap.last_error = False
            snap.updated_at = time.monotonic()

    def record_openrouter_key(self, key_data: dict) -> None:
        """Record usage from OpenRouter's /api/v1/key endpoint."""
        free = key_data.get("free_model_daily_requests")
        if not free or not isinstance(free, dict):
            return
        snap = self._snapshots.setdefault("openrouter",
                                          UsageSnapshot(provider="openrouter"))
        snap.used = int(free.get("used", 0))
        snap.limit = int(free.get("limit", 0))
        snap.remaining = int(free.get("remaining", 0))
        snap.updated_at = time.monotonic()

    def _record_openrouter(self, headers: dict, status_code: int) -> None:
        limit = headers.get("X-RateLimit-Limit") or headers.get("x-ratelimit-limit")
        remaining = headers.get("X-RateLimit-Remaining") or headers.get("x-ratelimit-remaining")
        reset = headers.get("X-RateLimit-Reset") or headers.get("x-ratelimit-reset")
        if limit is None and remaining is None and reset is None:
            return
        snap = self._snapshots.setdefault("openrouter",
                                          UsageSnapshot(provider="openrouter"))

        reset_secs: Optional[float] = None
        if reset is not None:
            try:
                raw_reset = int(reset)
                reset_epoch = raw_reset / 1000.0 if raw_reset > 1_000_000_000_000 else float(raw_reset)
                reset_secs = max(0.0, reset_epoch - time.time())
                snap.reset_seconds = reset_secs
            except (ValueError, TypeError):
                pass

        parsed_limit: Optional[int] = None
        if limit is not None:
            try:
                parsed_limit = int(limit)
            except (ValueError, TypeError):
                pass

        # Don't let a short per-minute RPM header (e.g. 20 RPM resetting in <=60s)
        # clobber the larger daily quota tracked from /api/v1/key (e.g. 20/50).
        is_short_rpm = (
            reset_secs is not None and reset_secs <= 60
            and parsed_limit is not None and snap.limit > parsed_limit
        )
        if not is_short_rpm:
            if parsed_limit is not None:
                snap.limit = parsed_limit
            if remaining is not None:
                try:
                    snap.remaining = int(remaining)
                    snap.used = max(0, snap.limit - snap.remaining)
                except (ValueError, TypeError):
                    pass
        if status_code == 429:
            snap.last_error = True
        snap.updated_at = time.monotonic()

    def _record_groq(self, headers: dict, status_code: int) -> None:
        limit = headers.get("x-ratelimit-limit-requests")
        remaining = headers.get("x-ratelimit-remaining-requests")
        reset_dur = headers.get("x-ratelimit-reset-requests")
        retry_after = headers.get("retry-after")
        if (limit is None and remaining is None
                and reset_dur is None and retry_after is None):
            return
        snap = self._snapshots.setdefault("groq",
                                          UsageSnapshot(provider="groq"))

        if limit is not None:
            try:
                snap.limit = int(limit)
            except (ValueError, TypeError):
                pass
        if remaining is not None:
            try:
                snap.remaining = int(remaining)
                snap.used = max(0, snap.limit - snap.remaining)
            except (ValueError, TypeError):
                pass
        if reset_dur:
            snap.reset_seconds = _parse_duration(reset_dur)
        elif retry_after:
            try:
                snap.reset_seconds = float(retry_after)
            except (ValueError, TypeError):
                pass
        if status_code == 429:
            snap.last_error = True
        snap.updated_at = time.monotonic()

    def _record_gemini(self, body: str, status_code: int) -> None:
        """Parse Gemini's 429 error body for limit info."""
        limit_match = re.search(r"limit:\s*(\d+)", body)
        retry_match = re.search(r"retry in\s+([\dhms.]+)", body)
        used_match = re.search(r"[Rr]equest[s]?.*?(\d+)\s*(?:of|/)\s*(\d+)", body)
        if not (limit_match or retry_match or used_match):
            return
        snap = self._snapshots.setdefault("gemini",
                                          UsageSnapshot(provider="gemini"))

        if limit_match:
            snap.limit = int(limit_match.group(1))

        if retry_match:
            snap.reset_seconds = _parse_duration(retry_match.group(1))

        if used_match:
            snap.used = int(used_match.group(1))
            snap.limit = int(used_match.group(2))
            snap.remaining = snap.limit - snap.used

        if snap.limit > 0 and snap.remaining == 0:
            snap.used = snap.limit
        if status_code == 429:
            snap.last_error = True
        snap.updated_at = time.monotonic()


def _provider_from_url(base_url: str) -> str:
    """Identify provider from the base URL."""
    url = base_url.lower()
    if "openrouter" in url:
        return "openrouter"
    if "groq" in url:
        return "groq"
    if "generativelanguage.googleapis" in url or "gemini" in url:
        return "gemini"
    if "cerebras" in url:
        return "cerebras"
    if "ollama" in url or "localhost" in url:
        return "ollama"
    if "pollinations" in url:
        return "pollinations"
    return ""


def _parse_duration(text: str) -> Optional[float]:
    """Parse various duration formats into seconds."""
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        pass

    total = 0.0
    for match in re.finditer(r"([\d.]+)(ms|us|ns|d|h|m|s)", text):
        val = float(match.group(1))
        unit = match.group(2)
        if unit == "d":
            total += val * 86400
        elif unit == "h":
            total += val * 3600
        elif unit == "m":
            total += val * 60
        elif unit == "s":
            total += val
        elif unit == "ms":
            total += val / 1000
        elif unit == "us":
            total += val / 1_000_000
        elif unit == "ns":
            total += val / 1_000_000_000
    return total if total > 0 else None


def fetch_openrouter_limits(api_key: str, *, timeout: float = 5.0) -> Optional[dict]:
    """Fetch OpenRouter key usage data. Returns the 'data' dict or None."""
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://openrouter.ai/api/v1/key",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        if resp.status_code == 200:
            return resp.json().get("data")
    except Exception:
        pass
    return None
