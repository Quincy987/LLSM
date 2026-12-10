"""Provider-neutral tool-use plumbing for the chat-window backends.

Owns:
- `MAX_TOOL_ITERATIONS` (single source of truth for every chat-window backend).
- `tools_for_turn(client)`: the tool server's tools and the system prompt for one turn, or a note saying
  why there are none.
- `invoke_tool(name, args, client, on_tool_event)`: runs a tool on the tool server through the client and
  fires the panel's tool-event callbacks; never raises.
- Provider-format adapters, all built from the server's tool list (`llm.tool_client.ToolSpec`):
    `to_openai_tools(specs)`, `to_anthropic_tools(specs)`, `to_gemini_tools(specs)`,
    `extract_openai_tool_calls(message)`, `extract_gemini_tool_calls(response)`,
    `format_openai_tool_result(...)`, `format_gemini_tool_result(...)`.
- `text_only_openai/anthropic/gemini(messages)`: the history of a turn without tools, text only.
  These import their SDK types lazily (inside the function) so importing tool_loop.py stays SDK-free at
  module load — same discipline as `providers.py` (CR-1).

There is no tool table here: the MCP server (`llsm.server_tools`) is the only place tools are defined.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..instructions import chat_system_prompt
from .tool_client import ToolServerUnavailable, ToolSpec


# Single source of truth for how many tool-loop iterations a chat() can
# burn before bailing out. Imported by anthropic_backend, openai_backend,
# gemini_backend, openai_compatible_backend.
MAX_TOOL_ITERATIONS = 40


# Internal neutral representation of one tool call. id may be empty for
# providers that don't track call ids (Gemini doesn't expose one at the
# `function_call` level — we generate a stable name to thread it through).
@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


# ---------- A turn without tool calls ----------
#
# A turn with no tool calls used to count as the final answer, even when it
# held no text either. Thinking models served over the OpenAI-compatible API
# (seen with Qwen3.5-35B-A3B on llama-server, 2026-11-25) sometimes write the
# next tool call inside their reasoning block: the server then reports
# finish_reason="stop" with empty content and no tool_calls, and the chat
# ended with an empty reply halfway through building the model. Such a turn
# is not an answer. The loop asks the model to continue a few times, then
# says plainly that it stopped; it never returns "" silently.

MAX_EMPTY_TURN_NUDGES = 2

EMPTY_TURN_NUDGE = (
    "Your last reply was empty: no text and no tool call. Continue the task: "
    "call the next tool, or give your final answer to the user."
)


@dataclass
class TurnOutcome:
    """What a tool loop does with a turn that made no tool calls.

    Exactly one of the two is set: `answer` ends the chat() call with that
    text; `nudge` is a user message to append before asking again.
    """
    answer: str | None = None
    nudge: str | None = None


_CUT_OFF_REASONS = {"length", "max_tokens"}
_FILTERED_REASONS = {"content_filter", "safety", "recitation", "blocklist",
                     "prohibited_content", "spii", "image_safety"}


def _reason_name(finish_reason) -> str:
    """'length', 'MAX_TOKENS', 'FinishReason.SAFETY' -> 'length', 'max_tokens', 'safety'."""
    return str(finish_reason or "").rsplit(".", 1)[-1].strip().lower()


def resolve_turn_without_tools(
    text: str | None,
    *,
    finish_reason: str | None,
    nudges_used: int,
    tool_calls_done: int,
    max_nudges: int = MAX_EMPTY_TURN_NUDGES,
    stall_hint: str = "",
) -> TurnOutcome:
    """Decide whether a no-tool-call turn is the answer, a cut-off, a block, or a stall.

    - Visible text: that is the answer, unchanged.
    - Empty and cut off by the token limit (OpenAI "length", Gemini
      "MAX_TOKENS"): say so; asking again would hit the same limit.
    - Empty and blocked by the provider's filter (OpenAI "content_filter",
      Gemini "SAFETY" and the like): say so; nudging a filter is pointless.
    - Empty otherwise: nudge the model to continue, up to `max_nudges`
      times per chat() call, then report that it stopped without an answer,
      followed by `stall_hint` (backend-specific advice, may be empty).
    """
    clean = (text or "").strip()
    if clean:
        return TurnOutcome(answer=clean)
    calls = f"{tool_calls_done} tool call{'' if tool_calls_done == 1 else 's'}"
    reason = _reason_name(finish_reason)
    if reason in _CUT_OFF_REASONS:
        return TurnOutcome(answer=(
            f"[ERROR] The model's reply was cut off by its token limit before it "
            f"gave an answer (after {calls})."
        ))
    if reason in _FILTERED_REASONS:
        return TurnOutcome(answer=(
            f"[ERROR] The provider's content filter blocked the model's reply "
            f"(after {calls}; finish reason {finish_reason})."
        ))
    if nudges_used < max_nudges:
        return TurnOutcome(nudge=EMPTY_TURN_NUDGE)
    asked = (
        f" and stayed silent when asked to continue ({nudges_used}x)"
        if nudges_used else ""
    )
    hint = f" {stall_hint}" if stall_hint else ""
    return TurnOutcome(answer=(
        f"[ERROR] The model stopped without an answer after {calls}{asked}. "
        f"What it built so far is kept (View > Show Model Sidebar); "
        f"ask it to continue.{hint}"
    ))


# ---------- The tools of one turn ----------

NO_TOOLS_NOTE = ("(SCIA tools are not available: {why}. This answer was made without them; "
                 "Tools > Restart MCP server starts the tool server again.)")


@dataclass(frozen=True)
class TurnTools:
    """What a chat-window backend sends for one turn: the server's tools and the system prompt around them.

    No tools: `specs` is empty and `note` tells the engineer why; the backend answers without tools.
    """
    specs: list[ToolSpec]
    system: str = ""
    note: str | None = None


def tools_for_turn(client) -> TurnTools:
    """The tool server's tools and the system prompt for this turn, both from one connection."""
    if client is None:
        return TurnTools([], note=NO_TOOLS_NOTE.format(why="LLSM's tool server is not running"))
    try:
        specs, server_text = client.tools(), client.instructions
    except ToolServerUnavailable as exc:
        return TurnTools([], note=NO_TOOLS_NOTE.format(why=f"LLSM's tool server is not reachable ({exc})"))
    if not specs:
        return TurnTools([], note=NO_TOOLS_NOTE.format(why="the tool server offered no tools"))
    return TurnTools(specs, system=chat_system_prompt(server_text))


# ---------- Tool dispatch ----------

def invoke_tool(
    name: str,
    args: dict,
    client,
    on_tool_event: Optional[Callable] = None,
    *,
    verbose: bool = False,
) -> dict:
    """Run a tool on the tool server and return its result dict.

    Always returns a dict — unknown tools and failures are wrapped as `{"ok": False, "error": ...}` so the
    provider's tool_result block can serialize them without dropping the loop.

    `on_tool_event(phase, name, payload)` fires once before (phase="start", payload=args) and once after
    (phase="end", payload={"ok": bool, "error": str}) each call. Best-effort: callback exceptions are
    swallowed so the panel queue can never break tool execution.
    """
    def _emit(phase: str, payload):
        if on_tool_event is None:
            return
        try:
            on_tool_event(phase, name, payload)
        except Exception:
            pass

    def _fail(error: str) -> dict:
        _emit("start", args)
        _emit("end", {"ok": False, "error": error})
        return {"ok": False, "error": error}

    if client is None:
        return _fail("LLSM's tool server is not running")
    try:
        known = client.tool_names()
    except Exception as exc:
        return _fail(f"LLSM's tool server is not reachable ({exc})")
    if name not in known:
        return _fail(f"unknown tool {name!r}")
    if verbose:
        print(f"[tool] {name}({args})")
    _emit("start", args)
    try:
        result = client.call(name, args if isinstance(args, dict) else {})
    except Exception as e:
        result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if not isinstance(result, dict):
        result = {"ok": True, "result": result}
    ok = result.get("ok") is not False  # a calculation still running answers ok null: not a failure
    error = str(result.get("error") or "") if not ok else ""
    _emit("end", {"ok": ok, "error": error})
    return result


# ---------- History for a turn without tools ----------
#
# A turn without tools (tools off, or the tool server gone) must not send earlier tool calls and tool
# results: Anthropic refuses tool blocks in a request that defines no tools, Gemini function calls
# likewise. These keep only the text of the conversation, one message per turn of the same role.

def _merged(turns: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for role, text in turns:
        if not text:
            continue
        if out and out[-1][0] == role:
            out[-1] = (role, f"{out[-1][1]}\n\n{text}")
        else:
            out.append((role, text))
    return out


def text_only_openai(messages: list[dict]) -> list[dict]:
    """OpenAI-format history without tool calls and tool results."""
    turns = [(m["role"], m.get("content") or "") for m in messages
             if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    return [{"role": role, "content": text} for role, text in _merged(turns)]


def _block_text(block) -> str:
    kind = block.get("type") if isinstance(block, dict) else getattr(block, "type", None)
    if kind != "text":
        return ""
    return (block.get("text") if isinstance(block, dict) else getattr(block, "text", "")) or ""


def text_only_anthropic(messages: list[dict]) -> list[dict]:
    """Anthropic-format history with only its text blocks."""
    turns = []
    for m in messages:
        content = m.get("content")
        text = content if isinstance(content, str) else "\n".join(
            t for t in (_block_text(b) for b in content or []) if t)
        turns.append((m.get("role"), text))
    return [{"role": role, "content": text} for role, text in _merged(turns)]


def text_only_gemini(messages: list) -> list[dict]:
    """Gemini-format history (dicts or SDK Content objects) with only its text parts."""
    turns = []
    for m in messages:
        role = m.get("role") if isinstance(m, dict) else getattr(m, "role", None)
        parts = m.get("parts") if isinstance(m, dict) else getattr(m, "parts", None)
        texts = [(p.get("text") if isinstance(p, dict) else getattr(p, "text", None)) for p in parts or []]
        turns.append((role, "\n".join(t for t in texts if t)))
    return [{"role": role, "parts": [{"text": text}]} for role, text in _merged(turns)]


# ---------- Anthropic tool format ----------

def to_anthropic_tools(specs: list[ToolSpec]) -> list[dict]:
    """The server's tools in Anthropic's `{"name", "description", "input_schema"}` shape."""
    return [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in specs]


# ---------- OpenAI tool format ----------

def to_openai_tools(specs: list[ToolSpec]) -> list[dict]:
    """The server's tools in OpenAI's tools array format.

    {"type": "function", "function": {"name", "description", "parameters": {...}}}
    """
    return [{
        "type": "function",
        "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
    } for t in specs]


def extract_openai_tool_calls(message) -> list[ToolCall]:
    """Pull tool-call blocks out of an OpenAI assistant message.

    `message` is a `chat.completions.Message`-like object with optional
    `tool_calls: list[ToolCall]` where each has `id`, `function.name`,
    `function.arguments` (JSON string).
    """
    raw = getattr(message, "tool_calls", None) or []
    out: list[ToolCall] = []
    for tc in raw:
        try:
            arg_str = tc.function.arguments or "{}"
            args = json.loads(arg_str) if isinstance(arg_str, str) else (arg_str or {})
        except Exception:
            args = {}
        out.append(ToolCall(id=getattr(tc, "id", "") or "", name=tc.function.name, arguments=args))
    return out


def format_openai_tool_result(tool_call_id: str, result: dict) -> dict:
    """OpenAI tool_result message format."""
    return {
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json.dumps(result, default=str),
    }


# ---------- Gemini tool format ----------

def to_gemini_tools(specs: list[ToolSpec]):
    """The server's tools as one Gemini `Tool(function_declarations=[...])`.

    Lazy SDK import (CR-1). The JSON schema goes in as is (`parameters_json_schema`) when the installed
    SDK has it, so no schema is converted by hand; an older SDK gets it as `parameters`.
    """
    from google.genai import types  # lazy
    as_json = "parameters_json_schema" in getattr(types.FunctionDeclaration, "model_fields", {})
    key = "parameters_json_schema" if as_json else "parameters"
    decls = [types.FunctionDeclaration(name=t.name, description=t.description, **{key: t.input_schema})
             for t in specs]
    return [types.Tool(function_declarations=decls)]


def extract_gemini_tool_calls(response) -> list[ToolCall]:
    """Walk a generate_content response and return ToolCalls.

    Gemini puts function_call entries in
    `response.candidates[0].content.parts[i].function_call`. There's no
    explicit call id — we generate one from index so format_gemini_tool_result
    can correlate, even though the SDK doesn't actually need it.
    """
    out: list[ToolCall] = []
    try:
        candidates = response.candidates or []
    except Exception:
        return []
    for c in candidates:
        content = getattr(c, "content", None)
        if content is None:
            continue
        parts = getattr(content, "parts", None) or []
        for i, p in enumerate(parts):
            fc = getattr(p, "function_call", None)
            if fc is None:
                continue
            args = getattr(fc, "args", None) or {}
            if not isinstance(args, dict):
                # Some SDK versions hand back a Struct-like object.
                try:
                    args = dict(args)
                except Exception:
                    args = {}
            out.append(ToolCall(id=f"gem-{i}", name=fc.name, arguments=args))
    return out


def format_gemini_tool_result(name: str, result: dict):
    """Gemini function-response Part."""
    from google.genai import types  # lazy
    return types.Part.from_function_response(name=name, response=result)


def format_gemini_assistant_with_tool_calls(response):
    """Capture the assistant's `function_call`-bearing content for replay.

    Gemini's chat history needs the assistant's full content (parts) appended
    so the next turn's tool_response is correlated. We just take the first
    candidate's content as-is.
    """
    try:
        return response.candidates[0].content
    except Exception:
        return None


__all__ = [
    "MAX_TOOL_ITERATIONS",
    "ToolCall",
    "TurnTools",
    "tools_for_turn",
    "invoke_tool",
    "text_only_openai",
    "text_only_anthropic",
    "text_only_gemini",
    "to_anthropic_tools",
    "to_openai_tools",
    "extract_openai_tool_calls",
    "format_openai_tool_result",
    "to_gemini_tools",
    "extract_gemini_tool_calls",
    "format_gemini_tool_result",
    "format_gemini_assistant_with_tool_calls",
]
