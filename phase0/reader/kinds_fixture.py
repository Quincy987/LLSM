"""Spike: write one combination of every SCIA type into a COPY of a model, with known factors.

Ground truth for the reader: SCIA 24's batch tool (ESA_XML, update) stores what the XML says, so the
binary record of combination "LLSM-K<t>" must show type <t> and the factors below. Also writes one
result class holding two of them. The source is only read; the output goes to phase0/reader/work.

Usage: python kinds_fixture.py <model.esa with >= 3 load cases>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from llsm.scia import load_xml as L  # noqa: E402
from llsm.scia.esa_file import read_loads  # noqa: E402
from llsm.scia.esa_xml import RESULT_CLASSES_DEF_FILE, run_update  # noqa: E402

KINDS = range(12)


def factors(kind: int) -> list[float]:
    # distinct per kind and per position, never 1: a mix-up shows
    return [1.35 + kind / 100, 0.5 + kind / 1000, 0.25]


def build(cases: list[str]) -> str:
    combos, classes = [], []
    for kind in KINDS:
        rows = "\n".join(
            f'               <row id="{r}">{L._value(0, c)}{L._value(1, f)}{L._ref(2, L._UNLISTED_ID + r, c)}</row>'
            for r, (c, f) in enumerate(zip(cases, factors(kind)))
        )
        combos.append(L._object(L._FIRST_NEW_ID + kind, f"LLSM-K{kind}", [L._value(0, f"LLSM-K{kind}"), L._value(1, kind), f"""<p2 t="">
             <h>
               <h0 t="Name"/>
               <h1 t="Coeff."/>
               <h2 t="Load case ID"/>
             </h>
{rows}
           </p2>"""]))
    members = "\n".join(
        f'             <row id="{r}">{L._ref(0, L._FIRST_NEW_ID + k, f"LLSM-K{k}")}{L._value(2, 1001)}{L._value(3, 1)}{L._value(4, 1)}</row>'
        for r, k in enumerate((2, 3))
    )
    classes.append(L._object(L._FIRST_NEW_ID + 50, "LLSM-class", [L._value(0, "LLSM-class"), f"""<p1 t="">
             <h>
               <h0 t="Load combi ID"/>
               <h1 t="Nonlinear combi ID"/>
               <h2 t="Case_Type"/>
               <h3 t="Case_Model"/>
               <h4 t="Case_tUS"/>
             </h>
{members}
           </p1>"""]))
    body = "\n".join([
        L._table(L._COMBINATIONS, "Combinations", ["Name", "Type", "Load cases"], combos),
        L._table(L._RESULT_CLASSES, "Result classes", ["Name", "Case"], classes),
    ])
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<project xmlns="http://www.scia.cz">
   <def uri="{RESULT_CLASSES_DEF_FILE.name}"/>
{body}
</project>
"""


def main(source: str) -> None:
    src = Path(source)
    cases = [c.name for c in read_loads(src).cases][:3]
    out = Path(__file__).resolve().parent / "work" / "kinds_fixture.esa"
    xml = build(cases)
    (out.with_suffix(".xml")).write_text(xml, encoding="utf-8")
    result = run_update(src, out, xml, timeout=900, def_file=RESULT_CLASSES_DEF_FILE)
    report = {"source": str(src), "cases": cases, "factors": {f"LLSM-K{k}": factors(k) for k in KINDS},
              "exit": result.exit_code, "message": result.message, "seconds": round(result.seconds, 1),
              "log_tail": result.log[-1500:]}
    out.with_suffix(".json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "log_tail"}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
