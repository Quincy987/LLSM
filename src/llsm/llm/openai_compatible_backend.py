"""OpenAI-compatible backend (Ollama, LM Studio, vLLM, OpenRouter, ...).

One backend covers any server that speaks the OpenAI Chat Completions API.
The user configures `base_url` (required) and an optional `api_key` (some
local servers accept anything; cloud-hosted services like OpenRouter / Groq
require a real key).

SCIA tools are on by default (`ProviderSpec.default_tools_enabled`): a
large local model (20-30 GB class) drives them correctly for simple beam
models, small ones (5-8 GB) build wrong models. See docs/verify/local-models.md and
scripts/local_model_trial.py. The Tools menu switches a chat to chat-only.
The tools and their instructions come from LLSM's tool server (`tool_client`), the same
ones Claude Code gets.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI

from ..instructions import chat_system_prompt
from .base import CancelledError
from .credentials import get_credential
from .tool_client import empty_snapshot
from .tool_loop import (
    MAX_TOOL_ITERATIONS,
    invoke_tool,
    tools_for_turn,
    to_openai_tools,
    extract_openai_tool_calls,
    format_openai_tool_result,
    resolve_turn_without_tools,
)


# No DEFAULT_MODEL — there is nothing universal here. Caller must set one.
_FALLBACK_MODEL = "local-model"

# Said after a stall: thinking models wrote their next tool call inside the
# reasoning block and came back empty (docs/verify/local-models.md).
_STALL_HINT = ("A larger local model, or one with thinking switched off, "
               "stops less often.")


def available_models():
    """Static fallback: empty, there is nothing universal across servers.

    An empty static list marks this provider as live-only: the File menu
    asks the server itself in the background (`providers.probe_models`).
    """
    return []


_SYSTEM_PROMPT_CHAT_ONLY = (
    "You are LLSM, an AI assistant for structural engineers using SCIA Engineer. "
    "In this conversation you are running in chat-only mode — you cannot drive "
    "SCIA directly. Answer the user's questions clearly and concisely."
)

def _host_label(base_url: str) -> str:
    """Short tag like '[ollama]' or '[localhost:1234]' for ModelRef display."""
    try:
        host = urlparse(base_url).hostname or "local"
    except Exception:
        host = "local"
    if host in ("localhost", "127.0.0.1"):
        # Try to disambiguate Ollama (default port 11434) vs LM Studio (1234)
        # vs other local servers via port.
        try:
            port = urlparse(base_url).port
        except Exception:
            port = None
        if port == 11434:
            return "ollama"
        if port == 1234:
            return "lmstudio"
        return f"local:{port}" if port else "local"
    return host


@dataclass
class OpenAICompatibleBackend:
    base_url: str = ""
    api_key: str | None = None
    model: str = _FALLBACK_MODEL
    max_tokens: int = 4096
    verbose: bool = True
    on_tool_event: Any = None
    # Matches ProviderSpec.default_tools_enabled; a chat's own flag wins.
    tools_enabled: bool = True
    # LLSM's tool server (llm.tool_client.ToolClient). Owned by whoever made it: close() leaves it open.
    tool_client: Any = None
    # Prompt tokens the server counted: the last request, and the largest in this backend's life.
    last_prompt_tokens: int | None = field(default=None, init=False)
    prompt_tokens_max: int = field(default=0, init=False)

    _client: OpenAI = field(init=False)
    _messages: list[dict] = field(default_factory=list, init=False)
    _cancelled: threading.Event = field(default_factory=threading.Event, init=False)
    _current_stream: Any = field(default=None, init=False)
    _host_label: str = field(default="", init=False)
    _busy: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        base_url = self.base_url or get_credential("openai-compatible", "base_url") or ""
        if not base_url:
            raise RuntimeError(
                "OpenAI-compatible backend needs a base_url. "
                "Use Tools -> Set up credentials -> OpenAI-compatible."
            )
        # api_key is optional; many local servers accept any value.
        api_key = self.api_key or get_credential("openai-compatible", "api_key") or "not-needed"
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self.base_url = base_url
        self._host_label = _host_label(base_url)

    def chat(self, user_message: str) -> str:
        self._cancelled.clear()
        self._busy = True
        try:
            return self._chat(user_message)
        finally:
            self._busy = False

    def _chat(self, user_message: str) -> str:
        import json as _json
        self._messages.append({"role": "user", "content": user_message})

        if not self.tools_enabled:
            return self._chat_no_tools()
        specs, note = tools_for_turn(self.tool_client)
        if not specs:
            return f"{note}\n\n{self._chat_no_tools()}"
        system = chat_system_prompt(self.tool_client.instructions)
        tools = to_openai_tools(specs)

        # Best-effort tool loop. A failed request (server down, no tool
        # support, ...) becomes one clear message instead of a crash.
        nudges = 0
        tool_calls_done = 0
        for _ in range(MAX_TOOL_ITERATIONS):
            if self._cancelled.is_set():
                raise CancelledError()
            try:
                resp = self._client.chat.completions.create(
                    model=self.model,
                    max_tokens=self.max_tokens,
                    messages=[
                        {"role": "system", "content": system},
                        *self._messages,
                    ],
                    tools=tools,
                )
            except Exception as exc:
                raise self._request_failed(exc) from exc
            if self._cancelled.is_set():
                raise CancelledError()
            self._count_tokens(resp)

            choice = resp.choices[0]
            msg = choice.message
            calls = extract_openai_tool_calls(msg)
            assistant_msg = {"role": "assistant", "content": msg.content or ""}
            if calls:
                assistant_msg["tool_calls"] = [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.name, "arguments": _json.dumps(c.arguments)}}
                    for c in calls
                ]
            self._messages.append(assistant_msg)

            if not calls:
                outcome = resolve_turn_without_tools(
                    msg.content,
                    finish_reason=getattr(choice, "finish_reason", None),
                    nudges_used=nudges,
                    tool_calls_done=tool_calls_done,
                    stall_hint=_STALL_HINT,
                )
                if outcome.answer is not None:
                    return outcome.answer
                nudges += 1
                self._messages.append({"role": "user", "content": outcome.nudge})
                continue

            tool_calls_done += len(calls)
            for tc in calls:
                if self._cancelled.is_set():
                    raise CancelledError()
                result = invoke_tool(
                    tc.name, tc.arguments, self.tool_client,
                    self.on_tool_event, verbose=self.verbose,
                )
                self._messages.append(format_openai_tool_result(tc.id, result))

        return "[ERROR] Hit max tool-use iterations without a final response."

    def _count_tokens(self, resp) -> None:
        tokens = getattr(getattr(resp, "usage", None), "prompt_tokens", None)
        if isinstance(tokens, int):
            self.last_prompt_tokens = tokens
            self.prompt_tokens_max = max(self.prompt_tokens_max, tokens)

    def _chat_no_tools(self) -> str:
        if self._cancelled.is_set():
            raise CancelledError()
        try:
            stream = self._client.chat.completions.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT_CHAT_ONLY},
                    *self._messages,
                ],
                stream=True,
            )
        except Exception as exc:
            raise self._request_failed(exc) from exc

        self._current_stream = stream
        parts: list[str] = []
        try:
            for chunk in stream:
                if self._cancelled.is_set():
                    raise CancelledError()
                try:
                    delta = chunk.choices[0].delta
                    text = getattr(delta, "content", None)
                except Exception:
                    text = None
                if text:
                    parts.append(text)
        finally:
            self._current_stream = None
            try:
                stream.close()
            except Exception:
                pass

        full = "".join(parts).strip()
        self._messages.append({"role": "assistant", "content": full})
        return full

    def _request_failed(self, exc: Exception) -> RuntimeError:
        """A failed request as a message that says what to do about it.

        Only a refusal of the `tools` parameter points at the Tools toggle;
        with tools on by default, "server not running" must not read as
        "this server cannot do tool calls".
        """
        from .providers import request_error_kind
        kind = request_error_kind(exc)
        detail = f"{type(exc).__name__}: {exc}"
        where = f"{self._host_label} ({self.base_url})"
        text = {
            "unreachable": f"{where} is not reachable. Is the server running? ({detail})",
            "timeout": f"{where} did not answer in time. ({detail})",
            "auth": f"{where} refused the API key. ({detail})",
            "not_found": (
                f"{where} answered 404: check that the URL ends in /v1 and that "
                f"'{self.model}' is a model the server lists. ({detail})"
            ),
            "rate_limited": f"{where} is rate limiting requests; try again shortly. ({detail})",
            "tools_unsupported": (
                f"{where} or this model does not accept tool calls. Pick a model "
                f"that supports tools, or turn off 'Enable SCIA tools for this "
                f"chat' under Tools. ({detail})"
            ),
        }.get(kind, f"{where} request failed: {detail}")
        return RuntimeError(text)

    def cancel(self) -> bool:
        """Stop the chat: close a streaming reply, stop waiting for a tool. True when a chat was running."""
        was_running = self._busy or self._current_stream is not None
        self._cancelled.set()
        s = self._current_stream
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
        if self.tool_client is not None:
            self.tool_client.cancel_pending()
        return was_running

    def close(self) -> None:
        """Close the HTTP client. SCIA and the tool server are not this backend's to close."""
        try:
            self._client.close()
        except Exception:
            pass

    def list_models(self, *, timeout_s: float | None = None):
        """Live `/v1/models`. Raises on failure, so a caller can tell a
        server that is down from one that has no models.

        With `timeout_s` the request gets that time-out and no retries (the
        client's defaults are minutes, with retries).
        """
        client = self._client
        if timeout_s is not None:
            client = client.with_options(timeout=timeout_s, max_retries=0)
        resp = client.models.list()
        from ..history.models import ModelRef
        out: list[ModelRef] = []
        label = self._host_label
        for m in resp.data:
            mid = getattr(m, "id", "")
            if not mid:
                continue
            out.append(ModelRef(
                "openai-compatible",
                mid,
                display_name=f"[{label}] {mid}",
            ))
        return out

    def available_models(self):
        """Live `/v1/models` — the only source for this backend. [] on failure."""
        try:
            return self.list_models(timeout_s=3.0)
        except Exception:
            return []

    def restore_messages(self, transcript) -> None:
        msgs = []
        for m in transcript:
            role = "user" if m.role == "user" else "assistant" if m.role == "llsm" else None
            if role is None or not m.text:
                continue
            msgs.append({"role": role, "content": m.text})
        self._messages = msgs

    def model_snapshot(self) -> dict:
        """The model on the tool server, for the sidebar; empty without tools."""
        if not self.tools_enabled or self.tool_client is None:
            return empty_snapshot()
        return self.tool_client.snapshot()


def build_backend(panel) -> OpenAICompatibleBackend:
    cur = panel._conv_session.current()
    model = (cur.model if cur else None) or panel._model or _FALLBACK_MODEL
    tools_enabled = bool(getattr(cur, "tools_enabled", True)) if cur else True
    backend = OpenAICompatibleBackend(
        model=model,
        verbose=False,
        on_tool_event=panel._on_tool_event_from_worker,
        tools_enabled=tools_enabled,
        tool_client=panel.tool_client(),
    )
    if cur is not None:
        try:
            backend.restore_messages(panel._conv_store.read_transcript(cur.id))
        except Exception as exc:
            import sys
            print(f"[panel] openai-compatible restore_messages failed: {exc}", file=sys.stderr)
    return backend
