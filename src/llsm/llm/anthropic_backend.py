"""Anthropic chat backend with tool-use loop.

Runs the classic agentic loop:
  1. send user message + the tool server's tools
  2. if stop_reason == tool_use: run each tool call on LLSM's tool server (`tool_client`, the same server
     Claude Code uses), append tool_result blocks, loop
  3. else: return to user

Keeps conversation history in memory across turns within one session.
"""
from __future__ import annotations
import os
import json
import threading
from dataclasses import dataclass, field
from typing import Any

from anthropic import Anthropic

from ..instructions import chat_system_prompt
from .base import CancelledError
from .tool_client import empty_snapshot
from .tool_loop import MAX_TOOL_ITERATIONS, invoke_tool, to_anthropic_tools, tools_for_turn


DEFAULT_MODEL = "claude-sonnet-4-5-20250929"


def available_models():
    """Single source of truth for the api backend's model list.

    Module-level so ModelCatalog can call it without instantiating the
    backend (which requires an ANTHROPIC_API_KEY). The instance method
    `AnthropicBackend.available_models` delegates here.
    """
    from ..history.models import ModelRef
    return [
        ModelRef("api", "claude-opus-4-5",            display_name="Opus 4.5"),
        ModelRef("api", DEFAULT_MODEL,                display_name="Sonnet 4.5"),
        ModelRef("api", "claude-haiku-4-5-20251001",  display_name="Haiku 4.5"),
    ]


_SYSTEM_PROMPT_CHAT_ONLY = (
    "You are LLSM, an AI assistant for structural engineers using SCIA Engineer. "
    "In this conversation you cannot drive SCIA directly. Answer the user's questions clearly and concisely."
)


@dataclass
class AnthropicBackend:
    api_key: str | None = None
    model: str = DEFAULT_MODEL
    max_tokens: int = 4096
    verbose: bool = True
    # Optional callback fired around each tool invocation. Signature:
    #   on_tool_event(phase: "start"|"end", name: str, payload: Any)
    # phase=="start": payload is the args dict.
    # phase=="end":   payload is {"ok": bool, "error": str}.
    # Runs synchronously on whatever thread the tool loop runs on.
    on_tool_event: Any = None
    # LLSM's tool server (llm.tool_client.ToolClient). Owned by whoever made it: close() leaves it open.
    tool_client: Any = None

    _client: Anthropic = field(init=False)
    _messages: list[dict] = field(default_factory=list, init=False)
    _cancelled: threading.Event = field(default_factory=threading.Event, init=False)
    _busy: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        key = self.api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY not set. Set it as an env var or pass api_key= explicitly."
            )
        self._client = Anthropic(api_key=key)

    # --- Public entrypoint -------------------------------------------------

    def chat(self, user_message: str) -> str:
        """Run one user-turn through the agentic tool loop."""
        self._cancelled.clear()
        self._busy = True
        try:
            return self._chat(user_message)
        finally:
            self._busy = False

    def _chat(self, user_message: str) -> str:
        self._messages.append({"role": "user", "content": user_message})
        specs, note = tools_for_turn(self.tool_client)
        if not specs:
            return f"{note}\n\n{self._chat_no_tools()}"
        system = chat_system_prompt(self.tool_client.instructions)
        tools = to_anthropic_tools(specs)
        for iteration in range(MAX_TOOL_ITERATIONS):
            if self._cancelled.is_set():
                raise CancelledError()
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                tools=tools,
                messages=self._messages,
            )
            if self._cancelled.is_set():
                raise CancelledError()
            assistant_blocks = response.content
            self._messages.append({"role": "assistant", "content": assistant_blocks})

            if response.stop_reason != "tool_use":
                return self._extract_text(assistant_blocks)

            # Execute each tool_use block via the shared dispatcher.
            tool_results = []
            for block in assistant_blocks:
                if block.type != "tool_use":
                    continue
                if self._cancelled.is_set():
                    raise CancelledError()
                result = invoke_tool(
                    block.name, block.input,
                    self.tool_client, self.on_tool_event, verbose=self.verbose,
                )
                if self.verbose:
                    print(f"  -> {result}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result, default=str),
                })
            self._messages.append({"role": "user", "content": tool_results})

        return "[ERROR] Hit max tool-use iterations without a final response."

    def _chat_no_tools(self) -> str:
        response = self._client.messages.create(
            model=self.model, max_tokens=self.max_tokens,
            system=_SYSTEM_PROMPT_CHAT_ONLY, messages=self._messages,
        )
        text = self._extract_text(response.content)
        self._messages.append({"role": "assistant", "content": text or "(no answer)"})
        return text

    def close(self) -> None:
        """Nothing of its own to close: SCIA and the tool server are not this backend's."""

    def cancel(self) -> bool:
        """Stop the chat at the next step and stop waiting for a tool. True when a chat was running.

        A request already sent to the API is not aborted; its answer is dropped.
        """
        was_running = self._busy
        self._cancelled.set()
        if self.tool_client is not None:
            self.tool_client.cancel_pending()
        return was_running

    def available_models(self):
        return available_models()

    def restore_messages(self, transcript) -> None:
        """Replay a transcript into the in-memory message list.

        Best-effort fidelity: the JSONL transcript only carries user/llsm role
        + text, so any tool_use blocks from the original turns are lost. The
        model can re-orient from the conversational context. For a fully
        accurate replay we'd need to persist tool_use/tool_result blocks too.
        """
        msgs = []
        for m in transcript:
            role = "user" if m.role == "user" else "assistant" if m.role == "llsm" else None
            if role is None or not m.text:
                continue
            msgs.append({"role": role, "content": m.text})
        self._messages = msgs

    def model_snapshot(self) -> dict:
        """The model on the tool server, for the sidebar (eight lists; empty without a tool server)."""
        if self.tool_client is None:
            return empty_snapshot()
        return self.tool_client.snapshot()

    # --- Internals ---------------------------------------------------------

    @staticmethod
    def _extract_text(blocks: list) -> str:
        parts = []
        for b in blocks:
            if getattr(b, "type", None) == "text":
                parts.append(b.text)
        return "\n".join(parts).strip()


# ---------- Registry hook (CR-5) ----------

def build_backend(panel) -> "AnthropicBackend":
    """Panel-coupled factory used by `providers._resolve(...)`.

    Replaces the inline `if self._backend_kind == "api"` branch in
    `panel._ensure_backend`. Reads the active conversation's model and
    transcript off the panel and constructs the backend with the panel's
    tool-event callback wired in.
    """
    cur = panel._conv_session.current()
    model = (cur.model if cur else None) or panel._model or DEFAULT_MODEL
    backend = AnthropicBackend(
        model=model,
        verbose=False,
        on_tool_event=panel._on_tool_event_from_worker,
        tool_client=panel.tool_client(),
    )
    if cur is not None:
        try:
            backend.restore_messages(panel._conv_store.read_transcript(cur.id))
        except Exception as exc:
            import sys as _sys
            print(f"[panel] api restore_messages failed: {exc}", file=_sys.stderr)
    return backend
