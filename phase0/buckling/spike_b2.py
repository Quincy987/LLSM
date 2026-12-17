"""B2: SCIA's OpenAPI on a COPY of the kademuur opened by path (as the start model is), one new pile pushed through
the ADM as the chat builder pushes its members, trying to set its member type; saved to a new file, SCIA closed.

  python spike_b2.py <model.esa> <pile> <x> <y>

Measures: whether the push is refused, whether the new member refers to the existing section and layer or to new
ones, its record (length, the member type at 26) against the source pile's, and every buckling record of the model.
Work in phase0/buckling/work/B2 (gitignored); the source is only read.
"""
from __future__ import annotations

import json
import math
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "phase0" / "calc"))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

from common import launch, log, run  # noqa: E402
from try10_batch import bypass  # noqa: E402
from try16_start_model import save  # noqa: E402

import spike as A  # noqa: E402
from llsm.piles import records as pr  # noqa: E402
from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.scia import esa_file as ef  # noqa: E402
from llsm.scia import tools as t  # noqa: E402

W = HERE / "work" / "B2"
SRC, PILE, X, Y = Path(sys.argv[1]).resolve(), sys.argv[2], float(sys.argv[3]), float(sys.argv[4])


def body(ctx, result):
    W.mkdir(parents=True, exist_ok=True)
    contents = ec.read_contents(SRC)
    m = next(m for m in contents.members if m.name == PILE)
    top, bottom = (m.begin, m.end) if m.begin[2] > m.end[2] else (m.end, m.begin)
    recs = pr.records_of(SRC)  # the pile's own section, by the id its member record names
    section = pr.names_by_id(recs, pr.SECTIONS)[pr.member_refs(recs[ec.BEAMS][PILE][1]).section_id]
    result["source_pile"] = {"begin": m.begin, "end": m.end, "section": section, "length": math.dist(m.begin, m.end)}
    t.new_model(ctx, "b2")
    b = ctx.builder
    b.add_material("b2_steel", "Steel", "S235")
    b.add_rectangular_section(section, "b2_steel", 300, 300)  # the source's section name: does SCIA take its own?
    dx, dy = X - top[0], Y - top[1]
    b.add_node("B2_HEAD", 1000 * (top[0] + dx), 1000 * (top[1] + dy), 1000 * top[2])
    b.add_node("B2_FOOT", 1000 * (bottom[0] + dx), 1000 * (bottom[1] + dy), 1000 * bottom[2])
    beam = b.add_beam("B2_PILE", "B2_FOOT", "B2_HEAD", section)
    adm = b._adm
    try:
        import clr  # noqa: F401
        from ModelExchanger.AnalysisDataModel.Subtypes import FlexibleEnum  # type: ignore
        beam.Type = FlexibleEnum[adm.Enums.Member1DType](adm.Enums.Member1DType.Column)
        result["type_set"] = str(beam.Type)
    except Exception as e:  # noqa: BLE001
        result["type_set"] = f"failed: {type(e).__name__}: {e}"
    log("type", result["type_set"])
    launch(ctx)
    sess = ctx.session
    copy = W / f"{SRC.stem}-{time.time_ns()}.esa"
    shutil.copyfile(SRC, copy)
    from SciaTools.Kernel.ModelExchangerExtension.Models.Exchange import AdmChangeStatus

    def open_it():
        proj = sess.env.OpenProject(str(copy))
        sess.set_project(proj)
        return proj is not None
    result["opened"] = bypass(sess, open_it, 300)
    log("opened", result["opened"])

    def push():
        out = []
        for elem in ctx.builder.model:
            name = str(elem.Name)
            if name in ("b2",) or "ModelInformation" in str(type(elem)):
                continue
            r = sess.project.Model.CreateAdmObject(elem)
            out.append({"name": name, "status": str(r.PartialAddResult.Status),
                        "errors": " ".join(str(r.PartialAddResult.Errors).split())[:300]})
        sess.project.Model.RefreshModel_ToSCIAEngineer()
        return out
    import os  # noqa: PLC0415
    control = os.environ.get("B2_CONTROL") == "1"  # open and save only: what the save alone changes
    result["control"] = control
    result["push"] = [] if control else bypass(sess, push, 600)
    log("push", json.dumps(result["push"])[:600])
    target = W / ("kademuur_b2_control.esa" if control else "kademuur_b2.esa")
    result["save"] = save(sess, target)
    log("save", result["save"])


def inspect(result):
    target = W / "kademuur_b2.esa"
    if not target.exists():
        return
    before = {k: v for k, v in ef.read_report_index(SRC).counts.items() if v}
    after = {k: v for k, v in ef.read_report_index(target).counts.items() if v}
    result["counts_changed"] = {k: [before.get(k, 0), after.get(k, 0)] for k in sorted(set(before) | set(after))
                                if before.get(k, 0) != after.get(k, 0)}
    recs = pr.records_of(target)
    beams = recs[ec.BEAMS]
    for n in (PILE, "B2_PILE"):
        if n in beams:
            refs = pr.member_refs(beams[n][1])
            result[f"member_{n}"] = {"length": len(beams[n][1]), "kind": refs.kind if refs else None,
                                     "section_id": refs.section_id if refs else None, "layer_id": refs.layer_id if refs else None}
    result["sections"] = {n: oid for n, (oid, _) in recs[pr.SECTIONS].items()}
    result["layers"] = {n: oid for n, (oid, _) in recs[pr.LAYERS].items()}
    cmp = A.compare(str(SRC), str(target))
    result["buckling"] = {k: cmp[k] for k in ("records", "counts")}


if __name__ == "__main__":
    holder = {}

    def wrapped(ctx, result):
        holder["r"] = result
        body(ctx, result)
    run("b2_openapi_pile", wrapped)
    r = holder.get("r", {})
    try:
        inspect(r)
    except Exception as e:  # noqa: BLE001
        r["inspect_error"] = f"{type(e).__name__}: {e}"
    W.mkdir(parents=True, exist_ok=True)
    (W / "b2.json").write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in r.items() if k not in ("traceback",)}, indent=1, default=str)[:4000])
