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
from dataclasses import dataclass, field
from typing import Any, Protocol

# Some API gateways reject the default "Python-urllib" user agent with HTTP 403.
USER_AGENT = "enterprise-intelligence-engine/0.1 (+https://github.com/dwicahyomariyanto/enterprise-intelligence-engine)"


@dataclass(frozen=True)
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    cost_usd: float
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments": str}]
    message: dict[str, Any] = field(default_factory=dict)  # assistant message to append to the history


class ToolCallRejected(RuntimeError):
    """The provider rejected a tool call the model generated (e.g. a tool that does not exist).

    `failed_generation` holds what the model tried to send, when the provider returns it.
    """

    def __init__(self, message: str, failed_generation: str | None):
        super().__init__(message)
        self.failed_generation = failed_generation


class ChatModel(Protocol):
    name: str

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Completion: ...


def _tool_calls(message: dict) -> list[dict]:
    return [
        {
            "id": c.get("id", f"call_{i}"),
            "name": c["function"]["name"],
            "arguments": c["function"].get("arguments") or "{}",
        }
        for i, c in enumerate(message.get("tool_calls") or [])
    ]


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

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Completion:
        body: dict = {"model": self.name, "messages": messages, "temperature": self.temperature}
        if self.seed is not None:
            body["seed"] = self.seed
        if tools:
            body["tools"], body["tool_choice"] = tools, "auto"
        elif self.json_mode:  # JSON mode and tool calling are not combined on every provider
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
                    body = err.read().decode(errors="replace")
                    if err.code == 400 and "tool_use_failed" in body:
                        try:
                            failed = json.loads(body)["error"].get("failed_generation")
                        except (json.JSONDecodeError, KeyError, TypeError):
                            failed = None
                        raise ToolCallRejected(f"HTTP 400 tool_use_failed: {body[:300]}", failed) from err
                    raise RuntimeError(f"HTTP {err.code} from {self.base_url}: {body[:300]}") from err
            except (urllib.error.URLError, TimeoutError):
                if attempt == self.max_retries:
                    raise
            time.sleep(delay)
            delay *= 2
        latency = time.perf_counter() - start
        usage = data.get("usage") or {}
        pin, pout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = (pin * self.usd_per_mtok_in + pout * self.usd_per_mtok_out) / 1e6
        message = data["choices"][0]["message"]
        assistant = {"role": "assistant", "content": message.get("content") or ""}
        if message.get("tool_calls"):
            assistant["tool_calls"] = message["tool_calls"]
        return Completion(message.get("content") or "", pin, pout, latency, cost, _tool_calls(message), assistant)


@dataclass
class FakeModel:
    """Deterministic stand-in for tests.

    `reply(messages)` returns either text, or an assistant message dict in the
    OpenAI format (with `tool_calls`) to simulate tool use.
    """

    reply: Callable[[list[dict]], str | dict]
    name: str = "fake"

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> Completion:
        out = self.reply(messages)
        message = out if isinstance(out, dict) else {"role": "assistant", "content": out}
        message.setdefault("role", "assistant")
        text = message.get("content") or ""
        prompt = sum(len(str(m.get("content") or "")) // 4 for m in messages)
        return Completion(text, prompt, len(text) // 4, 0.0, 0.0, _tool_calls(message), message)
