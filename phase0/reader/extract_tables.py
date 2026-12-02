"""Spike helper: the table blocks of a model into a pickle for the probes; finds table headers up to 127 characters (the point support
header is 82 and names_in stops at 80). Usage: python extract_tables.py <model.esa> <out.pkl>"""
import pickle
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from llsm.scia.esa_file import iter_tables, saved_by_version  # noqa: E402

LOG = re.compile(rb"- \d+ - (\d+) - ([A-Za-z0-9_.]+) -")
HEAD = re.compile(rb"([\x01-\x7f])\x00((?:[\x20-\x7e]\x00){1,127})")
TABLE = re.compile(r"^\^\$[0-9A-F]+ \{[0-9A-F-]{36}\} ([A-Za-z0-9_.]+)$")
WANT = ("Combi", "SelectedLC", "EP_LoadCase", "EP_LoadGroup", "Support", "Hinge", "Force", "Moment", "StructNode",
        "EP_Beam", "EP_Plane", "SlabInternalEdge", "Generated")


def table_of(chunk):
    m = HEAD.match(chunk)
    if not m or m.group(1)[0] != len(m.group(2)) // 2:
        return None
    t = TABLE.match(m.group(2).decode("utf-16le"))
    return t.group(1) if t else None


data = Path(sys.argv[1]).read_bytes()
tables, counts = {}, {}
for chunk in iter_tables(data):
    counts.update((m.group(2).decode(), int(m.group(1))) for m in LOG.finditer(chunk))
    t = table_of(chunk)
    if t and any(w in t for w in WANT):
        tables.setdefault(t, []).append(chunk)
version = saved_by_version(Path(sys.argv[1]))
del data
Path(sys.argv[2]).write_bytes(pickle.dumps({"tables": tables, "counts": counts, "version": version}))
print(version, {k: (len(v), sum(map(len, v))) for k, v in sorted(tables.items())})
