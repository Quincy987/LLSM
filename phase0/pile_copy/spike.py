"""Spike: copy a pile (a 1D member with its beddings, foot support and head hinge) in a saved model through ESA_XML.

Gate for the pile copy tool (docs/verify/pile-copy.md). Sources are only read; every file goes to
phase0/pile_copy/work (gitignored).

  python spike.py fixture <brugdek_llsm-01.esa>   the demo deck; column C2 gets three beddings and a head hinge
                                                 (its foot already has the fixed support Sn2); then calculated
  python spike.py copy                           G1/G2: a copy of C2 at (3, 2) with its node, support, hinge and
                                                 beddings; A without, B with the plate's internal node at its head
  python spike.py calc                           G3: LIN + results export of the fixture, A and B; N per column
  python spike.py refs                           members with a second section and on a second layer: which bytes
                                                 of a member record name them
  python spike.py one                            everything in one run: C6 copies C1 with a head hinge added (G4),
                                                 C7 copies C2, C8 copies C2 outside the plate (control)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "phase0" / "moving_load"))
sys.path.insert(0, str(ROOT / "phase0" / "reader"))
sys.path.insert(0, str(ROOT / "src"))

import objects_fixture as F  # noqa: E402
import xmlgen as G  # noqa: E402
from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402
from llsm.scia import esa_xml  # noqa: E402
from llsm.scia.load_xml import build_case_classes_update  # noqa: E402
from llsm.scia.xmlio import parse_xmlio  # noqa: E402

WORK = HERE / "work"
FIXTURE = WORK / "fixture.esa"
FULL_DEF = F.DEF
CASES = ["BG1", "LLSM-ML TS L1A 01"]
# Beddings on C2 (it runs from its foot Q2 at z = -1 to its head P2 at z = 0): relative from the foot.
BEDDINGS = [(0.0, 0.3, 1.0e6), (0.3, 0.7, 3.0e6), (0.7, 1.0, 6.0e6)]
FREE, RIGID = 0, 1
HEAD_HINGE = [(RIGID, 0), (RIGID, 0), (RIGID, 0), (RIGID, 0), (FREE, 0), (FREE, 0)]  # ux uy uz fix rigid; fiy fiz free
TARGET = (3.0, 2.0)
PLATE_CORNERS = ["P1", "P2", "P3", "P4"]


def run(source: Path, out: Path, xml: str, def_file: Path = FULL_DEF, timeout: float = 900) -> dict:
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    r = esa_xml.run_update(source, out, xml, timeout=timeout, def_file=def_file)
    return {"exit": r.exit_code, "message": r.message, "seconds": round(r.seconds, 1), "output": out.exists(),
            "log_tail": r.log[-600:] if not out.exists() or r.exit_code else ""}


def hinge_obj(oid: int, name: str, beam: str, beam_id: int, position: int, dofs) -> str:
    cells = [f'<p0 v="{name}"/>', F.ref(F.BEAM, beam_id, beam, 1), f'<p2 v="{position}"/>']
    for k, (kind, value) in enumerate(dofs):
        cells += [f'<p{3 + 2 * k} v="{kind}"/>', f'<p{4 + 2 * k} v="{value}"/>']
    return F.obj(oid, name, cells)


def hinges_table(objs: list[str]) -> str:
    return F.table("{56DE8D92-C9D3-11D4-A46B-00C06C542707}", "DataAddScia.EP_Hinge.1",
                   "DEED8AA5-977E-4D07-B13F-985BF2AB9A65", [], objs)


def project(*parts: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<project xmlns="http://www.scia.cz">
   <def uri="{FULL_DEF.name}"/>
{chr(10).join(parts)}
</project>
"""


def describe(path: Path, members=("C1", "C2", "C3", "C4", "C5")) -> dict:
    c = ec.read_contents(path)
    loads = ef.read_loads(path)
    return {
        "nodes": {n.name: n.point for n in loads.nodes},
        "members": {m.name: [m.begin, m.end] for m in c.members if m.name in members},
        "point_supports": [(s.name, s.node, [(f.direction, f.kind, f.stiffness) for f in s.freedoms or ()]) for s in c.point_supports],
        "hinges": [(h.name, h.member, h.position, [(f.direction, f.kind, f.stiffness) for f in h.freedoms or ()]) for h in c.hinges],
        "line_supports": [(s.name, getattr(s, "member", None) or getattr(s, "member_id", None), s.x1, s.x2,
                           s.stiffness_y, s.stiffness_z) for s in c.line_supports],
        "counts": {k: v for k, v in ef.read_report_index(path).counts.items()
                   if k.startswith(("EP_DSG_Elements.EP_", "DataAdd"))},
    }


def fixture(source: str) -> None:
    WORK.mkdir(exist_ok=True)
    step1 = WORK / "fixture_step1.esa"
    report = {"step1": run(Path(source), step1, project(hinges_table([
        hinge_obj(9201, "LLSM-H-C2", "C2", 2, 1, HEAD_HINGE)])))}
    c2 = {m.name: m for m in ef.read_esa(step1).members}["C2"]
    supports = [esa_xml.UpdateSupport(f"LLSM-LS{k}", "C2", c2.member_id, x1, x2, s)
                for k, (x1, x2, s) in enumerate(BEDDINGS, start=1)]
    report["step2"] = run(step1, FIXTURE, esa_xml.build_update(supports), def_file=esa_xml.DEF_FILE)
    report["contents"] = describe(FIXTURE)
    (WORK / "fixture.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


# --- G1/G2: the copy -----------------------------------------------------------------------------------

def copy_xml(with_internal_node: bool, source_member="C2", hinge=True, suffix="5") -> str:
    """Nodes, member, foot support and head hinge of the copy; the plate D1 rewritten with an internal node."""
    x, y = TARGET
    head, foot, member = f"P{suffix}", f"Q{suffix}", f"C{suffix}"
    parts = [G.container("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1",
                         "B1A479D4-C299-4862-8A70-3BA1B0C684B0", "Node", ["Name", "Coord X", "Coord Y", "Coord Z"],
                         [G.obj(9001, head, {0: head, 1: x, 2: y, 3: 0.0}), G.obj(9002, foot, {0: foot, 1: x, 2: y, 3: -1.0})]),
             G.container("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1",
                         "C0A38299-A246-4843-AECC-EBEE7CEFD582", "Member 1D",
                         ["Name", "Layer", "Beg. node", "End node", "Cross-section"],
                         [G.obj(9003, member, {0: member, 2: G.Ref(9002, foot), 3: G.Ref(9001, head),
                                               4: G.Ref(8001, "column_d400")})]),
             G.container("{1CBCA4DE-355B-40F7-A91D-8EFD26A6404D}", "DataAddSupport.EP_PointSupportPoint.1",
                         "C32168B2-FDF9-4E8E-8AE7-DE29D9FEC4E4", "Supports in node",
                         ["Name", "Reference Table", "Constraint", "Type", "X", "Stiffness X", "Y", "Stiffness Y", "Z",
                          "Stiffness Z", "Rx", "Stiffness Rx", "Ry", "Stiffness Ry", "Rz", "Stiffness Rz", "Default size",
                          "System"],
                         [G.obj(9004, f"Sn{suffix}", {0: f"Sn{suffix}", 1: G.member_ref(G.NODE, 9002, foot), 2: 0, 3: 0,
                                                       4: 1, 6: 1, 8: 1, 10: 1, 12: 1, 14: 1, 17: 0})])]
    if hinge:
        parts.append(hinges_table([hinge_obj(9005, f"LLSM-H-{member}", member, 9003, 1, HEAD_HINGE)]))
    if with_internal_node:
        rows = "\n".join(f'               <row id="{i}"><p0 v="1"/><p1 i="{8101 + i}" n="{n}"/><p2 v="0"/></row>'
                         for i, n in enumerate(PLATE_CORNERS))
        geometry = G.Raw(f"""<pX t="">
             <h><h0 t="Closed curve"/><h1 t="Node"/><h2 t="Edge"/></h>
{rows}
           </pX>""")
        internal = G.Raw(f"""<pX t="">
             <h><h0 t="Index"/><h1 t="Node"/></h>
               <row id="0"><p0 v="1"/><p1 i="9001" n="{head}"/></row>
           </pX>""")
        parts.append(G.container("{8708ED31-8E66-11D4-AD94-F6F5DE2BE344}", "EP_DSG_Elements.EP_Plane.1",
                                 "C92EDB4A-35EE-43AB-A36B-6D136E7259A2", "Member 2D",
                                 ["Name", "Layer", "Material", "Type", "Thickness", "Table of geometry", "Internal nodes",
                                  "Swap orientation", "LCS angle", "FEM model"],
                                 [G.obj(9006, "D1", {0: "D1", 2: G.Ref(8201, "C20/25"), 3: 0, 4: 0.3, 5: geometry,
                                                     6: internal, 9: 0})]))
    return project(*parts)


def beddings_on(path: Path, member: str) -> list[esa_xml.UpdateSupport]:
    m = {m.name: m for m in ef.read_esa(path).members}[member]
    return [esa_xml.UpdateSupport(f"LLSM-LS{member}-{k}", member, m.member_id, x1, x2, s)
            for k, (x1, x2, s) in enumerate(BEDDINGS, start=1)]


def copy() -> None:
    report = {}
    for label, internal in (("A_no_internal_node", False), ("B_internal_node", True)):
        step = WORK / f"{label}_step1.esa"
        out = WORK / f"{label}.esa"
        report[label] = {"step1": run(FIXTURE, step, copy_xml(internal))}
        if step.exists():
            report[label]["step2"] = run(step, out, esa_xml.build_update(beddings_on(step, "C5")),
                                         def_file=esa_xml.DEF_FILE)
        if out.exists():
            report[label]["contents"] = describe(out)
            report[label]["records"] = member_bytes(out)
    report["fixture_records"] = member_bytes(FIXTURE)
    (WORK / "copy.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, indent=1, default=str))


def member_bytes(path: Path) -> dict:
    """Each member's record, as hex, and its length: to compare the copy with its source outside names, ids, points."""
    out = {}
    for chunk in ef.iter_tables(path.read_bytes()):
        if ec.table_name(chunk) == ec.BEAMS:
            for o in ec.objects(chunk):
                out[o.name] = {"own_id": o.own_id, "length": len(o.body), "hex": o.body.hex()}
    return out


# --- G3: calculation -------------------------------------------------------------------------------------

def forces(path: Path, folder: Path) -> dict:
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(CASES), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / f"{path.stem}.results.xml"
    started = time.time()
    r = esa_xml.run_on_copy(path, folder, "LIN", [str(update), f"-x{out}"], 1800)
    data = {"exit": r.exit_code, "message": r.message, "seconds": round(time.time() - started, 1), "rows": {}}
    if out.exists():
        for t in parse_xmlio(out):
            if t.name.startswith("Interne 1D-krachten") and t.selection in CASES:
                for row in t.rows:
                    c = dict(zip(t.columns, row))
                    key = f"{t.selection}|{c.get('Naam')}|{c.get('dx')}"
                    data["rows"][key] = {k: c.get(k) for k in ("N", "V_y", "V_z", "M_x", "M_y", "M_z")}
    return data


def calc(labels=None) -> None:
    labels = labels or ("fixture", "A_no_internal_node", "B_internal_node")
    out = {}
    with tempfile.TemporaryDirectory(prefix="llsm-pile-calc-", ignore_cleanup_errors=True) as temp:
        for label in labels:
            path = FIXTURE if label == "fixture" else WORK / f"{label}.esa"
            if path.exists():
                out[label] = forces(path, Path(temp))
                print(label, {k: v for k, v in out[label].items() if k != "rows"}, len(out[label]["rows"]), "rows")
    for label, data in out.items():
        summary = {}
        for case in CASES:
            per = {}
            for key, row in data["rows"].items():
                c, member, dx = key.split("|")
                if c == case and row.get("N") not in (None, ""):
                    per.setdefault(member, []).append((float(dx), float(row["N"]), row.get("M_y"), row.get("M_z")))
            summary[case] = {m: {"N_foot": min(v)[1], "N_head": max(v)[1], "My_head": max(v)[2], "Mz_head": max(v)[3]}
                             for m, v in per.items()}
            summary[case]["sum_N_foot"] = round(sum(s["N_foot"] for s in summary[case].values()), 3)
        data["summary"] = summary
        print(label, json.dumps(summary, indent=1))
    (WORK / f"calc_{'_'.join(out)}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


# --- C: everything in one run; G4 a head hinge added to a copy of C1; a control pile outside the plate ------

# (suffix, x, y, hinge, beddings): C6 copies C1 (no hinge of its own) with a head hinge added; C7 copies C2 whole;
# C8 copies C2 outside the plate, to see that the connection comes from the plate.
ONE_RUN = [("6", 1.5, 1.0, True, False), ("7", 4.5, 1.0, True, True), ("8", 8.0, 2.0, True, True)]


def one_run_xml() -> str:
    node_objs, beam_objs, support_objs, hinge_objs, bedding_objs = [], [], [], [], []
    for k, (suffix, x, y, hinge, beddings) in enumerate(ONE_RUN):
        base = 9000 + 10 * k
        head, foot, member = f"P{suffix}", f"Q{suffix}", f"C{suffix}"
        node_objs += [G.obj(base + 1, head, {0: head, 1: x, 2: y, 3: 0.0}), G.obj(base + 2, foot, {0: foot, 1: x, 2: y, 3: -1.0})]
        beam_objs.append(G.obj(base + 3, member, {0: member, 2: G.Ref(base + 2, foot), 3: G.Ref(base + 1, head),
                                                  4: G.Ref(8001, "column_d400")}))
        support_objs.append(G.obj(base + 4, f"Sn{suffix}", {0: f"Sn{suffix}", 1: G.member_ref(G.NODE, base + 2, foot), 2: 0,
                                                            3: 0, 4: 1, 6: 1, 8: 1, 10: 1, 12: 1, 14: 1, 17: 0}))
        if hinge:
            hinge_objs.append(hinge_obj(base + 5, f"LLSM-H-{member}", member, base + 3, 1, HEAD_HINGE))
        if beddings:
            bedding_objs += [esa_xml._support_object(base + 6 + j, esa_xml.UpdateSupport(
                f"LLSM-LS{member}-{j + 1}", member, base + 3, x1, x2, st)) for j, (x1, x2, st) in enumerate(BEDDINGS)]
    head = "\n".join(f'            <h{i} t="{t}"/>' for i, t in enumerate(esa_xml._HEADERS))
    beddings_table = f"""   <container id="{{61FC64DE-5B75-4074-BF61-DA1AAA0A194C}}" t="DataAddSupport.EP_LineSupportLine.1">
      <table id="F1872059-F8EE-4009-8094-18C23FDC874D" t="DataAddSupport.EP_LineSupportLine.1" name="Line supports on beam">
         <h>
{head}
         </h>
{"".join(bedding_objs)}
      </table>
   </container>"""
    return project(
        G.container("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1",
                    "B1A479D4-C299-4862-8A70-3BA1B0C684B0", "Node", ["Name", "Coord X", "Coord Y", "Coord Z"], node_objs),
        G.container("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1",
                    "C0A38299-A246-4843-AECC-EBEE7CEFD582", "Member 1D",
                    ["Name", "Layer", "Beg. node", "End node", "Cross-section"], beam_objs),
        G.container("{1CBCA4DE-355B-40F7-A91D-8EFD26A6404D}", "DataAddSupport.EP_PointSupportPoint.1",
                    "C32168B2-FDF9-4E8E-8AE7-DE29D9FEC4E4", "Supports in node",
                    ["Name", "Reference Table", "Constraint", "Type", "X", "Stiffness X", "Y", "Stiffness Y", "Z",
                     "Stiffness Z", "Rx", "Stiffness Rx", "Ry", "Stiffness Ry", "Rz", "Stiffness Rz", "Default size",
                     "System"], support_objs),
        hinges_table(hinge_objs), beddings_table)


def one() -> None:
    out = WORK / "C_one_run.esa"
    report = {"run": run(FIXTURE, out, one_run_xml())}
    if out.exists():
        report["contents"] = describe(out, members=tuple(f"C{s[0]}" for s in ONE_RUN))
        report["records"] = member_bytes(out)
    (WORK / "one.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "records"}, indent=1, default=str))


if __name__ == "__main__" and sys.argv[1] != "refs":
    {"fixture": lambda: fixture(sys.argv[2]), "copy": copy, "calc": lambda: calc(tuple(sys.argv[2:]) or None),
     "one": one}[sys.argv[1]]()


# --- where a member record names its cross-section and its layer -----------------------------------------

def refs() -> None:
    """C9 with a second section (column_d500), C10 on a second layer (Laag2), C11 with both: which bytes change."""
    members = [("9", 1.0, 3.0, "column_d500", None), ("10", 2.0, 3.0, "column_d400", "Laag2"),
               ("11", 4.0, 3.0, "column_d500", "Laag2"), ("12", 5.0, 3.0, "column_d400", None)]
    node_objs, beam_objs = [], []
    for k, (suffix, x, y, css, layer) in enumerate(members):
        base = 9100 + 10 * k
        head, foot = f"P{suffix}", f"Q{suffix}"
        node_objs += [G.obj(base + 1, head, {0: head, 1: x, 2: y, 3: 0.0}), G.obj(base + 2, foot, {0: foot, 1: x, 2: y, 3: -1.0})]
        cells = {0: f"C{suffix}", 2: G.Ref(base + 2, foot), 3: G.Ref(base + 1, head),
                 4: G.Ref(9001 if css == "column_d500" else 8001, css)}
        if layer:
            cells[1] = G.Ref(9002, layer)
        beam_objs.append(G.obj(base + 3, f"C{suffix}", cells))
    xml = project(
        G.circle_section("column_d500", "C20/25", 0.5).replace('<obj id="1"', '<obj id="9001"'),
        G.container("{D3885EC4-BAE5-11D4-B3FA-00104BC3B531}", "EP_DSG_Elements.EP_DataLayer.1",
                    "10A055D6-B1C0-4572-AEDF-721878960FE5", "Layer", ["Name", "Comment", "Structural model only"],
                    [G.obj(9002, "Laag2", {0: "Laag2", 1: "probe", 2: 0})]),
        G.container("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1",
                    "B1A479D4-C299-4862-8A70-3BA1B0C684B0", "Node", ["Name", "Coord X", "Coord Y", "Coord Z"], node_objs),
        G.container("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1",
                    "C0A38299-A246-4843-AECC-EBEE7CEFD582", "Member 1D",
                    ["Name", "Layer", "Beg. node", "End node", "Cross-section"], beam_objs))
    out = WORK / "refs.esa"
    report = {"run": run(FIXTURE, out, xml)}
    if out.exists():
        report["records"] = member_bytes(out)
        own = {}
        for chunk in ef.iter_tables(out.read_bytes()):
            t = ec.table_name(chunk)
            if t in ("CrossSection.EP_CrossSection.1", "EP_DSG_Elements.EP_DataLayer.1"):
                own[t] = [(o.name, o.own_id) for o in ec.objects(chunk)]
        report["objects"] = own
    (WORK / "refs.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "records"}, indent=1))


if __name__ == "__main__" and sys.argv[1] == "refs":
    refs()
