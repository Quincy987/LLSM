"""What copying a pile needs from the file that the readers do not give, and the byte check of a copy.

Measured in phase0/pile_copy/spike.py (docs/verify/pile-copy.md):
- A member record names its layer and its cross-section by their own ids, after a fixed pattern: four bytes
  0xFF, then (offsets from them) 0x0000 at 8, 1 at 14, 4 at 22 and 2 at 30 (u32). The layer's own id is the u32
  at 18 and the cross-section's at 34. The u32 at 26 differs between the engineer's piles (2) and beams (1) and
  every member written through XML (0): probably the member's type, which the XML definition cannot write.
- A copy written through ESA_XML differs from its source only where it holds ids and coordinates (the same 11 bytes
  in which two columns of the demo deck differ). So a copy is checked byte for byte against its source: every
  differing byte must lie in a u32 that holds a mapped id or in an f64 that holds a moved coordinate.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ..move.records import table_objects  # one pass over the file: {progid: {name: (own id, body)}}
from ..scia import esa_contents as ec

LAYERS = "EP_DSG_Elements.EP_DataLayer.1"
SECTIONS = "CrossSection.EP_CrossSection.1"
_FF = b"\xff\xff\xff\xff"


@dataclass(frozen=True)
class MemberRefs:
    layer_id: int
    section_id: int
    kind: int  # the u32 at 26 (probably the member type: 0 general as XML writes it, 1 beam, 2 column)


def member_refs(body: bytes) -> MemberRefs | None:
    """None unless the pattern occurs exactly once (the layout is then not the measured one)."""
    found = []
    at = body.find(_FF)
    while at >= 0:
        w = body[at:at + 38]
        if (len(w) == 38 and w[8:10] == b"\0\0" and w[14:18] == b"\x01\0\0\0" and w[22:26] == b"\x04\0\0\0"
                and w[30:34] == b"\x02\0\0\0"):
            found.append(at)
        at = body.find(_FF, at + 1)
    if len(found) != 1:
        return None
    a = found[0]
    return MemberRefs(*(struct.unpack_from("<I", body, a + k)[0] for k in (18, 34, 26)))


def unexplained(source: bytes, copy: bytes, ids: dict[int, set[int]], points: dict[float, set[float]],
                tol: float = 1e-9) -> list[int]:
    """Offsets where ``copy`` differs from ``source`` in a way the copy does not explain.

    ``ids`` maps a u32 of the source to the values the copy may hold there (node ids, the member's own id, ...: one
    number can be both a node's id and a member's, so it may map to more than one);
    ``points`` maps an f64 of the source to the values the copy may hold (each coordinate component: a head's x and
    its y may be the same number and move differently); an f64 that is the same number
    in other bytes (-0.0 written back as 0.0) is the same. A record of another length is unexplained as a whole
    (offset -1). Its limit: a changed field that happens to hold, in source and copy, the same numbers as a mapped id
    or coordinate passes as that id or coordinate; any other change is caught."""
    if len(source) != len(copy):
        return [-1]
    diff = [i for i in range(len(source)) if source[i] != copy[i]]
    covered: set[int] = set()
    for i in diff:
        if i in covered:
            continue
        done = False
        for start in range(max(0, i - 3), i + 1):
            if start + 4 <= len(source):
                a, b = struct.unpack_from("<I", source, start)[0], struct.unpack_from("<I", copy, start)[0]
                if b in ids.get(a, ()):
                    covered.update(range(start, start + 4))
                    done = True
                    break
        if done:
            continue
        for start in range(max(0, i - 7), i + 1):
            if start + 8 <= len(source):
                a, b = struct.unpack_from("<d", source, start)[0], struct.unpack_from("<d", copy, start)[0]
                if a == b or any(abs(a - k) <= tol and any(abs(b - v) <= tol for v in vs)  # a == b: -0.0, 0.0
                                 for k, vs in points.items()):
                    covered.update(range(start, start + 8))
                    break
    return [i for i in diff if i not in covered]


TABLES = (ec.NODES, ec.BEAMS, ec.POINT_SUPPORTS, ec.HINGES, ec.LINE_SUPPORTS, ec.PLATES, LAYERS, SECTIONS)


def records_of(path: Path) -> dict[str, dict[str, tuple[int, bytes]]]:
    """The records a pile copy writes, refers to or must leave alone, by table and name, in one pass."""
    return table_objects(path, TABLES)


def names_by_id(recs: dict[str, dict[str, tuple[int, bytes]]], progid: str) -> dict[int, str]:
    return {oid: name for name, (oid, _) in recs.get(progid, {}).items()}
