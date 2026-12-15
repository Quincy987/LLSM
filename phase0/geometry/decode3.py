"""Third decode: a free surface load's 'Select' (Auto / Select, with its selected objects).

Usage: python decode3.py <brugdek_llsm-01.esa>   (writes phase0/geometry/work/decode3.esa)
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src"))
import gxml as X  # noqa: E402
from decode import SQUARE, bodies  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402


def surface(i, name, select, kind=None):
    cells = [X.v(0, name), X.ref(1, 8001, "BG1"), X.v(2, 2), X.v(3, 0), X.v(4, 0), X.v(5, -2000.0), X.v(6, -2000.0),
             X.v(7, 0.0), X.v(8, 0.0), X.v(9, 0), X.v(10, select), X.v(11, 0), X.v(12, 0), X.geometry(13, SQUARE)]
    if kind:
        cells.append(f"""<p14 t="">
             <h><h0 t="Name"/><h1 t="Type"/><h2 t="Id"/></h>
             <row id="0"><p0 v="D1"/><p1 v="{kind}"/><p2 v="1"/></row>
           </p14>""")
    return X.obj(9771 + i, name, cells)


def main(source):
    objs = [surface(0, "LLSM-FS3-AUTO", 0), surface(1, "LLSM-FS3-SEL", 1, "EP_DSG_Elements.EP_Plane.1")]
    headers = X.SURFACE_HEADERS + ["Selected objects"]
    xml = X.project([X.table("DataAddLoad.EP_SurfaceForceFree.1", headers, objs)])
    out = HERE / "work" / "decode3.esa"
    r = run_update(Path(source), out, xml, timeout=600, def_file=X.DEF)
    print(r.exit_code, r.message, r.log[-300:])
    b = {n.removeprefix("LLSM-FS3-"): v for n, v in bodies(out).items() if n.startswith("LLSM-FS3-")}
    print({n: len(v) for n, v in b.items()})
    if len(b) == 2:
        a, s = b["AUTO"], b["SEL"]
        count = struct.unpack_from("<I", a, 47)[0]
        guid = 91 + 24 * count + 69 * count + 2
        print("guid", guid, "differs at guid +", [i - guid for i in range(min(len(a), len(s))) if a[i] != s[i]][:30])
        print("bytes 460..480 AUTO", list(a[guid + 455:guid + 480]))
        print("bytes 460..480 SEL ", list(s[guid + 455:guid + 480]))


if __name__ == "__main__":
    main(sys.argv[1])
