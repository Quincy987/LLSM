"""A turn without tools sends only the conversation's text, never earlier tool calls or results."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from llsm.llm.tool_client import ToolServerUnavailable
from llsm.llm.tool_loop import NO_TOOLS_NOTE, text_only_anthropic, text_only_gemini, text_only_openai


def test_openai_history_loses_tool_calls_and_results():
    history = [
        {"role": "user", "content": "Maak een ligger."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                                                              "function": {"name": "new_model", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": '{"ok": true}'},
        {"role": "assistant", "content": "Klaar."},
        {"role": "user", "content": "Maak hem 8 m."},
    ]
    assert text_only_openai(history) == [
        {"role": "user", "content": "Maak een ligger."},
        {"role": "assistant", "content": "Klaar."},
        {"role": "user", "content": "Maak hem 8 m."},
    ]


def test_anthropic_history_keeps_text_blocks_only():
    text = SimpleNamespace(type="text", text="Ik bouw hem.")
    use = SimpleNamespace(type="tool_use", id="t1", name="new_model", input={})
    history = [
        {"role": "user", "content": "Maak een ligger."},
        {"role": "assistant", "content": [text, use]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "{}"}]},
        {"role": "assistant", "content": [SimpleNamespace(type="text", text="Klaar.")]},
        {"role": "user", "content": "Maak hem 8 m."},
    ]
    assert text_only_anthropic(history) == [
        {"role": "user", "content": "Maak een ligger."},
        {"role": "assistant", "content": "Ik bouw hem.\n\nKlaar."},
        {"role": "user", "content": "Maak hem 8 m."},
    ]


def test_gemini_history_keeps_text_parts_only():
    call = SimpleNamespace(role="model", parts=[SimpleNamespace(text=None, function_call=object())])
    history = [
        {"role": "user", "parts": [{"text": "Maak een ligger."}]},
        call,
        {"role": "user", "parts": [SimpleNamespace(text=None, function_response=object())]},
        {"role": "model", "parts": [{"text": "Klaar."}]},
        {"role": "user", "parts": [{"text": "Maak hem 8 m."}]},
    ]
    assert text_only_gemini(history) == [
        {"role": "user", "parts": [{"text": "Maak een ligger."}]},
        {"role": "model", "parts": [{"text": "Klaar."}]},
        {"role": "user", "parts": [{"text": "Maak hem 8 m."}]},
    ]


class _ToolsThatDie:
    """Tools in the first turn; the server is gone in the second."""

    instructions = "SERVER"

    def __init__(self):
        from llsm.llm.tool_client import ToolSpec
        self.alive = True
        self.specs = [ToolSpec("new_model", "", {"type": "object", "properties": {}})]

    def tools(self):
        if not self.alive:
            raise ToolServerUnavailable("connection refused")
        return self.specs

    def tool_names(self):
        return {"new_model"}

    def call(self, name, args=None):
        return {"ok": True}

    def cancel_pending(self):
        return False


def test_local_route_answers_without_tools_when_the_server_is_gone(monkeypatch):
    pytest.importorskip("openai")
    from llsm.llm import openai_compatible_backend as mod
    sent = []

    def _call(i, name):
        fn = SimpleNamespace(name=name, arguments="{}")
        return SimpleNamespace(id=f"c{i}", function=fn)

    replies = [
        SimpleNamespace(content="", tool_calls=[_call(1, "new_model")]),
        SimpleNamespace(content="Model gemaakt.", tool_calls=None),
    ]

    class _Stream(list):  # the streamed reply of a turn without tools
        def close(self):
            pass

    class _Completions:
        def create(self, **kwargs):
            sent.append(kwargs)
            if kwargs.get("stream"):
                chunk = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Zonder SCIA."))])
                return _Stream([chunk])
            msg = replies.pop(0)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")], usage=None)

    class _Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=_Completions())

        def close(self):
            pass

    monkeypatch.setattr(mod, "OpenAI", _Client)
    tools = _ToolsThatDie()
    backend = mod.OpenAICompatibleBackend(base_url="http://127.0.0.1:1/v1", api_key="x", verbose=False,
                                          tool_client=tools)
    assert backend.chat("Maak een ligger.") == "Model gemaakt."
    tools.alive = False
    reply = backend.chat("Maak hem 8 m.")
    assert reply.startswith(NO_TOOLS_NOTE.split("{")[0]) and reply.endswith("Zonder SCIA.")
    last = sent[-1]
    assert "tools" not in last
    roles = [m["role"] for m in last["messages"]]
    assert "tool" not in roles and all("tool_calls" not in m for m in last["messages"])
    assert json.dumps(last["messages"]).count("Maak hem 8 m.") == 1


def test_api_route_answers_without_tools_when_the_server_is_gone(monkeypatch):
    from llsm.llm import anthropic_backend as mod
    sent = []
    first = [SimpleNamespace(type="tool_use", id="t1", name="new_model", input={})]
    second = [SimpleNamespace(type="text", text="Model gemaakt.")]
    replies = [SimpleNamespace(content=first, stop_reason="tool_use"),
               SimpleNamespace(content=second, stop_reason="end_turn"),
               SimpleNamespace(content=[SimpleNamespace(type="text", text="Zonder SCIA.")], stop_reason="end_turn")]

    class _Messages:
        def create(self, **kwargs):
            sent.append(kwargs)
            return replies.pop(0)

    class _Client:
        def __init__(self, **kwargs):
            self.messages = _Messages()

    monkeypatch.setattr(mod, "Anthropic", _Client)
    tools = _ToolsThatDie()
    backend = mod.AnthropicBackend(api_key="x", verbose=False, tool_client=tools)
    assert backend.chat("Maak een ligger.") == "Model gemaakt."
    tools.alive = False
    reply = backend.chat("Maak hem 8 m.")
    assert reply.startswith(NO_TOOLS_NOTE.split("{")[0]) and reply.endswith("Zonder SCIA.")
    last = sent[-1]
    assert "tools" not in last
    for m in last["messages"]:
        assert isinstance(m["content"], str), m  # no tool_use or tool_result blocks
