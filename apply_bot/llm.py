"""Thin chat client. Supports OpenAI-compatible endpoints (OpenRouter, Groq,
Gemini, Cerebras, Ollama) and plain-text endpoints like Pollinations.ai
(no key, no signup)."""
from __future__ import annotations

import os
import json
import logging
import re
import time
from typing import Callable, List, Optional

import requests

from .config import LLMConfig
from .usage_tracker import (UsageTracker, _provider_from_url,
                            fetch_openrouter_limits, render_usage_bar)

log = logging.getLogger(__name__)

_HARD_QUOTA_RE = re.compile(
    r"quota|daily|per[- ]day|exhaust|insufficient|credit|"
    r"free-models-per-day|resource_exhausted",
    re.I,
)


class LLMError(RuntimeError):
    pass


class LLMQuotaExhaustedError(LLMError):
    """Raised when all configured LLM endpoints are out of API usage/quota."""


class _TransientLLMError(LLMError):
    """Temporary error (e.g. RPM limit, 503, timeout) eligible for Pass-2 retry."""


class LLMClient:
    # `timeout` caps a single HTTP request; `budget` caps the whole chat()
    # call across all endpoints and retries (default 60s, override with
    # EMPLOYIM_LLM_BUDGET).
    def __init__(self, cfg: LLMConfig, timeout: int = 240, retries: int = 4,
                 budget: float | None = None,
                 on_usage: Callable[[str], None] | None = None):
        self.cfg = cfg
        self.timeout = timeout
        self.retries = retries
        if budget is None:
            try:
                budget = float(os.environ.get("EMPLOYIM_LLM_BUDGET", "60"))
            except ValueError:
                budget = 60.0
        self.budget = budget
        self.session = requests.Session()
        self.usage = UsageTracker()
        self.on_usage = on_usage
        self._last_usage_text = ""
        self._openrouter_key_fetched = False
        self._exhausted_reasons: dict[str, str] = {}
        self.quota_exhausted = False
        self.quota_exhausted_reason = ""

    def chat(self, messages: List[dict], *, temperature: float = 0.7,
             max_tokens: int = 1600, json_mode: bool = False) -> str:
        if not self.cfg.configured:
            raise LLMError("LLM not configured (set EMPLOYIM_BASE_URL / EMPLOYIM_MODEL)")
        self._maybe_fetch_openrouter_limits()

        endpoints = [cfg for cfg in [self.cfg] + self.cfg.fallbacks
                     if cfg.configured]
        deadline = time.monotonic() + self.budget

        last_err: Optional[LLMError] = None
        last_non_quota_err: Optional[LLMError] = None
        last_quota_err: Optional[LLMQuotaExhaustedError] = None
        all_quota_exhausted = True
        transient_candidates: list[LLMConfig] = []

        try:
            # --- Pass 1: try each endpoint, failing over quickly ----------
            for idx, cfg in enumerate(endpoints):
                provider = _provider_from_url(cfg.base_url)
                snap = self.usage.get(provider) if provider else None
                if snap is not None and snap.is_hard_exhausted():
                    reason = self._exhausted_reasons.get(cfg.base_url) or (
                        f"{snap.provider} quota exhausted ({snap.used}/{snap.limit})"
                    )
                    last_quota_err = LLMQuotaExhaustedError(reason)
                    last_err = last_quota_err
                    continue

                now = time.monotonic()
                if now >= deadline:
                    all_quota_exhausted = False
                    last_non_quota_err = last_non_quota_err or LLMError(
                        f"no LLM answer within the {self.budget:.0f}s budget")
                    last_err = last_non_quota_err
                    break

                # Reserve budget for remaining endpoints that aren't known exhausted
                remaining_eps = sum(
                    1 for c in endpoints[idx:]
                    if not ((p := _provider_from_url(c.base_url))
                            and (s := self.usage.get(p)) is not None
                            and s.is_hard_exhausted())
                )
                remaining_eps = max(1, remaining_eps)
                ep_deadline = min(
                    deadline,
                    now + max(10.0, (deadline - now) / remaining_eps),
                )
                has_next = idx + 1 < len(endpoints)

                try:
                    return self._call_endpoint(
                        cfg, messages, temperature=temperature,
                        max_tokens=max_tokens, json_mode=json_mode,
                        deadline=ep_deadline, has_next=has_next,
                    )
                except LLMQuotaExhaustedError as exc:
                    last_quota_err = exc
                    last_err = exc
                    self._exhausted_reasons[cfg.base_url] = str(exc)
                    if has_next:
                        log.warning("LLM endpoint quota exhausted (%s) - trying fallback endpoint",
                                    exc)
                except _TransientLLMError as exc:
                    all_quota_exhausted = False
                    last_non_quota_err = exc
                    last_err = exc
                    transient_candidates.append(cfg)
                    if has_next:
                        log.warning("LLM endpoint failed (%s) - trying fallback endpoint",
                                    exc)
                except LLMError as exc:
                    all_quota_exhausted = False
                    last_non_quota_err = exc
                    last_err = exc
                    if has_next:
                        log.warning("LLM endpoint failed (%s) - trying fallback endpoint",
                                    exc)

            # --- Pass 2: retry transient failures if time remains ----------
            if transient_candidates and time.monotonic() < deadline:
                for idx, cfg in enumerate(transient_candidates):
                    if time.monotonic() >= deadline:
                        break
                    provider = _provider_from_url(cfg.base_url)
                    snap = self.usage.get(provider) if provider else None
                    wait_s = 5.0
                    if snap is not None and snap.last_error:
                        rem = snap.remaining_reset_seconds()
                        if rem is not None and 0 < rem <= 15:
                            wait_s = rem + 0.5
                    self._sleep(wait_s, deadline)
                    if time.monotonic() >= deadline:
                        break
                    has_next = idx + 1 < len(transient_candidates)
                    try:
                        return self._call_endpoint(
                            cfg, messages, temperature=temperature,
                            max_tokens=max_tokens, json_mode=json_mode,
                            deadline=deadline, has_next=has_next,
                        )
                    except LLMQuotaExhaustedError as exc:
                        last_quota_err = exc
                        last_err = exc
                        self._exhausted_reasons[cfg.base_url] = str(exc)
                    except LLMError as exc:
                        last_non_quota_err = exc
                        last_err = exc

            if all_quota_exhausted and last_quota_err is not None:
                self.quota_exhausted = True
                self.quota_exhausted_reason = str(last_quota_err)
                raise last_quota_err
            raise (last_non_quota_err or last_err)  # type: ignore[misc]
        finally:
            self._report_usage()

    def _call_endpoint(self, cfg: LLMConfig, messages: List[dict], *,
                       temperature: float, max_tokens: int,
                       json_mode: bool, deadline: float,
                       has_next: bool) -> str:
        if cfg.plain_text:
            return self._chat_plain(cfg, messages, temperature=temperature,
                                    deadline=deadline, has_next=has_next)
        return self._chat_openai(cfg, messages, temperature=temperature,
                                 max_tokens=max_tokens, json_mode=json_mode,
                                 deadline=deadline, has_next=has_next)

    def _sleep(self, seconds: float, deadline: float) -> None:
        """Sleep, but never longer than the remaining budget."""
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(seconds, remaining))

    # -- usage tracking --------------------------------------------------------
    def _maybe_fetch_openrouter_limits(self) -> None:
        if self._openrouter_key_fetched:
            return
        for cfg in [self.cfg] + self.cfg.fallbacks:
            if "openrouter" in cfg.base_url.lower() and cfg.api_key:
                self._openrouter_key_fetched = True
                key_data = fetch_openrouter_limits(cfg.api_key)
                if key_data:
                    self.usage.record_openrouter_key(key_data)
                return

    def _report_usage(self) -> None:
        if self.on_usage is None:
            return
        text = render_usage_bar(self.usage.snapshots)
        if not text or text == self._last_usage_text:
            return
        self._last_usage_text = text
        try:
            self.on_usage(text)
        except Exception:  # noqa: BLE001
            log.debug("usage bar display failed", exc_info=True)

    # -- OpenAI-compatible ---------------------------------------------------
    def _is_hard_quota_exhausted(self, base_url: str, hint: str) -> bool:
        if _HARD_QUOTA_RE.search(hint):
            return True
        snap = self.usage.get(_provider_from_url(base_url))
        if snap is not None and snap.is_hard_exhausted():
            return True
        return False

    def _chat_openai(self, cfg: LLMConfig, messages, *, temperature,
                     max_tokens, json_mode, deadline: float,
                     has_next: bool) -> str:
        url = cfg.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        payload = {
            "model": cfg.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if "openrouter.ai" in cfg.base_url:
            payload["reasoning"] = {"enabled": False}
            max_tokens = max(max_tokens, 512)
            payload["max_tokens"] = max_tokens
        if "groq.com" in cfg.base_url:
            payload["reasoning_effort"] = "low"
            max_tokens = max(max_tokens, 512)
            payload["max_tokens"] = max_tokens

        # Fail over quickly when fallback endpoints exist; retry more when alone.
        max_attempts = 2 if has_next else (self.retries + 1)
        last_err: Optional[Exception] = None
        stripped_json_mode = False

        for attempt in range(max_attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _TransientLLMError(
                    f"no answer within endpoint budget "
                    f"(last error: {last_err}) - giving up on this endpoint")
            try:
                resp = self.session.post(url, headers=headers,
                                         data=json.dumps(payload),
                                         timeout=min(self.timeout, remaining))
                self.usage.record_from_headers(cfg.base_url, resp.headers,
                                               resp.status_code)
                if resp.status_code >= 400:
                    self.usage.record_from_body(cfg.base_url, resp.text,
                                                resp.status_code)
                if resp.status_code == 402:
                    hint = self._error_hint(resp)
                    raise LLMQuotaExhaustedError(
                        f"LLM credits exhausted (HTTP 402): {hint}"
                    )
                if resp.status_code == 400:
                    if "response_format" in payload and not stripped_json_mode:
                        payload.pop("response_format", None)
                        stripped_json_mode = True
                        continue
                    hint = self._error_hint(resp)
                    raise LLMError(f"LLM bad request (400): {hint}")
                if resp.status_code in (401, 403):
                    raise LLMError(
                        f"LLM auth/credit failed ({resp.status_code}) - check "
                        f"the API key and credits for this endpoint"
                    )
                if resp.status_code == 429:
                    hint = self._error_hint(resp)
                    if self._is_hard_quota_exhausted(cfg.base_url, hint):
                        raise LLMQuotaExhaustedError(
                            f"HTTP 429: {hint}")
                    last_err = _TransientLLMError(
                        f"HTTP 429 (rate limit): {hint}")
                    if has_next:
                        raise last_err
                    self._sleep(min(3 * (attempt + 1), 15), deadline)
                    continue
                if resp.status_code == 503:
                    hint = self._error_hint(resp)
                    last_err = _TransientLLMError(f"HTTP 503: {hint}")
                    self._sleep(1.0 if has_next else min(3 * (attempt + 1), 15),
                                deadline)
                    continue
                resp.raise_for_status()
                data = resp.json()
                content = (data["choices"][0]["message"].get("content")
                           or "").strip()
                if not content:
                    raise ValueError("empty completion")
                self.usage.record_success(cfg.base_url, resp.headers)
                return content
            except (requests.RequestException, KeyError, ValueError, IndexError) as exc:
                last_err = _TransientLLMError(f"LLM request failed: {exc}")
                if attempt + 1 < max_attempts:
                    self._sleep(1.0 if has_next else 1.5 * (attempt + 1),
                                deadline)
        if isinstance(last_err, LLMError):
            raise last_err
        raise _TransientLLMError(f"LLM request failed: {last_err}")

    @staticmethod
    def _error_hint(resp) -> str:
        """Best-effort short description of an error response body."""
        try:
            data = resp.json()
        except ValueError:
            return (resp.text or "").strip()[:200] or f"HTTP {resp.status_code}"
        if isinstance(data, list) and data:
            data = data[0]
        if isinstance(data, dict):
            err = data.get("error", data)
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"]).strip()[:300]
        return (resp.text or "").strip()[:300] or f"HTTP {resp.status_code}"

    # -- plain-text (Pollinations & friends) ---------------------------------
    def _chat_plain(self, cfg: LLMConfig, messages, *, temperature,
                    deadline: float, has_next: bool = False) -> str:
        url = cfg.base_url.rstrip("/")
        payload = {"messages": messages, "model": cfg.model}
        flat = "\n".join(
            f"{m['role']}: {m['content']}" for m in messages
        )
        get_url = url + "/" + requests.utils.quote(flat)
        last_err: Optional[Exception] = None
        attempts = 2 if has_next else 8
        for attempt in range(attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _TransientLLMError(
                    f"no answer within endpoint budget "
                    f"(last error: {last_err}) - giving up on this endpoint")
            use_get = attempt >= 3 and len(flat) < 1500
            try:
                if use_get:
                    resp = self.session.get(get_url,
                                            timeout=min(self.timeout, remaining))
                else:
                    resp = self.session.post(url, json=payload,
                                             timeout=min(self.timeout, remaining))
                if resp.status_code == 400:
                    raise LLMError(
                        "HTTP 400 - prompt too long or unsupported model; "
                        "set a proper LLM preset (see README)"
                    )
                if resp.status_code == 402:
                    raise LLMQuotaExhaustedError("HTTP 402")
                if resp.status_code == 429:
                    last_err = _TransientLLMError("HTTP 429 (rate limit)")
                    if has_next:
                        raise last_err
                    self._sleep(min(8 * (attempt + 1), 30), deadline)
                    continue
                if resp.status_code in (408, 500, 502, 503, 504):
                    last_err = _TransientLLMError(f"HTTP {resp.status_code}")
                    self._sleep(1.5 if has_next else min(8 * (attempt + 1), 30),
                                deadline)
                    continue
                resp.raise_for_status()
                text = resp.text.strip()
                if not text:
                    raise _TransientLLMError("empty response")
                if text.lower().startswith("rate limit"):
                    last_err = _TransientLLMError(f"rate limit: {text[:120]}")
                    if has_next:
                        raise last_err
                    self._sleep(min(5 * (attempt + 1), 30), deadline)
                    continue
                if text.lower().startswith("error"):
                    raise _TransientLLMError(f"empty/error response: {text[:120]}")
                return text
            except _TransientLLMError as exc:
                last_err = exc
                if has_next and attempt + 1 >= attempts:
                    raise
                self._sleep(1.5 if has_next else min(5 * (attempt + 1), 30),
                            deadline)
            except requests.RequestException as exc:
                last_err = _TransientLLMError(f"LLM request failed: {exc}")
                if attempt + 1 < attempts:
                    self._sleep(1.5 if has_next else min(5 * (attempt + 1), 30),
                                deadline)
        if isinstance(last_err, LLMError):
            raise last_err
        raise _TransientLLMError(f"LLM request failed: {last_err}")