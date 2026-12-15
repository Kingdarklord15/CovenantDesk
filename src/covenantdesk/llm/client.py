"""One small interface over several LLM providers, with no SDK dependencies.

* ``OpenAICompatible`` - any server speaking ``/v1/chat/completions``: Ollama on a laptop
  (``http://localhost:11434/v1``), a llama.cpp server, vLLM, or OpenAI itself.
* ``Anthropic`` - the Messages API.
* ``FakeLLM`` - canned replies, for tests and for the eval's deterministic runs.

Every call is logged (model, prompt hash, tokens, seconds) so evals can report cost.
JSON output is requested with a JSON schema where the provider supports it; the reply is
always parsed and validated by the caller anyway, never trusted.

Choose a provider with ``COVENANTDESK_LLM``:

    ollama:qwen2.5:3b
    openai-compatible:http://127.0.0.1:8080/v1|qwen2.5-3b
    openai:gpt-4o-mini            (needs OPENAI_API_KEY)
    anthropic:claude-haiku-4-5    (needs ANTHROPIC_API_KEY)
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

Message = dict[str, str]  # {"role": "system" | "user" | "assistant", "content": "..."}


@dataclass(frozen=True)
class Call:
    model: str
    prompt_sha: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def calls(self) -> list[Call]: ...

    def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 800,
    ) -> str: ...


def _sha(messages: Sequence[Message]) -> str:
    return hashlib.sha256(json.dumps(list(messages), sort_keys=True).encode()).hexdigest()[:16]


def _post(url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise LLMError(f"{url}: HTTP {e.code} {e.read()[:300]!r}") from e
    except (urllib.error.URLError, TimeoutError, http.client.HTTPException, OSError) as e:
        raise LLMError(f"{url}: {e}") from e


@dataclass
class OpenAICompatible:
    base_url: str
    model: str
    api_key: str | None = None
    timeout: float = 600.0
    temperature: float = 0.0
    schema_style: str = "json_schema"  # or "json_object" (llama-cpp-python server)
    calls: list[Call] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.model

    def _response_format(self, schema: dict[str, Any]) -> dict[str, Any]:
        if self.schema_style == "json_object":
            return {"type": "json_object", "schema": schema}
        return {
            "type": "json_schema",
            "json_schema": {"name": "reply", "schema": schema, "strict": True},
        }

    def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 800,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "seed": 0,
        }
        if schema is not None:
            body["response_format"] = self._response_format(schema)
        headers = {"authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        start = time.monotonic()
        try:
            data = _post(url, body, headers, self.timeout)
        except LLMError as e:
            # llama-cpp-python's server wants {"type": "json_object", "schema": ...} instead.
            if schema is None or self.schema_style != "json_schema" or "json_object" not in str(e):
                raise
            self.schema_style = "json_object"
            body["response_format"] = self._response_format(schema)
            data = _post(url, body, headers, self.timeout)
        usage = data.get("usage") or {}
        self.calls.append(
            Call(
                self.model,
                _sha(messages),
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
                round(time.monotonic() - start, 2),
            )
        )
        return str(data["choices"][0]["message"]["content"] or "")


@dataclass
class Anthropic:
    model: str
    api_key: str
    timeout: float = 300.0
    calls: list[Call] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.model

    def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 800,
    ) -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        if schema is not None:
            system += (
                "\n\nReply with a single JSON value matching this JSON schema, and nothing "
                f"else:\n{json.dumps(schema)}"
            )
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system,
            "messages": [m for m in messages if m["role"] != "system"],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        start = time.monotonic()
        data = _post("https://api.anthropic.com/v1/messages", body, headers, self.timeout)
        usage = data.get("usage") or {}
        self.calls.append(
            Call(
                self.model,
                _sha(messages),
                int(usage.get("input_tokens", 0)),
                int(usage.get("output_tokens", 0)),
                round(time.monotonic() - start, 2),
            )
        )
        return "".join(b.get("text", "") for b in data.get("content", []))


@dataclass
class FakeLLM:
    """Replies from a function of the messages (or a fixed list, in order)."""

    reply: Callable[[Sequence[Message]], str] | list[str]
    name: str = "fake"
    calls: list[Call] = field(default_factory=list)

    def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 800,
    ) -> str:
        self.calls.append(Call(self.name, _sha(messages), 0, 0, 0.0))
        if callable(self.reply):
            return self.reply(messages)
        if not self.reply:
            raise LLMError("FakeLLM has no replies left")
        return self.reply.pop(0)


def from_env(spec: str | None = None) -> LLM:
    spec = spec or os.environ.get("COVENANTDESK_LLM", "")
    kind, _, rest = spec.partition(":")
    match kind:
        case "ollama":
            return OpenAICompatible("http://localhost:11434/v1", rest or "qwen2.5:3b")
        case "openai-compatible":
            url, _, model = rest.partition("|")
            return OpenAICompatible(url, model or "local")
        case "openai":
            key = os.environ.get("OPENAI_API_KEY")
            if not key:
                raise LLMError("OPENAI_API_KEY is not set")
            return OpenAICompatible("https://api.openai.com/v1", rest or "gpt-4o-mini", key)
        case "anthropic":
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise LLMError("ANTHROPIC_API_KEY is not set")
            return Anthropic(rest or "claude-haiku-4-5", key)
        case _:
            raise LLMError(
                "set COVENANTDESK_LLM, e.g. 'ollama:qwen2.5:3b' or "
                "'openai-compatible:http://127.0.0.1:8080/v1|qwen2.5-3b'"
            )


def parse_json(text: str) -> Any:
    """Parse a JSON reply, tolerating a ```json fence or prose around one object/array."""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[4:] if t.lower().startswith("json") else t
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
        if not starts:
            raise
        start = min(starts)
        end = max(t.rfind("}"), t.rfind("]"))
        return json.loads(t[start : end + 1])


@dataclass
class CachedLLM:
    """Replays earlier replies for identical requests (same model, messages and schema).

    Makes reruns of an eval free and reproducible; delete the cache folder to re-query.
    """

    inner: LLM
    folder: Path
    hits: int = 0

    @property
    def name(self) -> str:
        return self.inner.name

    @property
    def calls(self) -> list[Call]:
        return self.inner.calls

    def complete(
        self,
        messages: Sequence[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 800,
    ) -> str:
        key = hashlib.sha256(
            json.dumps([self.inner.name, list(messages), schema, max_tokens]).encode()
        ).hexdigest()[:24]
        path = self.folder / f"{key}.json"
        if path.exists():
            self.hits += 1
            cached = json.loads(path.read_text())
            # Replay the original call's cost, so a cached rerun reports the same seconds.
            self.inner.calls.append(
                Call(
                    self.inner.name,
                    key,
                    int(cached.get("prompt_tokens", 0)),
                    int(cached.get("completion_tokens", 0)),
                    float(cached.get("seconds", 0.0)),
                )
            )
            return str(cached["reply"])
        reply = self.inner.complete(messages, schema=schema, max_tokens=max_tokens)
        last = self.inner.calls[-1] if self.inner.calls else None
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "reply": reply,
                    "prompt_tokens": last.prompt_tokens if last else 0,
                    "completion_tokens": last.completion_tokens if last else 0,
                    "seconds": last.seconds if last else 0.0,
                }
            )
        )
        return reply
