"""The XML update that adds load groups, load cases, point forces and free surface loads to a saved model.

Written by :func:`llsm.scia.esa_xml.run_update` with ``def_file=LOADS_DEF_FILE``. What the
numbers mean, and that the XML takes N and m, was measured on the plate fixture:
docs/verify/phase3-moving-load.md. Objects are keyed by name: a name that already exists
in the model is overwritten (S7), so callers must check for collisions first.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from xml.sax.saxutils import quoteattr

from .esa_xml import LOADS_DEF_FILE, MOVE_DEF_FILE, PILE_COPY_DEF_FILE, RESULT_CLASSES_DEF_FILE

RELATION = {"standard": 0, "exclusive": 1, "together": 2}
VARIABLE = 1  # load group "Load" and load case "Action type": 0 permanent, 1 variable
STATIC = 0  # load case "Load type" of a variable case: SCIA's first option (static; not checked in
# the GUI). For a permanent case 0 is self weight (paaltje.xml's "BG1 Eigen gewicht"): that is
# why this module only writes variable cases.

_BEAM = ("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1")
_GROUPS = ("{F9D4AA72-49D5-11D4-A3CF-000000000000}", "DataSetScia.EP_LoadGroup.1", "196E8F76-7A40-441C-81DB-6476DAC8BCFF")
_CASES = ("{0908D21F-481F-11D4-AB84-00C06C452330}", "DataSetScia.EP_LoadCase.1", "CA2AF6CC-B980-4C45-AFE3-85EC125810E8")
_FREE = ("{E03984FC-B420-4C03-8D2F-72EA2FAB147D}", "DataAddLoad.EP_PointForceFree.1", "9C68624A-8E5C-47BD-A150-2AEC783D8A93")
_NODES = ("{39A7F468-A0D4-4DFF-8E5C-5843E1807D13}", "EP_DSG_Elements.EP_StructNode.1", "B1A479D4-C299-4862-8A70-3BA1B0C684B0")
_MEMBERS = ("{ECB5D684-7357-11D4-9F6C-00104BC3B443}", "EP_DSG_Elements.EP_Beam.1", "C0A38299-A246-4843-AECC-EBEE7CEFD582")
_POINT_SUPPORTS = ("{1CBCA4DE-355B-40F7-A91D-8EFD26A6404D}", "DataAddSupport.EP_PointSupportPoint.1",
                   "C32168B2-FDF9-4E8E-8AE7-DE29D9FEC4E4")
_HINGES = ("{56DE8D92-C9D3-11D4-A46B-00C06C542707}", "DataAddScia.EP_Hinge.1", "DEED8AA5-977E-4D07-B13F-985BF2AB9A65")
_LINE_SUPPORTS = ("{61FC64DE-5B75-4074-BF61-DA1AAA0A194C}", "DataAddSupport.EP_LineSupportLine.1",
                  "F1872059-F8EE-4009-8094-18C23FDC874D")
_SURFACE = ("{3E5FFA16-D1A4-4589-AD5A-4A0FC555E8B8}", "DataAddLoad.EP_SurfaceForceFree.1", "3BA95345-687F-4D1A-8BDB-462EAF38C865")
_ON_BEAM = ("{BC16B3C2-F464-11D4-94D3-000000000000}", "DataAddLoad.EP_PointForceLine.1", "D7DC5706-2FCC-434E-9E37-8C0D0156F034")
_COMBINATIONS = ("{C0FBF7E1-4A71-11D4-AB86-00C06C452330}", "DataSetSciaTom.EP_LoadCombi.1", "9F5CF12B-1690-400E-8030-62B13CE4E579")
_RESULT_CLASSES = ("{8E5A5442-7217-460C-853D-9D35EC18FAB9}", "DataSetSciaTom.EP_SelectedLC.1", "84DFD127-4444-4378-A414-814FB757AE04")
LINEAR_SLS = 3  # combination type "Lineair - BGT": the cases added up with their coefficients, nothing else
# Ids for new combinations and result classes. A result class written with the id of an existing
# one was stored as an extra class (report spike, second run), so new objects get ids far from
# SCIA's own; objects that already exist are referred to by name with an id not in the document,
# which SCIA resolves by name (phase0/moving_load/reactions.py: the combination of three existing
# cases gave the 900 kN of their loads).
_FIRST_NEW_ID = 9001
_UNLISTED_ID = 8001


def newton(kilonewton: float) -> float:
    """kN to N. The one place LLSM converts a force for SCIA's XML."""
    return kilonewton * 1000.0


def metre(millimetre: float) -> float:
    """mm to m. The one place LLSM converts a length for SCIA's XML."""
    return millimetre / 1000.0


@dataclass(frozen=True)
class LoadCaseRow:
    name: str
    description: str = ""


@dataclass(frozen=True)
class PointForceRow:
    """A vertical point force, already in SI: N, and m or a relative position.

    Free when ``member_name`` is None (global x, y, z); otherwise on that beam at the
    relative position ``position`` from its start.
    """

    name: str
    case: str
    value_n: float
    x: float | None = None
    y: float | None = None
    z: float = 0.0
    member_name: str | None = None
    member_id: int | None = None
    position: float | None = None


@dataclass(frozen=True)
class SurfaceForceRow:
    """A uniform vertical free surface load, already in SI: N/m², corners in m (x, y, z).

    Valid on all 2D members, picked automatically, global axes, like the free point forces
    (docs/verify/phase4-traffic-rules.md, S9).
    """

    name: str
    case: str
    value_n_m2: float
    corners: tuple[tuple[float, float, float], ...]


def _corners(index: int, corners: tuple[tuple[float, float, float], ...], cell=None) -> str:
    """A 'Table of geometry'. ``cell(k, value)`` writes a coordinate (default: nine decimals; the move: exact)."""
    cell = cell or (lambda k, value: _value(k, float(value)))
    rows = "\n".join(
        f"""             <row id="{i}">
               {cell(0, x)}
               {cell(1, y)}
               {cell(2, z)}
               <p3 v="Line"/>
             </row>"""
        for i, (x, y, z) in enumerate(corners)
    )
    return f"""<p{index} t="">
             <h>
               <h0 t="Coord X"/>
               <h1 t="Coord Y"/>
               <h2 t="Coord Z"/>
               <h3 t="Edge"/>
             </h>
{rows}
           </p{index}>"""


def _table(spec: tuple[str, str, str], name: str, headers: list[str], objects: list[str]) -> str:
    head = "\n".join(f'            <h{i} t="{text}"/>' for i, text in enumerate(headers))
    body = "\n".join(objects)
    return f"""   <container id="{spec[0]}" t="{spec[1]}">
      <table id="{spec[2]}" t="{spec[1]}" name="{name}">
         <h>
{head}
         </h>
{body}
      </table>
   </container>"""


def _object(object_id: int, name: str, cells: list[str]) -> str:
    inner = "\n".join(f"           {cell}" for cell in cells)
    return f"""         <obj id="{object_id}" nm={quoteattr(name)}>
{inner}
         </obj>"""


def number(value: float) -> str:
    """Plain decimal notation, never exponent: 1e-16 from path arithmetic is written as 0.

    Nine decimals: 1e-6 mm for a coordinate in m, 1e-9 N for a force.
    """
    text = f"{float(value):.9f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _value(index: int, value: object) -> str:
    return f"<p{index} v={quoteattr(number(value) if isinstance(value, float) else str(value))}/>"


def _ref(index: int, object_id: int, name: str) -> str:
    return f"<p{index} i=\"{object_id}\" n={quoteattr(name)}/>"


def _beam_reference(index: int, member_id: int | None, member_name: str) -> str:
    return f"""<p{index} t="">
             <h>
               <h0 t="Member Type"/>
               <h1 t="Member Type Name"/>
               <h2 t="Member Id"/>
               <h3 t="Member Name"/>
             </h>
             <row id="0">
               <p0 v="{_BEAM[0]}"/>
               <p1 v="{_BEAM[1]}"/>
               <p2 v="{member_id or 0}"/>
               <p3 v={quoteattr(member_name)}/>
             </row>
           </p{index}>"""


def build_load_update(
    group: str,
    cases: list[LoadCaseRow],
    forces: list[PointForceRow],
    relation: str = "exclusive",
    def_name: str = LOADS_DEF_FILE.name,
    surfaces: list[SurfaceForceRow] | None = None,
) -> str:
    """One variable load group, its (static, variable) cases, their point forces and free surface loads."""
    return build_groups_update([(group, cases)], forces, relation, def_name, surfaces)


def build_groups_update(
    groups: list[tuple[str, list[LoadCaseRow]]],
    forces: list[PointForceRow],
    relation: str = "exclusive",
    def_name: str = LOADS_DEF_FILE.name,
    surfaces: list[SurfaceForceRow] | None = None,
) -> str:
    """Several variable load groups with their cases and loads, in one update (one ESA_XML run)."""
    if not groups or not all(cases for _, cases in groups):
        raise ValueError("at least one load group, each with at least one load case")
    names = [g for g, _ in groups]
    if len(set(names)) != len(names):
        raise ValueError("load group names must be unique")
    group_id = {g: i + 1 for i, g in enumerate(names)}
    owner = [(c, g) for g, cases in groups for c in cases]
    case_id = {c.name: i + 1 for i, (c, _) in enumerate(owner)}
    if len(case_id) != len(owner):
        raise ValueError("load case names must be unique")
    surfaces = surfaces or []
    unknown = sorted({f.case for f in [*forces, *surfaces]} - case_id.keys())
    if unknown:
        raise ValueError(f"forces on cases that are not written: {unknown}")
    parts = [
        _table(_GROUPS, "Load groups", ["Name", "Relation", "Load"], [
            _object(group_id[g], g, [_value(0, g), _value(1, RELATION[relation]), _value(2, VARIABLE)]) for g in names
        ]),
        _table(_CASES, "Load cases", ["Name", "Action type", "Description", "Load group", "Load type"], [
            _object(case_id[c.name], c.name, [
                _value(0, c.name), _value(1, VARIABLE), _value(2, c.description), _ref(3, group_id[g], g), _value(4, STATIC),
            ])
            for c, g in owner
        ]),
    ]
    free = [f for f in forces if f.member_name is None]
    if free:
        parts.append(_table(_FREE, "Free point loads", [
            "Name", "Load case", "Direction", "Type", "Validity", "Select", "Value - F", "Coord X", "Coord Y", "Coord Z", "System",
        ], [
            # Z direction, force, valid on all 2D members, picked automatically, global axes
            _object(i + 1, f.name, [
                _value(0, f.name), _ref(1, case_id[f.case], f.case), _value(2, 2), _value(3, 0), _value(4, 0), _value(5, 0),
                _value(6, float(f.value_n)), _value(7, float(f.x)), _value(8, float(f.y)), _value(9, float(f.z)), _value(10, 0),
            ])
            for i, f in enumerate(free)
        ]))
    on_beam = [f for f in forces if f.member_name is not None]
    if on_beam:
        parts.append(_table(_ON_BEAM, "Point loads on beam", [
            "Name", "Load case", "Reference Table", "Direction", "Type", "Value - F", "System", "Coord. definition", "Position x", "Origin",
        ], [
            # Z direction, force, global axes, relative position from the start
            _object(i + 1, f.name, [
                _value(0, f.name), _ref(1, case_id[f.case], f.case), _beam_reference(2, f.member_id, f.member_name),
                _value(3, 2), _value(4, 0), _value(5, float(f.value_n)), _value(6, 0), _value(7, 1),
                _value(8, float(f.position)), _value(9, 0),
            ])
            for i, f in enumerate(on_beam)
        ]))
    for s in surfaces:
        if len(s.corners) < 3:
            raise ValueError(f"surface load {s.name} needs at least three corners")
    if surfaces:
        parts.append(_table(_SURFACE, "Free surface loads", [
            "Name", "Load case", "Direction", "Type", "Distribution", "q", "q1", "q2", "q3", "Validity", "Select",
            "System", "Location", "Table of geometry",
        ], [
            # Every column up to the geometry, in the def's order: with a gap SCIA read the geometry as
            # another column ("Unknown element 'row'", S9). Z direction, force, uniform, valid on all 2D
            # members, picked automatically, global axes, length. A uniform load's value is q1: a value in q
            # alone was not stored (S9). q gets the same value; with both, the load was not doubled (S10).
            _object(i + 1, s.name, [
                _value(0, s.name), _ref(1, case_id[s.case], s.case), _value(2, 2), _value(3, 0), _value(4, 0),
                _value(5, float(s.value_n_m2)), _value(6, float(s.value_n_m2)), _value(7, 0.0), _value(8, 0.0), _value(9, 0),
                _value(10, 0), _value(11, 0), _value(12, 0), _corners(13, s.corners),
            ])
            for i, s in enumerate(surfaces)
        ]))
    body = "\n".join(parts)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<project xmlns="http://www.scia.cz">
   <def uri={quoteattr(def_name)}/>
{body}
</project>
"""


@dataclass(frozen=True)
class CombinationRow:
    """A load combination as the XML writes it: its SCIA type (the ``Type`` enum, 0..11) and EVERY entry.

    SCIA replaces a combination's whole "Load cases" list with the rows of the update
    (docs/verify/combination-edit.md), so an entry left out here is removed from the model.
    """

    name: str
    kind: int
    entries: tuple[tuple[str, float], ...]  # (load case name, coefficient)


def factor_text(value: float) -> str:
    """A coefficient written so that it reads back as the same double: the shortest text that round-trips,
    never an exponent. ``number`` rounds to nine decimals, which would change a factor such as 1/3."""
    value = float(value)
    return "0" if value == 0 else _plain(value)


def _plain(value: float) -> str:
    """The shortest digits that read back as the same double, without an exponent (SCIA's XML takes none)."""
    if not math.isfinite(value):
        raise ValueError(f"{value!r} is not a number SCIA can store")
    return format(Decimal(repr(value)), "f").removesuffix(".0")


def _reference_ids(names: list[str], first: int, limit: int = _FIRST_NEW_ID) -> dict[str, int]:
    """One id per distinct name for references to objects that are not in the document (SCIA resolves them by
    name). The same id must never stand for two names, nor equal the id of an object the document writes."""
    ids: dict[str, int] = {}
    for name in names:
        ids.setdefault(name, first + len(ids))
    if ids and max(ids.values()) >= limit:
        raise ValueError(f"{len(ids)} names to refer to: more than the {limit - first} ids this update can give")
    return ids


def _combination_object(object_id: int, combination: CombinationRow, case_ids: dict[str, int]) -> str:
    """One combination with its type and every case row; a case is referred to by name, with its own id."""
    rows = "\n".join(
        f'               <row id="{r}">{_value(0, case)}<p1 v="{factor_text(factor)}"/>'
        f'{_ref(2, case_ids[case], case)}</row>'
        for r, (case, factor) in enumerate(combination.entries)
    )
    return _object(object_id, combination.name, [_value(0, combination.name), _value(1, combination.kind), f"""<p2 t="">
             <h>
               <h0 t="Name"/>
               <h1 t="Coeff."/>
               <h2 t="Load case ID"/>
             </h>
{rows}
           </p2>"""])


def _class_object(object_id: int, name: str, members: list[tuple[int, str]]) -> str:
    """A result class holding combinations, each referred to by (id, name)."""
    rows = "\n".join(
        f'             <row id="{r}">{_ref(0, member_id, member)}{_value(2, 1001)}{_value(3, 1)}{_value(4, 1)}</row>'
        for r, (member_id, member) in enumerate(members)
    )
    return _object(object_id, name, [_value(0, name), f"""<p1 t="">
             <h>
               <h0 t="Load combi ID"/>
               <h1 t="Nonlinear combi ID"/>
               <h2 t="Case_Type"/>
               <h3 t="Case_Model"/>
               <h4 t="Case_tUS"/>
             </h>
{rows}
           </p1>"""])


def _document(parts: list[str], def_name: str) -> str:
    body = "\n".join(parts)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<project xmlns="http://www.scia.cz">
   <def uri={quoteattr(def_name)}/>
{body}
</project>
"""


def _combinations_table(objects: list[str]) -> str:
    return _table(_COMBINATIONS, "Combinations", ["Name", "Type", "Load cases"], objects)


def _classes_table(objects: list[str]) -> str:
    return _table(_RESULT_CLASSES, "Result classes", ["Name", "Case"], objects)


def build_case_classes_update(cases: list[str], def_name: str = RESULT_CLASSES_DEF_FILE.name) -> str:
    """One linear combination (coefficient 1) and one result class per existing load case.

    Both are named after the case, so a report item set to *all result classes* prints a
    chapter per case. For a copy that is printed and thrown away: it adds objects the engineer
    did not make.
    """
    if not cases:
        raise ValueError("at least one load case")
    if len(set(cases)) != len(cases):
        raise ValueError("load case names must be unique")
    combinations, classes = [], []
    case_ids = _reference_ids(cases, _UNLISTED_ID)
    for i, case in enumerate(cases):
        combo_id = _FIRST_NEW_ID + i
        combinations.append(_combination_object(combo_id, CombinationRow(case, LINEAR_SLS, ((case, 1.0),)),
                                                case_ids))
        classes.append(_class_object(_FIRST_NEW_ID + i, case, [(combo_id, case)]))
    return _document([_combinations_table(combinations), _classes_table(classes)], def_name)


def build_combinations_update(combinations: list[CombinationRow], classes: dict[str, list[str]] | None = None,
                              def_name: str = RESULT_CLASSES_DEF_FILE.name) -> str:
    """Combinations written whole, keyed by name: a name that exists in the model is that combination, its
    type and its full list of cases replaced (docs/verify/combination-edit.md). ``classes``: result classes to
    write as well, by name, each with the names of the combinations it holds."""
    if not combinations:
        raise ValueError("at least one combination")
    names = [c.name for c in combinations]
    if len(set(names)) != len(names):
        raise ValueError("combination names must be unique")
    for c in combinations:
        if not c.entries:
            raise ValueError(f"combination {c.name} needs at least one load case")
        cases = [case for case, _ in c.entries]
        if len(set(cases)) != len(cases):
            raise ValueError(f"combination {c.name} names a load case twice")
        if not 0 <= int(c.kind) <= 11:
            raise ValueError(f"combination {c.name}: type {c.kind} is not one of SCIA's 0..11")
    ids = {c.name: _FIRST_NEW_ID + i for i, c in enumerate(combinations)}
    # References: one id per load case, and after them one per existing combination a class names; all below
    # the ids of the objects written here.
    case_ids = _reference_ids([case for c in combinations for case, _ in c.entries], _UNLISTED_ID)
    parts = [_combinations_table([_combination_object(ids[c.name], c, case_ids) for c in combinations])]
    if classes:
        existing = [m for members in classes.values() for m in members if m not in ids]
        refs = {**_reference_ids(existing, _UNLISTED_ID + len(case_ids)), **ids}
        objects = [_class_object(_FIRST_NEW_ID + len(combinations) + i, name, [(refs[m], m) for m in members])
                   for i, (name, members) in enumerate(classes.items())]
        parts.append(_classes_table(objects))
    return _document(parts, def_name)


def coordinate_text(value: float) -> str:
    """A coordinate in m written so it reads back as the same number (no rounding to nine decimals: a move must
    shift by exactly the vector). Below 1e-12 m it is 0: arithmetic noise, not a position."""
    value = float(value)
    return "0" if abs(value) < 1e-12 else _plain(value)


def _exact(index: int, value: float) -> str:
    return f'<p{index} v="{coordinate_text(value)}"/>'


@dataclass(frozen=True)
class FreeSurfaceRow:
    """A free surface load written whole: every column up to its geometry, in the definition's order (a gap makes
    SCIA misread the geometry: "Unknown element 'row'", docs/verify/model-move.md). Values as SCIA stores them:
    N/m2, enums by number. 'q' is not stored by SCIA; it gets q1."""

    name: str
    case: str
    direction: int
    distribution: int
    validity: int
    system: int
    location: int
    q1: float
    q2: float
    q3: float
    corners: tuple[tuple[float, float, float], ...]


def build_move_update(nodes: list[tuple[str, tuple[float, float, float]]], surfaces: list[FreeSurfaceRow],
                      def_name: str = MOVE_DEF_FILE.name) -> str:
    """The nodes at their new place, by name (a node written under its own name is moved, not added), and the free
    surface loads written whole at their new place, by name."""
    if not nodes:
        raise ValueError("at least one node")
    names = [n for n, _ in nodes]
    if len(set(names)) != len(names):
        raise ValueError("node names must be unique")
    parts = [_table(_NODES, "Nodes", ["Name", "Coord X", "Coord Y", "Coord Z"], [
        _object(_FIRST_NEW_ID + i, name, [_value(0, name), _exact(1, x), _exact(2, y), _exact(3, z)])
        for i, (name, (x, y, z)) in enumerate(nodes)])]
    if surfaces:
        loads = [s.name for s in surfaces]
        if len(set(loads)) != len(loads):
            raise ValueError("free surface load names must be unique")
        case_ids = _reference_ids([s.case for s in surfaces], _UNLISTED_ID)
        parts.append(_table(_SURFACE, "Free surface loads", [
            "Name", "Load case", "Direction", "Type", "Distribution", "q", "q1", "q2", "q3", "Validity", "Select",
            "System", "Location", "Table of geometry"], [
            _object(_FIRST_NEW_ID + len(nodes) + i, s.name, [
                _value(0, s.name), _ref(1, case_ids[s.case], s.case), _value(2, s.direction), _value(3, 0),
                _value(4, s.distribution), f'<p5 v="{factor_text(s.q1)}"/>', f'<p6 v="{factor_text(s.q1)}"/>',
                f'<p7 v="{factor_text(s.q2)}"/>', f'<p8 v="{factor_text(s.q3)}"/>', _value(9, s.validity),
                _value(10, 0), _value(11, s.system), _value(12, s.location), _corners(13, s.corners, _exact)])
            for i, s in enumerate(surfaces)]))
    return _document(parts, def_name)


# --- pile copy -----------------------------------------------------------------------------------------------

KIND = {"free": 0, "rigid": 1, "flexible": 2}
_SYSTEM = {"GCS": 0, "LCS of node": 1}
_POSITION = {"begin": 0, "end": 1, "both": 2}


@dataclass(frozen=True)
class Freedoms:
    """Six (kind, stiffness) pairs, kind as SCIA's enum (0 free, 1 rigid, 2 flexible), stiffness in SI."""

    values: tuple[tuple[int, float], ...]

    @classmethod
    def read(cls, freedoms) -> "Freedoms":
        """From the contents reader's freedoms (kind 'free' / 'rigid' / 'flexible')."""
        values = tuple((KIND[f.kind], float(f.stiffness or 0.0)) for f in freedoms)
        if len(values) != 6:
            raise ValueError(f"{len(values)} freedoms, expected 6")
        return cls(values)

    def cells(self, first: int) -> list[str]:
        out = []
        for k, (kind, stiffness) in enumerate(self.values):
            out.append(_value(first + 2 * k, kind))
            if kind == 2:
                out.append(f'<p{first + 2 * k + 1} v="{factor_text(stiffness)}"/>')
        return out


@dataclass(frozen=True)
class PileRow:
    """One new pile: its two nodes, the member between them, and the copies of what hangs on it."""

    member: str
    head: tuple[str, tuple[float, float, float]]
    foot: tuple[str, tuple[float, float, float]]
    head_is_end: bool
    section: str
    layer: str
    supports: tuple[tuple[str, str, str, Freedoms], ...] = ()  # (name, "head" / "foot", system, freedoms)
    hinges: tuple[tuple[str, str, Freedoms], ...] = ()  # (name, position begin / end / both, freedoms)
    beddings: tuple[tuple[str, float, float, float, float], ...] = ()  # (name, x1, x2, k_y, k_z), relative


def _node_reference(index: int, object_id: int, node_name: str) -> str:
    return f"""<p{index} t="">
             <h>
               <h0 t="Member Type"/>
               <h1 t="Member Type Name"/>
               <h2 t="Member Id"/>
               <h3 t="Member Name"/>
             </h>
             <row id="0">
               <p0 v="{_NODES[0]}"/>
               <p1 v="{_NODES[1]}"/>
               <p2 v="{object_id}"/>
               <p3 v={quoteattr(node_name)}/>
             </row>
           </p{index}>"""


def _constraint(f: Freedoms) -> int:
    kinds = [k for k, _ in f.values]
    if kinds == [1] * 6:
        return 0  # Fixed
    if kinds == [1, 1, 1, 0, 0, 0]:
        return 1  # Hinged
    return 3  # Custom


def build_pile_copy_update(piles: list[PileRow], def_name: str = PILE_COPY_DEF_FILE.name) -> str:
    """New nodes, members, point supports, hinges and line supports in one document (measured: one ESA_XML run,
    docs/verify/pile-copy.md). New objects refer to each other by their ids in this document; the section and the
    layer, which exist, by name. Coordinates are written exactly; what is written is checked against the source after."""
    if not piles:
        raise ValueError("at least one pile")
    names = [p.member for p in piles]
    if len(set(names)) != len(names):
        raise ValueError("member names must be unique")
    # One reference id per section and per layer (a layer may share a section's name: separate ids)
    sections = _reference_ids([p.section for p in piles], _UNLISTED_ID)
    layers = _reference_ids([p.layer for p in piles], _UNLISTED_ID + len(sections))
    nodes, members, supports, hinges, beddings = [], [], [], [], []
    oid = _FIRST_NEW_ID
    for p in piles:
        head_id, foot_id, member_id = oid, oid + 1, oid + 2
        oid += 3
        for node_id, (name, (x, y, z)) in ((head_id, p.head), (foot_id, p.foot)):
            nodes.append(_object(node_id, name, [_value(0, name), _exact(1, x), _exact(2, y), _exact(3, z)]))
        if p.head_is_end:
            begin, end = (foot_id, p.foot[0]), (head_id, p.head[0])
        else:
            begin, end = (head_id, p.head[0]), (foot_id, p.foot[0])
        members.append(_object(member_id, p.member, [
            _value(0, p.member), _ref(1, layers[p.layer], p.layer), _ref(2, *begin), _ref(3, *end),
            _ref(4, sections[p.section], p.section)]))
        for name, at, system, freedoms in p.supports:
            node_id, node_name = (head_id, p.head[0]) if at == "head" else (foot_id, p.foot[0])
            supports.append(_object(oid, name, [_value(0, name), _node_reference(1, node_id, node_name),
                                                _value(2, _constraint(freedoms)), _value(3, 0), *freedoms.cells(4),
                                                _value(17, _SYSTEM[system])]))
            oid += 1
        for name, position, freedoms in p.hinges:
            hinges.append(_object(oid, name, [_value(0, name), _beam_reference(1, member_id, p.member),
                                              _value(2, _POSITION[position]), *freedoms.cells(3)]))
            oid += 1
        for name, x1, x2, k_y, k_z in p.beddings:
            # As the bedding tool writes them (esa_xml.build_update): X and rotations free, Y and Z sprung.
            beddings.append(_object(oid, name, [
                _beam_reference(0, member_id, p.member), _value(1, 3), _value(2, 0), _value(3, 0),
                _value(5, 2), f'<p6 v="{factor_text(k_y)}"/>', _value(7, 2), f'<p8 v="{factor_text(k_z)}"/>',
                _value(9, 0), _value(11, 0), _value(13, 0), f'<p24 v="{factor_text(x1)}"/>',
                f'<p25 v="{factor_text(x2)}"/>']))
            oid += 1
    parts = [_table(_NODES, "Nodes", ["Name", "Coord X", "Coord Y", "Coord Z"], nodes),
             _table(_MEMBERS, "Members 1D", ["Name", "Layer", "Beg. node", "End node", "Cross-section"], members)]
    if supports:
        parts.append(_table(_POINT_SUPPORTS, "Supports in node", [
            "Name", "Reference Table", "Constraint", "Type", "X", "Stiffness X", "Y", "Stiffness Y", "Z", "Stiffness Z",
            "Rx", "Stiffness Rx", "Ry", "Stiffness Ry", "Rz", "Stiffness Rz", "Default size", "System"], supports))
    if hinges:
        parts.append(_table(_HINGES, "Hinges on beams", [
            "Name", "Reference Table", "Position", "ux", "Stiff - ux", "uy", "Stiff - uy", "uz", "Stiff - uz", "fix",
            "Stiff - fix", "fiy", "Stiff - fiy", "fiz", "Stiff - fiz"], hinges))
    if beddings:
        parts.append(_table(_LINE_SUPPORTS, "Line supports on beam", [
            "Reference Table", "Constraint", "Type", "X", "Stiffness X", "Y", "Stiffness Y", "Z", "Stiffness Z", "Rx",
            "Stiffness Rx", "Ry", "Stiffness Ry", "Rz", "Stiffness Rz", "Function X", "Function Y", "Function Z",
            "Function Rx", "Function Ry", "Function Rz", "System", "Coord. definition", "Extent", "Position x1",
            "Position x2", "Origin"], beddings))
    return _document(parts, def_name)
