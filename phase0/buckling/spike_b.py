"""Part B of the buckling spike: routes to copy a pile of a model whose members carry buckling data.

  python spike_b.py pile <model.esa> <pile> <x> <y> <label> [type]   the pile tool's own write with the buckling
        refusal bypassed HERE ONLY; with ``type`` (0 general, 1 beam, 2 column) the member table also gets SCIA's
        "Type" column ({7ACE87D0-...} from Configuration/Metadata/1D_Member_meta.xml) in a copy of the definition file
  python spike_b.py after <source.esa> <written.esa> <pile> <copy>   the member records of the pile and its copy, and
        every member's buckling record in source and written file (also after SCIA's calculation of the written one)

Every file goes to phase0/buckling/work (gitignored); sources are only read.
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import spike as A  # noqa: E402
from llsm.piles import apply as pile_apply  # noqa: E402
from llsm.piles import plan as pile_plan  # noqa: E402
from llsm.piles import records as pile_records  # noqa: E402
from llsm.piles.plan import PileCopyRequest  # noqa: E402
from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_xml  # noqa: E402
from llsm.scia import load_xml  # noqa: E402

WORK = HERE / "work"
TYPE_GUID = "{7ACE87D0-E095-11D4-AE45-000000000000}"
TYPE_NAMES = {0: "general (0)", 80: "beam (80)", 100: "column (100)", 1: "beam", 2: "column"}


def def_with_type(folder: Path) -> Path:
    """The pile copy definition with a "Type" enum column in the member table."""
    text = esa_xml.PILE_COPY_DEF_FILE.read_text(encoding="utf-8")
    marker = '<def_property x="6" name="LCS Rotation"'
    at = text.index(marker)
    end = text.index("</def_table>", at)
    items = "".join(f'<it_enum v="{v}" t="{t}"/>' for v, t in TYPE_NAMES.items())
    column = (f'\n         <def_property x="7" name="Type" type="enum" id="{TYPE_GUID}">'
              f'<def_enum size="{len(TYPE_NAMES)}">{items}</def_enum></def_property>\n')
    text = text[:end] + column + text[end:]
    start = text.rfind('size="7"', 0, at)
    text = text[:start] + 'size="8"' + text[start + len('size="7"'):]
    out = folder / esa_xml.PILE_COPY_DEF_FILE.name
    out.write_text(text, encoding="utf-8")
    return out


def pile(model: str, name: str, x: float, y: float, label: str, kind: int | None) -> dict:
    folder = (WORK / label).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    real_buckling = pile_plan.BUCKLING
    pile_plan.BUCKLING = "the buckling refusal bypassed in this spike"  # no table has this name
    real_build = pile_apply.build_pile_copy_update
    def_file = esa_xml.PILE_COPY_DEF_FILE
    if kind is not None:
        def_file = def_with_type(folder)

        def build(rows, def_name=esa_xml.PILE_COPY_DEF_FILE.name):
            xml = real_build(rows, def_name)
            xml = xml.replace('<h4 t="Cross-section"/>', '<h4 t="Cross-section"/>\n            <h5 t="Type"/>', 1)
            for r in rows:
                cell = f'n={load_xml.quoteattr(r.section)}/>'
                head = f'nm={load_xml.quoteattr(r.member)}>'
                i = xml.index(head)
                j = xml.index(cell, i) + len(cell)
                xml = xml[:j] + f'\n           <p5 v="{kind}"/>' + xml[j:]
            return xml
        pile_apply.build_pile_copy_update = build
    real_writer = esa_xml.run_update

    def writer(src, out, xml, timeout, def_file_arg):
        (folder / "update.xml").write_text(xml, encoding="utf-8")
        return real_writer(src, out, xml, timeout=timeout, def_file=def_file)
    try:
        result = pile_apply.apply_copy(Path(model), PileCopyRequest(name, ((x, y),)), out_dir=folder,
                                       writer=lambda s, o, xml, timeout, def_file: writer(s, o, xml, timeout, def_file),
                                       progress=print)
    finally:
        pile_plan.BUCKLING = real_buckling
        pile_apply.build_pile_copy_update = real_build
    keep = {k: result.get(k) for k in ("ok", "problems", "output", "copied", "mismatches", "other_changes", "seconds",
                                      "esa_xml")}
    (WORK / f"{label}.json").write_text(json.dumps(keep, indent=1, default=str), encoding="utf-8")
    print(json.dumps(keep, default=str)[:3000])
    return result


def member_view(path: Path, names: list[str]) -> dict:
    recs = pile_records.records_of(path)[ec.BEAMS]
    refs_by_name = {n: e["ref"] for n, e in A.member_records(path)["members"].items()}  # in the whole record
    out = {}
    for n in names:
        if n not in recs:
            out[n] = None
            continue
        oid, body = recs[n]
        refs = pile_records.member_refs(body)
        out[n] = {"own_id": oid, "length": len(body), "kind": refs.kind if refs else None,
                  "buckling_ref": refs_by_name.get(n), "body": body}
    return out


def after(source: str, written: str, name: str, copy: str) -> dict:
    a = member_view(Path(source), [name])[name]
    b = member_view(Path(written), [name, copy])
    report = {"source_pile": {k: v for k, v in a.items() if k != "body"},
              "written_pile": {k: v for k, v in (b[name] or {}).items() if k != "body"},
              "written_copy": {k: v for k, v in (b[copy] or {}).items() if k != "body"} if b[copy] else None}
    if b[copy]:
        x, y = b[name]["body"], b[copy]["body"]
        report["pile_vs_copy_in_written"] = {"same_length": len(x) == len(y),
                                             "bytes_differing": sum(1 for i in range(min(len(x), len(y))) if x[i] != y[i])}
    report["pile_record_unchanged_by_write"] = a["body"] == b[name]["body"]
    m = A.member_records(Path(written))["members"]
    if copy in m and "content" in m[copy] and name in m and "content" in m[name]:
        report["copy_buckling_equals_pile_buckling"] = m[copy]["content"][:-4] == m[name]["content"][:-4]
        report["copy_buckling_parts"] = m[copy]["parts"]
    cmp = A.compare(source, written)
    report["buckling_per_member_source_vs_written"] = {k: cmp[k] for k in ("records", "counts", "largest_relative_difference")}
    print(json.dumps(report, indent=1, default=str))
    return report


if __name__ == "__main__":
    WORK.mkdir(exist_ok=True)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "pile":
        pile(args[0], args[1], float(args[2]), float(args[3]), args[4], int(args[5]) if len(args) > 5 else None)
    elif cmd == "after":
        r = after(*args[:4])
        (WORK / f"after_{Path(args[1]).stem}.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    else:
        raise SystemExit(__doc__)
