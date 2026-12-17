"""What a move needs from the file that the readers do not give: a free surface load's every setting, and the own id
of each node (to prove a node was moved in place, not added).

Layout of a free surface load (body from the end of its name; measured in phase0/geometry/decode*.py on loads with
3..6 corners and checked on bridge N01's 150 loads against SCIA's printed report):
- the corner count n (u32) at 47; corners first at 91 + 24 n, 69 bytes apart, x y z 12 bytes apart (S11);
- the load case GUID 2 bytes after the last corner (``guid``), the case's own id at guid + 20;
- validity at guid + 377, direction + 399, distribution + 407, system + 463, location + 467 (one byte each);
- q1, q2, q3 at guid + 413, + 427, + 441 (f64); SCIA keeps no separate 'q';
- a point on the load's plane that SCIA keeps itself at guid + 516, + 524, + 532 (f64): (0, 0, 0) while the
  plane passes through the origin, else a corner; SCIA sets it again when the load is written;
- an Auto load (no selected objects) is exactly 93 n + 733 bytes; selected objects make it longer.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ..scia import esa_contents as ec
from ..scia import esa_file as ef

VALIDITY = {0: "All", 1: "-Z", 2: "+Z", 3: "From-to", 4: "Z=0", 5: "-Z (incl. 0)", 6: "+Z (incl. 0)"}
DISTRIBUTION = {0: "Uniform", 1: "Dir X", 2: "Dir Y", 3: "3 points"}
DIRECTION = {0: "X", 1: "Y", 2: "Z"}
SYSTEM = {0: "GCS", 1: "Member LCS", 2: "Load LCS"}
LOCATION = {0: "Length", 1: "Projection"}
MAX_CORNERS = 64


@dataclass(frozen=True)
class SurfaceSettings:
    case_id: int
    direction: int
    distribution: int
    validity: int
    system: int
    location: int
    q1: float
    q2: float
    q3: float
    corners: tuple[tuple[float, float, float], ...]
    point: tuple[float, float, float]  # a point on the load's plane that SCIA keeps itself


def _f64(b: bytes, at: int) -> float:
    return struct.unpack_from("<d", b, at)[0]


def surface_settings(body: bytes) -> SurfaceSettings | None:
    """None when the record is not an Auto load in the measured layout, or a value is outside its known choices."""
    if len(body) < 51:
        return None
    n = struct.unpack_from("<I", body, 47)[0]
    if not 3 <= n <= MAX_CORNERS or len(body) != 93 * n + 733:
        return None
    first = 91 + 24 * n
    guid = first + 69 * n + 2
    if body[guid:guid + 16] != ef.CASE_GUID:
        return None
    settings = SurfaceSettings(
        case_id=struct.unpack_from("<I", body, guid + 20)[0], direction=body[guid + 399],
        distribution=body[guid + 407], validity=body[guid + 377], system=body[guid + 463], location=body[guid + 467],
        q1=_f64(body, guid + 413), q2=_f64(body, guid + 427), q3=_f64(body, guid + 441),
        corners=tuple(tuple(_f64(body, first + 69 * k + d) for d in (0, 12, 24)) for k in range(n)),
        point=tuple(_f64(body, guid + 516 + 8 * k) for k in range(3)))
    known = (settings.direction in DIRECTION and settings.distribution in DISTRIBUTION and settings.validity in VALIDITY
             and settings.system in SYSTEM and settings.location in LOCATION)
    return settings if known else None


def table_objects(path: Path, progids: tuple[str, ...]) -> dict[str, dict[str, tuple[int, bytes]]]:
    """{progid: {name: (own id, body)}} of every named record in these tables, in one pass over the file."""
    out: dict[str, dict[str, tuple[int, bytes]]] = {p: {} for p in progids}
    for chunk in ef.iter_tables(Path(path).read_bytes()):
        table = ec.table_name(chunk)
        if table in out:
            out[table].update({o.name: (o.own_id, o.body) for o in ec.objects(chunk) if o.name})
    return out


@dataclass(frozen=True)
class Record:
    """One object of a table, named or not: its own id, its name if it has one, and every byte of it."""
    own_id: int
    name: str | None
    data: bytes  # from its object header to its end


def _walk(chunk: bytes) -> list[Record]:
    """Every object of one table block, as ``esa_contents.objects`` walks them, but kept whole: a record without a
    name (whose body that walk leaves empty) is kept with all its bytes, and none is keyed by name."""
    out: list[Record] = []
    at = chunk.find(ec._OBJECT)
    while at >= 0 and chunk[at + 10:at + 15] != ec._ARCHIVE:
        at = chunk.find(ec._OBJECT, at + 1)
    while at >= 4 and chunk[at + 10:at + 15] == ec._ARCHIVE:
        size = struct.unpack_from("<I", chunk, at - 4)[0]
        end = at + size
        xml_end = at + 19 + 2 * struct.unpack_from("<I", chunk, at + 15)[0] if at + 19 <= len(chunk) else end + 1
        if end > len(chunk) or xml_end > end:
            break
        named = ec._name_after(chunk, xml_end, end)
        out.append(Record(struct.unpack_from("<I", chunk, at + 6)[0], named[0] if named else None, chunk[at:end]))
        nxt = end + 4
        if chunk[nxt:nxt + 6] != ec._OBJECT:
            break
        at = nxt
    return out[1:]  # the first object is the table's own


def all_records(path: Path, progids: tuple[str, ...]) -> dict[str, list[Record]]:
    """{progid: every record, in file order} for these tables, in one pass. Check the count against SCIA's object log
    (``walked_as_logged``) before comparing anything: a block in another layout stops the walk early."""
    out: dict[str, list[Record]] = {p: [] for p in progids}
    for chunk in ef.iter_tables(Path(path).read_bytes()):
        table = ec.table_name(chunk)
        if table in out:
            out[table].extend(_walk(chunk))
    return out


def walked_as_logged(records: list[Record], logged: int) -> str | None:
    """None when every record SCIA logs was walked and own ids are unique, else why the table cannot be compared."""
    if len(records) != logged:
        return f"{len(records)} records walked where SCIA counts {logged}"
    if len({r.own_id for r in records}) != len(records):
        return "two records share an own id"
    return None


def on_plane(point: tuple[float, float, float], corners: tuple[tuple[float, float, float], ...], tol: float = 1e-6) -> bool:
    """Whether ``point`` lies in the plane of the corners (the first three that are not on one line)."""
    a = corners[0]
    for i in range(1, len(corners)):
        for j in range(i + 1, len(corners)):
            u = [corners[i][k] - a[k] for k in range(3)]
            v = [corners[j][k] - a[k] for k in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            length = sum(c * c for c in n) ** 0.5
            if length > 1e-12:
                return abs(sum(n[k] * (point[k] - a[k]) for k in range(3))) / length <= tol
    return False
