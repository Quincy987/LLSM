"""Copying a pile in a saved model: the plan and its refusals, the XML, and the check after writing.

What SCIA does with the update is measured in docs/verify/pile-copy.md; these tests pin LLSM's side.
"""
from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

import pytest

from llsm.piles import plan as plan_mod
from llsm.piles import records
from llsm.piles.apply import apply_copy, compare, preview_copy, rows
from llsm.piles.plan import PileCopyRequest, describe, plan
from llsm.scia import esa_contents as ec
from llsm.scia import esa_file as ef
from llsm.scia.esa_xml import RunResult
from llsm.scia.load_xml import Freedoms, PileRow, build_pile_copy_update

OK = RunResult(0, "Succeeded", 1.0, "", "")
SAVED_BY = "+D_344_24.0.3015.64"
F = ec.Freedom
RIGID6 = tuple(F(d, "rigid", None) for d in ("X", "Y", "Z", "Rx", "Ry", "Rz"))
HEAD_HINGE = (F("ux", "rigid", None), F("uy", "rigid", None), F("uz", "rigid", None), F("fix", "rigid", None),
              F("fiy", "free", None), F("fiz", "free", None))


# --- stand-in records: the fields a real record holds that a copy changes ----------------------------------------

def member_body(foot_id, head_id, own_id, foot, head, layer=1, section=1, kind=0) -> bytes:
    b = bytearray(160)
    struct.pack_into("<I", b, 4, foot_id)
    struct.pack_into("<3d", b, 8, *foot)
    struct.pack_into("<I", b, 36, head_id)
    struct.pack_into("<3d", b, 40, *head)
    struct.pack_into("<I", b, 70, own_id)
    a = 100
    b[a:a + 4] = b"\xff\xff\xff\xff"
    for at, value in ((4, 1), (10, 10), (14, 1), (18, layer), (22, 4), (26, kind), (30, 2), (34, section)):
        struct.pack_into("<I", b, a + at, value)
    return bytes(b)


def ref_body(ref_id, own_id, value=1.0e6, x=0.0) -> bytes:
    """A support, hinge or bedding: what it hangs on, its own id, a value and a position."""
    return struct.pack("<IIdd", ref_id, own_id, value, x) + b"\x07" * 8


def model(nodes=None, members=None, line_supports=None, point_supports=None, hinges=None, point_forces=None,
          plates=None, counts=None, saved_by=SAVED_BY, member_record=None):
    """The demo deck in small: C2 from Q2 (6, 0, -1) to P2 (6, 0, 0) under plate D1 (0..6 x 0..4 at z 0), with
    three beddings, the foot support Sn2 and a head hinge H1."""
    nodes = nodes or [ef.Node("P2", 2, (6.0, 0.0, 0.0)), ef.Node("Q2", 6, (6.0, 0.0, -1.0)),
                      ef.Node("P1", 1, (0.0, 0.0, 0.0)), ef.Node("Q1", 5, (0.0, 0.0, -1.0))]
    members = members or [ef.Member("C2", 2, (6.0, 0.0, -1.0), (6.0, 0.0, 0.0)),
                          ef.Member("C1", 1, (0.0, 0.0, -1.0), (0.0, 0.0, 0.0))]
    beddings = line_supports if line_supports is not None else [
        ef.LineSupport(f"LS{k}", 2, x1, x2, s, s) for k, (x1, x2, s) in
        enumerate([(-0.0, 0.3, 1e6), (0.3, 0.7, 3e6), (0.7, 1.0, 6e6)], start=1)]
    supports = point_supports if point_supports is not None else [ec.PointSupport("Sn2", "Q2", "GCS", RIGID6)]
    hinge_list = hinges if hinges is not None else [ec.Hinge("H1", "C2", "end", HEAD_HINGE)]
    contents = ec.ModelContents(SAVED_BY, {1: "BG1"}, {"BG1": 0}, [], [], [], [], supports, hinge_list, [], [], [], [],
                                [], 0, point_forces=point_forces or [], members=members, line_supports=beddings)
    loads = ef.LoadModel([], nodes, plates if plates is not None else [
        ef.Plate("D1", (1, 2, 3, 4), ((0.0, 0.0, 0.0), (6.0, 0.0, 0.0), (6.0, 4.0, 0.0), (0.0, 4.0, 0.0)))], [], [], [])
    recs = {
        ec.NODES: {n.name: (n.node_id, struct.pack("<I3d", n.node_id, *n.point)) for n in nodes},
        ec.BEAMS: {"C2": (2, member_record or member_body(6, 2, 2, (6.0, 0.0, -1.0), (6.0, 0.0, 0.0))),
                   "C1": (1, member_body(5, 1, 1, (0.0, 0.0, -1.0), (0.0, 0.0, 0.0)))},
        ec.POINT_SUPPORTS: {s.name: (k + 1, ref_body(6, k + 1)) for k, s in enumerate(supports)},
        ec.HINGES: {h.name: (k + 1, ref_body(2, k + 1)) for k, h in enumerate(hinge_list)},
        ec.LINE_SUPPORTS: {s.name: (k + 1, ref_body(2, k + 1, s.stiffness_y, s.x1 or 0.0)) for k, s in enumerate(beddings)},
        ec.PLATES: {"D1": (1, b"plate")}, records.LAYERS: {"Laag1": (1, b"layer")},
        records.SECTIONS: {"column_d400": (1, b"section")},
    }
    counts = counts if counts is not None else {ec.NODES: len(nodes), ec.BEAMS: len(members),
                                                ec.POINT_SUPPORTS: len(supports), ec.HINGES: len(hinge_list),
                                                ec.LINE_SUPPORTS: len(beddings), ec.PLATES: 1}
    return {"contents": contents, "loads": loads, "records": recs, "counts": counts, "saved_by": saved_by}


def install(monkeypatch, world: dict, after: dict | None = None, path_after: str = "out.esa"):
    """Point every reader at ``world`` (and at ``after`` for the file named ``path_after``)."""
    def pick(path):
        return after if after is not None and Path(path).name == path_after else world
    monkeypatch.setattr(ef, "read_report_index", lambda p: ef.ReportIndex([], pick(p)["counts"], pick(p)["saved_by"]))
    monkeypatch.setattr(ef, "read_loads", lambda p: pick(p)["loads"])
    monkeypatch.setattr(ec, "read_contents", lambda p: pick(p)["contents"])
    monkeypatch.setattr(records, "records_of", lambda p: pick(p)["records"])


REQUEST = PileCopyRequest.of("C2", [(3.0, 2.0)])


# --- the record checks ---------------------------------------------------------------------------------------

def test_section_layer_and_kind_are_read_after_their_pattern():
    body = member_body(6, 2, 2, (0, 0, 0), (0, 0, 1), layer=3, section=5, kind=2)
    assert records.member_refs(body) == records.MemberRefs(3, 5, 2)
    assert records.member_refs(body[:100]) is None  # no pattern: not the measured layout
    assert records.member_refs(body + body) is None  # twice: ambiguous


def test_a_copy_may_differ_only_in_ids_and_place():
    src = member_body(6, 2, 2, (6.0, 0.0, -1.0), (6.0, 0.0, 0.0))
    new = member_body(10, 9, 5, (3.0, 2.0, -1.0), (3.0, 2.0, 0.0))
    ids = {6: {10}, 2: {9, 5}}  # 2 is both the head node's id and the member's own id
    points = {6.0: {3.0}, 0.0: {2.0}}
    assert records.unexplained(src, new, ids, points) == []
    assert records.unexplained(src, new, {6: {10}}, points)  # the head node's id not explained
    assert records.unexplained(src, member_body(10, 9, 5, (3.0, 2.0, -1.0), (3.0, 2.0, 0.0), section=2),
                               ids, points)  # another section
    assert records.unexplained(src, src + b"\0", ids, points) == [-1]
    assert records.unexplained(struct.pack("<d", -0.0), struct.pack("<d", 0.0), {}, {}) == []
    # a head at x = y = 2 moving to (5, 4): one source number, two new ones
    assert records.unexplained(struct.pack("<2d", 2.0, 2.0), struct.pack("<2d", 5.0, 4.0), {}, {2.0: {5.0, 4.0}}) == []


# --- the plan ------------------------------------------------------------------------------------------------

def test_a_pile_under_the_plate_is_planned_with_new_names(monkeypatch):
    install(monkeypatch, model())
    p = plan(Path("m.esa"), PileCopyRequest.of("C2", [(3.0, 2.0), (1.5, 1.0)]))
    assert not p.problems, p.problems
    s = p.source
    assert (s.section, s.layer, s.head_node, s.foot_node, s.head_is_end, s.length) == \
        ("column_d400", "Laag1", "P2", "Q2", True, 1.0)
    a, b = p.copies
    assert (a.member, a.head_node, a.foot_node, a.head, a.foot, a.plate) == \
        ("C3", "P3", "Q3", (3.0, 2.0, 0.0), (3.0, 2.0, -1.0), "D1")
    assert (b.member, b.head_node, b.foot_node) == ("C4", "P4", "Q4")
    assert a.supports == {"Sn2": "Sn3"} and b.supports == {"Sn2": "Sn4"}
    assert a.hinges == {"H1": "H2"} and list(a.beddings.values()) == ["LS4", "LS5", "LS6"]
    out = describe(p)
    assert out["source"]["length_m"] == 1.0 and len(out["source"]["beddings"]) == 3
    assert [c["name"] for c in out["new_piles"]] == ["C3", "C4"]


def test_a_raking_pile_keeps_its_rake_and_a_head_hinge_is_added_on_request(monkeypatch):
    nodes = [ef.Node("K1", 1, (2.5, 1.0, 0.0)), ef.Node("K2", 2, (0.5, 1.0, -10.0))]
    world = model(nodes=nodes, members=[ef.Member("S1", 7, (2.5, 1.0, 0.0), (0.5, 1.0, -10.0))], hinges=[],
                  point_supports=[], line_supports=[])
    world["records"][ec.BEAMS] = {"S1": (7, member_body(2, 1, 7, (0.5, 1.0, -10.0), (2.5, 1.0, 0.0)))}
    install(monkeypatch, world)
    p = plan(Path("m.esa"), PileCopyRequest.of("S1", [(4.0, 3.0)], hinged=True))
    assert not p.problems, p.problems
    c = p.copies[0]
    assert c.head == (4.0, 3.0, 0.0) and c.foot == (2.0, 3.0, -10.0) and not p.source.head_is_end
    assert c.added_hinge == "S2-H1"
    assert rows(p)[0].hinges[0][1] == "begin"  # the head is this member's begin node


@pytest.mark.parametrize("request_, change, expected", [
    (PileCopyRequest.of("X9", [(3, 2)]), {}, "no 1D member named 'X9'"),
    (PileCopyRequest.of("C2", []), {}, "no target"),
    (PileCopyRequest.of("C2", [(3, 2)] * 51), {}, "at most 50 piles"),
    (PileCopyRequest.of("C2", [(3000_000, 2)]), {}, "coordinates are in metres"),
    (PileCopyRequest.of("C2", [(float("nan"), 2)]), {}, "not a number"),
    (REQUEST, {"saved_by": "+D_344_17.1.1.1"}, "untested SCIA"),
    (REQUEST, {"counts": {"DataAddSupport.8.00.EP_CSSBucklingPro.1": 32}},
     "carry SCIA's buckling data (32 x). On both real models measured the member record"),
    (REQUEST, {"counts": {"DataAddSupport.8.00.EP_CSSBucklingPro.1": 32}}, "Multicopy waits for a dialog filled in"),
    (PileCopyRequest.of("C2", [(8, 2)]), {}, "would not lie inside a horizontal plate"),
    (PileCopyRequest.of("C2", [(3, 0.0)]), {}, "would not lie inside a horizontal plate"),  # on its edge: not measured
    (PileCopyRequest.of("C2", [(0.0004, 0.0)]), {}, "coincides with an existing node"),
    (PileCopyRequest.of("C2", [(3, 2), (3, 2)]), {}, "would touch another new pile"),
    (REQUEST, {"line_supports": [ef.LineSupport("LS1", 2, None, None, 1e6, 1e6)]}, "a position LLSM does not read"),
    (REQUEST, {"point_supports": [ec.PointSupport("Sn2", "Q2", None, None)]}, "not read whole: Sn2"),
    (REQUEST, {"hinges": [ec.Hinge("H1", "C2", None, None)]}, "hinges on C2 are not read whole"),
    (REQUEST, {"member_record": b"\0" * 300}, "layout LLSM has not measured"),
    (REQUEST, {"members": [ef.Member("C2", 2, (6.0, 0.0, 0.0), (0.0, 0.0, 0.0))]}, "horizontal"),
    (REQUEST, {"members": [ef.Member("C2", 2, (121000.0, 487000.0, -1.0), (121000.0, 487000.0, 0.0))]},
     "skips nodes over 100 km from the origin"),  # a model in RD coordinates
    (REQUEST, {"member_record": member_body(6, 2, 2, (6.0, 0.0, -1.0), (6.0, 0.0, 0.0), kind=2)},
     "member type column, which the XML LLSM writes cannot set"),
    (REQUEST, {"counts": {"EP_DSG_Elements.EP_OpenSlab.1": 1}}, "1 x openings in plates: LLSM does not read"),
    # the head in a wall's plane only: not measured
    (REQUEST, {"plates": [ef.Plate("W1", (1, 2, 3, 4), ((0.0, 2.0, -2.0), (6.0, 2.0, -2.0), (6.0, 2.0, 2.0),
                                                         (0.0, 2.0, 2.0)))]}, "inside a horizontal plate"),
])
def test_refusals(monkeypatch, request_, change, expected):
    install(monkeypatch, model(**change))
    p = plan(Path("m.esa"), request_)
    assert any(expected in problem for problem in p.problems), p.problems


def test_hinges_and_beddings_named_after_their_pile_are_named_after_the_copy(monkeypatch):
    world = model(hinges=[ec.Hinge("LLSM-H-C2", "C2", "end", HEAD_HINGE)],
                  line_supports=[ef.LineSupport("LLSM:C2:1", 2, 0.0, 1.0, 1e6, 1e6)])
    world["records"][ec.HINGES] = {"LLSM-H-C2": (1, ref_body(2, 1))}
    world["records"][ec.LINE_SUPPORTS] = {"LLSM:C2:1": (1, ref_body(2, 1))}
    install(monkeypatch, world)
    c = plan(Path("m.esa"), REQUEST).copies[0]
    assert c.hinges == {"LLSM-H-C2": "LLSM-H-C3"} and c.beddings == {"LLSM:C2:1": "LLSM:C3:1"}
    assert plan_mod._copy_name("H-C22", "C2", "C3", {"H-C22"}) == "H-C23"  # C22 is not C2: its prefix, next number


def test_loads_on_the_pile_are_said_not_copied(monkeypatch):
    world = model(point_forces=[ec.PointForce("F1", "BG1", -1000.0, member="C2", position=0.5)])
    world["counts"]["DataAddLoad.EP_LineForceLine.1"] = 4
    install(monkeypatch, world)
    out = describe(plan(Path("m.esa"), REQUEST))
    assert out["not_copied"] == {"loads on the pile": ["F1"]}
    assert "4 line loads on members" in out["notes"][0]


def test_a_refused_target_does_not_claim_a_connection(monkeypatch):
    install(monkeypatch, model())
    out = describe(plan(Path("m.esa"), PileCopyRequest.of("C2", [(3, 2), (8, 2)])))
    assert [c["head_in_plate"] for c in out["new_piles"]] == ["D1", None] and "connection" not in out


# --- the XML -------------------------------------------------------------------------------------------------

def test_the_update_writes_each_pile_whole():
    pile = PileRow("C3", ("P3", (3.0, 2.0, 0.1 + 0.2)), ("Q3", (3.0, 2.0, -1.0)), True, "column_d400", "Laag1",
                   supports=(("Sn3", "foot", "GCS", Freedoms(((1, 0.0),) * 6)),),
                   hinges=(("H2", "end", Freedoms(((1, 0.0),) * 4 + ((0, 0.0),) * 2)),),
                   beddings=(("LS4", 0.0, 0.3, 1.0e6, 2.5e6),))
    xml = build_pile_copy_update([pile])
    assert '<p3 v="0.30000000000000004"/>' in xml  # coordinates exact
    assert 'n="column_d400"' in xml and 'n="Laag1"' in xml
    assert '<p2 i="9002" n="Q3"/>' in xml and '<p3 i="9001" n="P3"/>' in xml  # begin = foot, end = head
    support = xml[xml.index('nm="Sn3"'):]
    assert '<p2 v="0"/>' in support[:2000] and '<p17 v="0"/>' in support  # Fixed, GCS, on node Q3 (id 9002)
    assert '<p2 v="9002"/>' in support[:1200]
    hinge = xml[xml.index('nm="H2"'):]
    assert '<p2 v="9003"/>' in hinge[:1200] and '<p2 v="1"/>' in hinge  # on C3, at its end
    bedding = xml[xml.index('nm="LS4"'):]
    assert '<p6 v="1000000"/>' in bedding and '<p8 v="2500000"/>' in bedding and '<p25 v="0.3"/>' in bedding
    swapped = build_pile_copy_update([replace(pile, head_is_end=False, supports=(), hinges=(), beddings=())])
    assert '<p2 i="9001" n="P3"/>' in swapped and '<p3 i="9002" n="Q3"/>' in swapped


def test_a_layer_named_as_a_section_gets_its_own_reference():
    pile = PileRow("C3", ("P3", (3.0, 2.0, 0.0)), ("Q3", (3.0, 2.0, -1.0)), True, "Fundering", "Fundering")
    xml = build_pile_copy_update([pile])
    assert '<p1 i="8002" n="Fundering"/>' in xml and '<p4 i="8001" n="Fundering"/>' in xml


def test_the_writer_refuses_double_names():
    pile = PileRow("C3", ("P3", (3.0, 2.0, 0.0)), ("Q3", (3.0, 2.0, -1.0)), True, "s", "l")
    with pytest.raises(ValueError):
        build_pile_copy_update([pile, pile])
    with pytest.raises(ValueError):
        build_pile_copy_update([])


# --- the check after writing -----------------------------------------------------------------------------------

def written(before_world: dict, p, *, drop_bedding=False, other_stiffness=False, move_head=0.0, change_c1=False,
            extra_count=0) -> dict:
    """The file a right write gives (then broken on purpose by the options)."""
    after = {k: (dict(v) if isinstance(v, dict) else v) for k, v in before_world.items()}
    recs = {t: dict(objs) for t, objs in before_world["records"].items()}
    nodes = list(before_world["loads"].nodes)
    members = list(before_world["contents"].members)
    hinges = list(before_world["contents"].hinges)
    supports = list(before_world["contents"].point_supports)
    beddings = list(before_world["contents"].line_supports)
    oid = 100
    for c in p.copies:
        head_id, foot_id, member_id = oid, oid + 1, oid + 2
        oid += 10
        head = (c.head[0] + move_head, c.head[1], c.head[2])
        nodes += [ef.Node(c.head_node, head_id, head), ef.Node(c.foot_node, foot_id, c.foot)]
        recs[ec.NODES][c.head_node] = (head_id, b"")
        recs[ec.NODES][c.foot_node] = (foot_id, b"")
        members.append(ef.Member(c.member, member_id, c.foot, head))
        recs[ec.BEAMS][c.member] = (member_id, member_body(foot_id, head_id, member_id, c.foot, head))
        for old, new in c.supports.items():
            supports.append(ec.PointSupport(new, c.foot_node, "GCS", RIGID6))
            recs[ec.POINT_SUPPORTS][new] = (oid, ref_body(foot_id, oid))
            oid += 1
        for old, new in c.hinges.items():
            hinges.append(ec.Hinge(new, c.member, "end", HEAD_HINGE))
            recs[ec.HINGES][new] = (oid, ref_body(member_id, oid))
            oid += 1
        for b in p.source.beddings:
            if drop_bedding and b.name == "LS2":
                continue
            new = c.beddings[b.name]
            k = b.stiffness_y * (2 if other_stiffness and b.name == "LS3" else 1)
            beddings.append(ef.LineSupport(new, member_id, b.x1, b.x2, k, k))
            recs[ec.LINE_SUPPORTS][new] = (oid, ref_body(member_id, oid, k, b.x1 or 0.0))
            oid += 1
    if change_c1:
        oid_c1, body = recs[ec.BEAMS]["C1"]
        recs[ec.BEAMS]["C1"] = (oid_c1, body[:-1] + b"\x01")
    n = len(p.copies)
    counts = dict(before_world["counts"])
    for progid, k in ((ec.NODES, 2 * n), (ec.BEAMS, n), (ec.POINT_SUPPORTS, n), (ec.HINGES, n),
                      (ec.LINE_SUPPORTS, n * (2 if drop_bedding else 3) + extra_count)):
        counts[progid] = counts.get(progid, 0) + k
    after.update(records=recs, counts=counts, loads=replace(before_world["loads"], nodes=nodes),
                 contents=replace(before_world["contents"], members=members, hinges=hinges, point_supports=supports,
                                  line_supports=beddings))
    return after


def checked(monkeypatch, **broken):
    world = model()
    install(monkeypatch, world)
    p = plan(Path("m.esa"), PileCopyRequest.of("C2", [(3.0, 2.0), (1.5, 1.0)]))
    install(monkeypatch, world, written(world, p, **broken))
    return compare(p, Path("out.esa"))


def test_a_right_copy_passes_the_check(monkeypatch):
    mismatches, other, done = checked(monkeypatch)
    assert (mismatches, other) == ([], [])
    assert done == {"piles": 2, "point_supports": 2, "hinges": 2, "beddings": 6}


@pytest.mark.parametrize("broken, expected", [
    ({"drop_bedding": True}, "bedding LS5: not in the new file"),
    ({"other_stiffness": True}, "differs from LS3 in"),
    ({"move_head": 0.01}, "its nodes are not at"),
])
def test_a_wrong_copy_fails_the_check(monkeypatch, broken, expected):
    mismatches, _, _ = checked(monkeypatch, **broken)
    assert any(expected in m for m in mismatches), mismatches


def test_anything_else_changing_fails_the_check(monkeypatch):
    _, other, _ = checked(monkeypatch, change_c1=True)
    assert other == ["member C1 changed"]
    _, other, _ = checked(monkeypatch, extra_count=1)
    assert other == [f"SCIA counts 10 x {ec.LINE_SUPPORTS}, expected 9"]


# --- apply ---------------------------------------------------------------------------------------------------

def test_preview_writes_nothing(tmp_path, monkeypatch):
    install(monkeypatch, model())
    model_path = tmp_path / "brug.esa"
    model_path.write_bytes(b"x")
    result = preview_copy(model_path, REQUEST)
    assert result["ok"] and "pile_copy_apply" in result["next"]
    assert sorted(f.name for f in tmp_path.iterdir()) == ["brug.esa"]


def _apply(tmp_path, monkeypatch, check=([], [], {"piles": 1}), writer_ok=True, problems=()):
    install(monkeypatch, model())
    model_path = tmp_path / "brug.esa"
    model_path.write_bytes(b"x")
    xml = []

    def writer(src, out, update, timeout, def_file):
        xml.append(update)
        if writer_ok:
            Path(out).write_bytes(b"y")
        return OK if writer_ok else RunResult(1, "Failed", 1.0, "", "boom")

    def planner(path, request):
        p = plan(path, request)
        p.problems += list(problems)
        return p
    return apply_copy(model_path, REQUEST, planner=planner, writer=writer, checker=lambda b, path: check), xml


def test_a_good_copy_is_ok_and_says_to_calculate_again(tmp_path, monkeypatch):
    result, xml = _apply(tmp_path, monkeypatch)
    assert result["ok"] and Path(result["output"]).name == "brug_llsm-01.esa"
    assert "Calculate the model in SCIA again" in result["warnings"][0]
    assert 'nm="C3"' in xml[0]


def test_a_failed_check_marks_the_file_failed(tmp_path, monkeypatch):
    result, _ = _apply(tmp_path, monkeypatch, check=(["pile C3: differs from C2 in 1 bytes"], [], {}))
    assert not result["ok"] and Path(result["output"]).name == "brug_llsm-01_FAILED.esa"


def test_a_failed_save_or_a_refusal_writes_nothing_usable(tmp_path, monkeypatch):
    result, _ = _apply(tmp_path, monkeypatch, writer_ok=False)
    assert not result["ok"] and "SCIA did not save" in result["problems"][0] and result["output"] is None
    result, xml = _apply(tmp_path, monkeypatch, problems=["refused"])
    assert not result["ok"] and xml == []


def test_an_output_folder_that_does_not_exist_is_said_before_reading(tmp_path):
    result = apply_copy(tmp_path / "m.esa", REQUEST, out_dir=tmp_path / "nope",
                        planner=lambda p, r: pytest.fail("read"), writer=lambda *a, **k: pytest.fail("written"))
    assert result["problems"] == [f"Output folder not found: {tmp_path / 'nope'}"]

