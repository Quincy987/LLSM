"""Spike: results per load case at a point of a saved model (gate for docs/verify/results-at-point.md).

Sources are only read; every file goes to phase0/results_point/work (gitignored).

  python spike.py export <model.esa> <label> [LIN|NONE] [case ...]
      one result class per case (or none), then ESA_XML <calc> with the XML IO export; writes
      work/<label>.results.xml and work/<label>.tables.json (per table: name, selection, columns, rows, a sample)
  python spike.py key <model.esa> <label>
      the same with three cases, an Envelope - ultimate and a Linear - ultimate of them (where SCIA prints a key)
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llsm.scia import esa_xml  # noqa: E402
from llsm.scia.load_xml import CombinationRow, build_case_classes_update, build_combinations_update  # noqa: E402
from llsm.scia.xmlio import parse_xmlio  # noqa: E402

WORK = HERE / "work"


CASES3 = ["BG1", "LLSM-ML TS L1A 01", "LLSM-ML TS L1A 02"]
ENVELOPE = (("BG1", 1.2), ("LLSM-ML TS L1A 01", 1.5), ("LLSM-ML TS L1A 02", 1.5))


def key_update() -> str:
    """Per case a linear combination and a class (as build_case_classes_update), plus an Envelope - ultimate and a
    Linear - ultimate of the same three cases with factors, each in its own class: where SCIA prints a key."""
    combos = [CombinationRow(c, 3, ((c, 1.0),)) for c in CASES3]
    combos += [CombinationRow("LLSM-ENV", 0, ENVELOPE), CombinationRow("LLSM-LIN", 2, ENVELOPE)]
    classes = {c: [c] for c in CASES3} | {"K-ENV": ["LLSM-ENV"], "K-LIN": ["LLSM-LIN"]}
    return build_combinations_update(combos, classes)


def export(model: str, label: str, calc: str = "LIN", cases: list[str] | None = None, xml: str | None = None) -> dict:
    WORK.mkdir(exist_ok=True)
    folder = WORK / label
    folder.mkdir(exist_ok=True)
    switches = []
    if cases or xml:
        update = folder / "classes.xml"
        update.write_text(xml or build_case_classes_update(cases), encoding="utf-8")
        shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
        switches.append(str(update))
    out = WORK / f"{label}.results.xml"
    out.unlink(missing_ok=True)
    started = time.time()
    run = esa_xml.run_on_copy(Path(model), folder, calc, [*switches, f"-x{out}"], 3600)
    report = {"exit": run.exit_code, "message": run.message, "seconds": round(time.time() - started, 1),
              "output": out.exists(), "bytes": out.stat().st_size if out.exists() else 0,
              "log_tail": run.log[-1500:], "tables": []}
    if out.exists():
        for t in parse_xmlio(out):
            report["tables"].append({"name": t.name, "selection": t.selection, "columns": list(t.columns),
                                     "rows": len(t.rows), "sample": [list(r) for r in t.rows[:3]]})
    (WORK / f"{label}.tables.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    if sys.argv[1] == "key":  # python spike.py key <model.esa> <label>
        r = export(sys.argv[2], sys.argv[3], "LIN", xml=key_update())
        print(json.dumps({k: v for k, v in r.items() if k != "tables"}, indent=1, ensure_ascii=False))
        for t in r["tables"]:
            print(f"{t['rows']:6d}  {t['selection'][:30]:30}  {t['name'][:50]:50}  {t['columns'][:14]}")
    if sys.argv[1] == "export":
        r = export(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "LIN", sys.argv[5:] or None)
        print(json.dumps({k: v for k, v in r.items() if k != "tables"}, indent=1, ensure_ascii=False))
        for t in r["tables"]:
            print(f"{t['rows']:6d}  {t['selection'][:30]:30}  {t['name'][:50]:50}  {t['columns'][:14]}")
