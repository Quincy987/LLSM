"""Where SCIA stores a free surface load's distribution, validity, direction and system, and its other values.

Writes, into a COPY of the demo deck, free surface loads that differ in one setting each, then lists the byte
offsets (from the end of the record's name) whose value follows that setting. Output: phase0/geometry/work.

Usage: python decode.py <brugdek_llsm-01.esa>
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src"))

import gxml as X  # noqa: E402
from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia.esa_file import iter_tables  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402

WORK = HERE / "work"
SQUARE = [(1.0, 1.0, 0.0), (3.0, 1.0, 0.0), (3.0, 2.5, 0.0), (1.0, 2.5, 0.0)]
VARIANTS = {f"V{k}": dict(validity=k) for k in range(7)}
VARIANTS.update({f"D{k}": dict(distribution=k, q2=-3000.0, q3=-4000.0) for k in range(1, 4)})
VARIANTS.update({f"R{k}": dict(direction=k) for k in range(2)})
VARIANTS.update({f"S{k}": dict(system=k) for k in range(1, 3)})


def build() -> str:
    objs = [X.free_surface(9701 + i, f"LLSM-FS-{n}", "BG1", SQUARE, -2000.0, **kw) for i, (n, kw) in enumerate(VARIANTS.items())]
    return X.project([X.table("DataAddLoad.EP_SurfaceForceFree.1", X.SURFACE_HEADERS, objs)])


def bodies(path: Path) -> dict[str, bytes]:
    out = {}
    for chunk in iter_tables(path.read_bytes()):
        if ec.table_name(chunk) == ec.FREE_SURFACE_LOADS:
            out.update({o.name: o.body for o in ec.objects(chunk) if o.name})
    return out


def main(source: str) -> None:
    WORK.mkdir(exist_ok=True)
    out = WORK / "decode.esa"
    xml = build()
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    r = run_update(Path(source), out, xml, timeout=600, def_file=X.DEF)
    print(r.exit_code, r.message, round(r.seconds, 1))
    b = bodies(out)
    mine = {n.removeprefix("LLSM-FS-"): body for n, body in b.items() if n.startswith("LLSM-FS-")}
    print("written:", sorted(mine), "lengths", sorted({len(x) for x in mine.values()}))
    base = mine["V0"]
    report = {}
    for group, key in (("V", "validity"), ("D", "distribution"), ("R", "direction"), ("S", "system")):
        names = [n for n in mine if n[0] == group]
        diffs = {n: [i for i in range(min(len(base), len(mine[n]))) if base[i] != mine[n][i]] for n in names}
        report[key] = {n: d[:12] for n, d in diffs.items()}
        print(key, {n: (len(mine[n]), d[:12]) for n, d in diffs.items()})
    # candidate bytes: the offset where every V<k> holds k
    lengths = {len(x) for x in mine.values() if True}
    for at in range(min(len(x) for x in mine.values())):
        if all(mine[f"V{k}"][at] == k for k in range(7)):
            print("validity byte candidate at", at)
        if all(mine[f"D{k}"][at] == k for k in range(1, 4)) and mine["V0"][at] == 0:
            print("distribution byte candidate at", at)
    (WORK / "decode.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
