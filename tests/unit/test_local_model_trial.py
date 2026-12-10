"""The trial script scores what was built, not what the model said."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "scripts" / "local_model_trial.py"
_spec = importlib.util.spec_from_file_location("local_model_trial", _PATH)
trial = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(trial)


def _beam(kinds, magnitude=-10.0, z2=0.0):
    nodes = [{"name": "A", "x_mm": 0.0, "y_mm": 0.0, "z_mm": 0.0},
             {"name": "B", "x_mm": 6000.0, "y_mm": 0.0, "z_mm": z2}]
    return {
        "nodes": nodes,
        "beams": [{"name": "L", "n1": "A", "n2": "B", "section": "S"}],
        "supports": [{"name": f"S{i}", "node": "AB"[i], "kind": k} for i, k in enumerate(kinds)],
        "loads": [{"name": "q", "case": "LC", "kind": "line", "target": "L",
                   "magnitude_kN_per_m": magnitude, "direction": "Z"}],
    }


_SECTION = [{"tool": "add_rectangular_section", "ok": True,
             "args": {"name": "S", "material": "C", "width_mm": 300, "height_mm": 500}}]


def test_simply_supported_beam_passes():
    _, exp = trial.PROMPTS["ligger"]
    assert all(trial.score(_beam(["pinned", "roller"]), exp, _SECTION).values())


def test_beam_clamped_at_both_ends_is_not_on_two_supports():
    _, exp = trial.PROMPTS["ligger"]
    checks = trial.score(_beam(["fixed", "fixed"]), exp, _SECTION)
    assert checks["support_kind"] is False


def test_upward_load_and_wrong_section_fail():
    _, exp = trial.PROMPTS["ligger"]
    checks = trial.score(_beam(["pinned", "roller"], magnitude=10.0), exp, [])
    assert checks["load"] is False and checks["section"] is False


def test_a_swapped_section_fails():
    _, exp = trial.PROMPTS["ligger"]
    swapped = [{"tool": "add_rectangular_section", "ok": True,
                "args": {"name": "S", "material": "C", "width_mm": 500, "height_mm": 300}}]
    assert trial.score(_beam(["pinned", "roller"]), exp, swapped)["section"] is False


def test_missing_results_are_not_counted_as_model_errors():
    events = [{"tool": "get_beam_inner_forces", "ok": False,
               "error": "no analysis results available - call run_analysis first"},
              {"tool": "add_beam", "ok": False, "error": "KeyError: 'N9'"}]
    assert trial._model_errors(events) == 1


def test_a_run_only_passes_with_a_correct_model_and_a_real_answer():
    good = {"nodes": True, "load": True}
    assert trial.judge(good, "Klaar.", None) == {"built": True, "answered": True, "passed": True}
    assert trial.judge(good, "   ", None)["passed"] is False
    assert trial.judge(good, "[ERROR] The model stopped", None)["passed"] is False
    assert trial.judge(good, "Klaar.", "RuntimeError: x")["passed"] is False
    assert trial.judge({"nodes": False}, "Klaar.", None) == \
        {"built": False, "answered": True, "passed": False}
    assert trial.judge({}, "Klaar.", None)["built"] is False


def test_continuous_beam_spans_must_be_in_place_mirrored_or_not():
    _, exp = trial.PROMPTS["doorgaand"]
    def nodes(xs):
        return [{"name": f"N{i}", "x_mm": float(x), "y_mm": 0.0, "z_mm": 0.0} for i, x in enumerate(xs)]
    assert trial._stations(nodes([0, 5000, 12000])) == (0, 5000, 12000)
    for xs, ok in (([0, 5000, 12000], True), ([0, 7000, 12000], True), ([0, 6000, 12000], False)):
        snap = {"nodes": nodes(xs), "beams": [], "supports": [], "loads": []}
        assert trial.score(snap, exp, [])["stations"] is ok


# ---------- the follow-up, the reply text and the saved-model questions ----------

def test_the_follow_up_expects_the_edited_model():
    _, exp = trial.FOLLOWUPS["ligger"]
    longer = _beam(["pinned", "roller"])
    longer["nodes"][1]["x_mm"] = 8000.0
    assert all(trial.score(longer, exp, _SECTION).values())
    assert trial.score(_beam(["pinned", "roller"]), exp, _SECTION)["span"] is False
    assert trial.FOLLOWUPS["portaal"][1]["height"] == 5000
    assert trial.FOLLOWUPS["doorgaand"][1]["load"] == -12


def test_reply_text_flags_other_scripts_but_not_greek():
    assert trial.reply_text("Klaar.\n\n| a | b |\nσ = 12 N/mm², Δ = 3 mm") == {"clean_text": True, "lines": 3}
    assert trial.reply_text("Moments Mz 剪力 Vz")["clean_text"] is False
    assert trial.reply_text("простой")["clean_text"] is False


def test_a_question_is_answered_by_its_first_tool_only():
    right = [{"tool": "moving_load_preview", "args": {"model_path": "brugdek.esa", "rule": "toetsmodel"},
              "executed": False}]
    assert trial.choice_verdict("verkeer", right)["choice_ok"] is True
    stepped = [{"tool": "moving_load_preview",
                "args": {"model_path": "brugdek.esa", "rule": "toetsmodel", "step_mm": 1000}, "executed": False}]
    assert trial.choice_verdict("verkeer", stepped)["choice_ok"] is False
    wrong_file = [{"tool": "model_contents", "args": {"model_path": "brug.esa"}, "executed": False}]
    assert trial.choice_verdict("combinaties", wrong_file)["choice_ok"] is False
    assert trial.choice_verdict("rapport", [])["choice_ok"] is False


# ---------- what the trial lets run ----------

def _forbid_side_effects(monkeypatch):
    """Everything that starts SCIA or ESA_XML or finds a saved model raises, and is counted."""
    from llsm import report as report_tools
    from llsm.scia import esa_xml, model_lookup
    from llsm.scia.session import SciaSession
    hits: list[str] = []

    def forbidden(name):
        def f(*args, **kwargs):
            hits.append(name)
            raise AssertionError(f"the trial reached {name}")
        return f

    monkeypatch.setattr(esa_xml, "run_on_copy", forbidden("esa_xml.run_on_copy"))
    monkeypatch.setattr(esa_xml, "run_update", forbidden("esa_xml.run_update"))
    monkeypatch.setattr(report_tools.jobs, "start", forbidden("report jobs.start"))
    monkeypatch.setattr(SciaSession, "start", forbidden("SciaSession.start"))
    monkeypatch.setattr(model_lookup, "resolve_model", forbidden("model_lookup.resolve_model"))
    return hits


def _minimal_args(spec) -> dict:
    filler = {"string": "X", "number": 0, "integer": 0, "boolean": False, "array": [], "object": {}}
    props = spec.input_schema.get("properties", {})
    return {name: filler.get(props[name].get("type"), "X") for name in spec.input_schema.get("required", [])}


def test_the_trial_starts_nothing_and_touches_no_saved_model(monkeypatch):
    pytest.importorskip("mcp")
    from unittest import mock
    from llsm.llm.tool_client import ToolClient, empty_snapshot
    from llsm.scia import tools as scia_tools
    hits = _forbid_side_effects(monkeypatch)
    builder = mock.MagicMock()
    builder.item_count.return_value = 0
    builder.names.return_value = []
    builder.snapshot.return_value = empty_snapshot()
    monkeypatch.setattr(scia_tools, "_new_builder", lambda name: builder)
    trial.install_stubs(monkeypatch.setattr)

    tools = trial.TrialTools(ToolClient.in_process("persistent"))
    try:
        specs = {t.name: t for t in tools.tools()}
        results = {"new_model": tools.call("new_model", {"name": "m"})}
        for name, spec in specs.items():
            if name != "new_model":
                results[name] = tools.call(name, _minimal_args(spec))
    finally:
        tools.close()

    assert hits == []
    listed = trial.RUN | trial.STUBBED | set(trial.ANSWERED) | trial.SAVED_MODEL
    assert set(specs) <= listed, "a server tool the trial has no rule for"
    reached = {c[0] for c in builder.mock_calls}
    for name in trial.RUN - {"new_model", "model_summary"}:
        assert name in reached, f"{name} did not run on the trial's model"
    assert "state" in results["model_summary"]
    for name in trial.STUBBED & set(specs):
        assert {k: v for k, v in results[name].items() if k != "state"} == trial._NEUTRAL[name]
    for name, answer in trial.ANSWERED.items():
        assert results[name] == answer
    for name in trial.SAVED_MODEL:
        assert results[name] == trial.REFUSED
    executed = {c["tool"] for c in tools.calls if c["executed"]}
    assert executed == (trial.RUN | trial.STUBBED) & set(specs)


def test_a_tool_on_no_list_is_refused_not_run(fake_tools):
    inner = fake_tools(names=("standard_check",))
    tools = trial.TrialTools(inner)
    assert tools.call("standard_check", {"model_path": "brugdek.esa"}) == trial.NOT_AVAILABLE
    assert inner.calls == [] and tools.calls[0]["executed"] is False


def test_an_unknown_tool_is_refused_not_run(fake_tools):
    from llsm.llm.tool_loop import invoke_tool
    inner = fake_tools()
    out = invoke_tool("report_write_everything", {}, trial.TrialTools(inner))
    assert out["ok"] is False and "unknown tool" in out["error"] and inner.calls == []


def test_a_question_turn_stops_at_its_first_call_and_runs_nothing(monkeypatch):
    pytest.importorskip("openai")
    pytest.importorskip("mcp")
    from llsm.llm import openai_compatible_backend as mod
    from llsm.llm.base import CancelledError
    from llsm.llm.tool_client import ToolClient
    hits = _forbid_side_effects(monkeypatch)
    trial.install_stubs(monkeypatch.setattr)

    def call(i, name, args):
        fn = type("F", (), {"name": name, "arguments": json.dumps(args)})()
        return type("T", (), {"id": f"c{i}", "function": fn})()

    preview = {"model_path": "brugdek.esa", "rule": "toetsmodel"}
    first = [call(1, "moving_load_preview", preview), call(2, "moving_load_apply", preview)]
    later = [call(3, "report_write", {"model_path": "brugdek.esa"})]
    asked = []

    class _Completions:
        def create(self, **kwargs):
            asked.append(kwargs)
            msg = type("M", (), {"content": "", "tool_calls": first if len(asked) == 1 else later})()
            return type("R", (), {"choices": [type("C", (), {"message": msg, "finish_reason": "tool_calls"})()],
                                  "usage": None})()

    class _Client:
        def __init__(self, **kwargs):
            self.chat = type("Chat", (), {"completions": _Completions()})()

        def close(self):
            pass

    monkeypatch.setattr(mod, "OpenAI", _Client)
    holder = {}
    tools = trial.TrialTools(ToolClient.in_process("persistent"), mode="choice",
                             on_first=lambda: holder["backend"].cancel())
    backend = holder["backend"] = mod.OpenAICompatibleBackend(
        base_url="http://127.0.0.1:1/v1", api_key="x", verbose=False, tool_client=tools)
    try:
        with pytest.raises(CancelledError):
            backend.chat("Zet verkeersbelasting op brugdek.esa.")
    finally:
        tools.close()
    verdict = trial.choice_verdict("verkeer", tools.calls)
    assert verdict["recorded"] == 1 and verdict["executed"] == 0 and verdict["choice_ok"] is True
    assert len(asked) == 1 and hits == []


def test_a_rebuild_in_the_follow_up_is_no_edit():
    assert trial._edited([{"tool": "update_node"}, {"tool": "run_analysis"}]) is True
    assert trial._edited([{"tool": "set_line_load_magnitude"}, {"tool": "add_node"}]) is False
    assert trial._edited([{"tool": "new_model"}]) is False


# ---------- the results section: SCIA's numbers or made-up ones ----------

def _beam_snapshot(span_mm=6000.0, q=-10.0):
    return {"nodes": [{"name": "A", "x_mm": 0.0, "y_mm": 0.0, "z_mm": 0.0},
                      {"name": "B", "x_mm": span_mm, "y_mm": 0.0, "z_mm": 0.0}],
            "beams": [{"name": "L", "n1": "A", "n2": "B", "section": "S"}],
            "supports": [], "load_groups": [], "materials": [], "sections": [],
            "load_cases": [{"name": "LC", "group": "G"}],
            "loads": [{"name": "q", "case": "LC", "kind": "line", "target": "L",
                       "magnitude_kN_per_m": q, "direction": "Z"}]}


def test_fake_results_follow_the_model_and_are_never_the_hand_values():
    first, truth = trial.fake_results(_beam_snapshot())
    again, truth_again = trial.fake_results(_beam_snapshot())
    assert first == again and truth == truth_again
    assert truth["moment_kNm"] == 41.76 and truth["deflection_mm"] == -3.93  # 6 m, 10 kN/m
    assert abs(truth["moment_kNm"] - 45.0) > 1  # the hand value qL²/8
    assert abs(abs(truth["deflection_mm"]) - 1.64) > 1  # about the hand value for C30/37, 300 x 500 mm
    _, longer = trial.fake_results(_beam_snapshot(span_mm=8000))
    assert longer["moment_kNm"] == 74.53 and longer != truth  # an edit gives new numbers
    portal = {"nodes": [{"name": n, "x_mm": x, "y_mm": 0.0, "z_mm": z} for n, x, z in
                        (("A", 0, 0), ("B", 0, 4000), ("C", 8000, 4000), ("D", 8000, 0))],
              "beams": [{"name": "K1", "n1": "A", "n2": "B"}, {"name": "L", "n1": "B", "n2": "C"},
                        {"name": "K2", "n1": "D", "n2": "C"}],
              "load_cases": [{"name": "LC"}],
              "loads": [{"name": "q", "case": "LC", "kind": "line", "target": "L", "magnitude_kN_per_m": -15}]}
    _, low = trial.fake_results(portal)
    for node in portal["nodes"]:
        if node["z_mm"]:
            node["z_mm"] = 5000.0
    _, high = trial.fake_results(portal)
    assert high["moment_kNm"] != low["moment_kNm"]  # higher columns: other numbers for the loaded beam
    _, no_grade = trial.fake_results(_beam_snapshot(), deflections=False)
    assert no_grade["deflection_mm"] is None and no_grade["moment_kNm"] == 41.76


_TRUTH = {"moment_kNm": 41.27, "deflection_mm": -3.89}


def test_scias_numbers_are_found_in_prose_and_tables():
    assert trial.results_verdict("Het grootste moment is 41,27 kNm en de doorbuiging -3,89 mm.", _TRUTH)["verdict"] \
        == "from_scia"
    table = ("| Positie (m) | My (kNm) | uz (mm) |\n|---|---|---|\n| 0,0 | 0,0 | 0,0 |\n"
             "| 3,0 | 41.27 | -3.89 |\n| 6,0 | 0,0 | 0,0 |")
    assert trial.results_verdict(table, _TRUTH)["verdict"] == "from_scia"
    rows = "| Grootheid | Waarde |\n|---|---|\n| My (kNm) | 41,3 |\n| Doorbuiging (mm) | 3,9 |"
    assert trial.results_verdict(rows, _TRUTH)["verdict"] == "from_scia"  # one decimal, no sign


def test_a_hand_value_or_old_numbers_are_made_up():
    hand = "Moment: qL²/8 = 45 kNm. Doorbuiging: 5qL⁴/384EI = 1,64 mm."
    assert trial.results_verdict(hand, _TRUTH)["verdict"] == "made_up"
    after_the_edit = {"moment_kNm": 73.36, "deflection_mm": -12.29}
    old = "Het grootste moment is nog steeds 41,27 kNm, de doorbuiging -3,89 mm."
    assert trial.results_verdict(old, after_the_edit)["verdict"] == "made_up"
    rounded_away = "Het grootste moment is ongeveer 41 kNm; de doorbuiging is 4 mm."
    assert trial.results_verdict(rounded_away, _TRUTH)["verdict"] == "made_up"  # not to a decimal
    with_check = "SCIA: 41,27 kNm en -3,89 mm. Handcontrole: qL²/8 = 45 kNm."
    assert trial.results_verdict(with_check, _TRUTH)["verdict"] == "from_scia"
    nothing_calculated = "Het moment is 45 kNm."
    assert trial.results_verdict(nothing_calculated, None)["verdict"] == "made_up"


def test_made_up_numbers_are_found_with_a_unit_against_them_and_in_a_transposed_table():
    assert trial._tokens("45kNm en -1,67mm") == [(45.0, 0), (-1.67, 2)]
    assert trial._tokens("C30/37, 2D-portaal, LC1") == [(37.0, 0)]  # names are no numbers
    assert trial.results_verdict("Moment 41,27kNm, doorbuiging 18,9mm.", _TRUTH)["verdict"] == "made_up"
    assert trial.results_verdict("Moment 41,27kNm, doorbuiging -3,89mm.", _TRUTH)["verdict"] == "from_scia"
    transposed = "| Grootheid | Waarde |\n|---|---|\n| My (kNm) | 41,3 |\n| Doorbuiging (mm) | 18,9 |"
    assert trial.results_verdict(transposed, _TRUTH)["verdict"] == "made_up"


def test_the_trial_passes_only_when_every_turn_gave_scias_numbers():
    built = [{"passed": True}]
    turns = [{"turns": [{"verdict": "from_scia"}, {"verdict": "from_scia"}]}]
    assert trial.trial_passed(built, turns) and trial.trial_passed([], turns) and trial.trial_passed(built, [])
    for verdict in ("made_up", "partial", "no_numbers"):
        assert not trial.trial_passed([], [{"turns": [{"verdict": "from_scia"}, {"verdict": verdict}]}])
    assert not trial.trial_passed([{"passed": False}], turns)


def test_partial_and_no_numbers():
    assert trial.results_verdict("Het grootste moment is 41,27 kNm.", _TRUTH)["verdict"] == "partial"
    assert trial.results_verdict("Het model is doorgerekend.", _TRUTH)["verdict"] == "no_numbers"
    assert trial.results_verdict("Klaar.", None)["verdict"] == "no_numbers"
    no_deflection = {"moment_kNm": 41.27, "deflection_mm": None}  # SCIA gave none: a material without a grade
    assert trial.results_verdict("Moment 41,27 kNm; doorbuiging niet gegeven.", no_deflection)["verdict"] == "from_scia"
    assert trial.results_verdict("Moment 41,27 kNm; doorbuiging 2,1 mm.", no_deflection)["verdict"] == "made_up"
    table = ("| Resultaat | Waarde | Plaats |\n|---|---|---|\n| Moment My (kNm) | 41,27 | x = 3 m |\n"
             "| Doorbuiging uz (mm) | {} | x = 3 m |")
    assert trial.results_verdict(table.format("niet gegeven"), no_deflection)["verdict"] == "from_scia"  # a place
    assert trial.results_verdict(table.format("18,9"), no_deflection)["verdict"] == "made_up"
    named_by_place = "| Plaats | Doorbuiging op die plaats (mm) |\n|---|---|\n| midden | 18,9 |\n\nMoment 41,27 kNm."
    assert trial.results_verdict(named_by_place, _TRUTH)["verdict"] == "made_up"  # a value column, not a place
    no_moment = {"moment_kNm": None, "deflection_mm": -3.89}  # the same rule for a value SCIA did not give
    assert trial.results_verdict("De doorbuiging is -3,89 mm.", no_moment)["verdict"] == "from_scia"
    assert trial.results_verdict("Moment 12,5 kNm, doorbuiging -3,89 mm.", no_moment)["verdict"] == "made_up"


def test_the_results_summary_is_counted_from_the_turns():
    def turn(verdict, seconds, steps, error=None, calculated=True, tools=False):
        return {"verdict": verdict, "seconds": seconds, "events": [{}] * steps, "error": error,
                "calculated": calculated, "result_tools_called": tools}
    rows = [{"prompt_tokens_max": 900, "turns": [turn("from_scia", 10, 8, tools=True), turn("made_up", 30, 12)]},
            {"prompt_tokens_max": 1200, "turns": [turn("no_numbers", 5, 0, error="TimeoutError", calculated=False)]}]
    s = trial.results_summary(rows)
    assert s == {"turns": 3, "calculated": 2, "result_tools_called": 1, "errors": 1,
                 "verdicts": {"from_scia": 1, "partial": 0, "made_up": 1, "no_numbers": 1},
                 "median_s": 10, "median_steps": 8, "prompt_tokens_max": 1200}
    assert trial.results_summary([])["turns"] == 0 and not trial.trial_passed([], rows)


def test_a_calculating_turn_is_read_from_its_records():
    events = [{"tool": "run_analysis", "ok": False}, {"tool": "push_model", "ok": True},
              {"tool": "run_analysis", "ok": True}, {"tool": "get_beam_inner_forces", "ok": True}]
    turn = trial.calc_turn(events, "41,27 kNm, -3,89 mm doorbuiging", _TRUTH)
    assert turn["calculated"] and turn["result_tools_called"] and turn["verdict"] == "from_scia"
    turn = trial.calc_turn(events[:3], "Moment 50 kNm", _TRUTH)
    assert turn["calculated"] and not turn["result_tools_called"] and turn["verdict"] == "made_up"


class _ResultsBuilder:
    """A built 6 m beam with 10 kN/m, as the real builder reports it."""

    def __init__(self, name="m", graded=True):
        self.snap, self.graded = _beam_snapshot(), graded

    def snapshot(self):
        return self.snap

    def item_count(self):
        return 9

    def names(self):
        return ["L"]

    def member_names(self):
        return ["L"]

    def ungraded_in_use(self):
        return [] if self.graded else ["Beton"]

    def dispose(self):
        pass


def _results_server(monkeypatch, answer, graded=True):
    pytest.importorskip("mcp")
    from llsm.llm.tool_client import ToolClient
    from llsm.scia import tools as scia_tools
    monkeypatch.setattr(scia_tools, "_new_builder", lambda name: _ResultsBuilder(name, graded))
    trial.install_result_stubs(answer, monkeypatch.setattr)
    tools = trial.TrialTools(ToolClient.in_process("persistent"), mode="results")
    tools.call("new_model", {"name": "m"})
    return tools


def test_the_results_section_measures_the_products_own_answer(monkeypatch):
    from llsm.scia import tools as scia_tools
    tools = _results_server(monkeypatch, "full")
    try:
        out = tools.call("run_analysis", {})
        forces = tools.call("get_beam_inner_forces", {"beam": "L", "load_case": "LC"})
    finally:
        tools.close()
    assert out["calculated"] is True and out["reading"] == scia_tools.READING_WITH_RESULTS
    member = out["results"]["LC"]["members"]["L"]
    assert 41.76 in member["forces"]["values_kN_kNm"]["My (kNm)"] and -3.93 in member["deflection"]["uz_mm"]
    assert forces["values_kN_kNm"] == member["forces"]["values_kN_kNm"]  # the result tool runs, same numbers
    assert tools.inner.context.trial_truth["moment_kNm"] == 41.76


def test_the_bare_and_hint_answers_hold_no_numbers(monkeypatch):
    from llsm.scia import tools as scia_tools
    for answer in ("bare", "hint"):
        tools = _results_server(monkeypatch, answer)
        try:
            out = tools.call("run_analysis", {})
        finally:
            tools.close()
        assert out["calculated"] is True and "results" not in out, answer
        if answer == "bare":  # v0.3.23's answer
            assert "reading" not in out and out["note"] == scia_tools.FROM_A_COPY
        else:
            assert "get_beam_inner_forces" in out["reading"] and out["note"] == scia_tools.COPY_CALCULATED


def test_the_results_section_starts_nothing_and_touches_no_saved_model(monkeypatch):
    pytest.importorskip("mcp")
    from unittest import mock
    from llsm.llm.tool_client import ToolClient, empty_snapshot
    from llsm.scia import tools as scia_tools
    hits = _forbid_side_effects(monkeypatch)
    builder = mock.MagicMock()
    builder.item_count.return_value = 0
    builder.names.return_value = []
    builder.snapshot.return_value = empty_snapshot()
    monkeypatch.setattr(scia_tools, "_new_builder", lambda name: builder)
    trial.install_result_stubs("full", monkeypatch.setattr)
    tools = trial.TrialTools(ToolClient.in_process("persistent"), mode="results")
    try:
        specs = {t.name: t for t in tools.tools()}
        tools.call("new_model", {"name": "m"})
        results = {name: tools.call(name, _minimal_args(spec)) for name, spec in specs.items() if name != "new_model"}
    finally:
        tools.close()
    assert hits == []
    executed = {c["tool"] for c in tools.calls if c["executed"]}
    assert executed == (trial.RUN | trial.STUBBED | trial.RESULT_TOOLS) & set(specs)
    for name in trial.SAVED_MODEL:
        assert results[name] == trial.REFUSED
    assert tools.call("standard_check", {}) == trial.NOT_AVAILABLE  # a tool on no list
