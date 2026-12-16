"""Every route offers the same tools and instructions: the MCP server's, and nothing of its own."""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from llsm.llm.tool_client import ToolClient, normalise_schema  # noqa: E402

BASELINE = Path(__file__).parent / "data" / "tool_list_v0.3.22.json"

# What the split added on purpose, per tool argument: the choices and argument descriptions the
# chat-window routes' own list (llm/tools.py, removed) had and the server did not.
ADDED = {
    ("add_line_load", "direction"): {"enum"},
    ("add_load_case", "action_type"): {"description", "enum"},
    ("add_load_case", "duration"): {"description", "enum"},
    ("add_load_case", "kind"): {"enum"},
    ("add_load_group", "kind"): {"description", "enum"},
    ("add_material", "grade"): {"description"},
    ("add_material", "kind"): {"enum"},
    ("add_rectangular_section", "material"): {"description"},
    ("add_roller_support", "direction"): {"enum"},
    ("launch_scia", "visible"): {"description"},
    ("model_contents", "cases"): {"description"},
    ("model_contents", "include_generated"): {"description"},
    ("model_contents", "kind"): {"description"},
    ("model_contents", "model_path"): {"description"},
    ("model_contents", "name"): {"description"},
    ("model_contents", "part"): {"enum"},
    ("new_model", "name"): {"description"},
    ("run_analysis", "confirm"): {"description"},
}


def _listing(mode: str) -> dict:
    import asyncio
    import llsm.mcp_server as server
    from llsm.scia.tools import LlsmContext
    mcp = server.build_server(mode, LlsmContext())
    tools = asyncio.run(mcp.list_tools())
    return {"instructions": mcp.instructions,
            "tools": {t.name: {"description": t.description, "inputSchema": t.inputSchema} for t in tools}}


@pytest.fixture(scope="module")
def listings():
    return {mode: _listing(mode) for mode in ("persistent", "stdio", "one-shot")}


def test_the_lifecycles_differ_only_in_close_scia(listings):
    persistent = set(listings["persistent"]["tools"])
    assert "close_scia" not in persistent
    assert set(listings["stdio"]["tools"]) == persistent | {"close_scia"}
    assert set(listings["one-shot"]["tools"]) == persistent


def test_the_split_changed_nothing_but_the_added_choices(listings):
    """Against the server of v0.3.22: every tool still there with the same description, schemas only gained.

    New tools may be added. A changed description or instruction text fails here: if that was on purpose,
    re-check the recorded demos it affects and write a new baseline. The instructions in the baseline were
    renewed for four added paragraphs (combination factors and moving a model on 2026-12-15, copying piles and
    results at a point on 2026-12-16); every other sentence is unchanged.
    """
    before = json.loads(BASELINE.read_text(encoding="utf-8"))
    for mode in ("persistent", "stdio"):
        old = {t["name"]: t for t in before[mode]["tools"]}
        new = listings[mode]["tools"]
        assert set(old) <= set(new), f"tools of v0.3.22 no longer offered: {sorted(set(old) - set(new))}"
        assert listings[mode]["instructions"] == before[mode]["instructions"], \
            "the server's instructions changed since v0.3.22 (see this test's docstring)"
        for name in old:
            tool = new[name]
            assert tool["description"] == old[name]["description"], name
            old_schema, new_schema = old[name]["inputSchema"], tool["inputSchema"]
            assert {k: v for k, v in new_schema.items() if k != "properties"} == \
                {k: v for k, v in old_schema.items() if k != "properties"}, name
            assert set(new_schema["properties"]) == set(old_schema["properties"]), name
            for arg, prop in new_schema["properties"].items():
                was = old_schema["properties"][arg]
                gained = set(prop) - set(was)
                assert gained <= ADDED.get((name, arg), set()), (name, arg, gained)
                assert {k: prop[k] for k in was} == was, (name, arg)


def test_every_chat_window_route_offers_exactly_the_servers_tools(monkeypatch, listings):
    """What the local route sends as `tools` is the server's persistent list, schema for schema."""
    pytest.importorskip("openai")
    mod = importlib.import_module("llsm.llm.openai_compatible_backend")
    sent = {}

    class _Completions:
        def create(self, **kwargs):
            sent.update(kwargs)
            msg = type("M", (), {"content": "Klaar.", "tool_calls": None})()
            return type("R", (), {"choices": [type("C", (), {"message": msg, "finish_reason": "stop"})()],
                                  "usage": None})()

    class _Client:
        def __init__(self, **kwargs):
            self.chat = type("Chat", (), {"completions": _Completions()})()

        def close(self):
            pass

    monkeypatch.setattr(mod, "OpenAI", _Client)
    with ToolClient.in_process("persistent") as tools:
        backend = mod.OpenAICompatibleBackend(base_url="http://127.0.0.1:1/v1", api_key="x",
                                              verbose=False, tool_client=tools)
        assert backend.chat("hoi") == "Klaar."
        system = sent["messages"][0]["content"]
        server_text = tools.instructions
    offered = {t["function"]["name"]: t["function"] for t in sent["tools"]}
    server = listings["persistent"]["tools"]
    assert set(offered) == set(server)
    for name, fn in offered.items():
        assert fn["description"] == server[name]["description"]
        assert fn["parameters"] == normalise_schema(server[name]["inputSchema"])
    from llsm.instructions import chat_system_prompt
    assert system == chat_system_prompt(server_text)
    assert listings["persistent"]["instructions"] in system


def test_every_provider_takes_every_tool(server_specs):
    jsonschema = pytest.importorskip("jsonschema")
    from llsm.llm.tool_loop import to_anthropic_tools, to_openai_tools
    for spec in server_specs:
        jsonschema.Draft202012Validator.check_schema(spec.input_schema)
        assert spec.input_schema["type"] == "object"
        assert "title" not in spec.input_schema
        for arg, prop in spec.input_schema["properties"].items():
            assert "title" not in prop and "anyOf" not in prop, (spec.name, arg)
            assert prop.get("default", "") is not None, (spec.name, arg)
    assert len(to_openai_tools(server_specs)) == len(server_specs)
    assert len(to_anthropic_tools(server_specs)) == len(server_specs)
    json.dumps(to_openai_tools(server_specs))
    pytest.importorskip("google.genai")
    from llsm.llm.tool_loop import to_gemini_tools
    assert len(to_gemini_tools(server_specs)[0].function_declarations) == len(server_specs)


def test_no_route_keeps_a_tool_list_of_its_own():
    with pytest.raises(ImportError):
        importlib.import_module("llsm.llm.tools")
    src = Path(__file__).resolve().parents[2] / "src" / "llsm" / "llm"
    for path in src.glob("*_backend.py"):
        text = path.read_text(encoding="utf-8")
        assert "TOOL_DEFS" not in text and "close_scia ->" not in text, path.name


def test_claude_code_gets_its_old_prompt_and_the_state_rule():
    from llsm import instructions
    from llsm.llm.claude_code_backend import PERSISTENT_SYSTEM_PROMPT
    before = json.loads(BASELINE.read_text(encoding="utf-8"))["claude_code_persistent_system_prompt"]
    assert PERSISTENT_SYSTEM_PROMPT.replace(instructions.STATE, "") == before
    assert instructions.STATE in PERSISTENT_SYSTEM_PROMPT
    assert instructions.STATE.strip() in instructions.chat_system_prompt("x")
