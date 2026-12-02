"""Spike: a line force and a line hinge on a plate edge with ABSOLUTE positions measured FROM THE END, to pin
the coordinate-definition and origin fields (objects_fixture/variation_fixture only use relative, from start).
Usage: python variation2_fixture.py <brugdek_llsm-01.esa>   (writes work/variation2_fixture.esa)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import objects_fixture as F  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402

lf = F.obj(9521, "LLSM-LF3", [F.ref(F.PLATE, 1, "D1", 0), f'<p1 i="8001" n="{F.CASE_A}"/>', '<p2 v="2"/>', '<p3 v="0"/>',
                              '<p4 v="-700"/>', '<p5 v="-700"/>', '<p6 v="0"/>', '<p7 v="0"/>', '<p8 v="0.5"/>',
                              '<p9 v="2.5"/>', '<p10 v="0"/>', '<p11 v="1"/>', '<p12 v="0"/>'])
lh = F.obj(9321, "LLSM-LH3", ['<p0 v="LLSM-LH3"/>', F.ref(F.PLATE, 1, "D1", 1), '<p2 v="0"/>', '<p3 v="1"/>',
                              '<p4 v="0"/>', '<p5 v="1"/>', '<p6 v="0"/>', '<p7 v="1"/>', '<p8 v="0"/>', '<p9 v="0"/>',
                              '<p10 v="0"/>', '<p11 v="0"/>', '<p12 v="1"/>', '<p13 v="3"/>', '<p14 v="1"/>'])
body = "\n".join(F.table(F.ids_from_def(p)[0], p, F.ids_from_def(p)[1], [], [o])
                 for p, o in (("DataAddLoad.EP_LineForceSurface.1", lf), ("DataAddScia.EP_LineHingeSurface.1", lh)))
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + chr(10) + '<project xmlns="http://www.scia.cz">' + chr(10)
xml = HEAD + f'   <def uri="{F.DEF.name}"/>' + chr(10) + body + chr(10) + "</project>" + chr(10)
out = Path(__file__).resolve().parent / "work" / "variation2_fixture.esa"
r = run_update(Path(sys.argv[1]), out, xml, timeout=600, def_file=F.DEF)
print(r.exit_code, r.message)
