"""XML pieces for the geometry spike: tables keyed by the header names the update lists (cell p<k> is header k).

Definitions: phase0/xml_route/defs/viktor_full.xml.def (the full table definition of SCIA 24's XML).
"""
from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[2]
DEF = ROOT / "phase0" / "xml_route" / "defs" / "viktor_full.xml.def"
_DEF_TEXT = DEF.read_text(encoding="utf-8", errors="replace")


def ids(progid: str) -> tuple[str, str]:
    """(container clsid, table id) of a table in the definition."""
    m = re.search(r'<def_container id="(\{[^"]+\})"[^>]*progid="%s".*?<def_table id="([^"]+)"' % re.escape(progid),
                  _DEF_TEXT, re.S)
    return m.group(1), m.group(2)


def num(value: float) -> str:
    text = repr(float(value))
    return text[:-2] if text.endswith(".0") else text


def v(index: int, value) -> str:
    return f"<p{index} v={quoteattr(num(value) if isinstance(value, float) else str(value))}/>"


def ref(index: int, ref_id: int, name: str) -> str:
    return f"<p{index} i=\"{ref_id}\" n={quoteattr(name)}/>"


def member_ref(index: int, clsid: str, progid: str, member_id: int, name: str) -> str:
    return f"""<p{index} t="">
             <h><h0 t="Member Type"/><h1 t="Member Type Name"/><h2 t="Member Id"/><h3 t="Member Name"/></h>
             <row id="0"><p0 v="{clsid}"/><p1 v="{progid}"/><p2 v="{member_id}"/><p3 v={quoteattr(name)}/></row>
           </p{index}>"""


def geometry(index: int, points: list[tuple[float, float, float]], closed_edges: bool = True) -> str:
    """A 'Table of geometry': corners (x, y, z) in m, straight edges."""
    rows = []
    for k, (x, y, z) in enumerate(points):
        edge = '<p3 v="Line"/>' if (k > 0 or closed_edges) else ""
        rows.append(f'             <row id="{k}">{v(0, float(x))}{v(1, float(y))}{v(2, float(z))}{edge}</row>')
    body = "\n".join(rows)
    return f"""<p{index} t="">
             <h><h0 t="Coord X"/><h1 t="Coord Y"/><h2 t="Coord Z"/><h3 t="Edge"/></h>
{body}
           </p{index}>"""


def obj(object_id: int, name: str, cells: list[str]) -> str:
    inner = "\n           ".join(cells)
    return f'         <obj id="{object_id}" nm={quoteattr(name)}>\n           {inner}\n         </obj>'


def table(progid: str, headers: list[str], objects: list[str]) -> str:
    clsid, table_id = ids(progid)
    head = "".join(f'<h{i} t="{h}"/>' for i, h in enumerate(headers))
    body = "\n".join(objects)
    return f"""   <container id="{clsid}" t="{progid}">
      <table id="{table_id}" t="{progid}" name="{progid}">
         <h>{head}</h>
{body}
      </table>
   </container>"""


def project(tables: list[str]) -> str:
    body = "\n".join(tables)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<project xmlns="http://www.scia.cz">\n'
            f'   <def uri="{DEF.name}"/>\n{body}\n</project>\n')


SURFACE_HEADERS = ["Name", "Load case", "Direction", "Type", "Distribution", "q", "q1", "q2", "q3", "Validity",
                   "Select", "System", "Location", "Table of geometry"]


def free_surface(object_id: int, name: str, case: str, corners, q1: float, q2: float = 0.0, q3: float = 0.0,
                 distribution: int = 0, validity: int = 0, direction: int = 2, system: int = 0, location: int = 0) -> str:
    """Every column up to the geometry, in the definition's order (a gap made SCIA misread the geometry, S9).
    'q' is not stored (decode2.py): it gets q1."""
    return obj(object_id, name, [
        v(0, name), ref(1, 8001, case), v(2, direction), v(3, 0), v(4, distribution), v(5, float(q1)),
        v(6, float(q1)), v(7, float(q2)), v(8, float(q3)), v(9, validity), v(10, 0), v(11, system), v(12, location),
        geometry(13, corners)])
