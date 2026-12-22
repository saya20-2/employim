"""Thin chat client. Supports OpenAI-compatible endpoints (OpenRouter, Groq,
Gemini, Cerebras, Ollama) and plain-text endpoints like Pollinations.ai
(no key, no signup)."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import List, Optional

import requests

from .config import LLMConfig

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    # 240s / 4 retries: gemini-4-hydrogen can take >2min on a single request
    # and intermittently answers 503 "high demand" or empty completions while
    # overloaded (observed 2026-12), so a bit more patience than the old
    # 120s / 2 retries helps ride out those spikes.
    def __init__(self, cfg: LLMConfig, timeout: int = 240, retries: int = 4):
        self.cfg = cfg
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()

    def chat(self, messages: List[dict], *, temperature: float = 0.7,
             max_tokens: int = 1600, json_mode: bool = False) -> str:
        if not self.cfg.configured:
            raise LLMError("LLM not configured (set EMPLOYIM_BASE_URL / EMPLOYIM_MODEL)")
        # Try the primary endpoint first; fall back to the secondary one
        # (EMPLOYIM_FALLBACK_*) when the primary is exhausted or broken.
        endpoints = [self.cfg]
        if self.cfg.fallback is not None and self.cfg.fallback.configured:
            endpoints.append(self.cfg.fallback)
        last_err: Optional[LLMError] = None
        for idx, cfg in enumerate(endpoints):
            try:
                if cfg.plain_text:
                    return self._chat_plain(cfg, messages, temperature=temperature)
                return self._chat_openai(cfg, messages, temperature=temperature,
                                         max_tokens=max_tokens, json_mode=json_mode)
            except LLMError as exc:
                last_err = exc
                if idx + 1 < len(endpoints):
                    log.warning("LLM endpoint failed (%s) - trying fallback endpoint",
                                exc)
        raise last_err  # type: ignore[misc]  # always set when endpoints is non-empty

    # -- OpenAI-compatible ---------------------------------------------------
    def _chat_openai(self, cfg: LLMConfig, messages, *, temperature,
                     max_tokens, json_mode) -> str:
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
        has_fallback = cfg.fallback is not None and cfg.fallback.configured

        last_err: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.post(url, headers=headers,
                                         data=json.dumps(payload),
                                         timeout=self.timeout)
                if resp.status_code in (429, 503):
                    # rate-limited, daily quota exhausted or overloaded
                    # ("high demand"). Keep the server's own message (it
                    # usually carries a retry hint) so the final error is
                    # actionable instead of "None".
                    hint = self._error_hint(resp)
                    # A daily-quota 429 will not recover within this run -
                    # hand over to the fallback endpoint immediately instead
                    # of burning backoff time.
                    if (resp.status_code == 429 and has_fallback
                            and re.search(r"quota|daily|exhaust|limit", hint,
                                          re.I)):
                        raise LLMError(f"HTTP {resp.status_code}: {hint}")
                    last_err = LLMError(f"HTTP {resp.status_code}: {hint}")
                    time.sleep(min(3 * (attempt + 1), 30))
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
                time.sleep(1.5 * (attempt + 1))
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
    def _chat_plain(self, cfg: LLMConfig, messages, *, temperature) -> str:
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
            # GET fallback only for short prompts - long prompts exceed
            # URL length limits and get rejected with HTTP 400.
            use_get = attempt >= 3 and len(flat) < 1500
            try:
                if use_get:
                    resp = self.session.get(get_url, timeout=self.timeout)
                else:
                    resp = self.session.post(url, json=payload,
                                             timeout=self.timeout)
                if resp.status_code == 400:
                    raise LLMError(
                        f"HTTP 400 - prompt too long or unsupported model; "
                        f"set a proper LLM preset (see README)"
                    )
                if resp.status_code in (402, 408, 429, 500, 502, 503, 504):
                    last_err = LLMError(f"HTTP {resp.status_code}")
                    time.sleep(min(8 * (attempt + 1), 45))
                    continue
                resp.raise_for_status()
                text = resp.text.strip()
                if not text or text.lower().startswith(("error", "rate limit")):
                    raise LLMError(f"empty/error response: {text[:120]}")
                return text
            except (requests.RequestException, LLMError) as exc:
                last_err = exc
                time.sleep(min(5 * (attempt + 1), 30))
        raise LLMError(f"LLM request failed: {last_err}")
