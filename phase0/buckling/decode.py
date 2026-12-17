"""Decode buckling records: [u32 count n] then n parts; returns per record the member own id at the end and the floats."""
import struct, math, sys
sys.path.insert(0, ".")
import spike as S
from llsm.scia import esa_contents as ec

def parts(data):
    xml_end = data.find(b"\x0d\x00\x0a\x00") + 4
    tail = data[xml_end:]
    floats = [struct.unpack_from("<d", tail, at)[0] for at in range(38, len(tail) - 4, 8)]
    return tail[:38], floats, struct.unpack_from("<I", tail, len(tail) - 4)[0]

def show(p, limit=8, keep_extra=()):
    t = S.tables_of(p, keep=(S.BUCKLING, ec.BEAMS) + tuple(keep_extra))
    bk = [k for k, v in t["classes"].items() if v == S.BUCKLING][0]
    owner = {}
    for oid, name, data in t["records"][ec.BEAMS]:
        at = data.find(bk)
        if at >= 0:
            owner[struct.unpack_from("<I", data, at + 20)[0]] = (name, oid)
    c = ec.read_contents(p)
    L = {m.name: math.dist(m.begin, m.end) for m in c.members}
    out = []
    for oid, name, data in t["records"][S.BUCKLING]:
        head, fl, last = parts(data)
        m = owner.get(oid)
        out.append((oid, m, len(data), head.hex(), fl, last))
    return t, owner, L, out
