"""Preview and apply a pile copy; the apply writes a NEW file and reads it back.

What SCIA does (docs/verify/pile-copy.md, phase0/pile_copy/spike.py): nodes, a member, point supports, hinges and
line supports written in one ESA_XML run are stored as written; a copied member's record equals its source's except
where it holds ids and coordinates. The read-back checks exactly that, record by record against the source, that
every object that was there is unchanged, and that SCIA's object log counts exactly the objects added.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from ..scia import esa_contents as ec
from ..scia import esa_file as ef
from ..scia import esa_xml
from ..scia.esa_file import EsaFormatError
from ..scia.load_xml import Freedoms, PileRow, build_pile_copy_update
from ..scia.output_files import mark_failed, next_output_path
from . import records
from .plan import CopyPlan, PileCopyRequest, describe, plan

TOLERANCE_M = 1e-9
HEAD_HINGE = Freedoms(((1, 0.0), (1, 0.0), (1, 0.0), (1, 0.0), (0, 0.0), (0, 0.0)))  # rotations about y, z free
# Contents that a copy must leave as they were (the lists that gain the copies are checked without them).
_KEPT = ("cases", "case_actions", "groups", "combinations", "nonlinear", "result_classes", "line_hinges",
         "plate_loads", "edge_loads", "free_line_loads", "point_moments", "generated_loads", "point_forces",
         "free_surface_loads")
_LABELS = {ec.NODES: "node", ec.BEAMS: "member", ec.POINT_SUPPORTS: "point support", ec.HINGES: "hinge",
           ec.LINE_SUPPORTS: "line support", ec.PLATES: "plate", records.LAYERS: "layer",
           records.SECTIONS: "cross-section"}


def _base(action: str, model_path: Path, request: PileCopyRequest) -> dict:
    return {"ok": False, "action": action, "model": str(model_path), "saved_by": None,
            "request": {"pile": request.pile, "targets_m": [list(t) for t in request.targets],
                        "hinged": request.hinged},
            "problems": [], "warnings": []}


def _prepare(action: str, model_path: Path, request: PileCopyRequest, planner) -> tuple[dict, CopyPlan | None]:
    result = _base(action, model_path, request)
    try:
        p = planner(model_path, request)
    except (EsaFormatError, OSError) as exc:
        result["problems"] = [f"The model could not be read: {exc}"]
        return result, None
    result["saved_by"] = p.saved_by
    result.update(describe(p))
    result["problems"] += p.problems
    return result, p


def preview_copy(model_path: Path, request: PileCopyRequest, planner=plan) -> dict:
    """The source pile as read, each new pile with its names and place, or why not. Writes nothing."""
    result, p = _prepare("preview", Path(model_path), request, planner)
    result["ok"] = p is not None and not result["problems"]
    if result["ok"]:
        result["next"] = ("Show this to the engineer and ask once; then pile_copy_apply with the same arguments writes "
                          "a NEW file and checks every copy against its source.")
    return result


def rows(p: CopyPlan) -> list[PileRow]:
    s = p.source
    out = []
    for c in p.copies:
        supports = tuple((c.supports[x.name], "head" if x.node == s.head_node else "foot", x.system,
                          Freedoms.read(x.freedoms)) for x in s.supports)
        hinges = tuple((c.hinges[h.name], h.position, Freedoms.read(h.freedoms)) for h in s.hinges)
        if c.added_hinge:
            hinges += ((c.added_hinge, "end" if s.head_is_end else "begin", HEAD_HINGE),)
        beddings = tuple((c.beddings[b.name], b.x1, b.x2, b.stiffness_y, b.stiffness_z) for b in s.beddings)
        out.append(PileRow(c.member, (c.head_node, c.head), (c.foot_node, c.foot), s.head_is_end, s.section, s.layer,
                           supports, hinges, beddings))
    return out


def _join(ids: dict[int, set[int]] | dict[int, int], more: dict[int, int]) -> dict[int, set[int]]:
    out = {k: set(v) if isinstance(v, set) else {v} for k, v in ids.items()}
    for k, v in more.items():
        out.setdefault(k, set()).add(v)
    return out


def _close(a, b) -> bool:
    return all(abs(x - y) <= TOLERANCE_M for x, y in zip(a, b))


def compare(before: CopyPlan, path: Path) -> tuple[list[str], list[str], dict]:
    """(mismatches of what was added, other changes, counts confirmed in the new file)."""
    s = before.source
    after_records = records.records_of(path)
    after_contents = ec.read_contents(path)
    after_loads = ef.read_loads(path)
    after_counts = {k: v for k, v in ef.read_report_index(path).counts.items() if v}
    nodes = {n.name: n for n in after_loads.nodes}
    members = {m.name: m for m in after_contents.members}
    mismatches: list[str] = []
    other: list[str] = []
    done = {"piles": 0, "point_supports": 0, "hinges": 0, "beddings": 0}
    src_member = before.records[ec.BEAMS][s.name]

    def same_record(table: str, source_name: str, new_name: str, ids: dict[int, set[int]],
                    points: dict[float, set[float]], what: str) -> bool:
        new = after_records[table].get(new_name)
        if new is None:
            mismatches.append(f"{what} {new_name}: not in the new file")
            return False
        src_id, src_body = before.records[table][source_name]
        bad = records.unexplained(src_body, new[1], _join(ids, {src_id: new[0]}), points)
        if bad == [-1]:
            mismatches.append(f"{what} {new_name}: its record is {len(new[1])} bytes where its source {source_name}'s "
                              f"is {len(src_body)}: the source holds data LLSM's XML does not write")
        elif bad:
            mismatches.append(f"{what} {new_name}: differs from {source_name} in {len(bad)} bytes besides ids and place "
                              f"(first at byte {bad[0]})")
        return not bad

    for c in before.copies:
        head, foot = nodes.get(c.head_node), nodes.get(c.foot_node)
        if head is None or foot is None or not _close(head.point, c.head) or not _close(foot.point, c.foot):
            mismatches.append(f"pile {c.member}: its nodes are not at {list(c.head)} / {list(c.foot)}")
            continue
        m = members.get(c.member)
        want = (c.foot, c.head) if s.head_is_end else (c.head, c.foot)
        if m is None or not _close(m.begin, want[0]) or not _close(m.end, want[1]):
            mismatches.append(f"pile {c.member}: not read back between its nodes")
            continue
        node_ids = _join({s.head_node_id: head.node_id}, {s.foot_node_id: foot.node_id})
        points: dict[float, set[float]] = {}
        for a, b in ((s.head, c.head), (s.foot, c.foot)):
            for k in range(3):
                if abs(a[k] - b[k]) > TOLERANCE_M:
                    points.setdefault(a[k], set()).add(b[k])
        new_member = after_records[ec.BEAMS].get(c.member)
        member_ids = _join(node_ids, {src_member[0]: new_member[0]}) if new_member else node_ids
        if same_record(ec.BEAMS, s.name, c.member, node_ids, points, "pile"):
            done["piles"] += 1
        for x in s.supports:
            if same_record(ec.POINT_SUPPORTS, x.name, c.supports[x.name], node_ids, points, "point support"):
                done["point_supports"] += 1
        for h in s.hinges:
            if same_record(ec.HINGES, h.name, c.hinges[h.name], member_ids, points, "hinge"):
                done["hinges"] += 1
        for b in s.beddings:
            if same_record(ec.LINE_SUPPORTS, b.name, c.beddings[b.name], member_ids, points, "bedding"):
                done["beddings"] += 1
        if c.added_hinge:
            h = next((h for h in after_contents.hinges if h.name == c.added_hinge), None)
            position = "end" if s.head_is_end else "begin"
            freedoms = [(f.direction, f.kind) for f in (h.freedoms or ())] if h else []
            if h is None or h.member != c.member or h.position != position or freedoms != [
                    ("ux", "rigid"), ("uy", "rigid"), ("uz", "rigid"), ("fix", "rigid"), ("fiy", "free"), ("fiz", "free")]:
                mismatches.append(f"head hinge {c.added_hinge}: not stored as written")
            else:
                done["hinges"] += 1

    # Everything that was there is still there, record for record.
    for table, objs in before.records.items():
        for name, (oid, body) in objs.items():
            new = after_records[table].get(name)
            if new is None or new[0] != oid or new[1] != body:
                other.append(f"{_LABELS[table]} {name} changed")
    for name in _KEPT:
        if getattr(before.contents, name) != getattr(after_contents, name):
            other.append(f"{name.replace('_', ' ')} changed")
    added = {ec.NODES: 2 * len(before.copies), ec.BEAMS: len(before.copies),
             ec.POINT_SUPPORTS: len(s.supports) * len(before.copies),
             ec.HINGES: len(s.hinges) * len(before.copies) + sum(1 for c in before.copies if c.added_hinge),
             ec.LINE_SUPPORTS: len(s.beddings) * len(before.copies)}
    for progid in sorted(set(before.counts) | set(after_counts)):
        want = before.counts.get(progid, 0) + added.get(progid, 0)
        if after_counts.get(progid, 0) != want:
            other.append(f"SCIA counts {after_counts.get(progid, 0)} x {progid}, expected {want}")
    return mismatches, other, done


def apply_copy(model_path: Path, request: PileCopyRequest, out_dir: Path | None = None, planner=plan,
               writer: Callable[..., esa_xml.RunResult] = esa_xml.run_update, checker=compare,
               progress: Callable[[str], None] = lambda step: None) -> dict:
    """Write the copies to a new file version and report what is really in it."""
    model_path = Path(model_path).resolve()  # ESA_XML runs from its install folder
    result = _base("apply", model_path, request)
    result.update(output=None, copied={}, mismatches=[], other_changes=[], seconds=None, esa_xml=None)
    if out_dir is not None and not Path(out_dir).is_dir():
        result["problems"] = [f"Output folder not found: {out_dir}"]
        return result
    progress("reading the model")
    prepared, before = _prepare("apply", model_path, request, planner)
    result.update(prepared)
    if before is None or result["problems"]:
        return result
    output = next_output_path(model_path, Path(out_dir).resolve() if out_dir else None)
    progress(f"SCIA's batch tool writes {len(before.copies)} piles to {output.name}")
    started = time.time()
    try:
        run = writer(model_path, output, build_pile_copy_update(rows(before)), timeout=_timeout(model_path),
                     def_file=esa_xml.PILE_COPY_DEF_FILE)
    except (esa_xml.EsaXmlError, OSError, ValueError) as exc:
        result["problems"] = [str(exc)]
        return result
    result["seconds"] = round(time.time() - started, 1)
    result["esa_xml"] = run.message
    if not run.succeeded or not output.exists():
        result["problems"] = [f"SCIA did not save the model: {run.message}. {run.stderr.strip()}".strip()]
        return result
    progress("checking every copy against its source")
    try:
        result["mismatches"], result["other_changes"], result["copied"] = checker(before, output)
    except (EsaFormatError, OSError) as exc:
        result["problems"] = [f"The saved file could not be read back: {exc}"]
        result["output"] = str(mark_failed(output))
        return result
    result["ok"] = not result["mismatches"] and not result["other_changes"]
    if result["ok"]:
        result["output"] = str(output)
        result["warnings"].append("Calculate the model in SCIA again before using results: stored results do not have "
                                  "the new piles. The original model is unchanged.")
    else:
        result["output"] = str(mark_failed(output))
    return result


def _timeout(model_path: Path) -> float:
    """Seconds for the batch tool: 28 s on the 36 MB demo deck (docs/verify/pile-copy.md); generous."""
    return 600 + 3 * Path(model_path).stat().st_size / 1e6
