"""Thin chat client. Supports OpenAI-compatible endpoints (OpenRouter, Groq,
Gemini, Cerebras, Ollama) and plain-text endpoints like Pollinations.ai
(no key, no signup)."""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Callable, List, Optional

import requests

from .config import LLMConfig
from .i18n import t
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
            raise LLMError(t("llm.not_configured"))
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
                        t("llm.budget_exceeded", budget=self.budget))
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
                        log.warning(t("llm.quota_fallback", exc=exc))
                except _TransientLLMError as exc:
                    all_quota_exhausted = False
                    last_non_quota_err = exc
                    last_err = exc
                    transient_candidates.append(cfg)
                    if has_next:
                        log.warning(t("llm.failed_fallback", exc=exc))
                except LLMError as exc:
                    all_quota_exhausted = False
                    last_non_quota_err = exc
                    last_err = exc
                    if has_next:
                        log.warning(t("llm.failed_fallback", exc=exc))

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

                    provider = _provider_from_url(cfg.base_url)
                    snap = self.usage.get(provider) if provider else None
                    if snap is not None and snap.is_hard_exhausted():
                        reason = self._exhausted_reasons.get(cfg.base_url) or (
                            f"{snap.provider} quota exhausted ({snap.used}/{snap.limit})"
                        )
                        last_quota_err = LLMQuotaExhaustedError(reason)
                        last_err = last_quota_err
                        continue

                    has_next = idx + 1 < len(transient_candidates)
                    try:
                        return self._call_endpoint(
                            cfg, messages, temperature=temperature,
                            max_tokens=max_tokens, json_mode=json_mode,
                            deadline=deadline, has_next=has_next,
                        )
                    except LLMQuotaExhaustedError as exc:
                        all_quota_exhausted = True
                        last_quota_err = exc
                        last_err = exc
                        self._exhausted_reasons[cfg.base_url] = str(exc)
                        log.warning(t("llm.quota_fallback", exc=exc))
                    except (_TransientLLMError, LLMError) as exc:
                        all_quota_exhausted = False
                        last_non_quota_err = exc
                        last_err = exc
                        if has_next:
                            log.warning(t("llm.failed_fallback", exc=exc))

            if all_quota_exhausted and last_quota_err is not None:
                self.quota_exhausted = True
                self.quota_exhausted_reason = str(last_quota_err)
                raise last_quota_err

            if last_non_quota_err is not None:
                raise last_non_quota_err

            if last_err is not None:
                raise last_err

            raise LLMError(t("llm.no_endpoints_available"))
        finally:
            if self.on_usage is not None:
                usage_text = self.render_usage()
                if usage_text and usage_text != self._last_usage_text:
                    self._last_usage_text = usage_text
                    self.on_usage(usage_text)

    def render_usage(self) -> str:
        if not self.usage.snapshots:
            return ""
        return render_usage_bar(self.usage.snapshots)

    def _maybe_fetch_openrouter_limits(self) -> None:
        if self._openrouter_key_fetched:
            return
        self._openrouter_key_fetched = True
        for cfg in [self.cfg] + self.cfg.fallbacks:
            if (cfg.configured
                    and _provider_from_url(cfg.base_url) == "openrouter"
                    and cfg.api_key):
                data = fetch_openrouter_limits(cfg.api_key)
                if data:
                    self.usage.record_openrouter_key(data)
                break

    @staticmethod
    def _sleep(seconds: float, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        delay = min(seconds, remaining)
        if delay > 0:
            time.sleep(delay)

    def _call_endpoint(
        self,
        cfg: LLMConfig,
        messages: List[dict],
        *,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        deadline: float,
        has_next: bool,
    ) -> str:
        provider = _provider_from_url(cfg.base_url)
        max_attempts = 1 if has_next else max(1, self.retries)
        last_err: Optional[LLMError] = None
        use_json_format = json_mode

        for attempt in range(max_attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _TransientLLMError(
                    t("llm.ep_budget_exceeded", err=last_err or "timeout")
                )

            req_timeout = min(self.timeout, max(1.0, remaining))
            headers = {"Content-Type": "application/json"}

            if cfg.plain_text:
                url = cfg.base_url.rstrip("/") + "/"
                payload = {
                    "messages": messages,
                    "model": cfg.model,
                    "temperature": temperature,
                }
                if json_mode:
                    payload["jsonMode"] = True
            else:
                url = f"{cfg.base_url.rstrip('/')}/chat/completions"
                if cfg.api_key:
                    headers["Authorization"] = f"Bearer {cfg.api_key}"
                payload = {
                    "model": cfg.model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if use_json_format:
                    payload["response_format"] = {"type": "json_object"}

            try:
                resp = self.session.post(
                    url, headers=headers, json=payload, timeout=req_timeout
                )
            except requests.RequestException as exc:
                last_err = _TransientLLMError(t("llm.req_failed", exc=exc))
                if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                    raise last_err from exc
                self._sleep(min(2.0 * (attempt + 1), 8.0), deadline)
                continue

            resp_headers = dict(resp.headers)
            self.usage.record_from_headers(
                cfg.base_url, resp_headers, resp.status_code
            )
            if resp.status_code >= 400:
                self.usage.record_from_body(
                    cfg.base_url, resp.text, resp.status_code
                )

            if resp.status_code == 200:
                self.usage.record_success(cfg.base_url, resp_headers)
                if cfg.plain_text:
                    content = (resp.text or "").strip()
                    if not content:
                        last_err = _TransientLLMError(
                            "Empty response from plain-text LLM"
                        )
                        if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                            raise last_err
                        self._sleep(2.0, deadline)
                        continue
                    return content
                try:
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    last_err = _TransientLLMError(
                        f"Malformed LLM response: {exc}"
                    )
                    if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                        raise last_err from exc
                    self._sleep(2.0, deadline)
                    continue
                if not content or not isinstance(content, str):
                    last_err = _TransientLLMError("Empty content in LLM response")
                    if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                        raise last_err
                    self._sleep(2.0, deadline)
                    continue
                return content

            hint = _error_hint(resp)

            if resp.status_code == 402:
                raise LLMQuotaExhaustedError(t("llm.credits_402", hint=hint))

            if resp.status_code in (401, 403):
                raise LLMQuotaExhaustedError(
                    t("llm.auth_failed", code=resp.status_code)
                )

            if resp.status_code == 400:
                if cfg.plain_text:
                    raise LLMError(t("llm.plain_400"))
                if use_json_format and attempt + 1 < max_attempts:
                    use_json_format = False
                    continue
                raise LLMError(t("llm.bad_request_400", hint=hint))

            if resp.status_code == 429:
                snap = self.usage.get(provider) if provider else None
                if _HARD_QUOTA_RE.search(resp.text) or (
                    snap is not None and snap.is_hard_exhausted()
                ):
                    raise LLMQuotaExhaustedError(t("llm.rate_limit_429", hint=hint))
                last_err = _TransientLLMError(t("llm.rate_limit_429", hint=hint))
                if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                    raise last_err
                wait_s = min(3.0 * (attempt + 1), 10.0)
                if snap is not None:
                    rem = snap.remaining_reset_seconds()
                    if rem is not None and 0 < rem <= 15:
                        wait_s = rem + 0.5
                self._sleep(wait_s, deadline)
                continue

            if resp.status_code >= 500:
                last_err = _TransientLLMError(
                    f"HTTP {resp.status_code}: {hint}"
                )
                if attempt + 1 >= max_attempts or time.monotonic() >= deadline:
                    raise last_err
                self._sleep(min(2.0 * (attempt + 1), 8.0), deadline)
                continue

            raise LLMError(f"HTTP {resp.status_code}: {hint}")

        raise last_err or _TransientLLMError(
            t("llm.ep_budget_exceeded", err="unknown")
        )


def _error_hint(resp: requests.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])[:200]
            if isinstance(err, str):
                return err[:200]
            if data.get("message"):
                return str(data["message"])[:200]
    except (ValueError, TypeError, json.JSONDecodeError):
        pass
    return (resp.text or "").strip()[:200] or f"HTTP {resp.status_code}"