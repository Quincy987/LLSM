"""Spike: write point supports, hinges, a line hinge and four load kinds with known values into a COPY.

Ground truth for the reader's step B and C: SCIA 24's batch tool stores what the XML says, so the binary
records must show these values. Source: the LLSM demo deck (4 columns C1-C4, nodes P1-P4 on top, Q1-Q4 at
the bottom, plate D1). The source is only read; the output goes to phase0/reader/work/objects_fixture.esa.

Usage: python objects_fixture.py <brugdek_llsm-01.esa>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from llsm.scia.esa_xml import run_update  # noqa: E402

DEF = ROOT / "phase0" / "xml_route" / "defs" / "viktor_full.xml.def"
NODE = ("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1")
BEAM = ("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1")
PLATE = ("{8708ED31-8E66-11D4-AD94-F6F5DE2BE344}", "EP_DSG_Elements.EP_Plane.1")
FREE, RIGID, FLEX = 0, 1, 2

# name -> (node name, node id, [(type, stiffness) for X, Y, Z, Rx, Ry, Rz])
POINT_SUPPORTS = {
    "LLSM-PS1": ("P1", 1, [(RIGID, 0), (FREE, 0), (FLEX, 12_300_000), (FLEX, 456_000), (RIGID, 0), (FREE, 0)]),
    "LLSM-PS2": ("P2", 2, [(FREE, 0), (FLEX, 2_500_000), (RIGID, 0), (FREE, 0), (FLEX, 78_000), (RIGID, 0)]),
}
# name -> (beam, id, position 0 begin 1 end 2 both, [(type, stiffness) for ux, uy, uz, fix, fiy, fiz])
HINGES = {
    "LLSM-H1": ("C1", 1, 0, [(RIGID, 0), (RIGID, 0), (RIGID, 0), (FREE, 0), (FLEX, 33_000), (RIGID, 0)]),
    "LLSM-H2": ("C2", 2, 1, [(RIGID, 0), (FLEX, 1_100_000), (RIGID, 0), (RIGID, 0), (FREE, 0), (FREE, 0)]),
    "LLSM-H3": ("C3", 3, 2, [(RIGID, 0), (RIGID, 0), (RIGID, 0), (RIGID, 0), (FREE, 0), (FREE, 0)]),
}
LINE_HINGE = ("LLSM-LH1", 1, [(RIGID, 0), (RIGID, 0), (RIGID, 0), (FLEX, 22_000)])  # edge index 1 = edge 2
CASE_A, CASE_B = "BG1", "LLSM-ML TS L1A 01"


def ref(member, member_id, name, index):
    return f"""<p{index} t="">
             <h><h0 t="Member Type"/><h1 t="Member Type Name"/><h2 t="Member Id"/><h3 t="Member Name"/></h>
             <row id="0"><p0 v="{member[0]}"/><p1 v="{member[1]}"/><p2 v="{member_id}"/><p3 v="{name}"/></row>
           </p{index}>"""


def obj(i, name, cells):
    return f'         <obj id="{i}" nm="{name}">\n           ' + "\n           ".join(cells) + "\n         </obj>"


def table(clsid, progid, table_id, headers, objs):
    headers = headers or headers_from_def(progid)
    head = "".join(f'<h{i} t="{h}"/>' for i, h in enumerate(headers))
    return f"""   <container id="{clsid}" t="{progid}">
      <table id="{table_id}" t="{progid}" name="{progid}">
         <h>{head}</h>
{chr(10).join(objs)}
      </table>
   </container>"""


def build() -> str:
    ps = []
    for i, (name, (node, node_id, dofs)) in enumerate(POINT_SUPPORTS.items()):
        cells = [f'<p0 v="{name}"/>', ref(NODE, node_id, node, 1), '<p2 v="3"/>', '<p3 v="0"/>']
        for k, (kind, k_value) in enumerate(dofs):
            cells += [f'<p{4 + 2 * k} v="{kind}"/>', f'<p{5 + 2 * k} v="{k_value}"/>']
        cells += ['<p17 v="0"/>']
        ps.append(obj(9101 + i, name, cells))
    hs = []
    for i, (name, (beam, beam_id, pos, dofs)) in enumerate(HINGES.items()):
        cells = [f'<p0 v="{name}"/>', ref(BEAM, beam_id, beam, 1), f'<p2 v="{pos}"/>']
        for k, (kind, k_value) in enumerate(dofs):
            cells += [f'<p{3 + 2 * k} v="{kind}"/>', f'<p{4 + 2 * k} v="{k_value}"/>']
        hs.append(obj(9201 + i, name, cells))
    name, edge, dofs = LINE_HINGE
    cells = [f'<p0 v="{name}"/>', ref(PLATE, 1, "D1", 1), f'<p2 v="{edge}"/>']
    for k, (kind, k_value) in enumerate(dofs):
        cells += [f'<p{3 + 2 * k} v="{kind}"/>', f'<p{4 + 2 * k} v="{k_value}"/>']
    cells += ['<p11 v="1"/>', '<p12 v="0"/>', '<p13 v="1"/>', '<p14 v="0"/>']
    lh = [obj(9301, name, cells)]
    sf = [obj(9401, "LLSM-SF1", ['<p0 v="LLSM-SF1"/>', f'<p1 i="8001" n="{CASE_A}"/>', ref(PLATE, 1, "D1", 2),
                                  '<p3 v="2"/>', '<p4 v="0"/>', '<p5 v="-3500"/>', '<p6 v="0"/>', '<p7 v="0"/>'])]
    lf = [obj(9501, "LLSM-LF1", [ref(PLATE, 1, "D1", 0), f'<p1 i="8002" n="{CASE_B}"/>', '<p2 v="2"/>', '<p3 v="0"/>',
                                  '<p4 v="-1250"/>', '<p5 v="-1250"/>', '<p6 v="0"/>', '<p7 v="0"/>', '<p8 v="0"/>',
                                  '<p9 v="1"/>', '<p10 v="1"/>', '<p11 v="0"/>', '<p12 v="2"/>'])]
    pm = [obj(9601, "LLSM-PM1", ['<p0 v="LLSM-PM1"/>', ref(NODE, 3, "P3", 1), f'<p2 i="8001" n="{CASE_A}"/>',
                                  '<p3 v="12345"/>', '<p4 v="1"/>', '<p5 v="0"/>'])]
    geometry = """<p11 t="">
             <h><h0 t="Coord X"/><h1 t="Coord Y"/><h2 t="Coord Z"/><h3 t="Edge"/></h>
             <row id="0"><p0 v="1"/><p1 v="1"/><p2 v="0"/></row>
             <row id="1"><p0 v="5"/><p1 v="1"/><p2 v="0"/><p3 v="Line"/></row>
           </p11>"""
    ll = [obj(9701, "LLSM-LL1", ['<p0 v="LLSM-LL1"/>', f'<p1 i="8001" n="{CASE_A}"/>', '<p2 v="2"/>', '<p3 v="0"/>',
                                  '<p4 v="0"/>', '<p5 v="-2000"/>', '<p6 v="-2000"/>', '<p7 v="0"/>', '<p8 v="0"/>',
                                  '<p9 v="0"/>', '<p10 v="0"/>', geometry])]
    parts = [
        table("{1CBCA4DE-355B-40F7-A91D-8EFD26A6404D}", "DataAddSupport.EP_PointSupportPoint.1",
              "C32168B2-FDF9-4E8E-8AE7-DE29D9FEC4E4", [], ps),
        table("{56DE8D92-C9D3-11D4-A46B-00C06C542707}", "DataAddScia.EP_Hinge.1", "DEED8AA5-977E-4D07-B13F-985BF2AB9A65", [], hs),
    ]
    return parts, {"line_hinge": lh, "surface": sf, "line_surface": lf, "moment": pm, "line_free": ll}


def headers_from_def(progid: str) -> list[str]:
    """Top-level column names of a table, in order (sub-table columns skipped)."""
    import re
    text = DEF.read_text(encoding="utf-8", errors="replace")
    body = re.search(r'<def_container[^>]*progid="%s".*?</def_container>' % re.escape(progid), text, re.S).group(0)
    names, depth = [], 0
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("<def_subtable"):
            depth += 1
        elif line.startswith("</def_subtable"):
            depth -= 1
        elif line.startswith("<def_property") and depth == 0:
            names.append(re.search(r'name="([^"]*)"', line).group(1))
    return names


def ids_from_def(progid: str) -> tuple[str, str]:
    import re
    text = DEF.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'<def_container id="(\{[^"]+\})"[^>]*progid="%s".*?<def_table id="([^"]+)"' % re.escape(progid), text, re.S)
    return m.group(1), m.group(2)


def main(source: str, only: str | None = None) -> None:
    parts, loads = build()
    progids = {"line_hinge": "DataAddScia.EP_LineHingeSurface.1", "surface": "DataAddLoad.EP_SurfaceForceSurface.1",
               "line_surface": "DataAddLoad.EP_LineForceSurface.1", "moment": "DataAddLoad.EP_PointMomentPoint.1",
               "line_free": "DataAddLoad.EP_LineForceFree.1"}
    for key, objs in loads.items():
        if only and key != only:
            continue
        clsid, table_id = ids_from_def(progids[key])
        parts.append(table(clsid, progids[key], table_id, [], objs))
    xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<project xmlns="http://www.scia.cz">
   <def uri="{DEF.name}"/>
{chr(10).join(parts)}
</project>
"""
    out = Path(__file__).resolve().parent / "work" / "objects_fixture.esa"
    out.with_suffix(".xml").write_text(xml, encoding="utf-8")
    result = run_update(Path(source), out, xml, timeout=900, def_file=DEF)
    print(json.dumps({"exit": result.exit_code, "message": result.message, "seconds": round(result.seconds, 1),
                      "log_tail": result.log[-2500:]}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
