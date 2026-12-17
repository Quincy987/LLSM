"""Spike: what SCIA's buckling data of members hold, whether a calculation remakes them the same, and which route
could copy a pile that carries them. Gate for docs/verify/model-move.md "Buckling data after a calculation" and
docs/verify/pile-copy.md "Real models: the routes measured". Sources are only read; every file goes to
phase0/buckling/work (gitignored).

  python spike.py census <model.esa> [...]     A0: every buckling record: length, own id, references resolved
                                               against the tables of the model, strings and numbers
  python spike.py dump <model.esa> [n]         the first n buckling records as hex, for reading by eye
  python spike.py calc <model.esa> <label>     SCIA's linear calculation of a copy, saved (-tESA): work/<label>/
  python spike.py move <model.esa> <label> dx dy dz   the move tool's write with its refusal bypassed (move_kinds)
  python spike.py layout <model.esa> [...]     A0: every byte of every buckling record accounted for
  python spike.py compare <a.esa> <b.esa>      A1/A2: each member's buckling record in a against b, by member
"""
from __future__ import annotations

import collections
import json
import math
import struct
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402

WORK = HERE / "work"
BUCKLING = ec.BUCKLING_DATA
XML_END = bytes([13, 0, 10, 0])  # CR LF in UTF-16 after the XML header of a record


def tables_of(path: Path, keep: tuple[str, ...] = (BUCKLING,)) -> dict:
    """{'classes': {class GUID bytes: progid}, 'ids': {progid: {own id: name}}, 'records': {progid: [(id, name, bytes)]}}
    in one pass; whole records only for the tables in ``keep``."""
    classes, ids, records = {}, {}, {p: [] for p in keep}
    for chunk in ef.iter_tables(Path(path).read_bytes()):
        match = ec._HEADER.match(chunk)
        if not match:
            continue
        head = ec._TABLE.match(match.group(2).decode("utf-16le"))
        if not head:
            continue
        progid = head.group(1)
        guid = match.group(2).decode("utf-16le").split("{")[1].split("}")[0]
        classes[uuid.UUID(guid).bytes_le] = progid
        spans = ec.object_spans(chunk)
        ids.setdefault(progid, {}).update({s.own_id: s.name for s in spans})
        if progid in records:
            records[progid].extend((s.own_id, s.name, chunk[s.start:s.end]) for s in spans)
    return {"classes": classes, "ids": ids, "records": records}


def references(data: bytes, classes: dict, ids: dict) -> list[dict]:
    """Every [class GUID][u32 n][u32 id...] in a record whose GUID is a table of the model."""
    out = []
    for at in range(0, len(data) - 24):
        progid = classes.get(data[at:at + 16])
        if progid is None:
            continue
        n = struct.unpack_from("<I", data, at + 16)[0]
        first = struct.unpack_from("<I", data, at + 20)[0]
        out.append({"at": at, "table": progid, "count": n, "id": first,
                    "name": ids.get(progid, {}).get(first, "?" if first not in ids.get(progid, {}) else None)})
    return out


def numbers(data: bytes) -> list[tuple[int, float]]:
    """f64 values at any offset that look like an engineer's number (not tiny, not huge, few significant digits)."""
    out = []
    for at in range(0, len(data) - 8):
        v = struct.unpack_from("<d", data, at)[0]
        if math.isfinite(v) and v != 0 and 1e-4 <= abs(v) <= 1e5 and round(v, 6) == v:
            out.append((at, v))
    return out


def census(paths: list[str]) -> None:
    for p in paths:
        t = tables_of(Path(p))
        recs = t["records"][BUCKLING]
        beams = t["ids"].get(ec.BEAMS, {})
        lengths = sorted({len(d) for _, _, d in recs})
        rows = []
        for oid, name, data in recs:
            refs = references(data, t["classes"], t["ids"])
            rows.append({"own_id": oid, "name": name, "length": len(data),
                         "refs": [(r["at"], r["table"].split(".")[-2], r["count"], r["id"], r["name"]) for r in refs],
                         "numbers": numbers(data)[:20]})
        out = {"model": p, "records": len(recs), "members": len(beams), "lengths": lengths, "rows": rows}
        name = Path(p).stem
        (WORK / f"census_{name}.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: out[k] for k in ("model", "records", "members", "lengths")}))
        for r in rows[:3]:
            print(json.dumps(r, default=str)[:900])


def member_records(path: Path) -> dict:
    """{member name: {"member_id", "ref" (the buckling id the member points to), "record_id", "content", "parts"}}.

    A member points to its buckling record ([class GUID][u32 1][u32 id] in the member record); the record ends with
    the member's own id. "content" is the record after its XML header without its own UniqueId GUID (bytes 1..17),
    so two records can be equal with other ids; "parts" decodes [u32 n] then n parts of five numbers (from and to
    along the member in m, the section's two moments of inertia in m4, E in Pa), flattened."""
    t = tables_of(path, keep=(BUCKLING, ec.BEAMS))
    bk = next((k for k, v in t["classes"].items() if v == BUCKLING), None)
    by_id = {oid: data for oid, _, data in t["records"][BUCKLING]}
    out = {}
    for oid, name, data in t["records"][ec.BEAMS]:
        at = data.find(bk) if bk else -1
        one = at >= 0 and struct.unpack_from("<I", data, at + 16)[0] == 1  # [class GUID][u32 1][u32 id]
        ref = struct.unpack_from("<I", data, at + 20)[0] if one else None
        rec = by_id.get(ref)
        entry = {"member_id": oid, "ref": ref, "record_id": ref if rec else None}
        if rec:
            tail = rec[rec.find(XML_END) + 4:]
            entry["content"] = tail[:1] + tail[17:]
            entry["tail_member_id"] = struct.unpack_from("<I", tail, len(tail) - 4)[0]
            n = struct.unpack_from("<I", tail, 26)[0]
            floats = [struct.unpack_from("<d", tail, k)[0] for k in range(30, len(tail) - 4, 8)]
            entry["parts"] = {"n": n, "floats": floats}
        out[name] = entry
    return {"members": out, "records": len(by_id), "unowned": sorted(set(by_id) - {e["ref"] for e in out.values()})}


def compare(a: str, b: str) -> dict:
    ma, mb = member_records(Path(a)), member_records(Path(b))
    rows = {"same content": [], "other content": [], "no record in a": [], "no record in b": [], "member missing in b": []}
    worst = 0.0
    for name, ea in ma["members"].items():
        eb = mb["members"].get(name)
        if eb is None:
            rows["member missing in b"].append(name)
        elif "content" not in ea:
            rows["no record in a"].append(name)
        elif "content" not in eb:
            rows["no record in b"].append(name)
        elif ea["content"] == eb["content"]:
            rows["same content"].append(name)
        else:
            fa, fb = ea["parts"]["floats"], eb["parts"]["floats"]
            if len(fa) == len(fb):
                worst = max(worst, max(abs(x - y) / max(abs(x), 1e-12) for x, y in zip(fa, fb)))
            rows["other content"].append((name, ea["parts"], eb["parts"]))
    out = {"a": a, "b": b, "records": [ma["records"], mb["records"]], "unowned": [ma["unowned"], mb["unowned"]],
           "counts": {k: len(v) for k, v in rows.items()}, "largest_relative_difference": worst,
           "same_record_ids": sum(1 for n, e in ma["members"].items()
                                  if e.get("record_id") and mb["members"].get(n, {}).get("record_id") == e["record_id"]),
           "tail_is_member": all(e.get("tail_member_id") == e["member_id"] for e in ma["members"].values() if "content" in e),
           "other": rows["other content"][:5], "missing": {k: v for k, v in rows.items() if k not in ("same content", "other content") and v}}
    return out


def calc(model: str, label: str) -> dict:
    from llsm.scia import esa_xml  # noqa: PLC0415
    folder = (WORK / label).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{Path(model).stem}_LIN.esa"
    run = esa_xml.run_on_copy(Path(model).resolve(), folder, "LIN", ["-tESA", f"-o{out}"], 1800)
    result = {"LIN": run.message, "exit": run.exit_code, "seconds": round(run.seconds, 1), "output": str(out),
              "exists": out.exists()}
    print(json.dumps(result))
    return result


def move(model: str, label: str, d) -> dict:
    import importlib.util  # noqa: PLC0415
    found = importlib.util.spec_from_file_location("move_kinds_spike", ROOT / "phase0" / "move_kinds" / "spike.py")
    mk = importlib.util.module_from_spec(found)
    found.loader.exec_module(mk)
    mk.WORK = WORK
    r = mk.move(model, label, d)
    print(json.dumps({k: r.get(k) for k in ("ok", "output", "moved", "mismatches", "other_changes", "seconds",
                                             "total_seconds", "plates_not_compared")}, default=str))
    return r


def dump(path: str, n: int = 2) -> None:
    t = tables_of(Path(path))
    for oid, name, data in t["records"][BUCKLING][:n]:
        print(f"--- own id {oid} name {name} length {len(data)}")
        for at in range(0, len(data), 32):
            row = data[at:at + 32]
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in row)
            print(f"{at:5d} {row.hex(' ')}  {text}")


def layout(path: str) -> dict:
    """A0: every byte of every buckling record accounted for. After the XML header: [00][UniqueId GUID 16]
    [9 bytes][u32 n at 26][n parts of 5 f64 at 30: from, to (m along the member), the section's two moments of
    inertia (m4), E (Pa)][u32 member id]. Checked per record: the length, the first byte 0, the GUID the UniqueId of
    the record's own XML header, the 9 bytes the same in all, parts contiguous from 0 to the member's length, the
    member id the one pointing at the record."""
    recs = member_records(Path(path))["members"]
    lengths = {m.name: math.dist(m.begin, m.end) for m in ec.read_contents(Path(path)).members}
    t = tables_of(Path(path))
    tails, unique = {}, {}
    for oid, _, data in t["records"][BUCKLING]:
        end = data.find(XML_END)
        tails[oid] = data[end + 4:]
        xml = data[19:end].decode("utf-16le", errors="replace")  # the XML header starts 19 bytes in
        at = xml.find("<UniqueId>{")
        unique[oid] = uuid.UUID(xml[at + 11:at + 47]).bytes_le if at >= 0 else None
    fixed = {tail[17:26] for tail in tails.values()}
    bad = []
    for name, e in recs.items():
        if "content" not in e:
            continue
        tail = tails[e["ref"]]
        n = struct.unpack_from("<I", tail, 26)[0]
        if tail[0] != 0 or tail[1:17] != unique[e["ref"]]:
            bad.append((name, "head: not 0 and the record's own UniqueId"))
        if len(tail) != 34 + 40 * n:
            bad.append((name, "length"))
            continue
        parts = [struct.unpack_from("<5d", tail, 30 + 40 * k) for k in range(n)]
        if parts[0][0] != 0 or any(parts[k][1] != parts[k + 1][0] for k in range(n - 1)):
            bad.append((name, "parts not contiguous from 0"))
        if abs(parts[-1][1] - lengths[name]) > 1e-9:
            bad.append((name, f"last part ends at {parts[-1][1]} where the member is {lengths[name]} m"))
        if struct.unpack_from("<I", tail, len(tail) - 4)[0] != e["member_id"]:
            bad.append((name, "member id"))
    out = {"model": path, "records": len(tails), "members_pointing": sum(1 for e in recs.values() if "content" in e),
           "fixed_bytes_variants": [f.hex(" ") for f in fixed], "bad": bad,
           "parts": dict(collections.Counter(struct.unpack_from("<I", tl, 26)[0] for tl in tails.values())),
           "values": sorted({(round(p[2], 12), round(p[3], 12), p[4]) for e in recs.values() if "content" in e
                             for p in [struct.unpack_from("<5d", tails[e["ref"]], 30)]})}
    print(json.dumps(out, default=str))
    return out


if __name__ == "__main__":
    WORK.mkdir(exist_ok=True)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "census":
        census(args)
    elif cmd == "calc":
        calc(args[0], args[1])
    elif cmd == "move":
        move(args[0], args[1], tuple(float(v) for v in args[2:5]))
    elif cmd == "compare":
        r = compare(args[0], args[1])
        (WORK / f"compare_{Path(args[0]).stem}__{Path(args[1]).stem}.json").write_text(
            json.dumps(r, indent=1, default=str), encoding="utf-8")
        print(json.dumps({k: r[k] for k in r if k != "other"}, default=str))
        for o in r["other"][:3]:
            print(json.dumps(o, default=str)[:700])
    elif cmd == "layout":
        for a in args:
            layout(a)
    elif cmd == "dump":
        dump(args[0], int(args[1]) if len(args) > 1 else 2)
    else:
        raise SystemExit(__doc__)

