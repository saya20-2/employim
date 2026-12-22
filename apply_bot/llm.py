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
from .usage_tracker import (UsageTracker, fetch_openrouter_limits,
                            render_usage_bar)

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    # `timeout` caps a single HTTP request; `budget` caps the whole chat()
    # call across all endpoints and retries (default 60s, override with
    # EMPLOYIM_LLM_BUDGET). Once the budget is used up the caller gets an
    # LLMError and can fall back to template letters, instead of the run
    # appearing stuck while an endpoint is out of quota or overloaded.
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
        # Quota tracking: collects rate-limit info from every response and
        # hands a rendered usage bar to `on_usage` after each chat() call.
        self.usage = UsageTracker()
        self.on_usage = on_usage
        self._last_usage_text = ""
        self._openrouter_key_fetched = False

    def chat(self, messages: List[dict], *, temperature: float = 0.7,
             max_tokens: int = 1600, json_mode: bool = False) -> str:
        if not self.cfg.configured:
            raise LLMError("LLM not configured (set EMPLOYIM_BASE_URL / EMPLOYIM_MODEL)")
        # One-off: OpenRouter's /api/v1/key reports free-tier quota used and
        # limit without spending a chat request on it.
        self._maybe_fetch_openrouter_limits()
        # Try the primary endpoint first, then every configured fallback
        # (EMPLOYIM_FALLBACK_*, EMPLOYIM_FALLBACK2_*, EMPLOYIM_FALLBACK3_*)
        # in order while the previous one is exhausted or broken. The whole
        # chain is capped by self.budget so a dead endpoint cannot stall the
        # run for minutes.
        endpoints = [cfg for cfg in [self.cfg] + self.cfg.fallbacks
                     if cfg.configured]
        deadline = time.monotonic() + self.budget
        last_err: Optional[LLMError] = None
        try:
            for idx, cfg in enumerate(endpoints):
                if time.monotonic() >= deadline:
                    last_err = last_err or LLMError(
                        f"no LLM answer within the {self.budget:.0f}s budget")
                    break
                try:
                    if cfg.plain_text:
                        return self._chat_plain(cfg, messages, temperature=temperature,
                                                deadline=deadline)
                    return self._chat_openai(cfg, messages, temperature=temperature,
                                             max_tokens=max_tokens, json_mode=json_mode,
                                             deadline=deadline,
                                             has_next=idx + 1 < len(endpoints))
                except LLMError as exc:
                    last_err = exc
                    if idx + 1 < len(endpoints):
                        log.warning("LLM endpoint failed (%s) - trying fallback endpoint",
                                    exc)
            raise last_err  # type: ignore[misc]  # always set when endpoints is non-empty
        finally:
            self._report_usage()

    def _sleep(self, seconds: float, deadline: float) -> None:
        """Sleep, but never longer than the remaining chat() budget."""
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(seconds, remaining))

    # -- usage tracking --------------------------------------------------------
    def _maybe_fetch_openrouter_limits(self) -> None:
        """Once per run, ask OpenRouter how much free-tier quota is left.

        GET /api/v1/key answers with used/limit/remaining for free-model
        requests, so the usage bar shows a real number even before a 429
        arrives. Never raises - a failed lookup just means no bar for that
        provider.
        """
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
        """Hand the current usage bar to the caller (deduplicated)."""
        if self.on_usage is None:
            return
        text = render_usage_bar(self.usage.snapshots)
        if not text or text == self._last_usage_text:
            return
        self._last_usage_text = text
        try:
            self.on_usage(text)
        except Exception:  # noqa: BLE001 - display must never break a run
            log.debug("usage bar display failed", exc_info=True)

    # -- OpenAI-compatible ---------------------------------------------------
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
        # OpenRouter-only: reasoning models would otherwise burn the whole
        # token budget on hidden thinking (empty completions at max_tokens=200
        # for the classifier, observed 2026-12). Other providers reject or
        # ignore this field, so only send it to OpenRouter.
        if "openrouter.ai" in cfg.base_url:
            payload["reasoning"] = {"enabled": False}
        # Groq rejects the OpenRouter-style "reasoning" field; its gpt-oss
        # models take "reasoning_effort" instead. Without it they can burn
        # the whole max_tokens budget on hidden thinking (empty
        # completions for short requests, observed 2026-12).
        if "groq.com" in cfg.base_url:
            payload["reasoning_effort"] = "low"
            # gpt-oss counts hidden reasoning tokens against max_tokens, so
            # keep a floor that leaves room for an actual answer even on
            # short requests like the classifier call.
            max_tokens = max(max_tokens, 512)
            payload["max_tokens"] = max_tokens

        last_err: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LLMError(
                    f"no answer within {self.budget:.0f}s "
                    f"(last error: {last_err}) - giving up on this endpoint")
            try:
                resp = self.session.post(url, headers=headers,
                                         data=json.dumps(payload),
                                         timeout=min(self.timeout, remaining))
                # Track quota for the usage bar, whatever the answer is.
                self.usage.record_from_headers(cfg.base_url, resp.headers,
                                               resp.status_code)
                if resp.status_code >= 400:
                    # Gemini only reports quota info in the error body.
                    self.usage.record_from_body(cfg.base_url, resp.text,
                                                resp.status_code)
                if resp.status_code in (429, 503):
                    # rate-limited, daily quota exhausted or overloaded
                    # ("high demand"). Keep the server's own message (it
                    # usually carries a retry hint) so the final error is
                    # actionable instead of "None".
                    hint = self._error_hint(resp)
                    # A daily-quota 429 will not recover within this run -
                    # hand over to the fallback endpoint immediately instead
                    # of burning backoff time.
                    if (resp.status_code == 429 and has_next
                            and re.search(r"quota|daily|exhaust|limit", hint,
                                          re.I)):
                        raise LLMError(f"HTTP {resp.status_code}: {hint}")
                    last_err = LLMError(f"HTTP {resp.status_code}: {hint}")
                    self._sleep(min(3 * (attempt + 1), 30), deadline)
                    continue
                if resp.status_code in (401, 402, 403):
                    raise LLMError(
                        f"LLM auth/credit failed ({resp.status_code}) - check "
                        f"the API key and credits for this endpoint"
                    )
                resp.raise_for_status()
                data = resp.json()
                content = (data["choices"][0]["message"].get("content")
                           or "").strip()
                if not content:
                    # occasional empty completion while the model is busy
                    raise ValueError("empty completion")
                return content
            except (requests.RequestException, KeyError, ValueError, IndexError) as exc:
                last_err = exc
                self._sleep(1.5 * (attempt + 1), deadline)
        raise LLMError(f"LLM request failed: {last_err}")

    @staticmethod
    def _error_hint(resp) -> str:
        """Best-effort short description of an error response body."""
        try:
            data = resp.json()
        except ValueError:
            return (resp.text or "").strip()[:200] or f"HTTP {resp.status_code}"
        # Gemini / OpenAI-compatible errors look like {"error": {"message": ...}},
        # sometimes wrapped in a list.
        if isinstance(data, list) and data:
            data = data[0]
        if isinstance(data, dict):
            err = data.get("error", data)
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"]).strip()[:300]
        return (resp.text or "").strip()[:300] or f"HTTP {resp.status_code}"

    # -- plain-text (Pollinations & friends) ---------------------------------
    def _chat_plain(self, cfg: LLMConfig, messages, *, temperature,
                    deadline: float) -> str:
        url = cfg.base_url.rstrip("/")
        payload = {"messages": messages, "model": cfg.model}
        # Pollinations also exposes a simple GET form; use it as a second
        # transport when POST keeps getting rate-limited.
        flat = "\n".join(
            f"{m['role']}: {m['content']}" for m in messages
        )
        get_url = url + "/" + requests.utils.quote(flat)
        last_err: Optional[Exception] = None
        attempts = 8
        for attempt in range(attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LLMError(
                    f"no answer within {self.budget:.0f}s "
                    f"(last error: {last_err}) - giving up on this endpoint")
            # GET fallback only for short prompts - long prompts exceed
            # URL length limits and get rejected with HTTP 400.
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
                        f"HTTP 400 - prompt too long or unsupported model; "
                        f"set a proper LLM preset (see README)"
                    )
                if resp.status_code in (402, 408, 429, 500, 502, 503, 504):
                    last_err = LLMError(f"HTTP {resp.status_code}")
                    self._sleep(min(8 * (attempt + 1), 45), deadline)
                    continue
                resp.raise_for_status()
                text = resp.text.strip()
                if not text or text.lower().startswith(("error", "rate limit")):
                    raise LLMError(f"empty/error response: {text[:120]}")
                return text
            except (requests.RequestException, LLMError) as exc:
                last_err = exc
                self._sleep(min(5 * (attempt + 1), 30), deadline)
        raise LLMError(f"LLM request failed: {last_err}")
