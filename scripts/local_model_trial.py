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
})
REFUSED = {"ok": False, "error": "Saved models are not available in this session."}
NOT_AVAILABLE = {"ok": False, "error": "This tool is not available in this session."}


def install_stubs(setter=setattr) -> None:
    """Replace SCIA's start, push, calculate and close by their neutral answers (on llsm.scia.tools)."""
    from llsm.scia import tools as scia_tools
    for name, answer in _NEUTRAL.items():
        setter(scia_tools, name, lambda ctx, _a=answer, **kw: dict(_a))


class TrialTools:
    """The trial's view of the tool server: offers every tool, runs only the builder (see the lists above).

    mode "build": RUN goes to the server, STUBBED goes to the server (its functions are stubbed),
    ANSWERED is answered here, everything else is refused. mode "choice": nothing is executed; the first
    call is recorded and `on_first()` stops the chat.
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
        if name in RUN or name in STUBBED:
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
    vals = sorted(values)
    return vals[len(vals) // 2] if vals else 0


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
    out = Path(args.out)

    def save():
        out.write_text(json.dumps(dict(base_url=args.base_url, model=args.model, tools_enabled=tools_on,
                                       runs=rows, choices=choice_rows),
                                  indent=1, default=str), encoding="utf-8")

    for key in (args.only or list(PROMPTS)):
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

    print()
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
    total = sum(r["passed"] for r in rows)
    built = sum(r["built"] for r in rows)
    print(f"\n{args.model}: {total} of {len(rows)} runs passed (model built correctly and a "
          f"final answer); {built} of {len(rows)} built correctly.")
    if choice_rows:
        right = sum(c["choice_ok"] for c in choice_rows)
        ran = sum(c["executed"] for c in choice_rows)
        print(f"Saved-model questions: the first tool was right in {right} of {len(choice_rows)}; "
              f"tools executed: {ran}.")
    print(f"Results: {out}")
    return 0 if total == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
