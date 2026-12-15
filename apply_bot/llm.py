"""Thin chat client. Supports OpenAI-compatible endpoints (OpenRouter, Groq,
Gemini, Cerebras, Ollama) and plain-text endpoints like Pollinations.ai
(no key, no signup)."""
from __future__ import annotations

import json
import time
from typing import List, Optional

import requests

from .config import LLMConfig


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, cfg: LLMConfig, timeout: int = 120, retries: int = 2):
        self.cfg = cfg
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()

    def chat(self, messages: List[dict], *, temperature: float = 0.7,
             max_tokens: int = 1600, json_mode: bool = False) -> str:
        if not self.cfg.configured:
            raise LLMError("LLM not configured (set EMPLOYIM_BASE_URL / EMPLOYIM_MODEL)")
        if self.cfg.plain_text:
            return self._chat_plain(messages, temperature=temperature)
        return self._chat_openai(messages, temperature=temperature,
                                 max_tokens=max_tokens, json_mode=json_mode)

    # -- OpenAI-compatible ---------------------------------------------------
    def _chat_openai(self, messages, *, temperature, max_tokens, json_mode) -> str:
        url = self.cfg.base_url.rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.cfg.api_key:
            headers["Authorization"] = f"Bearer {self.cfg.api_key}"
        payload = {
            "model": self.cfg.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        last_err: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.post(url, headers=headers,
                                         data=json.dumps(payload),
                                         timeout=self.timeout)
                if resp.status_code == 429:
                    time.sleep(3 * (attempt + 1))
                    continue
                if resp.status_code in (401, 403):
                    raise LLMError(
                        f"LLM auth failed ({resp.status_code}) - check "
                        f"EMPLOYIM_API_KEY"
                    )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
            except (requests.RequestException, KeyError, ValueError, IndexError) as exc:
                last_err = exc
                time.sleep(1.5 * (attempt + 1))
        raise LLMError(f"LLM request failed: {last_err}")

    # -- plain-text (Pollinations & friends) ---------------------------------
    def _chat_plain(self, messages, *, temperature) -> str:
        url = self.cfg.base_url.rstrip("/")
        payload = {"messages": messages, "model": self.cfg.model}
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
