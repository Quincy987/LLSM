"""Spike helpers shared by the probes: load an extracted pickle, list records, hexdump."""
from __future__ import annotations

import pickle
import struct
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from llsm.scia.esa_file import CASE_GUID, names_in  # noqa: E402,F401 (CASE_GUID re-exported for the probes)

WORK = Path(__file__).resolve().parent / "work"
TOP = b"\x01\x00\x00\x00"


def load(tag: str) -> dict:
    return pickle.loads((WORK / f"{tag}.pkl").read_bytes())


def first(tag: str, part: str) -> bytes:
    d = load(tag)
    for k, v in d["tables"].items():
        if part in k:
            return v[0]
    raise KeyError(part)


def records(chunk: bytes):
    """Top-level records: (start, end-of-name, name) with the u32 1 in front."""
    ns = [(s, n) for s, n in names_in(chunk) if s >= 4 and chunk[s - 4:s] == TOP]
    return [(s, s + 2 + 2 * len(n), n) for s, n in ns]


def hexdump(b: bytes, base: int = 0, width: int = 16) -> str:
    out = []
    for i in range(0, len(b), width):
        row = b[i:i + width]
        out.append(f"{base + i:6d}  {row.hex(' ')}")
    return "\n".join(out)


def guid_at(b: bytes, at: int) -> str:
    return str(uuid.UUID(bytes_le=b[at:at + 16])).upper()


def u32(b, at):
    return struct.unpack_from("<I", b, at)[0]


def f64(b, at):
    return struct.unpack_from("<d", b, at)[0]


MARK = b"\x00\x80\x01\x00\x00\x00"
ARCH = b"\x7b\x06\x00\x00\x00"


def objects(chunk: bytes):
    """Walk the table's objects by their size field: [(own_id, start, end, name, name_end)].
    The first object is the table's own; it is skipped."""
    p = chunk.find(MARK)
    out = []
    while 0 <= p and chunk[p + 10:p + 15] == ARCH:
        size = u32(chunk, p - 4)
        start, end = p - 4, p + size
        own = u32(chunk, p + 6)
        xml_end = p + 19 + 2 * u32(chunk, p + 15)
        name, name_end = None, None
        for s, n in names_in(chunk[xml_end:end]):
            if s >= 4 and chunk[xml_end + s - 4:xml_end + s] == TOP:
                name, name_end = n, xml_end + s + 2 + 2 * len(n)
                break
        out.append((own, start, end, name, name_end))
        nxt = end + 4
        if chunk[nxt:nxt + 6] != MARK:
            break
        p = nxt
    return out[1:]


def table(tag: str, part: str) -> bytes:
    d = load(tag)
    hits = [k for k in d["tables"] if part in k]
    assert len(hits) == 1, hits
    return d["tables"][hits[0]][0]
