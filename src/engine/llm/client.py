"""Model clients behind one small interface.

`OpenAICompatibleModel` talks to any endpoint that implements the OpenAI chat
completions API: OpenRouter, Groq, vLLM, Ollama, LM Studio or a LiteLLM proxy.
Only the standard library is used, so the client adds no dependency.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

# Some API gateways reject the default "Python-urllib" user agent with HTTP 403.
USER_AGENT = "enterprise-intelligence-engine/0.1 (+https://github.com/dwicahyomariyanto/enterprise-intelligence-engine)"


@dataclass(frozen=True)
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    cost_usd: float


class ChatModel(Protocol):
    name: str

    def complete(self, messages: list[dict]) -> Completion: ...


@dataclass
class OpenAICompatibleModel:
    name: str  # model ID as the endpoint expects it
    base_url: str
    api_key: str = ""
    usd_per_mtok_in: float = 0.0
    usd_per_mtok_out: float = 0.0
    temperature: float = 0.0
    seed: int | None = 0
    json_mode: bool = True
    timeout_s: float = 120.0
    max_retries: int = 4

    @classmethod
    def from_env(cls, name: str | None = None) -> OpenAICompatibleModel:
        """Configure from LLM_BASE_URL, LLM_API_KEY, LLM_MODEL and optional LLM_USD_IN/LLM_USD_OUT."""
        return cls(
            name=name or os.environ["LLM_MODEL"],
            base_url=os.environ.get("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
            api_key=os.environ.get("LLM_API_KEY", ""),
            usd_per_mtok_in=float(os.environ.get("LLM_USD_IN", "0")),
            usd_per_mtok_out=float(os.environ.get("LLM_USD_OUT", "0")),
            json_mode=os.environ.get("LLM_JSON_MODE", "1") == "1",
        )

    def complete(self, messages: list[dict]) -> Completion:
        body: dict = {"model": self.name, "messages": messages, "temperature": self.temperature}
        if self.seed is not None:
            body["seed"] = self.seed
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": USER_AGENT,
            },
        )
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            start = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    data = json.loads(resp.read())
                break
            except urllib.error.HTTPError as err:
                if err.code not in (429, 500, 502, 503, 504) or attempt == self.max_retries:
                    body = err.read().decode(errors="replace")[:300]
                    raise RuntimeError(f"HTTP {err.code} from {self.base_url}: {body}") from err
            except (urllib.error.URLError, TimeoutError):
                if attempt == self.max_retries:
                    raise
            time.sleep(delay)
            delay *= 2
        latency = time.perf_counter() - start
        usage = data.get("usage") or {}
        pin, pout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = (pin * self.usd_per_mtok_in + pout * self.usd_per_mtok_out) / 1e6
        return Completion(data["choices"][0]["message"]["content"] or "", pin, pout, latency, cost)


@dataclass
class FakeModel:
    """Deterministic stand-in for tests: maps the message list to a reply."""

    reply: Callable[[list[dict]], str]
    name: str = "fake"

    def complete(self, messages: list[dict]) -> Completion:
        text = self.reply(messages)
        return Completion(text, sum(len(m["content"]) // 4 for m in messages), len(text) // 4, 0.0, 0.0)
