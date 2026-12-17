"""What moving a whole saved model by a vector does, worked out from the file alone.

Geert's ask (docs/14-wishes.md): "Kun je het model inclusief alle belastingen en opleggingen met {x} meter
verschuiven in positieve z-richting? Of in welke richting dan ook." LLSM moves the nodes and the free surface
loads; members, plates, supports, hinges and the loads on members, plates and edges follow the nodes
(docs/verify/model-move.md). It moves nothing else, so a model holding any other kind of object is refused,
named: SCIA's object log lists every kind (`tables.py`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from ..scia import esa_contents as ec
from ..scia import esa_file as ef
from . import records, tables

MAX_SHIFT_M = 5000.0  # more than this in any direction is a unit mistake (mm for m), not a move


@dataclass(frozen=True)
class MoveRequest:
    dx_m: float = 0.0
    dy_m: float = 0.0
    dz_m: float = 0.0

    @property
    def vector(self) -> tuple[float, float, float]:
        return (float(self.dx_m or 0.0), float(self.dy_m or 0.0), float(self.dz_m or 0.0))


@dataclass(frozen=True)
class NodeAt:
    name: str
    own_id: int | None
    point: tuple[float, float, float]


@dataclass(frozen=True)
class SurfaceAt:
    name: str
    case: str
    settings: records.SurfaceSettings


@dataclass
class MovePlan:
    request: MoveRequest
    saved_by: str | None = None
    tables: dict[str, dict[str, int]] = field(default_factory=dict)  # class -> {progid: count}
    nodes: list[NodeAt] = field(default_factory=list)
    surfaces: list[SurfaceAt] = field(default_factory=list)
    result_sets: int = 0
    reports: int = 0
    problems: list[str] = field(default_factory=list)
    # What the plan read, kept so the apply's read-back does not read the same file again.
    contents: ec.ModelContents | None = None
    loads: ef.LoadModel | None = None
    records: dict[str, list[records.Record]] = field(default_factory=dict)  # every record of a CHECKED_BY_RECORD kind


def _bbox(points) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    points = list(points)
    if not points:
        return None
    return tuple(min(p[k] for p in points) for k in range(3)), tuple(max(p[k] for p in points) for k in range(3))


def bounding_box(p: MovePlan, shift: tuple[float, float, float] = (0.0, 0.0, 0.0)):
    pts = [n.point for n in p.nodes] + [c for s in p.surfaces for c in s.settings.corners]
    return _bbox(tuple(a + d for a, d in zip(pt, shift)) for pt in pts)


def plan(path: Path, request: MoveRequest) -> MovePlan:
    """Read the model and decide. The object log is read first: a model that holds a kind of object the move cannot
    handle is refused before the rest of a large file is read."""
    out = MovePlan(request)
    d = request.vector
    if any(not math.isfinite(v) for v in d):
        out.problems.append("the vector is not a number")
        return out
    if all(v == 0 for v in d):
        out.problems.append("the vector is zero: nothing to move")
    if any(abs(v) > MAX_SHIFT_M for v in d):
        out.problems.append(f"a shift over {MAX_SHIFT_M:g} m: the vector is in metres (a value in mm?)")
    index = ef.read_report_index(path)
    out.saved_by, out.result_sets, out.reports = index.saved_by, index.result_sets, len(index.reports)
    version = (index.saved_by or "").split("_")
    if len(version) < 3 or not version[2].startswith(ef.TESTED_VERSIONS):
        out.problems.append(f"saved by an untested SCIA ({index.saved_by})")
    out.tables = tables.sort(index.counts)
    unknown = out.tables["unknown"]
    if unknown:
        out.problems.append("the model holds objects LLSM cannot move, or cannot prove to follow the nodes: "
                            + "; ".join(f"{n} x {tables.label(p)}" for p, n in sorted(unknown.items(), key=lambda x: -x[1])))
    if out.problems:
        return out

    loads = out.loads = ef.read_loads(path)
    own = records.table_objects(path, (ec.NODES, ec.FREE_SURFACE_LOADS))
    node_ids = {name: oid for name, (oid, _) in own[ec.NODES].items()}
    out.nodes = [NodeAt(n.name, node_ids.get(n.name), n.point) for n in loads.nodes]
    logged = index.counts.get(ec.NODES, 0)
    if len(out.nodes) != logged or len(node_ids) != logged:
        out.problems.append(f"{len(out.nodes)} nodes read where SCIA counts {logged}")
    # A plate whose outline is not read cannot be shown to have moved: refused before anything is written.
    no_outline = [p.name for p in loads.plates if not p.outline]
    if no_outline:
        out.problems.append(f"{len(no_outline)} plates have an outline LLSM does not read (a node not resolved), so their "
                            f"move cannot be checked: {', '.join(sorted(no_outline)[:5])}")
    out.contents = ec.read_contents(path)
    cases = out.contents.cases
    unreadable, from_to = [], []
    for name, (_, body) in own[ec.FREE_SURFACE_LOADS].items():
        settings = records.surface_settings(body)
        if settings is None or settings.case_id not in cases:
            unreadable.append(name)
        elif settings.validity == 3:
            from_to.append(name)
        else:
            out.surfaces.append(SurfaceAt(name, cases[settings.case_id], settings))
    logged = index.counts.get(ec.FREE_SURFACE_LOADS, 0)
    if unreadable:
        out.problems.append(f"{len(unreadable)} free surface loads are not in the layout LLSM can write back whole "
                            f"(selected objects, or another layout): {', '.join(sorted(unreadable)[:5])}")
    if from_to:
        out.problems.append(f"{len(from_to)} free surface loads have validity 'From-to': their levels are not read, "
                            f"so they cannot be moved with the model: {', '.join(sorted(from_to)[:5])}")
    if not unreadable and len(out.surfaces) + len(from_to) != logged:
        out.problems.append(f"{len(out.surfaces) + len(from_to)} free surface loads read where SCIA counts {logged}")
    if loads.unread_surfaces:
        out.problems.append(f"{len(loads.unread_surfaces)} free surface loads were not read by the load reader")
    checked = tuple(k for k in tables.CHECKED_BY_RECORD if index.counts.get(k))
    if checked:
        out.records = records.all_records(path, checked)
        for kind in checked:
            why = records.walked_as_logged(out.records[kind], index.counts[kind])
            if why:
                out.problems.append(f"{tables.label(kind)}: {why}, so they cannot be checked after the move")
    return out


def describe(p: MovePlan) -> dict:
    """The plan as the engineer reads it."""
    d = p.request.vector
    out: dict = {"vector_m": {"dx": d[0], "dy": d[1], "dz": d[2]}}
    if p.tables:
        out["moved_by_llsm"] = {tables.label(k): n for k, n in p.tables["moved by LLSM"].items()}
        out["follow_the_nodes"] = {tables.label(k): n for k, n in p.tables["follows the nodes"].items()}
        # What SCIA derives from the geometry: the write may remove it (it removed all of these on N01, kept the
        # buckling data on the kademuur and the deck); the next calculation makes it again. The apply says which.
        rebuilt = {tables.label(k): n for k, n in p.tables["regenerated by a calculation"].items()
                   if k in tables.REMOVED_BY_THE_WRITE}
        if rebuilt:
            out["rebuilt_by_a_calculation"] = rebuilt
        if p.tables["not moved"]:
            out["not_moved"] = [tables.label(k) for k in p.tables["not moved"]]
        if p.tables["unknown"]:
            out["cannot_be_moved"] = {tables.label(k): n for k, n in p.tables["unknown"].items()}
    before = bounding_box(p)
    if before:
        after = bounding_box(p, d)
        out["extent_m"] = {"before": {"min": [round(v, 3) for v in before[0]], "max": [round(v, 3) for v in before[1]]},
                           "after": {"min": [round(v, 3) for v in after[0]], "max": [round(v, 3) for v in after[1]]}}
    held = [f"stored results ({p.result_sets} result sets)"] * bool(p.result_sets) +         [f"{p.reports} engineering report{'s' * (p.reports != 1)}"] * bool(p.reports)
    if held:
        out["results_and_reports"] = (f"The file holds {' and '.join(held)}: the move keeps them, but they show the "
                                      "model before the move until it is calculated again.")
    return out
