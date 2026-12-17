"""Preview and apply a move of a whole saved model; the apply writes a NEW file and reads it back.

What SCIA does (docs/verify/model-move.md, phase0/geometry/spike.py): a node written under its own name moves in
place (same own id); members, plates, supports, hinges and the loads on members, plates and edges follow; free
surface loads are written whole at their new place and keep every setting. The read-back checks exactly that, and
that SCIA's object log counts the same objects; anything else marks the output failed.
"""
from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable
from pathlib import Path

from ..scia import esa_xml
from ..scia.esa_file import EsaFormatError
from ..scia.load_xml import FreeSurfaceRow, build_move_update
from ..scia.output_files import mark_failed, next_output_path
from . import records, tables
from .plan import MovePlan, MoveRequest, describe, plan

TOLERANCE_M = 1e-9
# What the contents reader reads that a move must leave exactly as it was. Members are checked for the shift
# instead; free surface loads by their own settings.
_KEPT = ("cases", "case_actions", "groups", "combinations", "nonlinear", "result_classes", "point_supports", "hinges",
         "line_hinges", "plate_loads", "edge_loads", "free_line_loads", "point_moments", "point_forces",
         "line_supports")  # generated loads: removed by the write and rebuilt by a calculation (tables.py), by count


def _base(action: str, model_path: Path, request: MoveRequest) -> dict:
    d = request.vector
    return {"ok": False, "action": action, "model": str(model_path), "saved_by": None,
            "request": {"dx_m": d[0], "dy_m": d[1], "dz_m": d[2]}, "problems": [], "warnings": []}


def _prepare(action: str, model_path: Path, request: MoveRequest, planner) -> tuple[dict, MovePlan | None]:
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


def preview_move(model_path: Path, request: MoveRequest, planner=plan) -> dict:
    """What would move and how far, what follows, what is refused. Writes nothing."""
    result, p = _prepare("preview", Path(model_path), request, planner)
    result["ok"] = p is not None and not result["problems"]
    if result["ok"]:
        result["next"] = ("Show this to the engineer and ask once; then model_move_apply with the same vector writes a "
                          "NEW file and reads it back.")
    return result


def _shifted(a, b, d) -> bool:
    return all(abs(bb - aa - dd) <= TOLERANCE_M for aa, bb, dd in zip(a, b, d))


def compare(before: MovePlan, after: MovePlan, d: tuple[float, float, float]) -> tuple[list[str], list[str], dict]:
    """(mismatches of what moved, other changes, counts confirmed in the new file), from what each plan read."""
    mismatches, other = [f"the new file: {problem}" for problem in after.problems], []
    if before.contents is None or before.loads is None or after.contents is None or after.loads is None:
        return mismatches or ["the new file was not read whole"], other, {}
    contents_before, contents_after = before.contents, after.contents
    loads_before, loads_after = before.loads, after.loads
    nb, na = {n.name: n for n in before.nodes}, {n.name: n for n in after.nodes}
    if set(nb) != set(na):
        mismatches.append(f"nodes differ: {sorted(set(nb) ^ set(na))[:5]}")
    nodes_ok = 0
    for name, node in nb.items():
        moved = na.get(name)
        if moved is None:
            continue
        if moved.own_id != node.own_id:
            mismatches.append(f"node {name}: own id {node.own_id} -> {moved.own_id} (added, not moved)")
        elif not _shifted(node.point, moved.point, d):
            mismatches.append(f"node {name}: {node.point} -> {moved.point}")
        else:
            nodes_ok += 1
    mb, ma = {m.name: m for m in contents_before.members}, {m.name: m for m in contents_after.members}
    members_ok = sum(1 for n, m in mb.items() if n in ma and _shifted(m.begin, ma[n].begin, d) and _shifted(m.end, ma[n].end, d))
    if set(mb) != set(ma) or members_ok != len(mb):
        mismatches.append(f"members: {members_ok} of {len(mb)} shifted by the vector")
    pb, pa = {p.name: p for p in loads_before.plates}, {p.name: p for p in loads_after.plates}
    plates_ok = sum(1 for n, p in pb.items() if n in pa and len(p.outline) == len(pa[n].outline) and p.outline
                    and all(_shifted(a, b, d) for a, b in zip(p.outline, pa[n].outline)))
    if set(pb) != set(pa) or plates_ok != len(pb):
        mismatches.append(f"plates: {plates_ok} of {len(pb)} outlines shifted by the vector")
    sb, sa = {s.name: s for s in before.surfaces}, {s.name: s for s in after.surfaces}
    surfaces_ok = 0
    for name, s in sb.items():
        t = sa.get(name)
        if t is None:
            mismatches.append(f"free surface load {name}: not read back")
            continue
        a, b = s.settings, t.settings
        same = dataclasses.replace(a, corners=(), point=(0.0, 0.0, 0.0)) == dataclasses.replace(b, corners=(), point=(0.0, 0.0, 0.0))
        corners = len(a.corners) == len(b.corners) and all(_shifted(x, y, d) for x, y in zip(a.corners, b.corners))
        if not (same and corners and records.on_plane(b.point, b.corners) and s.case == t.case):
            mismatches.append(f"free surface load {name}: not the same load at its new place")
        else:
            surfaces_ok += 1
    if set(sa) - set(sb):
        mismatches.append(f"free surface loads appeared: {sorted(set(sa) - set(sb))[:5]}")
    for name in _KEPT:
        if getattr(contents_before, name) != getattr(contents_after, name):
            other.append(f"{name.replace('_', ' ')} changed")
    cb = {p: n for c in before.tables.values() for p, n in c.items()}
    ca = {p: n for c in after.tables.values() for p, n in c.items()}
    checked = {}
    for kind, recs in before.records.items():
        if kind in tables.REMOVED_BY_THE_WRITE and not ca.get(kind):
            continue  # all removed by the write: said below; the next calculation makes them again
        after_recs = {r.own_id: r for r in after.records.get(kind, [])}
        same = sum(1 for r in recs if r.own_id in after_recs and after_recs[r.own_id].data == r.data)
        if same != len(recs) or len(after_recs) != len(recs):
            mismatches.append(f"{tables.label(kind)}: {same} of {len(recs)} unchanged after the move")
        if tables.classify(kind) == "follows the nodes":
            checked[kind] = same
    removed = {}
    for progid in sorted(set(cb) | set(ca)):
        if cb.get(progid) == ca.get(progid):
            continue
        if progid in tables.REMOVED_BY_THE_WRITE and not ca.get(progid):
            removed[tables.label(progid)] = cb.get(progid, 0)
            continue
        other.append(f"SCIA counts {ca.get(progid, 0)} x {progid}, was {cb.get(progid, 0)}")
    out = {"nodes": nodes_ok, "members": members_ok, "plates": plates_ok, "free_surface_loads": surfaces_ok}
    out.update({tables.label(k): n for k, n in checked.items()})
    if removed:
        out["removed_until_a_calculation"] = removed
    return mismatches, other, out


def apply_move(model_path: Path, request: MoveRequest, out_dir: Path | None = None, planner=plan,
               writer: Callable[..., esa_xml.RunResult] = esa_xml.run_update,
               progress: Callable[[str], None] = lambda step: None) -> dict:
    """Move the model to a new file version and report what is really in it."""
    model_path = Path(model_path).resolve()  # ESA_XML runs from its install folder
    if out_dir is not None and not Path(out_dir).is_dir():
        result = _base("apply", model_path, request)
        result.update(output=None, moved={}, mismatches=[], other_changes=[], seconds=None, esa_xml=None,
                      problems=[f"Output folder not found: {out_dir}"])
        return result
    progress("reading the model")
    result, before = _prepare("apply", model_path, request, planner)
    result.update(output=None, moved={}, mismatches=[], other_changes=[], seconds=None, esa_xml=None)
    if before is None or result["problems"]:
        return result
    d = request.vector
    nodes = [(n.name, tuple(a + b for a, b in zip(n.point, d))) for n in before.nodes]
    surfaces = [FreeSurfaceRow(s.name, s.case, s.settings.direction, s.settings.distribution, s.settings.validity,
                               s.settings.system, s.settings.location, s.settings.q1, s.settings.q2, s.settings.q3,
                               tuple(tuple(a + b for a, b in zip(c, d)) for c in s.settings.corners))
                for s in before.surfaces]
    output = next_output_path(model_path, Path(out_dir).resolve() if out_dir else None)
    progress(f"SCIA's batch tool writes {len(nodes)} nodes and {len(surfaces)} free surface loads to {output.name}")
    started = time.time()
    try:
        run = writer(model_path, output, build_move_update(nodes, surfaces), timeout=_timeout(model_path),
                     def_file=esa_xml.MOVE_DEF_FILE)
    except (esa_xml.EsaXmlError, OSError, ValueError) as exc:
        result["problems"] = [str(exc)]
        return result
    result["seconds"] = round(time.time() - started, 1)
    result["esa_xml"] = run.message
    if not run.succeeded or not output.exists():
        result["problems"] = [f"SCIA did not save the model: {run.message}. {run.stderr.strip()}".strip()]
        return result
    progress("reading the new file back")
    try:
        compared = compare(before, planner(output, request), d)
    except (EsaFormatError, OSError) as exc:
        result["problems"] = [f"The saved file could not be read back: {exc}"]
        result["output"] = str(mark_failed(output))
        return result
    result["mismatches"], result["other_changes"], result["moved"] = compared
    removed = result["moved"].pop("removed_until_a_calculation", None)
    if removed:
        result["removed_until_a_calculation"] = removed
        result["warnings"].append("SCIA removed what it derives from the geometry ("
                                  + ", ".join(f"{n} x {k}" for k, n in removed.items())
                                  + "); its next calculation makes them again for the new place.")
    result["ok"] = not result["mismatches"] and not result["other_changes"]
    if result["ok"]:
        result["output"] = str(output)
        result["warnings"].append("Calculate the moved model in SCIA again before using results: stored results and "
                                  "report pictures show it at its old place. The original model is unchanged.")
    else:
        result["output"] = str(mark_failed(output))
    return result


def _timeout(model_path: Path) -> float:
    """Seconds for the batch tool: 21-28 s on the 36 MB demo deck (docs/verify/model-move.md); generous."""
    return 600 + 3 * Path(model_path).stat().st_size / 1e6
