"""The connection a model route has to LLSM's tool server."""
from __future__ import annotations

import threading
import time

import pytest

pytest.importorskip("mcp")

from llsm.llm.tool_client import (  # noqa: E402
    ToolClient, ToolServerUnavailable, _result_dict, empty_snapshot, normalise_schema,
)
from llsm.llm.tool_loop import NO_TOOLS_NOTE, tools_for_turn  # noqa: E402


def test_schemas_lose_titles_and_null_options_but_keep_choices():
    schema = {
        "title": "fArguments", "type": "object", "required": ["name"],
        "properties": {
            "name": {"title": "Name", "type": "string"},
            "title": {"title": "Title", "type": "string"},  # an argument may be called title
            "kind": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None,
                     "enum": ["A", "B"], "description": "d", "title": "Kind"},
            "direction": {"default": "Z", "enum": ["X", "Y", "Z"], "type": "string", "title": "Direction"},
            "layers": {"anyOf": [{"type": "array", "items": {"type": "object", "additionalProperties": True}},
                                 {"type": "null"}], "default": None, "title": "Layers"},
        },
    }
    out = normalise_schema(schema)
    assert out == {
        "type": "object", "required": ["name"],
        "properties": {
            "name": {"type": "string"},
            "title": {"type": "string"},
            "kind": {"type": "string", "enum": ["A", "B"], "description": "d"},
            "direction": {"default": "Z", "enum": ["X", "Y", "Z"], "type": "string"},
            "layers": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        },
    }
    assert schema["properties"]["kind"]["title"] == "Kind"  # the input is not changed


class _Text:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Result:
    def __init__(self, text, error=False, structured=None):
        self.content = [_Text(text)]
        self.isError = error
        self.structuredContent = structured


def test_results_come_back_as_the_tools_own_dict():
    assert _result_dict(_Result('{"ok": true, "items": 3}')) == {"ok": True, "items": 3}
    assert _result_dict(_Result("Unknown tool: x", error=True)) == {"ok": False, "error": "Unknown tool: x"}
    assert _result_dict(_Result("not json")) == {"ok": True, "text": "not json"}
    assert _result_dict(_Result("[1, 2]")) == {"ok": True, "result": [1, 2]}


def test_an_in_process_server_runs_the_tools_on_its_own_model(monkeypatch):
    from llsm.scia import tools as scia_tools
    monkeypatch.setattr(scia_tools, "model_summary", lambda ctx: {"ok": True, "items": 0, "names": []})
    with ToolClient.in_process("persistent") as client:
        assert len(client.tools()) == 32
        assert "PERSISTENT session" in client.instructions
        out = client.call("model_summary", {})
        assert out["ok"] is True and out["state"] == {"model": None, "counts": {"items": 0}, "scia": "not launched"}
        assert client.call("no_such_tool", {})["ok"] is False
        assert client.snapshot() == empty_snapshot()
        assert client.context is not None and client.context.builder is None


def test_two_in_process_servers_do_not_share_a_model(monkeypatch):
    from llsm.scia import tools as scia_tools
    monkeypatch.setattr(scia_tools, "new_model",
                        lambda ctx, name="m": setattr(ctx, "model_name", name) or {"ok": True})
    with ToolClient.in_process("persistent") as first, ToolClient.in_process("persistent") as second:
        first.call("new_model", {"name": "Eerste"})
        assert first.context.model_name == "Eerste"
        assert second.context.model_name is None


def test_a_server_that_is_not_there_is_a_clear_message():
    client = ToolClient.http("http://127.0.0.1:9/mcp", "token")
    try:
        with pytest.raises(ToolServerUnavailable):
            client.tools()
        out = client.call("new_model", {"name": "m"})
        assert out["ok"] is False and "not reachable" in out["error"] and "Restart MCP server" in out["error"]
        assert client.snapshot() == empty_snapshot()
        specs, note = tools_for_turn(client)
        assert specs == [] and note.startswith(NO_TOOLS_NOTE.split("{")[0])
    finally:
        client.close()
    assert tools_for_turn(None)[1].startswith("(SCIA tools are not available")


def test_cancel_stops_waiting_for_a_slow_tool(monkeypatch):
    from llsm.scia import tools as scia_tools
    release = threading.Event()

    def slow(ctx):
        release.wait(20)
        return {"ok": True, "items": 0, "names": []}

    monkeypatch.setattr(scia_tools, "model_summary", slow)
    with ToolClient.in_process("persistent") as client:
        client.tools()
        answer = {}
        worker = threading.Thread(target=lambda: answer.update(client.call("model_summary", {})))
        worker.start()
        deadline = time.monotonic() + 5
        while not client.cancel_pending():
            assert time.monotonic() < deadline, "the call never started"
            time.sleep(0.05)
        worker.join(5)
        assert not worker.is_alive()
        assert answer["ok"] is False and answer.get("cancelled") is True
        release.set()


def test_closing_an_in_process_client_closes_its_model(monkeypatch):
    closed = []
    client = ToolClient.in_process("one-shot")
    monkeypatch.setattr(client.context, "close", lambda: closed.append(1))
    client.tools()
    client.close()
    assert closed == [1]
    assert client.call("model_summary", {})["ok"] is False  # closed for good
