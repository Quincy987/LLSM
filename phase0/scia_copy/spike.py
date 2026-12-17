"""Spike: can SCIA copy an existing member itself, driven without its window? (docs/verify/pile-copy.md, "SCIA's own
copy"). Work in phase0/scia_copy/work (gitignored); sources are only read.

  python spike.py list      A1: every method of SCIA's managed interfaces (EnvESA80, SCIA.OpenAPI incl. non-public),
                            filtered for copy, clone, duplicate, move, select, command, action, macro, paste
  python spike.py commands  A2: SCIA's own command list (Configuration/Commands.xml) for copy, move and selection,
                            with their backend ids and what CommandsEvaluation.xml requires for them
  python spike.py run <model.esa> <candidate>   B: one candidate (CANDIDATES) in a fresh hidden SCIA on a copy;
                            every SCIA window is recorded, none is clicked; saved only if every call returned
  python spike.py measure <source> <control.esa> <written.esa>   counts, added and changed records, buckling data
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
WORK = HERE / "work"
FILTER = re.compile(r"copy|clone|duplic|move|select|command|action|macro|paste|execute|script", re.I)


def list_calls() -> dict:
    from llsm.scia import loader  # noqa: PLC0415
    loader.load()
    import clr  # noqa: F401, PLC0415
    from System.Reflection import Assembly, BindingFlags as BF  # noqa: PLC0415
    root = loader.discover().install_folder
    fl = BF.Public | BF.NonPublic | BF.Instance | BF.Static | BF.DeclaredOnly
    out = {}
    for dll in ("EnvESA80.dll", "SCIA.OpenAPI.dll"):
        asm = Assembly.LoadFrom(str(root / dll))
        every, hits = {}, {}
        for t in asm.GetTypes():
            try:
                methods = sorted({f"{m.Name}({', '.join(p.ParameterType.Name for p in m.GetParameters())})"
                                  for m in t.GetMethods(fl)})
            except Exception as e:  # noqa: BLE001
                methods = [f"<{type(e).__name__}>"]
            every[t.FullName] = methods
            found = [m for m in methods if FILTER.search(m.split("(")[0])]
            if found:
                hits[t.FullName] = found
        out[dll] = {"types": len(every), "matching": hits, "all": every}
    (WORK / "calls.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for dll, r in out.items():
        print("==", dll, r["types"], "types")
        for k, v in r["matching"].items():
            print("  ", k, v)
    return out


def commands() -> dict:
    cfg = Path(r"C:\Program Files\SCIA\Engineer24.0\Configuration")
    text = (cfg / "Commands.xml").read_text(encoding="utf-8", errors="replace")
    evaluation = (cfg / "CommandsEvaluation.xml").read_text(encoding="utf-8", errors="replace")
    want = re.compile(r'uuid="(CMD\.(?:MODIFY\.(?:COPY|MULTICOPY|MOVE|COPY_ADD_DATA)|TOOLS\.SELECTION\.[A-Z_-]+|EDIT\.[A-Z_]+))"')
    out = {}
    for line in text.splitlines():
        m = want.search(line)
        if not m:
            continue
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', line))
        at = evaluation.find(f'<command uuid="{m.group(1)}">')
        rule = evaluation[at:evaluation.find("</command>", at)] if at >= 0 else ""
        out[m.group(1)] = {k: attrs.get(k) for k in ("command_name", "command_abbreviation", "backend_command_id",
                                                     "parameterstring", "short_description", "internal")}
        out[m.group(1)]["evaluation"] = " ".join(rule.split())[:600]
    params = re.findall(r'uuid="([^"]+)"[^>]*parameterstring="([^"]*)"', text)
    out["_commands_with_a_parameter_string"] = [u for u, _ in params]
    (WORK / "commands.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for k, v in out.items():
        if isinstance(v, dict):
            print(k, v["backend_command_id"], v["command_name"], "|", v["short_description"])
    print("commands with a parameter string:", out["_commands_with_a_parameter_string"])
    return out


# --- Part B: each candidate in LLSM's own hidden SCIA, on a fresh copy of the model -------------------------------

COPY = "{1E487579-1E3D-42CA-856F-A64AD99B479E}"       # CMD.MODIFY.COPY
MULTICOPY = "{573C48DF-6BD4-41BF-993C-EFE3573FA51A}"  # CMD.MODIFY.MULTICOPY
SELECT_ALL = "{107A78C4-8100-428b-A204-B45E38AB6F4E}"  # CMD.TOOLS.SELECTION.SELECT_ALL
LOAD_SELECTION = "{57DB2069-161C-42f0-9575-D360A10A7F5B}"  # CMD.TOOLS.SELECTION.LOAD_SELECTION
VECTOR = "1.5;3.5;0"  # a guess at a parameter: SCIA documents none for these commands
CANDIDATES = {
    "control": [],
    "copy_nothing_selected": [("clsid", COPY, "")],
    "select_all": [("clsid", SELECT_ALL, "")],
    "select_all_then_copy": [("clsid", SELECT_ALL, ""), ("clsid", COPY, VECTOR)],
    "select_all_then_copy_by_name": [("clsid", SELECT_ALL, ""), ("string", "CMD.MODIFY.COPY", VECTOR)],
    "select_all_then_copy_hidden": [("clsid", SELECT_ALL, ""), ("hide", "CMD.MODIFY.COPY", VECTOR)],
    "select_all_then_multicopy": [("clsid", SELECT_ALL, ""), ("clsid", MULTICOPY, VECTOR)],
    "load_selection": [("clsid", LOAD_SELECTION, "")],
    # SCIA answered "CommandId not found" to the selection commands by id: the same by name
    "select_all_by_name_then_copy": [("string", "CMD.TOOLS.SELECTION.SELECT_ALL", ""), ("clsid", COPY, VECTOR)],
    "select_all_hidden_then_copy": [("hide", "CMD.TOOLS.SELECTION.SELECT_ALL", ""), ("hide", "CMD.MODIFY.COPY", VECTOR)],
    "select_all_by_name_then_multicopy": [("string", "CMD.TOOLS.SELECTION.SELECT_ALL", ""),
                                          ("string", "CMD.MODIFY.MULTICOPY", VECTOR)],
}
CALL_TIMEOUT_S = 120


def _watch(pids_of, stop, seen: dict) -> None:
    """Record every visible window of LLSM's own SCIA (title, texts, buttons, a picture of a dialog). Nothing is
    clicked here."""
    import time  # noqa: PLC0415
    from llsm.scia.autoclick import _capture, visible_windows  # noqa: PLC0415
    while not stop.is_set():
        try:
            for w in visible_windows(pids_of()):
                if w.hwnd not in seen:
                    picture = _capture(w) if w.cls == "#32770" else None
                    seen[w.hwnd] = {"title": w.title, "class": w.cls, "texts": list(w.texts), "buttons": w.labels,
                                    "size": [w.width, w.rect[3] - w.rect[1]],
                                    "picture": str(picture) if picture else None, "at": time.strftime("%H:%M:%S")}
        except Exception:  # noqa: BLE001 - a watcher keeps watching
            pass
        time.sleep(0.4)


def run_candidate(model: str, name: str) -> dict:
    """One candidate in a fresh hidden SCIA: open a copy by path, run its steps, save if every call returned."""
    import shutil  # noqa: PLC0415
    import threading  # noqa: PLC0415
    import time  # noqa: PLC0415
    sys.path.insert(0, str(ROOT / "phase0" / "calc"))
    from common import launch, log, run  # noqa: PLC0415
    from try05_entrypoints import com_app  # noqa: PLC0415
    from try10_batch import bypass  # noqa: PLC0415
    from try16_start_model import save  # noqa: PLC0415
    from llsm.scia import esa_xml  # noqa: PLC0415
    from llsm.scia.session import our_scia_processes  # noqa: PLC0415

    folder = WORK / name
    folder.mkdir(parents=True, exist_ok=True)
    holder: dict = {}

    def body(ctx, result):
        import System  # noqa: PLC0415
        holder["r"] = result
        if esa_xml.running_scia():
            raise RuntimeError("a SCIA is running; never touch someone's session")
        launch(ctx)
        sess = ctx.session
        copy = folder / f"{Path(model).stem}-{time.time_ns()}.esa"
        shutil.copyfile(model, copy)

        def open_it():
            proj = sess.env.OpenProject(str(copy))
            sess.set_project(proj)
            return proj is not None
        result["opened"] = bypass(sess, open_it, 300)
        seen: dict = {}
        stop = threading.Event()
        threading.Thread(target=_watch, args=(lambda: {p.pid for p in our_scia_processes()}, stop, seen),
                         daemon=True).start()
        result["steps"] = []
        returned_all = True
        try:
            for kind, what, params in CANDIDATES[name]:
                def call(kind=kind, what=what, params=params):
                    app, out = com_app(sess), System.String("")
                    if kind == "clsid":
                        return str(app.ExecuteCommandClsid(System.Guid(what), params, out))
                    fn = app.ExecuteCommandString_Hide if kind == "hide" else app.ExecuteCommandString
                    return str(fn(what, params, out))
                started = time.time()
                try:
                    ret = bypass(sess, call, CALL_TIMEOUT_S)
                except Exception as e:  # noqa: BLE001
                    ret = f"did not return: {type(e).__name__}: {e}"
                    returned_all = False
                step = {"call": kind, "command": what, "params": params, "returned": str(ret),
                        "seconds": round(time.time() - started, 1)}
                result["steps"].append(step)
                log(name, step)
                if not returned_all:
                    break
                time.sleep(3)
        finally:
            time.sleep(2)
            stop.set()
            result["windows"] = list(seen.values())
        if returned_all:
            target = folder / f"{name}.esa"
            result["save"] = save(sess, target)
            result["output"] = str(target) if target.exists() else None
    run(f"scia_copy_{name}", body)
    r = holder.get("r", {})
    (WORK / f"{name}.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: r.get(k) for k in ("opened", "steps", "windows", "save", "output", "exception")},
                     indent=1, default=str)[:4000])
    return r


def measure(source: str, control: str, written: str) -> dict:
    """What a candidate's file holds against the control save and the source: counts per table, the records added and
    changed by name, and every buckling record per member."""
    import importlib.util  # noqa: PLC0415
    found = importlib.util.spec_from_file_location("buckling_spike", ROOT / "phase0" / "buckling" / "spike.py")
    bk = importlib.util.module_from_spec(found)
    found.loader.exec_module(bk)
    from llsm.piles import records as pr  # noqa: PLC0415
    from llsm.scia import esa_file as ef  # noqa: PLC0415

    def counts(p):
        return {k: v for k, v in ef.read_report_index(Path(p)).counts.items() if v}
    cc, cw = counts(control), counts(written)
    rc, rw = pr.records_of(Path(control)), pr.records_of(Path(written))
    added = {t: sorted(set(rw[t]) - set(rc[t])) for t in rw if set(rw[t]) - set(rc[t])}
    changed = {t: sorted(n for n in rc[t] if n in rw[t] and rw[t][n] != rc[t][n]) for t in rc}
    out = {"counts_vs_control": {k: [cc.get(k, 0), cw.get(k, 0)] for k in sorted(set(cc) | set(cw))
                                 if cc.get(k, 0) != cw.get(k, 0)},
           "added_by_name": added, "changed_vs_control": {t: v[:10] for t, v in changed.items() if v},
           "buckling_vs_source": {k: v for k, v in bk.compare(source, written).items() if k in ("records", "counts")}}
    print(json.dumps(out, indent=1, default=str)[:3000])
    return out


if __name__ == "__main__":
    WORK.mkdir(exist_ok=True)
    cmd = sys.argv[1]
    if cmd in ("list", "commands"):
        {"list": list_calls, "commands": commands}[cmd]()
    elif cmd == "run":
        run_candidate(sys.argv[2], sys.argv[3])
    elif cmd == "measure":
        r = measure(sys.argv[2], sys.argv[3], sys.argv[4])
        (WORK / f"measure_{Path(sys.argv[4]).stem}.json").write_text(json.dumps(r, indent=1, default=str),
                                                                     encoding="utf-8")
    else:
        raise SystemExit(__doc__)
