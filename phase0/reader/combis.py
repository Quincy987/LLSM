"""Spike: decode combinations (case id + factor per entry) and the per-table id list; cross-check.

Usage: python combis.py lbg|hmk|n01
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from probe import CASE_GUID, f64, first, load, records, u32  # noqa: E402


def id_list(chunk, n):
    """Positions in the table head where u32 n is followed by n distinct nonzero u32s, preceded by 0x01."""
    head_end = records(chunk)[0][0]
    hits = []
    for p in range(1, head_end - 4 * (n + 1)):
        if chunk[p - 1] != 1 or u32(chunk, p) != n:
            continue
        ids = struct.unpack_from(f"<{n}I", chunk, p + 4)
        if all(0 < i < 10_000_000 for i in ids) and len(set(ids)) == n:
            hits.append((p, ids))
    return hits


def combis(chunk):
    out = []
    for s, e, name in records(chunk):
        kind = chunk[e:e + 5]
        n = u32(chunk, e + 5)
        entries = []
        ok = 0 < n < 10_000
        for k in range(n if ok else 0):
            at = e + 9 + 48 * k
            if chunk[at:at + 2] != b"\x04\x00" or chunk[at + 22:at + 24] != b"\x01\x00":
                ok = False
                break
            entries.append((u32(chunk, at + 2), f64(chunk, at + 24)))
        out.append((name, kind.hex(), n, entries if ok else None))
    return out



def main(tag):
    d = load(tag)
    print(tag, d["version"], {k: v for k, v in d["counts"].items() if "Combi" in k or "LoadCase" in k or "SelectedLC" in k})
    case_chunk = first(tag, "EP_LoadCase")
    cases = [n for _, _, n in records(case_chunk)]
    hits = id_list(case_chunk, len(cases))
    print("cases", len(cases), "id list hits", [(p, ids[:12]) for p, ids in hits])
    case_id = dict(zip(hits[0][1], cases)) if len(hits) == 1 else {}
    combi_chunk = first(tag, "EP_LoadCombi")
    cs = combis(combi_chunk)
    chits = id_list(combi_chunk, len(cs))
    print("combis", len(cs), "id list hits", [(p, ids[:8]) for p, ids in chits])
    kinds = {}
    for name, kind, n, entries in cs:
        kinds.setdefault(kind, []).append(name)
        if entries is None:
            print("  UNREAD", name, kind, n)
            continue
        missing = [i for i, _ in entries if i not in case_id]
        if missing:
            print("  unresolved ids", name, missing[:5])
    print("kinds:", {k: (len(v), v[:4]) for k, v in kinds.items()})
    for name, kind, n, entries in cs[:3] + cs[-2:]:
        print(" ", name, kind, n, [(case_id.get(i, i), round(f, 4)) for i, f in (entries or [])][:10])


if __name__ == "__main__":
    main(sys.argv[1])
