"""Spike: line hinges and line loads on the plate's edges, positioned RELATIVE FROM THE END and ABSOLUTE from the
start and from the end, with values that cannot be mistaken for one another (asymmetric, distinct per object).

Ground truth for the origin and the absolute positions in the reader (docs/verify/model-contents.md). Source: the
LLSM demo deck (plate D1, 6 x 4 m: edges 1 and 3 are 6 m, edges 2 and 4 are 4 m). The source is only read; the
output goes to phase0/reader/work/variation3_fixture.esa, with a JSON of what was written.

Usage: python variation3_fixture.py <brugdek_llsm-01.esa>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import objects_fixture as F  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402

RELA, ABSO = 1, 0
FROM_START, FROM_END = 0, 1
# name -> (edge index 0-based, coordinate definition, origin, x1, x2)
HINGES = {
    "LLSM-LH4": (0, RELA, FROM_END, 0.2, 0.7),
    "LLSM-LH5": (1, ABSO, FROM_START, 0.6, 2.2),
    "LLSM-LH6": (2, ABSO, FROM_END, 1.0, 3.0),
}
LOADS = {
    "LLSM-LF4": (3, RELA, FROM_END, 0.2, 0.7, -1100),
    "LLSM-LF5": (0, ABSO, FROM_START, 0.4, 1.9, -1200),
    "LLSM-LF6": (2, ABSO, FROM_END, 0.5, 2.5, -1300),
}


def hinge(i: int, name: str, edge: int, coord: int, origin: int, x1: float, x2: float) -> str:
    cells = [f'<p0 v="{name}"/>', F.ref(F.PLATE, 1, "D1", 1), f'<p2 v="{edge}"/>',
             '<p3 v="1"/>', '<p4 v="0"/>', '<p5 v="1"/>', '<p6 v="0"/>', '<p7 v="1"/>', '<p8 v="0"/>',
             '<p9 v="0"/>', '<p10 v="0"/>',
             f'<p11 v="{coord}"/>', f'<p12 v="{x1}"/>', f'<p13 v="{x2}"/>', f'<p14 v="{origin}"/>']
    return F.obj(9331 + i, name, cells)


def load(i: int, name: str, edge: int, coord: int, origin: int, x1: float, x2: float, value: float) -> str:
    cells = [F.ref(F.PLATE, 1, "D1", 0), f'<p1 i="8001" n="{F.CASE_A}"/>', '<p2 v="2"/>', '<p3 v="0"/>',
             f'<p4 v="{value}"/>', f'<p5 v="{value}"/>', '<p6 v="0"/>', '<p7 v="0"/>',
             f'<p8 v="{x1}"/>', f'<p9 v="{x2}"/>', f'<p10 v="{coord}"/>', f'<p11 v="{origin}"/>', f'<p12 v="{edge}"/>']
    return F.obj(9531 + i, name, cells)


def main(source: str) -> None:
    hinges = [hinge(i, n, *v) for i, (n, v) in enumerate(HINGES.items())]
    loads = [load(i, n, *v) for i, (n, v) in enumerate(LOADS.items())]
    body = "\n".join(F.table(*F.ids_from_def(p)[:1], p, F.ids_from_def(p)[1], [], objs)
                     for p, objs in (("DataAddScia.EP_LineHingeSurface.1", hinges),
                                     ("DataAddLoad.EP_LineForceSurface.1", loads)))
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<project xmlns="http://www.scia.cz">\n'
           f'   <def uri="{F.DEF.name}"/>\n{body}\n</project>\n')
    work = Path(__file__).resolve().parent / "work"
    work.mkdir(exist_ok=True)
    out = work / "variation3_fixture.esa"
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    r = run_update(Path(source), out, xml, timeout=600, def_file=F.DEF)
    written = {"hinges": HINGES, "loads": LOADS, "exit": r.exit_code, "message": r.message, "seconds": round(r.seconds, 1)}
    out.with_suffix(".json").write_text(json.dumps(written, indent=1), encoding="utf-8")
    print(r.exit_code, r.message, round(r.seconds, 1), out.exists())


if __name__ == "__main__":
    main(sys.argv[1])
