"""Spike: write each table of objects_fixture.py on its own (one bad table makes ESA_XML drop the whole
update while still answering 'Succeeded'), then all tables that landed together. Prints which landed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import objects_fixture as F  # noqa: E402
from llsm.scia.esa_file import iter_tables  # noqa: E402
from llsm.scia.esa_xml import run_update  # noqa: E402

SRC = Path(sys.argv[1])
WORK = Path(__file__).resolve().parent / "work"
PROGIDS = {"line_hinge": "DataAddScia.EP_LineHingeSurface.1", "surface": "DataAddLoad.EP_SurfaceForceSurface.1",
           "line_surface": "DataAddLoad.EP_LineForceSurface.1", "moment": "DataAddLoad.EP_PointMomentPoint.1",
           "line_free": "DataAddLoad.EP_LineForceFree.1"}
NAMES = {"point_supports": "LLSM-PS1", "hinges": "LLSM-H1", "line_hinge": "LLSM-LH1", "surface": "LLSM-SF1",
         "line_surface": None, "moment": "LLSM-PM1", "line_free": "LLSM-LL1"}


def tables():
    parts, loads = F.build()
    out = {"point_supports": parts[0], "hinges": parts[1]}
    for key, objs in loads.items():
        clsid, table_id = F.ids_from_def(PROGIDS[key])
        out[key] = F.table(clsid, PROGIDS[key], table_id, [], objs)
    return out


def write(body: str, out: Path) -> bytes:
    xml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<project xmlns="http://www.scia.cz">\n   <def uri="{F.DEF.name}"/>\n{body}\n</project>\n'
    r = run_update(SRC, out, xml, timeout=600, def_file=F.DEF)
    return out.read_bytes() if r.succeeded else b""


def landed(data: bytes, key: str) -> bool:
    if key == "line_surface":  # no name: look for the table's object count in SCIA's log
        return b"- 1 - DataAddLoad.EP_LineForceSurface.1 -" in b"".join(iter_tables(data))
    return sum(c.count(NAMES[key].encode("utf-16le")) for c in iter_tables(data)) > 0


def main() -> None:
    all_tables = tables()
    good = []
    for key, body in all_tables.items():
        data = write(body, WORK / f"each_{key}.esa")
        ok = landed(data, key)
        print(key, "landed" if ok else "DROPPED", flush=True)
        if ok:
            good.append(key)
    data = write("\n".join(all_tables[k] for k in good), WORK / "objects_fixture.esa")
    print("together:", {k: landed(data, k) for k in good})


if __name__ == "__main__":  # variation_fixture.py imports write() and landed() from here
    main()
