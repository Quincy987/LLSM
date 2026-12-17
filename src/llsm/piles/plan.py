"""What copying a pile does, worked out from the file alone.

Geert's ask (docs/14-wishes.md): two piles at given places "met dezelfde lengte, doorsnede, beddingen en
opleggingen", "scharnierend … zodat ze enkel een axiale kracht opnemen". A copy is the source member moved
sideways so its head (its end with the higher z) lands on the target x, y: the same length, direction, section and
layer, with copies of its beddings (line supports on it), the point supports in its two end nodes and its hinges.

Measured (docs/verify/pile-copy.md): such a copy is written in one ESA_XML run; it is connected to the structure by
itself when its head lies inside a plate, and not when it lies outside every plate. So a target is accepted only
when the new head lies inside a plate, in its plane, clear of its edges.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..move.records import on_plane
from ..scia import esa_contents as ec
from ..scia import esa_file as ef
from . import records

MAX_TARGETS = 50
MAX_COORDINATE_M = 5000.0  # a target further out than this is a unit mistake (mm for m)
CLEARANCE_M = 0.001  # a new head or foot this close to an existing node or member would coincide with it
EDGE_CLEARANCE_M = 0.001  # measured: a head inside a plate; on or at its edge is not measured
LEVEL_M = 0.001  # a plate counts as horizontal when its corners' z differ by less (only that was measured)
# Things SCIA keeps per member that LLSM can neither read per member nor copy: a model holding them is refused,
# because LLSM cannot tell whether the source pile has one (the copy would silently lack it).
MEMBER_DATA = {
    "DataAddScia.EP_SectionOnBeam.1": "sections on members",
    "DataAddSupport.EP_PointSupportLine.1": "point supports on members",
    "EP_DataAddStructure.EP_RigidArm.1": "rigid arms",
}
# Buckling data: SCIA's calculation makes them again for every member, the copy included (measured 2026-12-17,
# docs/verify/pile-copy.md). Refused for what was measured on the two real models that hold them, both drawn in SCIA:
# the batch tool writes a member without a block the source's record holds (244 bytes on the kademuur, among them the
# pile's own place; its "Type" column from SCIA's metadata is accepted and ignored), and SCIA's OpenAPI rewrote every
# member and section of the model when one pile was pushed into it. SCIA's own copy (measured 2026-12-17,
# phase0/scia_copy): its Copy and Multicopy commands can be started, but only "select all" can be called to select,
# Copy then returns at once and changes nothing, and Multicopy opens a dialog that must be filled in.
BUCKLING = ec.BUCKLING_DATA
BUCKLING_REFUSAL = ("the piles of this model were most likely drawn in SCIA: its members carry SCIA's buckling data "
                    "({n} x). On both real models measured the member record of such a pile (not its buckling data) holds "
                    "data LLSM cannot write (on the kademuur a block with the pile's own place, on bridge N01 the "
                    "member type column), SCIA's OpenAPI rewrote "
                    "every member when a pile was added, and SCIA's own copy commands cannot be run without its "
                    "window (Copy returned at once and changed nothing, Multicopy waits for a dialog filled in, "
                    "and only 'select all' can be called); so a model with buckling data is refused. The buckling data "
                    "themselves are not the problem: SCIA's next calculation makes them for a copy too")
# LLSM does not read where openings are: a new head could lie in one, and then it would not be connected.
OPENINGS = "EP_DSG_Elements.EP_OpenSlab.1"
# Loads on members LLSM does not attribute to a member: said, because a load on the source is not copied.
UNREAD_MEMBER_LOADS = {
    "DataAddLoad.EP_LineForceLine.1": "line loads on members",
    "DataAddLoad.EP_LineMomentLine.1": "line moments on members",
    "DataAddLoad.EP_LineTemperatureLine.1": "temperature loads on members",
}
_KIND_NAMES = {0: "general (as LLSM writes it)", 1: "beam", 2: "column"}


@dataclass(frozen=True)
class PileCopyRequest:
    pile: str
    targets: tuple[tuple[float, float], ...]  # where each new head goes, in m
    hinged: bool | None = None  # True: a head hinge (rotations free) when the source has none; else as the source

    @classmethod
    def of(cls, pile: str, targets, hinged: bool | None = None) -> "PileCopyRequest":
        return cls(str(pile).strip(), tuple((float(x), float(y)) for x, y in targets), hinged)


@dataclass
class Source:
    name: str
    own_id: int
    head: tuple[float, float, float]
    foot: tuple[float, float, float]
    head_node: str
    foot_node: str
    head_node_id: int
    foot_node_id: int
    head_is_end: bool  # True when the head is the member's end node (else its begin node)
    section: str
    layer: str
    kind: int
    beddings: list[ef.LineSupport]
    supports: list[ec.PointSupport]
    hinges: list[ec.Hinge]
    loads: list[str]  # point loads on the member: not copied

    @property
    def length(self) -> float:
        return math.dist(self.head, self.foot)


@dataclass
class Copy:
    """One new pile, with every name it gets."""
    target: tuple[float, float]
    member: str
    head_node: str
    foot_node: str
    head: tuple[float, float, float]
    foot: tuple[float, float, float]
    supports: dict[str, str]  # source support name -> new name
    hinges: dict[str, str]
    beddings: dict[str, str]
    added_hinge: str | None = None  # a head hinge added because the request asks for one and the source has none
    plate: str | None = None


@dataclass
class CopyPlan:
    request: PileCopyRequest
    saved_by: str | None = None
    source: Source | None = None
    copies: list[Copy] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    contents: ec.ModelContents | None = None
    loads: ef.LoadModel | None = None
    records: dict[str, dict[str, tuple[int, bytes]]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _next_names(prefix: str, taken: set[str], count: int) -> list[str]:
    """``prefix`` + the next free numbers after the highest one in use with that prefix."""
    pattern = re.compile(re.escape(prefix) + r"(\d+)$")
    n = max((int(m.group(1)) for name in taken if (m := pattern.match(name))), default=0)
    out = []
    while len(out) < count:
        n += 1
        if prefix + str(n) not in taken:
            out.append(prefix + str(n))
    taken.update(out)
    return out


def _prefix(name: str) -> str:
    return re.sub(r"\d+$", "", name) or name


def _copy_name(name: str, source: str, member: str, taken: set[str]) -> str:
    """A hinge or bedding named after its pile (LLSM-H-C2, LLSM:S4:1) is named after the copy (LLSM-H-C5,
    LLSM:S69:1); any other name gets its prefix with the next free number (H1 -> H2)."""
    pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(source) + r"(?![0-9])")
    if pattern.search(name):
        candidate = pattern.sub(member, name)
        if candidate not in taken:
            taken.add(candidate)
            return candidate
    return _next_names(_prefix(name), taken, 1)[0]


def _segment_distance(p1, q1, p2, q2) -> float:
    """Shortest distance between two segments in 3D."""
    d1 = [q1[k] - p1[k] for k in range(3)]
    d2 = [q2[k] - p2[k] for k in range(3)]
    r = [p1[k] - p2[k] for k in range(3)]
    dot = lambda u, v: sum(u[k] * v[k] for k in range(3))  # noqa: E731
    a, e, f = dot(d1, d1), dot(d2, d2), dot(d2, r)
    if a <= 1e-18 and e <= 1e-18:
        return math.dist(p1, p2)
    if a <= 1e-18:
        s, t = 0.0, min(max(f / e, 0.0), 1.0)
    else:
        c = dot(d1, r)
        if e <= 1e-18:
            s, t = min(max(-c / a, 0.0), 1.0), 0.0
        else:
            b = dot(d1, d2)
            denom = a * e - b * b
            s = min(max((b * f - c * e) / denom, 0.0), 1.0) if denom > 1e-18 else 0.0
            t = (b * s + f) / e
            if t < 0:
                s, t = min(max(-c / a, 0.0), 1.0), 0.0
            elif t > 1:
                s, t = min(max((b - c) / a, 0.0), 1.0), 1.0
    c1 = [p1[k] + d1[k] * s for k in range(3)]
    c2 = [p2[k] + d2[k] * t for k in range(3)]
    return math.dist(c1, c2)


def _inside_plate(point, outline) -> bool:
    """In a horizontal plate's plane and inside its outline, at least EDGE_CLEARANCE_M from every edge."""
    if len(outline) < 3 or max(p[2] for p in outline) - min(p[2] for p in outline) > LEVEL_M:
        return False
    if not on_plane(point, tuple(outline)):
        return False
    a, b, c = outline[0], outline[1], outline[2]
    n = [abs(v) for v in ((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
                          (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
                          (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))]
    drop = n.index(max(n))  # project on the plane of the two other axes
    i, j = [k for k in range(3) if k != drop]
    px, py = point[i], point[j]
    poly = [(p[i], p[j]) for p in outline]
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    edges = zip(outline, list(outline[1:]) + [outline[0]])
    return inside and all(_segment_distance(point, point, p, q) >= EDGE_CLEARANCE_M for p, q in edges)


def _source(request: PileCopyRequest, contents: ec.ModelContents, loads: ef.LoadModel, recs: dict,
            problems: list[str]) -> Source | None:
    member = next((m for m in contents.members if m.name == request.pile), None)
    record = recs[ec.BEAMS].get(request.pile)
    if member is None or record is None:
        names = sorted(m.name for m in contents.members)
        problems.append(f"no 1D member named {request.pile!r} in the model (members: {', '.join(names[:30])}"
                        f"{' …' if len(names) > 30 else ''})")
        return None
    own_id, body = record
    refs = records.member_refs(body)
    if refs is None:
        problems.append(f"member {request.pile} is stored in a layout LLSM has not measured (its section and layer "
                        "cannot be read), so it cannot be copied")
        return None
    section = records.names_by_id(recs, records.SECTIONS).get(refs.section_id)
    layer = records.names_by_id(recs, records.LAYERS).get(refs.layer_id)
    if section is None or layer is None:
        problems.append(f"the section or layer of {request.pile} is not found in the model")
        return None
    if refs.kind != 0:
        problems.append(f"{request.pile} carries the member type {_KIND_NAMES.get(refs.kind, refs.kind)}, which the "
                        "XML LLSM writes cannot set: a copy would come out as a general member, not the same pile")
        return None
    by_point: dict[tuple, list] = {}
    for n in loads.nodes:
        by_point.setdefault(tuple(round(v, 9) for v in n.point), []).append(n)
    ends = []
    for point in (member.begin, member.end):
        found = by_point.get(tuple(round(v, 9) for v in point), [])
        if len(found) != 1:
            far = " (the node reader skips nodes over 100 km from the origin)" if max(map(abs, point)) > 1e5 else ""
            problems.append(f"the end of {request.pile} at {point} is not exactly one node ({len(found)} found){far}")
            return None
        ends.append(found[0])
    begin, end = ends
    if abs(member.begin[2] - member.end[2]) < 1e-6:
        problems.append(f"{request.pile} is horizontal: a pile has a head above its foot")
        return None
    head_is_end = member.end[2] > member.begin[2]
    head, foot = (end, begin) if head_is_end else (begin, end)
    beddings = [s for s in contents.line_supports if s.member_id == own_id]
    unread = [s.name for s in beddings if s.x1 is None or s.x2 is None]
    if unread:
        problems.append(f"{len(unread)} beddings on {request.pile} have a position LLSM does not read: "
                        f"{', '.join(unread[:5])}")
    supports = [s for s in contents.point_supports if s.node in (head.name, foot.name)]
    bad = [s.name for s in supports if s.freedoms is None or s.system is None]
    if bad:
        problems.append(f"point supports at the ends of {request.pile} are not read whole: {', '.join(bad)}")
    hinges = [h for h in contents.hinges if h.member == request.pile]
    bad = [h.name for h in hinges if h.freedoms is None or h.position is None]
    if bad:
        problems.append(f"hinges on {request.pile} are not read whole: {', '.join(bad)}")
    on_member = [f.name for f in contents.point_forces if f.member == request.pile]
    return Source(request.pile, own_id, head.point, foot.point, head.name, foot.name, head.node_id, foot.node_id,
                  head_is_end, section, layer, refs.kind, beddings, supports, hinges, on_member)


def plan(path: Path, request: PileCopyRequest) -> CopyPlan:
    out = CopyPlan(request)
    if not request.targets:
        out.problems.append("no target: give the x, y of each new pile's head in m")
    if len(request.targets) > MAX_TARGETS:
        out.problems.append(f"{len(request.targets)} targets: at most {MAX_TARGETS} piles per write")
    flat = [v for t in request.targets for v in t]
    if any(not math.isfinite(v) for v in flat):
        out.problems.append("a target is not a number")
    elif any(abs(v) > MAX_COORDINATE_M for v in flat):
        out.problems.append(f"a target over {MAX_COORDINATE_M:g} m from the origin: coordinates are in metres (mm?)")
    index = ef.read_report_index(path)
    out.saved_by, out.counts = index.saved_by, {k: v for k, v in index.counts.items() if v}
    version = (index.saved_by or "").split("_")
    if len(version) < 3 or not version[2].startswith(ef.TESTED_VERSIONS):
        out.problems.append(f"saved by an untested SCIA ({index.saved_by})")
    if out.counts.get(BUCKLING):
        out.problems.append(BUCKLING_REFUSAL.format(n=out.counts[BUCKLING]))
    held = {label: out.counts[p] for p, label in MEMBER_DATA.items() if out.counts.get(p)}
    if held:
        out.problems.append("the model holds data SCIA keeps per member that LLSM cannot read per member or copy, so a "
                            "copy could lack what its source has: "
                            + "; ".join(f"{n} x {label}" for label, n in held.items()))
    if out.counts.get(OPENINGS):
        out.problems.append(f"the model holds {out.counts[OPENINGS]} x openings in plates: LLSM does not read where "
                            "they are, so a new head could lie in one and not be connected")
    if out.problems:
        return out

    out.loads = ef.read_loads(path)
    out.contents = ec.read_contents(path)
    out.records = records.records_of(path)
    src = out.source = _source(request, out.contents, out.loads, out.records, out.problems)
    if src is None or out.problems:
        return out
    unread = {label: out.counts[p] for p, label in UNREAD_MEMBER_LOADS.items() if out.counts.get(p)}
    if unread:
        out.notes.append("The model holds " + ", ".join(f"{n} {label}" for label, n in unread.items())
                         + ": LLSM does not read which member each is on; one on this pile is not copied.")

    taken = {t: set(objs) for t, objs in out.records.items()}
    taken_nodes = set(taken[ec.NODES])
    existing_nodes = [n.point for n in out.loads.nodes]
    existing_members = [(m.begin, m.end) for m in out.contents.members]
    member_names = _next_names(_prefix(src.name), set(taken[ec.BEAMS]), len(request.targets))
    head_prefix, foot_prefix = _prefix(src.head_node), _prefix(src.foot_node)
    for k, target in enumerate(request.targets):
        d = (target[0] - src.head[0], target[1] - src.head[1], 0.0)
        head = tuple(a + b for a, b in zip(src.head, d))
        foot = tuple(a + b for a, b in zip(src.foot, d))
        where = f"pile {k + 1} at ({target[0]:g}, {target[1]:g})"
        if any(math.dist(p, q) < CLEARANCE_M for p in (head, foot) for q in existing_nodes):
            out.problems.append(f"{where}: its head or foot coincides with an existing node")
        if any(_segment_distance(head, foot, a, b) < CLEARANCE_M for a, b in existing_members):
            out.problems.append(f"{where}: it would touch or cross an existing member")
        for c in out.copies:
            if _segment_distance(head, foot, c.head, c.foot) < CLEARANCE_M:
                out.problems.append(f"{where}: it would touch another new pile")
        plate = next((p.name for p in out.loads.plates if _inside_plate(head, p.outline)), None)
        if plate is None:
            out.problems.append(f"{where}: its head at z {head[2]:g} m would not lie inside a horizontal plate (clear of "
                                "its edges), so it would not be connected to the structure: only a head inside such a "
                                "plate was measured to carry load")
        head_node, = _next_names(head_prefix, taken_nodes, 1)
        foot_node, = _next_names(foot_prefix, taken_nodes, 1)
        supports = {s.name: _next_names(_prefix(s.name), taken[ec.POINT_SUPPORTS], 1)[0] for s in src.supports}
        hinges = {h.name: _copy_name(h.name, src.name, member_names[k], taken[ec.HINGES]) for h in src.hinges}
        beddings = {b.name: _copy_name(b.name, src.name, member_names[k], taken[ec.LINE_SUPPORTS])
                    for b in src.beddings}
        added = None
        if request.hinged and not any(_hinge_at_head(h, src) for h in src.hinges):
            added = _next_names(f"{member_names[k]}-H", taken[ec.HINGES], 1)[0]
        out.copies.append(Copy(target, member_names[k], head_node, foot_node, head, foot, supports, hinges, beddings,
                               added, plate))
    return out


def _hinge_at_head(h: ec.Hinge, src: Source) -> bool:
    return h.position == "both" or h.position == ("end" if src.head_is_end else "begin")


def _round(p) -> list[float]:
    return [round(v, 3) for v in p]


def describe(p: CopyPlan) -> dict:
    """The plan as the engineer reads it."""
    out: dict = {}
    s = p.source
    if s is not None:
        out["source"] = {
            "name": s.name, "length_m": round(s.length, 3), "head_m": _round(s.head), "foot_m": _round(s.foot),
            "section": s.section, "layer": s.layer,
            "beddings": [{"name": b.name, "from": b.x1 + 0.0, "to": b.x2 + 0.0, "stiffness_y": b.stiffness_y,
                          "stiffness_z": b.stiffness_z} for b in s.beddings],
            "point_supports": [{"name": x.name, "node": x.node, "at": "head" if x.node == s.head_node else "foot",
                                "freedoms": {f.direction: f.kind if f.kind != "flexible" else f.stiffness
                                             for f in x.freedoms or ()}} for x in s.supports],
            "hinges": [{"name": h.name, "position": h.position,
                        "freedoms": {f.direction: f.kind if f.kind != "flexible" else f.stiffness
                                     for f in h.freedoms or ()}} for h in s.hinges],
        }
        if s.loads:
            out["not_copied"] = {"loads on the pile": s.loads}
    if p.copies:
        out["new_piles"] = [{"name": c.member, "head_m": _round(c.head), "foot_m": _round(c.foot),
                             "head_in_plate": c.plate, "nodes": [c.head_node, c.foot_node],
                             "point_supports": list(c.supports.values()),
                             "hinges": list(c.hinges.values()) + ([c.added_hinge] if c.added_hinge else []),
                             "beddings": len(c.beddings)} for c in p.copies]
        if all(c.plate for c in p.copies):
            out["connection"] = ("Each new pile's head lies inside a plate; SCIA connects it there by itself (measured: "
                                 "a pile under a plate carries load, one outside every plate does not).")
    if p.notes:
        out["notes"] = p.notes
    return out
