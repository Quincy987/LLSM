"""Second decode: a free surface load's 'q' column, its location (length / projection) and q1..q3 per distribution.

Usage: python decode2.py <brugdek_llsm-01.esa>   (writes phase0/geometry/work/decode2.esa)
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

VARIANTS = {
    "BASE": dict(q1=-2000.0),
    "LOC1": dict(q1=-2000.0, location=1),
    "Q": dict(q1=-2000.0, q=-1234.0),
    "DX": dict(q1=-1111.0, q2=-2222.0, distribution=1),
    "P3": dict(q1=-1111.0, q2=-2222.0, q3=-3333.0, distribution=3),
}


def surface(i, name, q1, q=None, q2=0.0, q3=0.0, distribution=0, location=0):
    return X.obj(9751 + i, name, [
        X.v(0, name), X.ref(1, 8001, "BG1"), X.v(2, 2), X.v(3, 0), X.v(4, distribution), X.v(5, float(q if q is not None else q1)),
        X.v(6, float(q1)), X.v(7, float(q2)), X.v(8, float(q3)), X.v(9, 0), X.v(10, 0), X.v(11, 0), X.v(12, location),
        X.geometry(13, SQUARE)])


def main(source):
    objs = [surface(i, f"LLSM-FS2-{n}", **kw) for i, (n, kw) in enumerate(VARIANTS.items())]
    xml = X.project([X.table("DataAddLoad.EP_SurfaceForceFree.1", X.SURFACE_HEADERS, objs)])
    out = HERE / "work" / "decode2.esa"
    r = run_update(Path(source), out, xml, timeout=600, def_file=X.DEF)
    print(r.exit_code, r.message)
    b = {n.removeprefix("LLSM-FS2-"): v for n, v in bodies(out).items() if n.startswith("LLSM-FS2-")}
    base = b["BASE"]
    count = struct.unpack_from("<I", base, 47)[0]
    guid = 91 + 24 * count + 69 * count + 2
    print("guid at", guid, "len", len(base))
    for n, body in b.items():
        diff = [i - guid for i in range(len(base)) if body[i] != base[i]]
        print(n, "differs at guid +", diff[:20])
    for n, body in b.items():
        vals = {off: round(struct.unpack_from("<d", body, guid + off)[0], 4) for off in range(380, 470) if
                abs(struct.unpack_from("<d", body, guid + off)[0]) in (1111.0, 2222.0, 3333.0, 2000.0, 1234.0)}
        print(n, "f64 values at guid +", vals)


if __name__ == "__main__":
    main(sys.argv[1])
