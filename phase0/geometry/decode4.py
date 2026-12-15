"""Fourth decode: the record length of an Auto free surface load with 3, 5 and 6 corners (the length tells an Auto
load from one with selected objects; measured for 4 corners in decode3).

Usage: python decode4.py <brugdek_llsm-01.esa>   (writes phase0/geometry/work/decode4.esa)
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src"))
import gxml as X  # noqa: E402
from decode import bodies  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402

SHAPES = {
    3: [(1, 1, 0), (3, 1, 0), (2, 3, 0)],
    5: [(1, 1, 0), (3, 1, 0), (3.5, 2, 0), (2, 3, 0), (1, 2, 0)],
    6: [(1, 1, 0), (3, 1, 0), (4, 2, 0), (3, 3, 0), (1, 3, 0), (0.5, 2, 0)],
}


def main(source):
    objs = [X.free_surface(9791 + n, f"LLSM-FS4-{n}", "BG1", [tuple(map(float, c)) for c in corners], -2000.0,
                           q2=-2500.0, q3=-3000.0, distribution=3, validity=4, system=2)
            for n, corners in SHAPES.items()]
    out = HERE / "work" / "decode4.esa"
    r = run_update(Path(source), out, X.project([X.table("DataAddLoad.EP_SurfaceForceFree.1", X.SURFACE_HEADERS, objs)]),
                   timeout=600, def_file=X.DEF)
    print(r.exit_code, r.message)
    for name, body in sorted(bodies(out).items()):
        if not name.startswith("LLSM-FS4-"):
            continue
        n = struct.unpack_from("<I", body, 47)[0]
        guid = 91 + 24 * n + 69 * n + 2
        ok = body[guid:guid + 16] == ef.CASE_GUID
        print(name, "corners", n, "length", len(body), "93n+733 =", 93 * n + 733, "guid ok", ok,
              "validity", body[guid + 377], "distribution", body[guid + 407], "system", body[guid + 463],
              "q", [round(struct.unpack_from("<d", body, guid + k)[0], 3) for k in (413, 427, 441)])


if __name__ == "__main__":
    main(sys.argv[1])
