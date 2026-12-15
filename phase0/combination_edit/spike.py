"""Spike: change the factors of EXISTING load combinations in a copy of a saved model, read them back.

Gate for the combination-edit tools (docs/verify/combination-edit.md). Sources are only read; every output
goes to phase0/combination_edit/work (gitignored), except the bridge, whose output goes next to its local
copy in phase0/xml_route/work (gitignored, in the main checkout).

  python spike.py fixture            kademuur_kaal copy + five combinations with known factors + classes
  python spike.py edits              the experiments E1..E5 on copies of the fixture
  python spike.py calc               LIN + results export, fixture before and after the edit
  python spike.py n01 <model.esa>    BG06-1..BG06-18 to 0.7 in the six BGT-freq combinations of a bridge copy
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_xml  # noqa: E402
from llsm.scia import load_xml as L  # noqa: E402
from llsm.scia.esa_file import iter_tables  # noqa: E402
from llsm.scia.load_xml import CombinationRow  # noqa: E402
from llsm.scia.xmlio import parse_xmlio  # noqa: E402

WORK = Path(__file__).resolve().parent / "work"
SOURCE = Path.home() / "Documents" / "LLSM demo" / "kademuur_kaal.esa"
FIXTURE = WORK / "fixture.esa"
CASES = ("BG1", "BG2", "BG3")
COMBOS = {  # name: (SCIA type, factors on CASES); no factor 1 where a mix-up could hide
    "LLSM-EU": (0, (1.35, 1.5, 0.9)),
    "LLSM-ES": (1, (1.0, 0.8, 0.5)),
    "LLSM-LU": (2, (1.35, 1.5, 1.2)),
    "LLSM-LS": (3, (1.0, 1.1, 0.8)),
    "LLSM-EN": (8, (1.0, 1.0, 1.0)),  # EN-SLS characteristic: only observed, never edited
}
CLASSES = {"LLSM-class": ["LLSM-LU", "LLSM-ES"], "C-EU": ["LLSM-EU"], "C-ES": ["LLSM-ES"],
           "C-LU": ["LLSM-LU"], "C-LS": ["LLSM-LS"]}


def rows(name: str, factors) -> CombinationRow:
    return CombinationRow(name, COMBOS[name][0], tuple(zip(CASES, factors)))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def run(source: Path, out: Path, xml: str, timeout: float = 900) -> dict:
    """run_update with the peak memory of everything ESA_XML starts, sampled every second."""
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    peak = [0]
    done = threading.Event()

    def sample():
        while not done.is_set():
            total = 0
            for p in psutil.process_iter(["name"]):
                if (p.info["name"] or "").lower() in esa_xml.SCIA_PROCESSES:
                    try:
                        total += p.memory_info().rss
                    except psutil.Error:
                        pass
            peak[0] = max(peak[0], total)
            done.wait(1)

    t = threading.Thread(target=sample, daemon=True)
    t.start()
    try:
        result = esa_xml.run_update(source, out, xml, timeout=timeout, def_file=esa_xml.RESULT_CLASSES_DEF_FILE)
    finally:
        done.set()
        t.join()
    return {"exit": result.exit_code, "message": result.message, "seconds": round(result.seconds, 1),
            "peak_mb": round(peak[0] / 1e6), "log_tail": result.log[-800:], "output": out.exists(),
            "size_mb": round(out.stat().st_size / 1e6, 1) if out.exists() else None}


def records(path: Path) -> list[tuple[int, str]]:
    """(own id, name) of every combination record, in file order."""
    out = []
    for chunk in iter_tables(path.read_bytes()):
        if ec.table_name(chunk) == ec.COMBINATIONS:
            out += [(o.own_id, o.name) for o in ec.objects(chunk)]
    return out


def summary(path: Path) -> dict:
    c = ec.read_contents(path)
    return {
        "records": records(path),
        "combinations": {x.name: {"kind": x.kind, "parent": x.parent,
                                  "entries": None if x.entries is None else [[e.case, e.factor] for e in x.entries]}
                         for x in c.combinations},
        "duplicate_names": sorted({x.name for x in c.combinations if [y.name for y in c.combinations].count(x.name) > 1}),
        "classes": {r.name: list(r.members) if r.members is not None else None for r in c.result_classes},
        "tables": {t.label: t.status for t in c.tables},
        "_contents": c,
    }


def rest(c: ec.ModelContents) -> dict:
    """Everything but the combinations, for 'nothing else changed'."""
    keep = {}
    for f in dataclasses.fields(c):
        if f.name in ("combinations",):
            continue
        keep[f.name] = repr(getattr(c, f.name))
    return keep


def compare(before: dict, after: dict, edited: set[str]) -> list[str]:
    """Differences outside the edited combinations and their SCIA copies."""
    diffs = []
    b, a = before["combinations"], after["combinations"]
    def mine(n, combos):
        return n in edited or (combos.get(n, {}).get("parent") in edited)
    for n in sorted(set(b) | set(a)):
        if mine(n, b) or mine(n, a):
            continue
        if b.get(n) != a.get(n):
            diffs.append(f"combination {n}: {b.get(n)} -> {a.get(n)}")
    if before["classes"] != after["classes"]:
        diffs.append(f"classes: {before['classes']} -> {after['classes']}")
    rb, ra = rest(before["_contents"]), rest(after["_contents"])
    diffs += [f"{k} changed" for k in rb if rb[k] != ra[k] and k not in ("tables", "warnings", "counts")]
    return diffs


def dump(path: Path, data: dict) -> None:
    clean = {k: v for k, v in data.items() if not k.startswith("_")}
    path.write_text(json.dumps(clean, indent=1, default=str), encoding="utf-8")


def fixture() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    before = sha(SOURCE)
    combos = [rows(n, f) for n, (_, f) in COMBOS.items()]
    xml = L.build_combinations_update(combos, CLASSES)
    report = run(SOURCE, FIXTURE, xml)
    report["source_unchanged"] = sha(SOURCE) == before
    if FIXTURE.exists():
        s = summary(FIXTURE)
        report.update({k: v for k, v in s.items() if k in ("combinations", "classes", "duplicate_names", "records")})
    dump(WORK / "fixture.json", report)
    print(json.dumps({k: report[k] for k in ("exit", "message", "seconds", "peak_mb", "output", "source_unchanged")}))
    for n in COMBOS:
        print(n, report.get("combinations", {}).get(n))


EDITS = {
    # E1: all rows of an envelope ULS, new factors incl. 0.676 and 0
    "e1_all_rows": lambda: L.build_combinations_update([rows("LLSM-EU", (0.7, 0.676, 0.0))]),
    # E2: only the changed row of a linear ULS: replaced whole, or merged per row?
    "e2_only_changed": lambda: L.build_combinations_update([CombinationRow("LLSM-LU", 2, (("BG2", 0.7),))]),
    # E3: the type left out
    "e3_no_type": lambda: re.sub(r'(<obj id="\d+" nm="LLSM-ES">\s*<p0 v="LLSM-ES"/>)\s*<p1 v="1"/>', r"\1",
                                 L.build_combinations_update([rows("LLSM-ES", (1.0, 0.7, 0.5))])),
    # E4: all four editable types in one update, as the tool will write
    "e4_all_types": lambda: L.build_combinations_update([
        rows("LLSM-EU", (0.7, 0.676, 1.35)), rows("LLSM-ES", (0.676, 0.7, 0.0)),
        rows("LLSM-LU", (1.35, 0.7, 0.676)), rows("LLSM-LS", (0.0, 0.7, 1.35))]),
    # E5: control, a new name is added
    "e5_new_name": lambda: L.build_combinations_update([CombinationRow("LLSM-NEW", 2, (("BG1", 0.7), ("BG2", 0.676)))]),
}


def edits(only: list[str]) -> None:
    before = summary(FIXTURE)
    fixture_hash = sha(FIXTURE)
    for key, make in EDITS.items():
        if only and key not in only:
            continue
        xml = make()
        if key == "e3_no_type":
            assert 'nm="LLSM-ES">' in xml and '<p1 v="1"/>' not in xml.split('nm="LLSM-ES">')[1].split("<p2")[0], "type not removed"
        out = WORK / f"{key}.esa"
        report = run(FIXTURE, out, xml)
        if out.exists():
            after = summary(out)
            edited = {m.group(1) for m in re.finditer(r'<obj id="\d+" nm="([^"]+)">', xml)}
            report["edited"] = sorted(edited)
            report["after"] = {n: after["combinations"].get(n) for n in sorted(edited)}
            report["copies_after"] = {n: v for n, v in after["combinations"].items() if v["parent"] in edited}
            report["copies_before"] = {n: v for n, v in before["combinations"].items() if v["parent"] in edited}
            report["records_with_name"] = {n: [r for r in after["records"] if r[1] == n] for n in edited}
            report["records_before"] = {n: [r for r in before["records"] if r[1] == n] for n in edited}
            report["duplicate_names"] = after["duplicate_names"]
            report["other_changes"] = compare(before, after, edited)
            report["record_count"] = [len(before["records"]), len(after["records"])]
        report["fixture_unchanged"] = sha(FIXTURE) == fixture_hash
        dump(WORK / f"{key}.json", report)
        print(f"== {key}: exit {report['exit']} {report['message']} {report['seconds']} s, peak {report['peak_mb']} MB")
        for k in ("after", "records_before", "records_with_name", "copies_before", "copies_after", "duplicate_names",
                  "other_changes", "record_count", "fixture_unchanged"):
            print(f"   {k}: {report.get(k)}")


# The calculation proof runs on the demo deck with traffic cases (a plate on columns C1..C4, the template that
# carries the XML results export): the kademuur copy calculates but SCIA could not write its results export
# there ("Error while creating XML outputs", exit 9, twice).
CALC_SOURCE = Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"
CALC_FIXTURE = WORK / "calc_fixture.esa"
CALC_EDITED = WORK / "calc_edited.esa"
CALC_CASES = ("BG1", "LLSM-ML TS L1A 01", "LLSM-ML TS L1A 02")  # self weight (permanent), two traffic positions
CALC_COMBOS = {"P-LU": (2, (1.35, 1.5, 1.2)), "P-EU": (0, (1.35, 1.5, 1.2)), "P-ES": (1, (1.0, 0.8, 0.5))}
CALC_EDIT = {"P-LU": (0.9, 0.7, 0.676), "P-EU": (0.9, 0.7, 0.676), "P-ES": (1.0, 0.7, 0.0)}


def _calc_rows(values: dict[str, tuple]) -> list[CombinationRow]:
    return [CombinationRow(n, CALC_COMBOS[n][0], tuple(zip(CALC_CASES, f))) for n, f in values.items()]


def _case_classes(folder: Path) -> str:
    update = folder / "case_classes.xml"
    update.write_text(L.build_case_classes_update(list(CALC_CASES)), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    return str(update)


def column_forces(path: Path, folder: Path, label: str) -> dict:
    """LIN on a copy with a class per case, export, and the normal force N in each column per selection."""
    out = folder / f"{label}.results.xml"
    started = time.time()
    run_result = esa_xml.run_on_copy(path, folder, "LIN", [_case_classes(folder), f"-x{out}"], 1800)
    data = {"exit": run_result.exit_code, "message": run_result.message, "seconds": round(time.time() - started, 1),
            "log_tail": run_result.log[-600:]}
    if out.exists():
        per: dict[str, dict[str, list[float]]] = {}
        for t in parse_xmlio(out):
            if not t.name.startswith("Interne 1D-krachten") or not t.rows or "N" not in t.columns:
                continue
            for r in t.rows:
                cells = dict(zip(t.columns, r))
                if cells.get("Naam", "").startswith("C") and cells.get("N", "") != "":
                    per.setdefault(f"{t.selection_kind}:{t.selection}", {}).setdefault(cells["Naam"], []).append(
                        float(cells["N"]))
        data["N"] = {sel: {m: sorted(set(round(v, 3) for v in vals)) for m, vals in cols.items()}
                     for sel, cols in per.items()}
    return data


def calc() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    report: dict = {}
    combos = _calc_rows({n: f for n, (_, f) in CALC_COMBOS.items()})
    classes = {f"K-{n}": [n] for n in CALC_COMBOS}
    report["fixture"] = {k: v for k, v in run(CALC_SOURCE, CALC_FIXTURE, L.build_combinations_update(combos, classes)).items()
                         if k != "log_tail"}
    report["edit"] = {k: v for k, v in run(CALC_FIXTURE, CALC_EDITED, L.build_combinations_update(_calc_rows(CALC_EDIT))).items()
                      if k != "log_tail"}
    edited = summary(CALC_EDITED)
    report["edited_entries"] = {n: edited["combinations"][n] for n in CALC_COMBOS}
    with tempfile.TemporaryDirectory(prefix="llsm-ce-calc-", ignore_cleanup_errors=True) as temp:
        for label, path in (("before", CALC_FIXTURE), ("after", CALC_EDITED)):
            report[label] = column_forces(path, Path(temp), label)
            print(label, {k: v for k, v in report[label].items() if k not in ("N", "log_tail")}, sorted(report[label].get("N", {})))
    (WORK / "calc.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


def n01(model: str) -> None:
    src = Path(model)
    folder = src.parent / "combination_edit"
    folder.mkdir(exist_ok=True)
    before_hash = sha(src)
    before = summary(src)
    freq = {n: v for n, v in before["combinations"].items() if n.startswith("BGT-freq") and v["parent"] is None}
    wanted = {f"BG06-{i}" for i in range(1, 19)}
    combos = [CombinationRow(n, v["kind"], tuple((c, 0.7 if c in wanted else f) for c, f in v["entries"]))
              for n, v in freq.items()]
    out = folder / "n01_freq_bg06_0.7.esa"
    report = run(src, out, L.build_combinations_update(combos), timeout=3600)
    report["source_unchanged"] = sha(src) == before_hash
    report["edited"] = sorted(freq)
    if out.exists():
        t0 = time.time()
        after = summary(out)
        report["read_seconds"] = round(time.time() - t0, 1)
        changed = equal_new = other_same = 0
        problems = []
        for n, v in freq.items():
            got = dict((c, f) for c, f in (after["combinations"].get(n, {}).get("entries") or []))
            for c, f in v["entries"]:
                if c in wanted:
                    changed += 1
                    equal_new += got.get(c) == 0.7
                else:
                    other_same += got.get(c) == f
                    if got.get(c) != f:
                        problems.append(f"{n} {c}: {f} -> {got.get(c)}")
            if set(got) != {c for c, _ in v["entries"]}:
                problems.append(f"{n}: cases {sorted(set(got) ^ {c for c, _ in v['entries']})} differ")
        report.update({"factors_to_change": changed, "now_0.7": equal_new, "others_unchanged": other_same,
                       "problems": problems, "duplicate_names": after["duplicate_names"],
                       "record_count": [len(before["records"]), len(after["records"])],
                       "copies_after": {n: v for n, v in after["combinations"].items() if v["parent"] in freq},
                       "other_changes": compare(before, after, set(freq))})
        t0 = time.time()
        report["second_read_same"] = rest(ec.read_contents(out)) == rest(after["_contents"])
        report["second_read_seconds"] = round(time.time() - t0, 1)
    dump(folder / "n01.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("log_tail", "copies_after")}, indent=1, default=str)[:4000])


if __name__ == "__main__":
    step = sys.argv[1]
    if step == "fixture":
        fixture()
    elif step == "edits":
        edits(sys.argv[2:])
    elif step == "calc":
        calc()
    elif step == "n01":
        n01(sys.argv[2])
    else:
        raise SystemExit(__doc__)
