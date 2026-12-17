"""Spike: do the 14 kinds that refuse bridge N01 follow its nodes when it is moved? (docs/verify/model-move.md)

The source is a copy of N01 (read only); every file goes to phase0/move_kinds/work (gitignored).

  python spike.py s0 <model.esa>                    every record of each refused kind walked vs SCIA's count
  python spike.py move <model.esa> <label> dx dy dz the move tool's own write with the refusal bypassed HERE ONLY
  python spike.py diff <before.esa> <after.esa> dx dy dz   per kind, record by record (by own id): identical,
                                                    shifted by the vector, stuck (holds an old node coordinate),
                                                    other; and every table's count before/after
"""
from __future__ import annotations

import collections
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llsm.move import apply as apply_mod  # noqa: E402
from llsm.move import plan as plan_mod  # noqa: E402
from llsm.move import records, tables  # noqa: E402
from llsm.move.plan import MoveRequest  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402

WORK = HERE / "work"


def refused_kinds(path: Path) -> tuple[dict[str, int], list[str]]:
    counts = {k: v for k, v in ef.read_report_index(path).counts.items() if v}
    return counts, [k for k in counts if tables.classify(k) == "unknown"]


def s0(model: str) -> dict:
    counts, kinds = refused_kinds(Path(model))
    recs = records.all_records(Path(model), tuple(kinds))
    out = {}
    for k in kinds:
        rs = recs[k]
        names = collections.Counter(r.name for r in rs if r.name)
        out[k] = {"logged": counts[k], "walked": len(rs), "named": sum(1 for r in rs if r.name),
                  "sharing_a_name": sum(n for n in names.values() if n > 1),
                  "problem": records.walked_as_logged(rs, counts[k])}
    return out


def move(model: str, label: str, d: tuple[float, float, float]) -> dict:
    """apply_move with the 14 kinds counted as 'no place' for this run only, so the tool's own write and read-back run."""
    WORK.mkdir(exist_ok=True)
    real_sort = tables.sort

    def bypass(counts):
        out = real_sort(counts)
        out["no place in the model"].update(out["unknown"])
        out["unknown"] = {}
        return out
    plan_mod.tables.sort = bypass
    # N01 also holds 9 plates whose outline the load reader does not resolve: the plan refuses those (found here);
    # for this measurement they are left out of the plan's read, so they are not compared (said in the result).
    real_loads = plan_mod.ef.read_loads
    skipped: list[str] = []

    def readable_plates(path):
        loads = real_loads(path)
        skipped[:] = [p.name for p in loads.plates if not p.outline]
        loads.plates = [p for p in loads.plates if p.outline]
        return loads
    plan_mod.ef.read_loads = readable_plates
    try:
        folder = WORK / label
        folder.mkdir(exist_ok=True)
        started = time.time()
        result = apply_mod.apply_move(Path(model), MoveRequest(*d), out_dir=folder, progress=print)
        result["total_seconds"] = round(time.time() - started, 1)
        result["plates_not_compared"] = list(skipped)
    finally:
        plan_mod.tables.sort = real_sort
        plan_mod.ef.read_loads = real_loads
    (WORK / f"{label}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    return result


def _f64s(data: bytes) -> dict[int, float]:
    return {i: struct.unpack_from("<d", data, i)[0] for i in range(0, len(data) - 7)}


def diff(before: str, after: str, d: tuple[float, float, float]) -> dict:
    counts_b, kinds = refused_kinds(Path(before))
    counts_a = {k: v for k, v in ef.read_report_index(Path(after)).counts.items() if v}
    nodes = ef.read_loads(Path(before)).nodes
    coords = [set(round(n.point[k], 9) for n in nodes) for k in range(3)]  # node x, y, z values
    distinct = [{v for v in coords[k] if abs(v) > 1e-6} for k in range(3)]
    rb = records.all_records(Path(before), tuple(kinds))
    ra = records.all_records(Path(after), tuple(kinds))
    out = {"counts_changed": {k: [counts_b.get(k, 0), counts_a.get(k, 0)]
                              for k in sorted(set(counts_b) | set(counts_a)) if counts_b.get(k, 0) != counts_a.get(k, 0)},
           "kinds": {}}
    for k in kinds:
        a_by_id = {r.own_id: r for r in ra[k]}
        verdict = collections.Counter()
        examples = []
        holds = 0
        for r in rb[k]:
            new = a_by_id.get(r.own_id)
            if new is None:
                verdict["lost"] += 1
                continue
            # what the record holds: f64 windows equal to a node coordinate (distinct non-zero values)
            vals = _f64s(r.data)
            at_coord = {i: (axis, v) for i, v in vals.items() for axis in range(3)
                        if any(abs(v - c) < 1e-9 for c in distinct[axis])}
            holds += bool(at_coord)
            if new.data == r.data:
                stuck = [i for i, (axis, v) in at_coord.items()]
                verdict["identical, holds node coordinates (stuck)" if stuck else "identical"] += 1
                if stuck and len(examples) < 3:
                    examples.append({"own_id": r.own_id, "name": r.name, "stuck_at": stuck[:6]})
                continue
            if len(new.data) != len(r.data):
                verdict["other length"] += 1
                if len(examples) < 3:
                    examples.append({"own_id": r.own_id, "name": r.name, "lengths": [len(r.data), len(new.data)]})
                continue
            points = {}
            for axis in range(3):
                for c in distinct[axis] | {0.0}:
                    points.setdefault(c, set()).add(round(c + d[axis], 12))
            bad = records_unexplained(r.data, new.data, points)
            if not bad:
                verdict["shifted by the vector"] += 1
            else:
                verdict["differs otherwise"] += 1
                if len(examples) < 3:
                    examples.append({"own_id": r.own_id, "name": r.name, "bytes": len(bad), "first": bad[:8]})
        added = len([r for r in ra[k] if r.own_id not in {x.own_id for x in rb[k]}])
        out["kinds"][k] = {"compared": len(rb[k]), "verdicts": dict(verdict), "added": added,
                           "records_holding_node_coordinates": holds, "examples": examples}
    return out


def records_unexplained(a: bytes, b: bytes, points: dict[float, set[float]]) -> list[int]:
    from llsm.piles.records import unexplained
    return unexplained(a, b, {}, points)


if __name__ == "__main__":
    step = sys.argv[1]
    if step == "s0":
        print(json.dumps(s0(sys.argv[2]), indent=1))
    elif step == "move":
        r = move(sys.argv[2], sys.argv[3], tuple(float(v) for v in sys.argv[4:7]))
        print(json.dumps({k: r.get(k) for k in ("ok", "output", "moved", "mismatches", "other_changes", "seconds",
                                                 "total_seconds", "problems", "esa_xml", "plates_not_compared")}, indent=1, default=str))
    elif step == "diff":
        r = diff(sys.argv[2], sys.argv[3], tuple(float(v) for v in sys.argv[4:7]))
        (WORK / f"diff_{Path(sys.argv[3]).stem}.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
        print(json.dumps(r, indent=1, default=str))


# --- S6: an internal edge on the demo deck, moved and calculated -------------------------------------

DECK = Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"
CASES = ["BG1", "LLSM-ML TS L1A 01"]


def s6_fixture() -> Path:
    """The deck with two nodes on plate D1 and an internal edge between them (written through viktor_full)."""
    sys.path.insert(0, str(ROOT / "phase0" / "moving_load"))
    import xmlgen as G  # noqa: PLC0415
    from llsm.scia import esa_xml  # noqa: PLC0415
    defs = ROOT / "phase0" / "xml_route" / "defs" / "viktor_full.xml.def"
    nodes = G.container("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1",
                        "B1A479D4-C299-4862-8A70-3BA1B0C684B0", "Node", ["Name", "Coord X", "Coord Y", "Coord Z"],
                        [G.obj(9001, "I1", {0: "I1", 1: 2.0, 2: 1.0, 3: 0.0}),
                         G.obj(9002, "I2", {0: "I2", 1: 4.0, 2: 3.0, 3: 0.0})])
    geometry = G.Raw("""<pX t="">
             <h><h0 t="Closed curve"/><h1 t="Node"/><h2 t="Edge"/></h>
               <row id="0"><p0 v="0"/><p1 i="9001" n="I1"/><p2 v="0"/></row>
               <row id="1"><p0 v="0"/><p1 i="9002" n="I2"/><p2 v="0"/></row>
           </pX>""")
    edge = G.container("{4FCA60AD-9308-468B-BD02-3D4E17830029}", "EP_DSG_Elements.EP_SlabInternalEdge.1",
                       "A6620110-E326-4CEE-BF06-F283C9982153", "Internal edge", ["Name", "2D member", "Table of geometry"],
                       [G.obj(9003, "LLSM-IE1", {0: "LLSM-IE1", 1: G.Ref(8001, "D1"), 2: geometry})])
    xml = G.project(defs.name, nodes, edge)
    out = WORK / "s6_fixture.esa"
    WORK.mkdir(exist_ok=True)
    (WORK / "s6_fixture.xml").write_text(xml, encoding="utf-8")
    run = esa_xml.run_update(DECK, out, xml, def_file=defs)
    print({"exit": run.exit_code, "message": run.message, "seconds": round(run.seconds, 1), "output": out.exists()})
    return out


def s6_forces(model: Path, folder: Path) -> dict:
    import shutil  # noqa: PLC0415
    from llsm.scia import esa_xml  # noqa: PLC0415
    from llsm.scia.load_xml import build_case_classes_update  # noqa: PLC0415
    from llsm.scia.xmlio import parse_xmlio  # noqa: PLC0415
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(CASES), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / "results.xml"
    run = esa_xml.run_on_copy(model.resolve(), folder, "LIN", [str(update), f"-x{out}"], 1800)
    rows = {}
    for t in parse_xmlio(out) if out.exists() else []:
        if t.name.startswith("Interne 1D-krachten") and t.selection in CASES:
            for raw in t.rows:
                c = dict(zip(t.columns, raw))
                rows[f"{t.selection}|{c['Naam']}|{c['dx']}"] = {q: float(c[q]) for q in ("N", "V_y", "V_z", "M_x", "M_y", "M_z")}
    return {"message": run.message, "rows": rows}


DERIVED = ("DataAddLoad.8.00.EP_GeneratedForceSur.1", "DataAddSupport.8.00.EP_CSSBucklingPro.1",
           "DataAddSupport.EP_3DMeshData.1")


def calculated(model: Path) -> Path:
    """The model after SCIA's linear calculation, saved (-tESA keeps no results but keeps what SCIA derived)."""
    from llsm.scia import esa_xml  # noqa: PLC0415
    folder = (WORK / "S6_lin").resolve()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{model.stem}_LIN.esa"
    run = esa_xml.run_on_copy(model.resolve(), folder, "LIN", ["-tESA", f"-o{out}"], 1800)
    print({"LIN": run.message, "seconds": round(run.seconds, 1), "output": out.exists()})
    return out


def s6() -> dict:
    fixture = calculated(s6_fixture())
    derived_before = {k: ef.read_report_index(fixture).counts.get(k, 0) for k in DERIVED}
    moved = move(str(fixture), "S6_moved", (1.5, -2.0, 0.75))
    kind = "EP_DSG_Elements.EP_SlabInternalEdge.1"
    before = records.all_records(fixture, (kind,))[kind]
    after = records.all_records(Path(moved["output"]), (kind,))[kind]
    derived_after = {k: ef.read_report_index(Path(moved["output"])).counts.get(k, 0) for k in DERIVED}
    report = {"derived_before_move": derived_before, "derived_after_move": derived_after,
              "move": {k: moved.get(k) for k in ("ok", "output", "moved", "mismatches", "other_changes")},
              "edge_before": [(r.own_id, r.name, len(r.data)) for r in before],
              "edge_identical": [r.data == next((a.data for a in after if a.own_id == r.own_id), None) for r in before]}
    base = s6_forces(fixture, WORK / "S6_calc_base")
    shifted = s6_forces(Path(moved["output"]), WORK / "S6_calc_moved")
    worst = max((abs(v - shifted["rows"][k][q]) for k, vals in base["rows"].items() for q, v in vals.items()
                 if k in shifted["rows"]), default=None)
    report["calculation"] = {"base": base["message"], "moved": shifted["message"], "rows": [len(base["rows"]), len(shifted["rows"])],
                             "largest_difference": worst}
    (WORK / "s6.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


if __name__ == "__main__" and sys.argv[1] == "s6":
    print(json.dumps(s6(), indent=1, default=str))
