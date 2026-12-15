"""Spike: move a whole saved model by a vector through ESA_XML updates, read it back, and calculate it.

Gate for the move tool (docs/verify/model-move.md). Sources are only read; every file goes to phase0/geometry/work.

  python spike.py fixture <brugdek_llsm-01.esa>   demo deck + supports, hinges, line supports, line hinge, plate and edge
                                                 loads, free surface loads of every distribution and validity kind
  python spike.py move                           M1 nodes only, M2 nodes + free surface loads, M3 the same in z only
  python spike.py calc                           LIN + results export of the fixture, M2 and M3; column forces compared
"""
from __future__ import annotations

import dataclasses
import json
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "phase0" / "reader"))
sys.path.insert(0, str(ROOT / "src"))

import gxml as X  # noqa: E402
import objects_fixture as F  # noqa: E402
from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402
from llsm.scia import esa_xml  # noqa: E402
from llsm.scia.load_xml import build_case_classes_update  # noqa: E402
from llsm.scia.xmlio import parse_xmlio  # noqa: E402

WORK = HERE / "work"
FIXTURE = WORK / "fixture.esa"
CASE_V = "LLSM-ML TS L1A 01"
VECTOR = (1.5, -2.0, 0.75)
VERTICAL = (0.0, 0.0, 3.0)
PLATE = [(0.5, 0.5), (5.5, 0.5), (5.5, 3.5), (0.5, 3.5)]


def at(z, corners=PLATE):
    return [(x, y, z) for x, y in corners]


# Free surface loads on the 6 x 4 m plate at z = 0: every distribution, validity kinds with the load plane on, above
# and below the plate, and each system. All in the variable case so one result class holds them.
FREE = {
    "LLSM-FS-U": dict(corners=at(0.0, [(1, 1), (3, 1), (3, 2.5), (1, 2.5)]), q1=-2000.0),
    "LLSM-FS-DX": dict(corners=at(0.0, [(3.5, 0.5), (5.5, 0.5), (5.5, 2), (3.5, 2)]), q1=-1000.0, q2=-3000.0,
                       distribution=1, validity=4),
    "LLSM-FS-DY": dict(corners=at(1.0, [(0.5, 2.5), (2.5, 2.5), (2.5, 3.5), (0.5, 3.5)]), q1=-1500.0, q2=-500.0,
                       distribution=2, validity=5),
    "LLSM-FS-3P": dict(corners=at(-1.0, [(3, 2.5), (5.5, 2.5), (5.5, 3.5), (3, 3.5)]), q1=-1000.0, q2=-2000.0,
                       q3=-4000.0, distribution=3, validity=6),
    "LLSM-FS-LCS": dict(corners=at(0.0, [(2, 1.5), (4, 1.5), (4, 3), (2, 3)]), q1=-800.0, system=1, validity=4),
}


def run(source: Path, out: Path, xml: str, def_file: Path = X.DEF, timeout: float = 900) -> dict:
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    r = esa_xml.run_update(source, out, xml, timeout=timeout, def_file=def_file)
    return {"exit": r.exit_code, "message": r.message, "seconds": round(r.seconds, 1), "output": out.exists()}


def fixture(source: str) -> None:
    WORK.mkdir(exist_ok=True)
    parts, loads = F.build()  # point supports LLSM-PS1/2 on P1/P2, hinges LLSM-H1..3 on C1..C3
    for key, progid in (("line_hinge", "DataAddScia.EP_LineHingeSurface.1"), ("surface", "DataAddLoad.EP_SurfaceForceSurface.1"),
                        ("line_surface", "DataAddLoad.EP_LineForceSurface.1")):
        clsid, table_id = F.ids_from_def(progid)
        parts.append(F.table(clsid, progid, table_id, [], loads[key]))
    free = [X.free_surface(9801 + i, n, CASE_V, **kw) for i, (n, kw) in enumerate(FREE.items())]
    parts.append(X.table("DataAddLoad.EP_SurfaceForceFree.1", X.SURFACE_HEADERS, free))
    step1 = WORK / "fixture_step1.esa"
    report = {"step1": run(Path(source), step1, X.project(parts))}
    # Line supports (beddings) on column C2, through the bedding tool's own writer.
    columns = {m.name: m for m in ef.read_esa(step1).members}
    c2 = columns["C2"]
    supports = [esa_xml.UpdateSupport(f"LLSM-LS{k}", "C2", c2.member_id, x1, x2, k_)
                for k, (x1, x2, k_) in enumerate([(0.0, 0.4, 2.0e6), (0.4, 1.0, 5.0e6)], start=1)]
    report["step2"] = run(step1, FIXTURE, esa_xml.build_update(supports), def_file=esa_xml.DEF_FILE)
    c = ec.read_contents(FIXTURE)
    report["contents"] = {
        "point_supports": [s.name for s in c.point_supports], "hinges": [h.name for h in c.hinges],
        "line_hinges": [h.name for h in c.line_hinges], "plate_loads": [p.name for p in c.plate_loads],
        "edge_loads": [e.name for e in c.edge_loads], "line_supports": [s.name for s in c.line_supports],
        "free_surface_loads": len(c.free_surface_loads), "tables": {t.label: t.status for t in c.tables}}
    (WORK / "fixture.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


# --- moving ----------------------------------------------------------------------------------------

def node_records(path: Path) -> dict[str, tuple[int, tuple[float, float, float]]]:
    """name -> (own id, (x, y, z)) from the node table (read_loads reads the coordinates)."""
    ids = {}
    for chunk in ef.iter_tables(path.read_bytes()):
        if ec.table_name(chunk) == ec.NODES:
            ids = {o.name: o.own_id for o in ec.objects(chunk) if o.name}
    loads = ef.read_loads(path)
    return {n.name: (ids.get(n.name), n.point) for n in loads.nodes}


def surface_bodies(path: Path) -> dict[str, bytes]:
    out = {}
    for chunk in ef.iter_tables(path.read_bytes()):
        if ec.table_name(chunk) == ec.FREE_SURFACE_LOADS:
            out.update({o.name: o.body for o in ec.objects(chunk) if o.name})
    return out


def surface_settings(body: bytes) -> dict | None:
    """A free surface load's settings, from its record (decode.py .. decode4.py): None when the record is not an
    Auto load in the measured layout (length 93 n + 733 for n corners, the load case GUID after the corners)."""
    n = struct.unpack_from("<I", body, 47)[0]
    guid = 91 + 24 * n + 69 * n + 2
    if not 3 <= n <= 64 or len(body) != 93 * n + 733 or body[guid:guid + 16] != ef.CASE_GUID:
        return None
    f = lambda k: struct.unpack_from("<d", body, guid + k)[0]  # noqa: E731
    return {"case_id": struct.unpack_from("<I", body, guid + 20)[0], "direction": body[guid + 399],
            "distribution": body[guid + 407], "validity": body[guid + 377], "system": body[guid + 463],
            "location": body[guid + 467], "q1": f(413), "q2": f(427), "q3": f(441)}


def move_xml(path: Path, d: tuple[float, float, float], with_loads: bool) -> str:
    nodes = ef.read_loads(path).nodes
    objs = [X.obj(9001 + i, n.name, [X.v(0, n.name), X.v(1, float(n.point[0] + d[0])), X.v(2, float(n.point[1] + d[1])),
                                     X.v(3, float(n.point[2] + d[2]))]) for i, n in enumerate(nodes)]
    tables = [X.table("EP_DSG_Elements.EP_StructNode.1", ["Name", "Coord X", "Coord Y", "Coord Z"], objs)]
    if with_loads:
        # Every column up to the geometry, as read (a gap: "Unknown element 'row'"); the corners moved.
        cases = ec.read_contents(path).cases
        bodies = surface_bodies(path)
        sobjs = []
        for i, s in enumerate(ef.read_loads(path).surfaces):
            st = surface_settings(bodies[s.name])
            assert st is not None and st["validity"] != 3, s.name
            sobjs.append(X.free_surface(9501 + i, s.name, cases[st["case_id"]],
                                        [(x + d[0], y + d[1], z + d[2]) for x, y, z in s.corners], st["q1"], st["q2"],
                                        st["q3"], st["distribution"], st["validity"], st["direction"], st["system"],
                                        location=st["location"]))
        tables.append(X.table("DataAddLoad.EP_SurfaceForceFree.1", X.SURFACE_HEADERS, sobjs))
    return X.project(tables)


def _shifted(a, b, d, tol=1e-9) -> bool:
    return all(abs(bb - aa - dd) <= tol for aa, bb, dd in zip(a, b, d))


def _float_windows(before: bytes, after: bytes) -> list[int]:
    return [i for i in range(len(before)) if before[i] != after[i]]


def check(before: Path, after: Path, d: tuple[float, float, float], loads_moved: bool) -> dict:
    out: dict = {}
    nb, na = node_records(before), node_records(after)
    out["nodes"] = {"before": len(nb), "after": len(na),
                    "same_ids": all(nb[n][0] == na.get(n, (None,))[0] for n in nb),
                    "shifted": sum(1 for n in nb if n in na and _shifted(nb[n][1], na[n][1], d))}
    mb, ma = {m.name: m for m in ef.read_esa(before).members}, {m.name: m for m in ef.read_esa(after).members}
    out["members_shifted"] = sum(1 for n in mb if _shifted(mb[n].begin, ma[n].begin, d) and _shifted(mb[n].end, ma[n].end, d))
    pb, pa = {p.name: p for p in ef.read_loads(before).plates}, {p.name: p for p in ef.read_loads(after).plates}
    out["plates_shifted"] = sum(1 for n in pb if all(_shifted(a, b, d) for a, b in zip(pb[n].outline, pa[n].outline)))
    sb, sa = {s.name: s for s in ef.read_loads(before).surfaces}, {s.name: s for s in ef.read_loads(after).surfaces}
    want = d if loads_moved else (0.0, 0.0, 0.0)
    out["free_surface_loads"] = {"before": len(sb), "after": len(sa),
                                 "corners_as_expected": sum(1 for n in sb if n in sa and all(
                                     _shifted(a, b, want) for a, b in zip(sb[n].corners, sa[n].corners))),
                                 "values_same": sum(1 for n in sb if n in sa and sb[n].value == sa[n].value and sb[n].case_id == sa[n].case_id)}
    bb, ba = surface_bodies(before), surface_bodies(after)
    settings_kept, other_bytes = 0, {}
    for n in bb:
        b0, b1 = bb[n], ba.get(n, b"")
        count = struct.unpack_from("<I", b0, 47)[0]
        guid = 91 + 24 * count + 69 * count + 2
        same = len(b0) == len(b1) and surface_settings(b0) == surface_settings(b1) and surface_settings(b0) is not None
        settings_kept += same
        if len(b0) == len(b1):
            changed = _float_windows(b0, b1)
            first = 91 + 24 * count
            coords = {first + 69 * k + dd + j for k in range(count) for dd in (0, 12, 24) for j in range(8)}
            stray = [i for i in changed if i not in coords]
            if stray:
                other_bytes[n] = stray[:12]
    out["free_surface_settings_kept"] = settings_kept
    out["free_surface_bytes_changed_outside_corners"] = {k: v for k, v in list(other_bytes.items())[:8]}
    out["free_surface_bytes_changed_outside_corners_count"] = len(other_bytes)
    cb, ca = ec.read_contents(before), ec.read_contents(after)
    diff = []
    for f in dataclasses.fields(cb):
        if f.name in ("members", "free_surface_loads", "tables", "warnings", "counts", "saved_by"):
            continue
        if getattr(cb, f.name) != getattr(ca, f.name):
            diff.append(f.name)
    out["contents_other_changes"] = diff
    lb, la = ef.read_report_index(before).counts, ef.read_report_index(after).counts
    out["object_log_changes"] = {k: (lb.get(k), la.get(k)) for k in sorted(set(lb) | set(la)) if lb.get(k) != la.get(k)}
    out["result_sets"] = [ef.read_report_index(before).result_sets, ef.read_report_index(after).result_sets]
    return out


def move() -> None:
    report = {}
    for key, src, d, loads in (("M1_nodes_only", FIXTURE, VECTOR, False), ("M2_nodes_and_loads", FIXTURE, VECTOR, True),
                               ("M3_vertical", FIXTURE, VERTICAL, True)):
        out = WORK / f"{key}.esa"
        r = run(src, out, move_xml(src, d, loads))
        if out.exists():
            r["check"] = check(src, out, d, loads)
        report[key] = r
        print("==", key, json.dumps(r, indent=1, default=str)[:3000])
    (WORK / "move.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")


# --- calculation ----------------------------------------------------------------------------------

def forces(path: Path, folder: Path, cases: list[str]) -> dict:
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(cases), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / f"{path.stem}.results.xml"
    started = time.time()
    r = esa_xml.run_on_copy(path, folder, "LIN", [str(update), f"-x{out}"], 1800)
    data = {"exit": r.exit_code, "message": r.message, "seconds": round(time.time() - started, 1), "rows": {}}
    if out.exists():
        for t in parse_xmlio(out):
            if t.name.startswith("Interne 1D-krachten") and t.selection in cases:
                for row in t.rows:
                    c = dict(zip(t.columns, row))
                    key = f"{t.selection}|{c.get('Naam')}|{c.get('dx')}"
                    data["rows"][key] = {k: c.get(k) for k in ("N", "V_y", "V_z", "M_x", "M_y", "M_z")}
    return data


def calc() -> None:
    cases = ["BG1", CASE_V]
    out = {}
    with tempfile.TemporaryDirectory(prefix="llsm-move-calc-", ignore_cleanup_errors=True) as temp:
        for label, path in (("fixture", FIXTURE), ("M2", WORK / "M2_nodes_and_loads.esa"), ("M3", WORK / "M3_vertical.esa")):
            out[label] = forces(path, Path(temp), cases)
            print(label, {k: v for k, v in out[label].items() if k != "rows"}, len(out[label]["rows"]), "rows")
    base = out["fixture"]["rows"]
    for label in ("M2", "M3"):
        rows = out[label]["rows"]
        worst, missing = 0.0, [k for k in base if k not in rows]
        for k, vals in base.items():
            for q, a in vals.items():
                b = rows.get(k, {}).get(q)
                if a not in (None, "") and b not in (None, ""):
                    worst = max(worst, abs(float(a) - float(b)))
        print(f"{label}: rows {len(rows)} of {len(base)}, missing {len(missing)}, largest difference {worst:.6g} (N or Nm)")
        out[label]["largest_difference"] = worst
        out[label]["missing"] = missing[:10]
    (WORK / "calc.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"fixture": lambda: fixture(sys.argv[2]), "move": move, "calc": calc}[sys.argv[1]]()
