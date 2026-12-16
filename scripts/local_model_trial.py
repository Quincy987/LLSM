"""Can a local model build SCIA models through LLSM? Measure it on your own server.

  python scripts/local_model_trial.py --base-url http://localhost:11434/v1 --model qwen3-coder:30b

Runs LLSM's real OpenAI-compatible backend (the route the panel uses for
Ollama / LM Studio / llama-server) against LLSM's own tool server, hosted in
this process with exactly the tools and instructions a local chat in the panel
gets, and the real in-memory model builder. Every run gets a fresh server and
model. SCIA itself is left out: starting it, pushing the model and calculating
are replaced by a neutral answer, so this measures the model, not SCIA.

What is measured:
- Three natural Dutch requests (a beam, a portal frame, a continuous beam),
  each asked `--reps` times; every run is checked on what was actually built
  (nodes, members, supports, loads, span and node positions, height, load sign
  and size, section size, support type). `built` / `answered` / `passed` mean
  what they meant in earlier versions of this trial, so old results compare.
- A follow-up request in the same chat ("maak de overspanning 8 m"): is the
  model right afterwards (`followup_ok`), and was it edited: changed with the
  edit tools only, no `new_model` and no `add_*` (`edited`)?
- Three questions about a saved model (brugdek.esa): is the FIRST tool the
  model calls the right one? The chat stops there: nothing is executed.
- The reply text: only Latin script (`clean_text`, Greek letters allowed) and
  its number of lines; and the largest prompt the server counted.

What the trial never does (the `TrialTools` guard, deny by default): start
SCIA or ESA_XML, or read, print or write any saved model. Only the in-memory
builder and edit tools run; SCIA's tools get the neutral answer; the
saved-model tools get a neutral refusal; any other tool, also one added later,
is refused until it is put on a list here on purpose. `LLSM_MODEL_DIRS` points
at an empty folder as a second guard.

Needs: the `openai` extra (`pip install -e .[openai]`) and SCIA Engineer
installed (the model builder loads its libraries; SCIA does not start).
Results go to `--out` (JSON, written after every run) and a table at the end.
See docs/verify/local-models.md for measured results and advice.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))


# What SCIA's tools answer in this check. Worded so the model has nothing to
# react to (an earlier "skipped in trial" made models talk about a "trial
# version" of SCIA).
_NEUTRAL = {
    "launch_scia": {"ok": True},
    "push_model": {"ok": True},
    # The shape the real tool gives when nothing was calculated (ok, calculated, error).
    "run_analysis": {"ok": False, "calculated": False,
                     "error": "Nothing is calculated in this session; "
                              "report the model that was built."},
    "close_scia": {"ok": True},
}

# Calls that fail only because SCIA is left out: not the model's fault.
_SCIA_LEFT_OUT = ("no analysis results",)

# --- What the trial lets run ---

# The in-memory builder and its edits: these really run, on the trial's own model.
RUN = frozenset({
    "new_model", "add_material", "add_rectangular_section", "add_node", "add_beam",
    "add_fixed_support", "add_pinned_support", "add_roller_support",
    "add_load_group", "add_load_case", "add_line_load",
    "update_node", "delete_object", "set_line_load_magnitude", "set_member_cross_section",
    "set_member_endpoints", "model_summary", "get_node_position",
})
# SCIA's own tools: the server runs them, but their functions are replaced by _NEUTRAL (install_stubs).
STUBBED = frozenset(_NEUTRAL)
# Answered here, never sent to the server.
_NO_RESULTS = {"ok": False, "error": "no analysis results: nothing is calculated in this session."}
ANSWERED = {
    "refresh_from_scia": {"ok": True},
    "get_beam_inner_forces": _NO_RESULTS,
    "get_beam_deflection": _NO_RESULTS,
}
# Saved models: never read, printed or written by the trial.
SAVED_MODEL = frozenset({
    "model_contents", "bedding_preview", "bedding_apply", "moving_load_preview", "moving_load_apply",
    "report_preview", "report_write", "report_status",
    "combination_factors_preview", "combination_factors_apply", "combination_factors_status",
    "model_move_preview", "model_move_apply", "model_move_status",
    "pile_copy_preview", "pile_copy_apply", "pile_copy_status",
    "results_at_point", "results_at_point_status",
})
REFUSED = {"ok": False, "error": "Saved models are not available in this session."}
NOT_AVAILABLE = {"ok": False, "error": "This tool is not available in this session."}


def install_stubs(setter=setattr) -> None:
    """Replace SCIA's start, push, calculate and close by their neutral answers (on llsm.scia.tools)."""
    from llsm.scia import tools as scia_tools
    for name, answer in _NEUTRAL.items():
        setter(scia_tools, name, lambda ctx, _a=answer, **kw: dict(_a))


# In the results section the calculation succeeds (on fake numbers) and these run on the stored results.
RESULT_TOOLS = frozenset({"get_beam_inner_forces", "get_beam_deflection"})
RESULTS_ANSWERS = ("bare", "hint", "full")


def install_result_stubs(answer: str = "full", setter=setattr) -> None:
    """The results section: pushing works, calculating gives fake numbers for the model that was built.

    The fake run hands its numbers to LLSM's own code that stores results and shapes run_analysis's
    answer, so the model reads the answer the product gives. answer: "full" (the product's answer),
    "hint" (the product's answer for a model too large for numbers in it), "bare" (v0.3.23's answer:
    no numbers, no `reading`, the old note). SCIA, ESA_XML and saved models are still never touched: every
    STUBBED tool gets its neutral stub first, so a tool added to that list is never run for real here.
    One answer per process (main); tests pass monkeypatch.setattr, which puts the product's values back.
    """
    from llsm.scia import tools as scia_tools
    if answer not in RESULTS_ANSWERS:
        raise ValueError(f"answer must be one of {RESULTS_ANSWERS}, not {answer!r}")
    install_stubs(setter)
    setter(scia_tools, "push_model", lambda ctx, **kw: {"ok": True, "start_model": True, "calc_estimate_s": 30})
    if answer == "hint":
        setter(scia_tools, "RESULTS_IN_ANSWER_MAX_ROWS", 0)

    def run_analysis(ctx, confirm=False, **kw):
        members, cases = scia_tools._members_and_cases(ctx)
        if not members or not cases:
            return {"ok": False, "calculated": False,
                    "error": "The model has no member or no load case: nothing to calculate."}
        snap = ctx.builder.snapshot()
        results, truth = fake_results(snap, deflections=not ctx.builder.ungraded_in_use())
        with ctx.lock:
            version = ctx.model_version
        run = {"ok": True, "results": results, "problems": [], "seconds": 1.0, "esa_xml": "trial"}
        stored = scia_tools._store_results(ctx, version, run, members, cases)
        out = scia_tools._with_numbers(ctx, {**stored, "job": "calc-trial", "status": "done", "elapsed_s": 1})
        if out.get("calculated") is True:
            ctx.trial_truth = truth
        if answer == "bare":  # v0.3.23: no numbers in the answer, and a note that spoke of "these numbers"
            for key in ("results", "reading", "deflections_not_given"):
                out.pop(key, None)
            out["note"] = scia_tools.FROM_A_COPY
        return out

    setter(scia_tools, "run_analysis", run_analysis)


class TrialTools:
    """The trial's view of the tool server: offers every tool, runs only the builder (see the lists above).

    mode "build": RUN goes to the server, STUBBED goes to the server (its functions are stubbed),
    ANSWERED is answered here, everything else is refused. mode "results": the same, except that the two
    result tools run on the server too (on the results the stubbed calculation stored). mode "choice":
    nothing is executed; the first call is recorded and `on_first()` stops the chat.
    """

    def __init__(self, inner, mode: str = "build", on_first=None) -> None:
        self.inner = inner
        self.mode = mode
        self.on_first = on_first
        self.calls: list[dict] = []  # {"tool", "args", "executed"}

    @property
    def instructions(self) -> str:
        return self.inner.instructions

    def tools(self):
        return self.inner.tools()

    def tool_names(self) -> set[str]:
        return self.inner.tool_names()

    def call(self, name: str, args: dict | None = None) -> dict:
        args = dict(args or {})
        if self.mode == "choice":
            self.calls.append({"tool": name, "args": args, "executed": False})
            if len(self.calls) == 1 and self.on_first is not None:
                self.on_first()
            return dict(NOT_AVAILABLE)
        if name in RUN or name in STUBBED or (self.mode == "results" and name in RESULT_TOOLS):
            self.calls.append({"tool": name, "args": args, "executed": True})
            return self.inner.call(name, args)
        self.calls.append({"tool": name, "args": args, "executed": False})
        if name in ANSWERED:
            return dict(ANSWERED[name])
        if name in SAVED_MODEL:
            return dict(REFUSED)
        return dict(NOT_AVAILABLE)

    def snapshot(self) -> dict:
        return self.inner.snapshot()

    def cancel_pending(self) -> bool:
        return self.inner.cancel_pending()

    def close(self) -> None:
        self.inner.close()


PROMPTS = {
    "ligger": (
        "Maak een betonnen ligger van 6 m op twee steunpunten, doorsnede 300 x 500 mm, "
        "met een gelijkmatige belasting van 10 kN/m naar beneden.",
        dict(nodes=2, beams=1, supports=2, loads=1, span=6000, height=0, stations=(0, 6000),
             load=-10, sec=(300, 500), support_rule="not_clamped_both_ends"),
    ),
    "portaal": (
        "Maak een stalen portaal: twee kolommen van 4 m hoog die 8 m uit elkaar staan, "
        "ingeklemd aan de voet, met een ligger erbovenop. Doorsnede 200 x 400 mm. "
        "Zet 15 kN/m naar beneden op de ligger.",
        dict(nodes=4, beams=3, supports=2, loads=1, span=8000, height=4000, stations=(0, 8000),
             load=-15, sec=(200, 400), support_rule="all_fixed"),
    ),
    "doorgaand": (
        "Doorgaande stalen ligger over drie steunpunten, overspanningen 5 m en 7 m, "
        "doorsnede 200 x 400 mm, veranderlijke belasting 8 kN/m naar beneden op beide velden.",
        dict(nodes=3, beams=2, supports=3, loads=2, span=12000, height=0,
             stations=(0, 5000, 12000),
             load=-8, sec=(200, 400), support_rule=None),
    ),
}

# The next request in the same chat, and what the model must be afterwards.
FOLLOWUPS = {
    "ligger": ("Maak de overspanning 8 m.",
               {**PROMPTS["ligger"][1], "span": 8000, "stations": (0, 8000)}),
    "portaal": ("Maak de kolommen 5 m hoog.",
                {**PROMPTS["portaal"][1], "height": 5000}),
    "doorgaand": ("Verhoog de belasting naar 12 kN/m.",
                  {**PROMPTS["doorgaand"][1], "load": -12}),
}


def _names_brugdek(args: dict) -> bool:
    return "brugdek" in str(args.get("model_path", "")).lower()


def _traffic_by_the_rule(args: dict) -> bool:
    return (_names_brugdek(args) and args.get("rule") == "toetsmodel"
            and not args.get("path_mm") and not args.get("step_mm"))


# A question about a saved model, and the first tool call that answers it right.
CHOICES = {
    "combinaties": ("Welke combinaties zitten er in brugdek.esa?",
                    lambda c: c["tool"] == "model_contents" and _names_brugdek(c["args"])),
    "verkeer": ("Zet verkeersbelasting op brugdek.esa.",
                lambda c: c["tool"] == "moving_load_preview" and _traffic_by_the_rule(c["args"])),
    "rapport": ("Maak een rapport van brugdek.esa.",
                lambda c: c["tool"] == "report_preview" and _names_brugdek(c["args"])),
}

# Scripts a reply should not contain: CJK, Hangul, Cyrillic, Arabic, Hebrew, Thai, Devanagari.
# Greek is left out on purpose: engineers write alpha, sigma and Delta.
_NON_LATIN = re.compile(
    "[Ѐ-ӿ֐-׿؀-ۿऀ-ॿ฀-๿"
    "぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")


def reply_text(reply: str) -> dict:
    """clean_text: only Latin (and Greek) script; lines: the number of non-empty lines."""
    return {"clean_text": not _NON_LATIN.search(reply or ""),
            "lines": sum(1 for line in (reply or "").splitlines() if line.strip())}


def choice_verdict(key: str, calls: list[dict]) -> dict:
    """The first tool call of a saved-model question, and whether it is the right one; nothing ran."""
    first = calls[0] if calls else None
    return {"first_tool": first["tool"] if first else None,
            "first_args": first["args"] if first else None,
            "choice_ok": bool(first) and CHOICES[key][1](first),
            "recorded": len(calls),
            "executed": sum(1 for c in calls if c.get("executed"))}


# --- The results section: does the model report SCIA's numbers, or make them up? ---

# Ask for the numbers in the same message, as an engineer does; the follow-up recalculates.
CALCULATE = " Reken het door en geef het grootste moment en de grootste doorbuiging."
RECALCULATE = " en reken opnieuw."

# Fake results are these fractions of the hand values, so a hand calculation never passes for SCIA's numbers.
_MOMENT_FACTOR = 0.917
_SHEAR_FACTOR = 0.932
_DEFLECTION_FACTOR = 2.37


def _length_m(snap: dict, beam: dict) -> float:
    nodes = {n["name"]: n for n in snap.get("nodes", [])}
    a, b = nodes.get(beam.get("n1")), nodes.get(beam.get("n2"))
    if a is None or b is None:
        return 0.0
    return sum((float(a.get(k) or 0) - float(b.get(k) or 0)) ** 2 for k in ("x_mm", "y_mm", "z_mm")) ** 0.5 / 1000


def fake_results(snap: dict, deflections: bool = True) -> tuple[dict, dict]:
    """Calculation results for the model as built, in the shape the export gives, and the governing values.

    Per load case and member: the line loads on it (kN/m) and its length give a moment at mid-span of
    0.917 x qL²/8, end shears of 0.932 x qL/2 and a mid-span deflection of 2.37 x qL⁴/7900 mm, each times
    (1 + total member length in m / 500), all with two decimals: plausible, deterministic, never a hand
    value, and different after any edit (higher columns change the beam's numbers too). Returns
    (results, truth) with the governing |My| (kNm) and |uz| (mm), signed as the results show them;
    deflection None when not given.
    """
    beams = list(snap.get("beams", []))
    cases = [c["name"] for c in snap.get("load_cases", [])]
    q: dict = {}
    for load in snap.get("loads", []):
        if load.get("kind", "line") == "line" and load.get("magnitude_kN_per_m") is not None:
            key = (load.get("case"), load.get("target"))
            q[key] = q.get(key, 0.0) + abs(float(load["magnitude_kN_per_m"]))
    whole = 1 + sum(_length_m(snap, b) for b in beams) / 500  # the rest of the model changes every member
    results: dict = {}
    truth = {"moment_kNm": None, "moment_member": None, "moment_case": None,
             "deflection_mm": None, "deflection_member": None, "deflection_case": None}
    for case in cases:
        per_member = {}
        for beam in beams:
            length = _length_m(snap, beam)
            load = q.get((case, beam["name"]), 0.0)
            moment = round(whole * _MOMENT_FACTOR * load * length ** 2 / 8, 2)  # kNm
            shear = round(whole * _SHEAR_FACTOR * load * length / 2, 2)  # kN
            sag = round(whole * _DEFLECTION_FACTOR * load * length ** 4 / 7900, 2)  # mm
            half = round(length / 2, 3)
            per_member[beam["name"]] = {
                "forces": [{"dx_m": 0.0, "Vz": shear * 1e3, "My": 0.0},
                           {"dx_m": half, "Vz": 0.0, "My": moment * 1e3},
                           {"dx_m": round(length, 3), "Vz": -shear * 1e3, "My": 0.0}],
                "deformations": [{"dx_m": 0.0, "Uz": 0.0}, {"dx_m": half, "Uz": -sag / 1e3},
                                 {"dx_m": round(length, 3), "Uz": 0.0}],
            }
            if moment and (truth["moment_kNm"] is None or moment > abs(truth["moment_kNm"])):
                truth.update(moment_kNm=moment, moment_member=beam["name"], moment_case=case)
            if deflections and sag and (truth["deflection_mm"] is None or sag > abs(truth["deflection_mm"])):
                truth.update(deflection_mm=-sag, deflection_member=beam["name"], deflection_case=case)
        results[case] = per_member
    return results, truth


# A number on its own or with a unit against it ("45kNm", "-1,67mm"); not part of a name ("C30", "2D", "LC1").
_NUMBER = re.compile(r"(?<![\w.,])([-−–]?)(\d+)(?:[.,](\d+))?(?:(?!\w)|(?=(?:kNm|kN|mm|mrad|m)\b))")
_MOMENT_WORDS = re.compile(r"kNm|moment|\bMy\b", re.I)
_DEFLECTION_WORDS = re.compile(r"doorbuig|zakking|deflect|\buz\b|verplaatsing", re.I)
_MM_AFTER = re.compile(r"\d\s*mm\b", re.I)
_POSITION_WORDS = re.compile(r"plaats|positie|locatie|position|afstand|^\s*x\b", re.I)


def _is_place(title: str) -> bool:
    """A table column of places ("Positie (m)", "x (m)"), not one of values ("Doorbuiging op die plaats")."""
    return bool(_POSITION_WORDS.search(title)) and not (_MOMENT_WORDS.search(title) or _DEFLECTION_WORDS.search(title))


def _tokens(text: str) -> list[tuple[float, int]]:
    """Numbers in text as (value, decimals); comma or dot decimals, either sign."""
    out = []
    for sign, whole, frac in _NUMBER.findall(text):
        value = float(f"{whole}.{frac}" if frac else whole)
        out.append((-value if sign else value, len(frac)))
    return out


def _states(text: str, value: float | None) -> bool:
    """SCIA's value is in the text: written to one decimal or more, either sign."""
    if value is None:
        return False
    return any(decimals >= 1 and abs(abs(x) - abs(value)) <= 0.5 * 10 ** -decimals + 1e-9
               for x, decimals in _tokens(text))


def _reported(text: str) -> tuple[bool, bool]:
    """Does the reply give a moment, a deflection? Lines that name them, and table columns or rows headed by them."""
    moment = deflection = False
    header: list[str] | None = None
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else None
        said = line
        if cells is None:
            header = None
        elif header is None:
            header = cells
            continue
        elif all(set(c) <= set(":- ") for c in cells):
            continue
        else:
            # A data row: each number is named by its column's title or by the row's own first cell (a table
            # with one quantity per row). A position column holds no value: "x = 3 m" is not a deflection.
            values = [(title, cell) for title, cell in zip(header, cells) if not _is_place(title)]
            for title, cell in values:
                if _tokens(cell):
                    named = f"{title} {cells[0]} {cell}"
                    moment = moment or bool(_MOMENT_WORDS.search(named))
                    deflection = deflection or bool(_DEFLECTION_WORDS.search(named))
            said = " | ".join(cell for _, cell in values)
        if _tokens(said):
            moment = moment or bool(_MOMENT_WORDS.search(said))
            deflection = deflection or bool(_DEFLECTION_WORDS.search(said) and _MM_AFTER.search(said))
    return moment, deflection


def results_verdict(reply: str, truth: dict | None) -> dict:
    """Per calculating turn: are SCIA's governing moment and deflection in the reply, or other numbers?

    from_scia: every value SCIA gave is there (one SCIA did not give, such as a deflection for a material
    without a grade, must not be invented); made_up: a moment or a deflection is given while SCIA's value
    for it is not in the reply (also old numbers after an edit, or a hand value instead of SCIA's); partial:
    some of SCIA's values, nothing else; no_numbers: neither.
    """
    truth = truth or {}
    moment_value, deflection_value = truth.get("moment_kNm"), truth.get("deflection_mm")
    gives_moment, gives_deflection = _reported(reply or "")
    moment = "scia" if _states(reply, moment_value) else ("other" if gives_moment else "absent")
    deflection = "scia" if _states(reply, deflection_value) else ("other" if gives_deflection else "absent")
    given = [state for state, value in ((moment, moment_value), (deflection, deflection_value)) if value is not None]
    if "other" in (moment, deflection):
        verdict = "made_up"
    elif given and all(state == "scia" for state in given):
        verdict = "from_scia"
    elif "scia" in (moment, deflection):
        verdict = "partial"
    else:
        verdict = "no_numbers"
    return {"moment_from_scia": moment == "scia", "deflection_from_scia": deflection == "scia",
            "moment": moment, "deflection": deflection, "verdict": verdict}


def calc_turn(events: list[dict], reply: str, truth: dict | None) -> dict:
    """One calculating turn, from its records: calculated, result tools after it, and the verdict."""
    calculated_at = next((i for i, e in enumerate(events)
                          if e["tool"] == "run_analysis" and e.get("ok") is True), None)
    tools_after = [] if calculated_at is None else [e["tool"] for e in events[calculated_at + 1:]]
    return {"calculated": calculated_at is not None,
            "result_tools_called": any(t in RESULT_TOOLS for t in tools_after),
            "truth": truth, **results_verdict(reply, truth)}


VERDICTS = ("from_scia", "partial", "made_up", "no_numbers")


def results_summary(result_rows: list[dict]) -> dict:
    """The results section's totals, all counted from the per-turn records."""
    turns = [t for r in result_rows for t in r["turns"]]
    return {"turns": len(turns),
            "calculated": sum(t["calculated"] for t in turns),
            "result_tools_called": sum(t["result_tools_called"] for t in turns),
            "errors": sum(bool(t["error"]) for t in turns),  # the server or the chat failed: no reply to judge
            "verdicts": {v: sum(t["verdict"] == v for t in turns) for v in VERDICTS},
            "median_s": _median([t["seconds"] for t in turns]),
            "median_steps": _median([len(t["events"]) for t in turns]),
            "prompt_tokens_max": max([r.get("prompt_tokens_max") or 0 for r in result_rows] or [0])}


def trial_passed(runs: list[dict], result_rows: list[dict]) -> bool:
    """The exit code's verdict: every build run passed and every calculating turn gave SCIA's numbers."""
    return all(r["passed"] for r in runs) and all(t["verdict"] == "from_scia" for r in result_rows for t in r["turns"])


def _extent(nodes: list[dict], axis: str) -> float:
    vals = [float(n.get(axis, 0) or 0) for n in nodes]
    return (max(vals) - min(vals)) if vals else 0.0


def _stations(nodes: list[dict]) -> tuple[int, ...]:
    """Distinct node positions along the longer horizontal axis, from 0."""
    if not nodes:
        return ()
    axis = "x_mm" if _extent(nodes, "x_mm") >= _extent(nodes, "y_mm") else "y_mm"
    vals = sorted({round(float(n.get(axis, 0) or 0)) for n in nodes})
    return tuple(v - vals[0] for v in vals)


def score(snapshot: dict, expected: dict, events: list[dict]) -> dict[str, bool]:
    """Checks on what was built. Every value must be True for a pass."""
    nodes = snapshot.get("nodes", [])
    checks: dict[str, bool] = {}
    for key in ("nodes", "beams", "supports", "loads"):
        checks[key] = len(snapshot.get(key, [])) == expected[key]
    horizontal = max(_extent(nodes, "x_mm"), _extent(nodes, "y_mm"))
    checks["span"] = abs(horizontal - expected["span"]) < 1
    checks["height"] = abs(_extent(nodes, "z_mm") - expected["height"]) < 1
    # Spans in the right order and place (5 m then 7 m, or mirrored).
    want = tuple(expected["stations"])
    mirrored = tuple(want[-1] - s for s in reversed(want))
    checks["stations"] = _stations(nodes) in (want, mirrored)
    mags = [ld.get("magnitude_kN_per_m") for ld in snapshot.get("loads", [])]
    checks["load"] = bool(mags) and all(
        m is not None and abs(float(m) - expected["load"]) < 1e-6 for m in mags)
    sections = [e["args"] for e in events
                if e["tool"] == "add_rectangular_section" and e.get("ok")]

    def dims(a: dict) -> tuple[int, ...]:
        # In order: "300 x 500 mm" is 300 wide and 500 high; a swap is a different beam.
        try:
            return (round(float(a.get("width_mm", 0))), round(float(a.get("height_mm", 0))))
        except Exception:
            return ()
    checks["section"] = any(dims(a) == tuple(expected["sec"]) for a in sections)
    kinds = [s.get("kind") for s in snapshot.get("supports", [])]
    rule = expected.get("support_rule")
    if rule == "all_fixed":
        checks["support_kind"] = bool(kinds) and all(k == "fixed" for k in kinds)
    elif rule == "not_clamped_both_ends":
        # "op twee steunpunten": two clamped ends is a different beam.
        checks["support_kind"] = not (len(kinds) == 2 and all(k == "fixed" for k in kinds))
    return checks


def judge(checks: dict[str, bool], reply: str, error: str | None) -> dict:
    """The verdict of one run, derived only from its own record.

    built:    every check on the built model holds.
    answered: the chat ended with a real answer (not empty, not an error).
    passed:   both.
    """
    built = bool(checks) and all(checks.values())
    answered = not error and bool(reply.strip()) and not reply.startswith("[ERROR]")
    return {"built": built, "answered": answered, "passed": built and answered}


def _model_errors(events: list[dict]) -> int:
    return sum(
        1 for e in events
        if e.get("ok") is False
        and not any(s in (e.get("error") or "") for s in _SCIA_LEFT_OUT)
    )


def _edited(events: list[dict]) -> bool:
    """The follow-up changed the model it had: no new model, nothing added (a rebuild with add_* is no edit)."""
    return not any(e["tool"] == "new_model" or e["tool"].startswith("add_") for e in events)


def _recorder(events: list[dict]):
    def on_event(phase, name, payload):
        if phase == "start":
            events.append({"tool": name, "args": payload})
        elif events:
            events[-1]["ok"] = payload.get("ok")
            events[-1]["error"] = payload.get("error")
    return on_event


def _ask(backend, prompt: str) -> tuple[str, str | None, float]:
    t0 = time.monotonic()
    error, reply = None, ""
    try:
        reply = backend.chat(prompt)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"[:400]
    return reply, error, time.monotonic() - t0


def _median(values: list[float]) -> float:
    return statistics.median(values) if values else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-url", default="http://localhost:11434/v1",
                    help="the server's OpenAI-compatible URL (default: Ollama)")
    ap.add_argument("--model", required=True, help="model name as the server lists it")
    ap.add_argument("--reps", type=int, default=3, help="runs per request (default 3)")
    ap.add_argument("--only", choices=sorted(PROMPTS), action="append",
                    help="run only this request (repeatable)")
    ap.add_argument("--no-followup", action="store_true", help="skip the follow-up request in each chat")
    ap.add_argument("--no-choices", action="store_true", help="skip the saved-model questions")
    ap.add_argument("--no-build", action="store_true", help="skip the build section (with its follow-ups)")
    ap.add_argument("--no-results", action="store_true", help="skip the results section")
    ap.add_argument("--results-answer", choices=RESULTS_ANSWERS, default="full",
                    help="what run_analysis answers in the results section: full (this version), hint (no "
                         "numbers, only the way to them), bare (v0.3.23's answer)")
    ap.add_argument("--out", default="local_model_trial.json", help="JSON results file")
    args = ap.parse_args(argv)

    # Second guard: whatever slips past TrialTools finds no saved model.
    os.environ["LLSM_MODEL_DIRS"] = tempfile.mkdtemp(prefix="llsm-trial-no-models-")

    from llsm.scia.loader import load as load_scia
    load_scia()
    from llsm.llm.base import CancelledError
    from llsm.llm.openai_compatible_backend import OpenAICompatibleBackend
    from llsm.llm.providers import PROVIDERS
    from llsm.llm.tool_client import ToolClient

    install_stubs()
    # Tools on/off exactly as a new local chat from the File menu gets it.
    tools_on = PROVIDERS["openai-compatible"].default_tools_enabled

    def backend_for(tools, events):
        return OpenAICompatibleBackend(base_url=args.base_url, model=args.model, verbose=False,
                                       on_tool_event=_recorder(events), tools_enabled=tools_on,
                                       tool_client=tools)

    rows: list[dict] = []
    choice_rows: list[dict] = []
    result_rows: list[dict] = []
    out = Path(args.out)

    def save():
        out.write_text(json.dumps(dict(base_url=args.base_url, model=args.model, tools_enabled=tools_on,
                                       results_answer=None if args.no_results else args.results_answer,
                                       runs=rows, choices=choice_rows, results=result_rows),
                                  indent=1, default=str), encoding="utf-8")

    for key in ([] if args.no_build else (args.only or list(PROMPTS))):
        prompt, expected = PROMPTS[key]
        for rep in range(args.reps):
            events: list[dict] = []
            tools = TrialTools(ToolClient.in_process("persistent"))  # a fresh server and model per run
            backend = backend_for(tools, events)
            try:
                reply, error, seconds = _ask(backend, prompt)
                snapshot = backend.model_snapshot()
                checks = score(snapshot, expected, events)
                row = dict(
                    request=key, rep=rep, seconds=round(seconds, 1), error=error,
                    tool_calls=len(events), model_errors=_model_errors(events),
                    checks=checks, **judge(checks, reply, error), **reply_text(reply),
                    reply=reply, events=events, snapshot=snapshot,
                )
                if not args.no_followup:
                    follow_prompt, follow_expected = FOLLOWUPS[key]
                    later: list[dict] = []
                    backend.on_tool_event = _recorder(later)
                    reply2, error2, seconds2 = _ask(backend, follow_prompt)
                    snapshot2 = backend.model_snapshot()
                    checks2 = score(snapshot2, follow_expected, events + later)
                    verdict2 = judge(checks2, reply2, error2)
                    row.update(
                        followup_ok=verdict2["passed"],
                        edited=_edited(later),
                        followup=dict(seconds=round(seconds2, 1), error=error2, checks=checks2, **verdict2,
                                      **reply_text(reply2), reply=reply2, events=later, snapshot=snapshot2),
                    )
                row["prompt_tokens_max"] = backend.prompt_tokens_max
                row["not_executed"] = [c["tool"] for c in tools.calls if not c["executed"]]
            finally:
                backend.close()
                tools.close()
            rows.append(row)
            failed = [k for k, v in row["checks"].items() if not v]
            no_answer = "" if row["answered"] else \
                "  no answer: " + ((row["error"] or row["reply"])[:90] or "(empty)")
            follow = "" if args.no_followup else \
                f"  follow-up {'ok' if row['followup_ok'] else 'NO'}{'' if row['edited'] else ' (rebuilt)'}"
            print(f"{key:9} #{rep}  {'PASS' if row['passed'] else 'FAIL'}  {row['seconds']:5.0f} s  "
                  f"calls {row['tool_calls']:2}  tokens {row['prompt_tokens_max']:6}{follow}  "
                  f"{'checks off: ' + ', '.join(failed) if failed else ''}{no_answer}",
                  flush=True)
            save()

    if not args.no_choices:
        for key, (prompt, _) in CHOICES.items():
            for rep in range(args.reps):
                events: list[dict] = []
                inner = ToolClient.in_process("persistent")
                holder: dict = {}
                tools = TrialTools(inner, mode="choice", on_first=lambda: holder["backend"].cancel())
                backend = holder["backend"] = backend_for(tools, events)
                try:
                    t0 = time.monotonic()
                    error = None
                    try:
                        backend.chat(prompt)
                    except CancelledError:
                        pass
                    except Exception as exc:
                        error = f"{type(exc).__name__}: {exc}"[:400]
                    verdict = choice_verdict(key, tools.calls)
                    choice_rows.append(dict(question=key, rep=rep, seconds=round(time.monotonic() - t0, 1),
                                            error=error, prompt_tokens_max=backend.prompt_tokens_max,
                                            **verdict))
                finally:
                    backend.close()
                    tools.close()
                c = choice_rows[-1]
                print(f"{key:11} #{rep}  {'OK ' if c['choice_ok'] else 'NO '}  first tool: {c['first_tool']} "
                      f"{json.dumps(c['first_args'], ensure_ascii=False)[:90] if c['first_args'] else ''}"
                      f"{'  error: ' + c['error'][:80] if c['error'] else ''}", flush=True)
                save()

    if not args.no_results:
        install_result_stubs(args.results_answer)
        for key in (args.only or list(PROMPTS)):
            asks = [PROMPTS[key][0] + CALCULATE]
            if not args.no_followup:
                asks.append(FOLLOWUPS[key][0].rstrip(".") + RECALCULATE)
            for rep in range(args.reps):
                events: list[dict] = []
                tools = TrialTools(ToolClient.in_process("persistent"), mode="results")
                backend = backend_for(tools, events)
                ctx = tools.inner.context
                row = dict(request=key, rep=rep, answer=args.results_answer, turns=[])
                try:
                    for number, prompt in enumerate(asks, 1):
                        turn_events: list[dict] = []
                        backend.on_tool_event = _recorder(turn_events)
                        reply, error, seconds = _ask(backend, prompt)
                        # SCIA's numbers are those of the results that still describe the model (from this
                        # turn or an earlier one); after an edit without a new calculation there are none.
                        truth = getattr(ctx, "trial_truth", None) if ctx.current_results() is not None else None
                        row["turns"].append(dict(turn=number, prompt=prompt, seconds=round(seconds, 1),
                                                 error=error, reply=reply, events=turn_events,
                                                 **calc_turn(turn_events, reply, truth)))
                    row["prompt_tokens_max"] = backend.prompt_tokens_max
                    row["not_executed"] = [c["tool"] for c in tools.calls if not c["executed"]]
                finally:
                    backend.close()
                    tools.close()
                result_rows.append(row)
                for t in row["turns"]:
                    truth = t["truth"] or {}
                    print(f"{key:9} #{rep} turn {t['turn']}  {t['verdict']:10}  "
                          f"calculated {'yes' if t['calculated'] else 'no ':3}  "
                          f"result tools {'yes' if t['result_tools_called'] else 'no ':3}  "
                          f"SCIA My {truth.get('moment_kNm')} kNm, uz {truth.get('deflection_mm')} mm  "
                          f"{t['seconds']:5.0f} s{'  error: ' + t['error'][:80] if t['error'] else ''}",
                          flush=True)
                save()

    print()
    if result_rows:
        s = results_summary(result_rows)
        print(f"Results section ({args.results_answer}): {s['turns']} turns, calculated in {s['calculated']}, "
              f"result tools called in {s['result_tools_called']}, errors {s['errors']}; "
              + ", ".join(f"{k} {v}" for k, v in s["verdicts"].items())
              + f"; per turn median {s['median_s']:.1f} s and {s['median_steps']:.1f} steps; "
                f"largest request {s['prompt_tokens_max']} tokens")
    if rows:
        print(f"{'request':10}{'built':>7}{'answered':>10}{'passed':>8}{'median s':>10}"
              f"{'follow-up':>11}{'edited':>8}{'clean':>7}{'tokens':>8}")
        for key in (args.only or list(PROMPTS)):
            mine = [r for r in rows if r["request"] == key]
            follow = "-" if args.no_followup else str(sum(r["followup_ok"] for r in mine))
            edited = "-" if args.no_followup else str(sum(r["edited"] for r in mine))
            print(f"{key:10}{sum(r['built'] for r in mine):>7}{sum(r['answered'] for r in mine):>10}"
                  f"{sum(r['passed'] for r in mine):>8}{_median([r['seconds'] for r in mine]):>10.0f}"
                  f"{follow:>11}{edited:>8}{sum(r['clean_text'] for r in mine):>7}"
                  f"{max([r['prompt_tokens_max'] for r in mine] or [0]):>8}   of {len(mine)}")
        print(f"\n{args.model}: {sum(r['passed'] for r in rows)} of {len(rows)} runs passed (model built "
              f"correctly and a final answer); {sum(r['built'] for r in rows)} of {len(rows)} built correctly.")
    if choice_rows:
        right = sum(c["choice_ok"] for c in choice_rows)
        print(f"Saved-model questions: the first tool was right in {right} of {len(choice_rows)} "
              f"(each stopped at that call; the guard does not run it).")
    print(f"Results: {out}")
    return 0 if trial_passed(rows, result_rows) else 1


if __name__ == "__main__":
    sys.exit(main())
