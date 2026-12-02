"""Spike: a second set of known objects that differs from objects_fixture.py in the fields that did not vary
there (support system, line-hinge edge and extent, load direction, distribution, edge, system), so each
field's offset is pinned by a change, not assumed. Also retries the point moment with fewer fields.

Usage: python variation_fixture.py <brugdek_llsm-01.esa>   (writes work/variation_fixture.esa)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import objects_fixture as F  # noqa: E402
from objects_fixture_each import PROGIDS, landed, write  # noqa: E402,F401 (write uses argv[1] as source)

R, FR, FX = 1, 0, 2
ps = F.obj(9111, "LLSM-PS3", ['<p0 v="LLSM-PS3"/>', F.ref(F.NODE, 3, "P3", 1), '<p2 v="3"/>', '<p3 v="0"/>',
                              '<p4 v="2"/>', '<p5 v="1111"/>', '<p6 v="1"/>', '<p7 v="0"/>', '<p8 v="0"/>', '<p9 v="0"/>',
                              '<p10 v="1"/>', '<p11 v="0"/>', '<p12 v="0"/>', '<p13 v="0"/>', '<p14 v="2"/>',
                              '<p15 v="2222"/>', '<p17 v="1"/>'])
lh = F.obj(9311, "LLSM-LH2", ['<p0 v="LLSM-LH2"/>', F.ref(F.PLATE, 1, "D1", 1), '<p2 v="2"/>', '<p3 v="0"/>',
                              '<p4 v="0"/>', '<p5 v="2"/>', '<p6 v="3333"/>', '<p7 v="1"/>', '<p8 v="0"/>', '<p9 v="0"/>',
                              '<p10 v="0"/>', '<p11 v="1"/>', '<p12 v="0.25"/>', '<p13 v="0.6"/>', '<p14 v="0"/>'])
sf = F.obj(9411, "LLSM-SF2", ['<p0 v="LLSM-SF2"/>', f'<p1 i="8001" n="{F.CASE_B}"/>', F.ref(F.PLATE, 1, "D1", 2),
                              '<p3 v="0"/>', '<p4 v="0"/>', '<p5 v="1234"/>', '<p6 v="1"/>', '<p7 v="0"/>'])
lf = F.obj(9511, "LLSM-LF2", [F.ref(F.PLATE, 1, "D1", 0), f'<p1 i="8001" n="{F.CASE_A}"/>', '<p2 v="1"/>', '<p3 v="1"/>',
                              '<p4 v="-100"/>', '<p5 v="-300"/>', '<p6 v="0"/>', '<p7 v="0"/>', '<p8 v="0.2"/>',
                              '<p9 v="0.7"/>', '<p10 v="1"/>', '<p11 v="0"/>', '<p12 v="3"/>'])
geometry = """<p11 t="">
             <h><h0 t="Coord X"/><h1 t="Coord Y"/><h2 t="Coord Z"/><h3 t="Edge"/></h>
             <row id="0"><p0 v="2"/><p1 v="3"/><p2 v="0"/></row>
             <row id="1"><p0 v="4"/><p1 v="3.5"/><p2 v="0"/><p3 v="Line"/></row>
           </p11>"""
ll = F.obj(9711, "LLSM-LL2", ['<p0 v="LLSM-LL2"/>', f'<p1 i="8001" n="{F.CASE_B}"/>', '<p2 v="0"/>', '<p3 v="0"/>',
                              '<p4 v="1"/>', '<p5 v="-111"/>', '<p6 v="-222"/>', '<p7 v="0"/>', '<p8 v="0"/>',
                              '<p9 v="0"/>', '<p10 v="0"/>', geometry])
pm = F.obj(9611, "LLSM-PM2", ['<p0 v="LLSM-PM2"/>', F.ref(F.NODE, 4, "P4", 1), f'<p2 i="8001" n="{F.CASE_A}"/>',
                              '<p3 v="5432"/>'])


def tab(progid, objs):
    clsid, table_id = F.ids_from_def(progid)
    return F.table(clsid, progid, table_id, [], objs)


tables = {
    "LLSM-PS3": tab("DataAddSupport.EP_PointSupportPoint.1", [ps]),
    "LLSM-LH2": tab("DataAddScia.EP_LineHingeSurface.1", [lh]),
    "LLSM-SF2": tab("DataAddLoad.EP_SurfaceForceSurface.1", [sf]),
    "LLSM-LF2": tab("DataAddLoad.EP_LineForceSurface.1", [lf]),
    "LLSM-LL2": tab("DataAddLoad.EP_LineForceFree.1", [ll]),
    "LLSM-PM2": tab("DataAddLoad.EP_PointMomentPoint.1", [pm]),
}
WORK = Path(__file__).resolve().parent / "work"
from llsm.scia.esa_file import iter_tables  # noqa: E402


def has(data, name):
    return sum(c.count(name.encode("utf-16le")) for c in iter_tables(data)) > 0


good = []
for name, body in tables.items():
    if name == "LLSM-LF2":  # no name stored: judge by the object log count of a one-object update
        data = write(body, WORK / "var_each.esa")
        ok = b"- 1 - DataAddLoad.EP_LineForceSurface.1 -" in b"".join(iter_tables(data))
    else:
        ok = has(write(body, WORK / "var_each.esa"), name)
    print(name, "landed" if ok else "DROPPED", flush=True)
    if ok:
        good.append(name)
data = write("\n".join(tables[n] for n in good), WORK / "variation_fixture.esa")
print("together:", {n: (has(data, n) if n != "LLSM-LF2" else None) for n in good})
