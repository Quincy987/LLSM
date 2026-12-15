"""read_contents: combinations, result classes, supports, hinges and loads, in synthetic files in the measured layout.

The layouts are the ones measured on files SCIA 24's batch tool wrote with known values and checked on three real
models (docs/verify/model-contents.md). Each table is built the way SCIA stores it: a header string, the table's
own object, then one object per record, back to back, each with its size, own id and an XML part.
"""
import struct
import uuid
import zlib

import pytest

from llsm.contents import overview
from llsm.scia import esa_contents as ec
from llsm.scia.esa_file import BEAM_GUID, CASE_GUID, NODE_GUID

CLASS = {  # progid -> class guid of the table header
    ec.CASES: "0908D21F-481F-11D4-AB84-00C06C452330",
    ec.GROUPS: "F9D4AA72-49D5-11D4-A3CF-000000000000",
    ec.COMBINATIONS: "C0FBF7E1-4A71-11D4-AB86-00C06C452330",
    ec.CLASSES: "8E5A5442-7217-460C-853D-9D35EC18FAB9",
    ec.NODES: "39A7F468-A0D4-4DFF-8E5C-5843E1807D13",
    ec.BEAMS: "ECB5D684-7357-11D4-9F6C-00104BC3B443",
    ec.PLATES: "8708ED31-8E66-11D4-AD94-F6F5DE2BE344",
    ec.INTERNAL_EDGES: "4FCA60AD-9308-468B-BD02-3D4E17830029",
    ec.POINT_SUPPORTS: "1CBCA4DE-355B-40F7-A91D-8EFD26A6404D",
    ec.HINGES: "56DE8D92-C9D3-11D4-A46B-00C06C542707",
    ec.LINE_HINGES: "6B9D1F02-40B5-4B87-B8B5-6E4B0A2C2C6C",
    ec.PLATE_LOADS: "A4C9D1C5-1E3A-4A5C-9F0E-7D3B2A1C0B9A",
    ec.EDGE_LOADS: "B5D0E2D6-2F4B-4B6D-A01F-8E4C3B2D1CAB",
    ec.FREE_LINE_LOADS: "C6E1F3E7-3A5C-4C7E-B12A-9F5D4C3E2DBC",
    ec.GENERATED_LOADS: "D7E8F4A8-4B6C-4D7F-C23B-A06E5D4F3ECD",
}
VERSION = "+D_344_24.0.3015.64"


def utf16(text):
    return struct.pack("<H", len(text)) + text.encode("utf-16le")


def obj(own_id, name=None, body=b"", refs=b""):
    """[u32 size][00 80][u32 1][u32 own id][7B 06 00 00 00][u32 n][XML] then refs, [guid][00 00][u32 1][name][body]."""
    xml = "<ARCHIVE><ID>0</ID></ARCHIVE>\r\n".encode("utf-16le")
    payload = (b"\x00\x80" + struct.pack("<I", 1) + struct.pack("<I", own_id) + b"\x7b\x06\x00\x00\x00"
               + struct.pack("<I", len(xml) // 2) + xml + refs)
    if name is not None:
        payload += uuid.uuid4().bytes_le + b"\x00\x00" + struct.pack("<I", 1) + utf16(name) + body
    return struct.pack("<I", len(payload)) + payload


def table(progid, records):
    header = utf16(f"^$C3 {{{CLASS[progid]}}} {progid}")
    return header + bytes(12) + obj(0) + b"".join(records) + bytes(16)


def esa(tmp_path, blocks, counts, stamp=VERSION, name="model.esa"):
    log = "".join(f"- 1 - {n} - {progid} - x\n" for progid, n in counts.items()).encode("ascii")
    tail = log + bytes(32) + stamp.encode("utf-16le") + bytes(32)
    path = tmp_path / name
    path.write_bytes(b"SEN\x00" + bytes(40) + b"".join(zlib.compress(b) + bytes(9) for b in [*blocks, tail]))
    return path


# --- record bodies in the measured layouts ---------------------------------------------------------

def case_body(action=0):
    return bytes(3) + bytes([action]) + bytes(20)


def group_body(relation=0, load=0):
    return b"\x00" + bytes([relation]) + b"\x00" + bytes([load]) + bytes(20)


def combination_body(kind, entries, parent=None):
    body = b"\x00" + struct.pack("<I", kind) + struct.pack("<I", len(entries))
    for case_id, factor in entries:
        body += b"\x04\x00" + struct.pack("<I", case_id) + bytes(16) + b"\x01\x00" + struct.pack("<d", factor) + bytes(16)
    body += b"\x01\x00\xff\xff" + (struct.pack("<HI", 1, parent) if parent is not None else struct.pack("<HI", 0, 0))
    return body + bytes(24)


def class_body(combination_ids, sub_object=True):
    body = bytes(3) + struct.pack("<I", len(combination_ids))
    for k, combo in enumerate(combination_ids):
        body += struct.pack("<HI", 1, combo) + struct.pack("<IIII", k + 4, 1001, 1, 0) + bytes(2)
    if sub_object:  # SCIA's fixed sub-objects inside a class record look like records: they are not
        body += uuid.UUID(CLASS[ec.CASES]).bytes_le + bytes(8) + struct.pack("<I", 1) + utf16("UGT Combinatie") + bytes(8)
    return body


def freedoms_at(body, first, stride, freedoms, type_at=0, stiffness_at=8, mark=None):
    for k, (kind, stiffness) in enumerate(freedoms):
        at = first + stride * k
        if mark:
            body[at:at + 4] = mark
        struct.pack_into("<I", body, at + type_at, kind)
        struct.pack_into("<d", body, at + stiffness_at, stiffness)


def ref_at(body, at, guid, target_id):
    body[at:at + 16] = guid
    struct.pack_into("<II", body, at + 16, 1, target_id)


def point_support_body(node_id, freedoms, system=0, length=496):
    body = bytearray(length)
    if length == 496:
        ref_at(body, 116, NODE_GUID, node_id)
        body[67] = system
        freedoms_at(body, 156, 16, freedoms)
    return bytes(body)


def hinge_body(member_id, position, freedoms):
    body = bytearray(430)
    ref_at(body, 264, BEAM_GUID, member_id)
    struct.pack_into("<H", body, 298, position)
    freedoms_at(body, 302, 16, freedoms)
    return bytes(body)


def edge_head(body, edge_index, guid, target_id, extent=None, origin=1, metres=None):
    """A position along the edge as SCIA stores it (phase0/reader/variation3_fixture.py): relative at 137/163,
    absolute in m at 149/175, coordinate definition at 99 and 131, origin +1/-1 at 103."""
    struct.pack_into("<HH", body, 45, edge_index, edge_index)
    ref_at(body, 200, guid, target_id)
    if extent or metres:
        struct.pack_into("<i", body, 103, origin)
    if extent:
        body[99] = body[131] = 1
        struct.pack_into("<d", body, 137, extent[0])
        struct.pack_into("<d", body, 163, extent[1])
    if metres:
        body[99] = body[131] = 0
        struct.pack_into("<d", body, 149, metres[0])
        struct.pack_into("<d", body, 175, metres[1])


def line_hinge_body(plate_id, edge_index, freedoms, extent=(0.0, 1.0), origin=1, metres=None):
    body = bytearray(358)
    edge_head(body, edge_index, ec.PLATE_GUID, plate_id, extent, origin, metres)
    freedoms_at(body, 234, 20, freedoms, type_at=4, stiffness_at=8, mark=struct.pack("<I", 0x80000002))
    return bytes(body)


def plate_load_body(case_id, plate_id, direction, value, system=0):
    body = bytearray(206)
    ref_at(body, 84, ec.PLATE_GUID, plate_id)
    ref_at(body, 113, CASE_GUID, case_id)
    struct.pack_into("<I", body, 146, direction)
    struct.pack_into("<d", body, 158, value)
    body[59] = system
    return bytes(body)


def edge_load_body(case_id, target_id, edge_index, direction, p1, p2, distribution=0, internal=False, extent=(0.0, 1.0),
                   origin=1, metres=None):
    body = bytearray(364)
    edge_head(body, edge_index, ec.INTERNAL_EDGE_GUID if internal else ec.PLATE_GUID, target_id, extent, origin, metres)
    ref_at(body, 229, CASE_GUID, case_id)
    struct.pack_into("<I", body, 262, direction)
    struct.pack_into("<d", body, 274, p1)
    struct.pack_into("<d", body, 286, p2)
    struct.pack_into("<H", body, 294, distribution)
    body[296:300] = b"\xff\xff\xff\xff"
    return bytes(body)


def free_line_body(case_id, direction, p1, p2, distribution=0):
    body = bytearray(757)
    ref_at(body, 170, CASE_GUID, case_id)
    struct.pack_into("<I", body, 561, direction)
    struct.pack_into("<H", body, 569, distribution)
    struct.pack_into("<d", body, 575, p1)
    struct.pack_into("<d", body, 587, p2)
    return bytes(body)


RIGID, FREE, FLEX = (1, 0.0), (0, 0.0), 2
# Case own ids deliberately not in record order: SCIA's table head lists them sorted by name, not by record.
CASE_RECORDS = [(1, "BG1", 0), (17, "BG6 Perm", 0), (21, "BG6 Var", 1), (3, "BG2", 0)]


def model(tmp_path, combos=None, classes=None, extra=(), counts_override=None, stamp=VERSION):
    combos = combos if combos is not None else [
        (40, "UGT1", combination_body(0, [(1, 1.3), (17, 1.3), (21, 0.43), (3, 1.3)])),
        (41, "BGT1", combination_body(1, [(1, 1.0), (21, 0.3)])),
        (42, "UGT1.1", combination_body(0, [(1, 1.3), (17, 1.3), (21, 0.43), (3, 1.3)], parent=40)),
    ]
    classes = classes if classes is not None else [(1, "Alle UGT", class_body([40]))]
    blocks = [
        table(ec.CASES, [obj(i, n, case_body(a)) for i, n, a in CASE_RECORDS]),
        table(ec.GROUPS, [obj(1, "LG1", group_body(0, 0)), obj(2, "Verkeer", group_body(1, 1))]),
        table(ec.COMBINATIONS, [obj(i, n, b) for i, n, b in combos]),
        table(ec.CLASSES, [obj(i, n, b) for i, n, b in classes]),
        table(ec.NODES, [obj(5, "K1"), obj(6, "K2")]),
        table(ec.BEAMS, [obj(7, "S1")]),
        table(ec.PLATES, [obj(1, "E1")]),
        table(ec.INTERNAL_EDGES, [obj(4, "leuning")]),
        *extra,
    ]
    counts = {ec.CASES: 4, ec.GROUPS: 2, ec.COMBINATIONS: len(combos), ec.CLASSES: len(classes), ec.NODES: 2,
              ec.BEAMS: 1, ec.PLATES: 1, ec.INTERNAL_EDGES: 1}
    for block in extra:
        progid = next(p for p in CLASS if f"}} {p}".encode("utf-16le") in block[:400])
        counts[progid] = counts.get(progid, 0) + 1
    counts.update(counts_override or {})
    return esa(tmp_path, blocks, counts, stamp)


# --- combinations and classes ---------------------------------------------------------------------

def test_combination_factors_resolve_by_each_cases_own_id(tmp_path):
    m = ec.read_contents(model(tmp_path))
    ugt = next(c for c in m.combinations if c.name == "UGT1")
    assert ugt.kind_name == "Envelope - ultimate"
    assert [(e.case, e.factor) for e in ugt.entries] == [("BG1", 1.3), ("BG6 Perm", 1.3), ("BG6 Var", 0.43), ("BG2", 1.3)]
    assert m.table(ec.COMBINATIONS).status == "read"
    assert m.case_actions == {"BG1": 0, "BG6 Perm": 0, "BG6 Var": 1, "BG2": 0}


def test_a_combination_may_hold_fewer_cases_than_the_model(tmp_path):
    m = ec.read_contents(model(tmp_path))
    bgt = next(c for c in m.combinations if c.name == "BGT1")
    assert bgt.kind_name == "Envelope - serviceability"
    assert [(e.case, e.factor) for e in bgt.entries] == [("BG1", 1.0), ("BG6 Var", 0.3)]


def test_a_combination_scia_made_names_the_one_it_came_from(tmp_path):
    m = ec.read_contents(model(tmp_path))
    child = next(c for c in m.combinations if c.name == "UGT1.1")
    assert child.parent == "UGT1"
    assert next(c for c in m.combinations if c.name == "UGT1").parent is None


@pytest.mark.parametrize("kind, name", [(2, "Linear - ultimate"), (3, "Linear - serviceability"),
                                        (9, "EN-SLS Frequent"), (11, "EN-ULS (STR/GEO) Set C"), (42, "unknown kind 42")])
def test_combination_kinds_are_scias_type_enum(tmp_path, kind, name):
    m = ec.read_contents(model(tmp_path, combos=[(40, "C", combination_body(kind, [(1, 1.35)]))],
                               classes=[(1, "K", class_body([40]))]))
    assert m.combinations[0].kind_name == name
    assert m.combinations[0].entries[0].factor == 1.35


def test_an_entry_with_an_unknown_case_id_keeps_the_combination_by_name_only(tmp_path):
    m = ec.read_contents(model(tmp_path, combos=[(40, "C", combination_body(0, [(1, 1.3), (99, 1.5)]))],
                               classes=[(1, "K", class_body([40]))]))
    assert m.combinations[0].entries is None
    assert m.table(ec.COMBINATIONS).status == "partly read"
    assert any("C" in w and "by name only" in w for w in m.warnings)  # which ones, by name


def test_a_count_mismatch_leaves_that_table_unread_and_the_others_read(tmp_path):
    m = ec.read_contents(model(tmp_path, counts_override={ec.COMBINATIONS: 5}))
    assert m.table(ec.COMBINATIONS).status == "not read"
    assert m.combinations == []
    assert m.table(ec.CASES).status == "read"
    assert m.table(ec.COMBINATIONS).reason == "found 3 records where SCIA counts 5"
    overview.forget()
    answer = overview.model_contents(model(tmp_path, counts_override={ec.COMBINATIONS: 5}), "combinations")
    assert answer["not_read"] == ["combinations: found 3 records where SCIA counts 5"]


def test_result_class_members_and_its_sub_objects_are_not_records(tmp_path):
    m = ec.read_contents(model(tmp_path))
    assert [(r.name, r.members) for r in m.result_classes] == [("Alle UGT", ("UGT1",))]
    assert m.table(ec.CLASSES).found == 1


def test_a_class_member_of_another_type_is_not_guessed(tmp_path):
    body = bytearray(class_body([40], sub_object=False))
    struct.pack_into("<H", body, 7, 0)  # a member that is not a combination: never measured
    m = ec.read_contents(model(tmp_path, classes=[(1, "K", bytes(body))]))
    assert m.result_classes[0].members is None


def test_an_untested_version_gives_names_only(tmp_path):
    m = ec.read_contents(model(tmp_path, stamp="+D_400_25.0.1000.64"))
    assert m.case_actions == {} and m.groups == [("LG1", None, None), ("Verkeer", None, None)]
    assert [c.name for c in m.combinations] == ["UGT1", "BGT1", "UGT1.1"]
    assert all(c.entries is None for c in m.combinations)
    assert m.table(ec.COMBINATIONS).status == "names only"
    assert any("measured on 19.1 and 24.0 only" in w for w in m.warnings)
    overview.forget()  # every part says it, not only the overview
    answer = overview.model_contents(model(tmp_path, stamp="+D_400_25.0.1000.64"), "combinations")
    assert any("measured on 19.1 and 24.0 only" in w for w in answer["warnings"])


def test_a_long_table_header_is_recognised(tmp_path):
    header = utf16("^$CB {1CBCA4DE-355B-40F7-A91D-8EFD26A6404D} DataAddSupport.EP_PointSupportPoint.1")
    assert len("^$CB {1CBCA4DE-355B-40F7-A91D-8EFD26A6404D} DataAddSupport.EP_PointSupportPoint.1") > 80
    assert ec.table_name(header + bytes(8)) == ec.POINT_SUPPORTS


# --- supports and hinges -----------------------------------------------------------------------

def test_point_supports_hinges_and_line_hinges(tmp_path):
    extra = [
        table(ec.POINT_SUPPORTS, [obj(1, "Sn1", point_support_body(5, [RIGID, FREE, (FLEX, 1.23e7), (FLEX, 4.56e5), RIGID, FREE], system=1))]),
        table(ec.HINGES, [obj(1, "H1", hinge_body(7, 2, [RIGID, RIGID, RIGID, FREE, (FLEX, 3.3e4), RIGID]))]),
        table(ec.LINE_HINGES, [obj(1, "LH1", line_hinge_body(1, 1, [RIGID, RIGID, RIGID, (FLEX, 2.2e4)], extent=(0.25, 0.6)))]),
    ]
    m = ec.read_contents(model(tmp_path, extra=extra))
    support = m.point_supports[0]
    assert (support.node, support.system) == ("K1", "LCS of node")
    assert [(f.direction, f.kind, f.stiffness) for f in support.freedoms] == [
        ("X", "rigid", None), ("Y", "free", None), ("Z", "flexible", 1.23e7), ("Rx", "flexible", 4.56e5),
        ("Ry", "rigid", None), ("Rz", "free", None)]
    hinge = m.hinges[0]
    assert (hinge.member, hinge.position) == ("S1", "both")
    assert hinge.freedoms[4].stiffness == 3.3e4
    line_hinge = m.line_hinges[0]
    assert (line_hinge.plate, line_hinge.edge, line_hinge.extent) == ("E1", 2, (0.25, 0.6))
    assert line_hinge.freedoms[3].stiffness == 2.2e4


def test_a_support_in_another_layout_is_kept_by_name(tmp_path):
    extra = [table(ec.POINT_SUPPORTS, [obj(1, "Sn9", point_support_body(5, [], length=500))])]
    m = ec.read_contents(model(tmp_path, extra=extra))
    assert m.point_supports[0].name == "Sn9" and m.point_supports[0].freedoms is None
    assert m.table(ec.POINT_SUPPORTS).status == "partly read"


def test_an_extent_outside_the_measured_case_is_not_read(tmp_path):
    extra = [table(ec.LINE_HINGES, [obj(1, "LH1", line_hinge_body(1, 0, [RIGID] * 4, extent=None))])]
    m = ec.read_contents(model(tmp_path, extra=extra))
    assert m.line_hinges[0].extent is None and m.line_hinges[0].edge == 1


def hinges_at(tmp_path, *bodies):
    extra = [table(ec.LINE_HINGES, [obj(i + 1, f"LH{i + 1}", b) for i, b in enumerate(bodies)])]
    return ec.read_contents(model(tmp_path, extra=extra, counts_override={ec.LINE_HINGES: len(bodies)})).line_hinges


def test_a_position_entered_from_the_end_is_turned_around(tmp_path):
    """Bridge N01's L5: SCIA prints 0..0.48 from the end, i.e. 0.52..1 from the start (it was read as 0..0.48)."""
    h = hinges_at(tmp_path, line_hinge_body(1, 0, [RIGID] * 4, extent=(0.0, 0.48), origin=-1))[0]
    assert h.extent == pytest.approx((0.52, 1.0)) and h.origin == "end" and h.extent_m is None
    h = hinges_at(tmp_path, line_hinge_body(1, 0, [RIGID] * 4, extent=(0.2, 0.7), origin=1))[0]
    assert h.extent == (0.2, 0.7) and h.origin == "begin"


def test_a_position_in_metres_is_read_with_its_origin(tmp_path):
    start, end = hinges_at(tmp_path, line_hinge_body(1, 0, [RIGID] * 4, extent=None, metres=(0.6, 2.2), origin=1),
                           line_hinge_body(1, 1, [RIGID] * 4, extent=None, metres=(1.0, 3.0), origin=-1))
    assert (start.extent, start.extent_m, start.origin) == (None, (0.6, 2.2), "begin")
    assert (end.extent, end.extent_m, end.origin) == (None, (1.0, 3.0), "end")


@pytest.mark.parametrize("damage", ["flags disagree", "unknown origin", "reversed"])
def test_a_position_that_does_not_read_as_measured_is_not_read(tmp_path, damage):
    body = bytearray(line_hinge_body(1, 0, [RIGID] * 4, extent=(0.2, 0.7)))
    if damage == "flags disagree":
        body[131] = 0
    elif damage == "unknown origin":
        struct.pack_into("<i", body, 103, 0)
    else:
        struct.pack_into("<d", body, 137, 0.9)
    h = hinges_at(tmp_path, bytes(body))[0]
    assert h.extent is None and h.extent_m is None


# --- loads ----------------------------------------------------------------------------------------

def test_loads_on_plates_edges_internal_edges_and_free_lines(tmp_path):
    extra = [
        table(ec.PLATE_LOADS, [obj(1, "SF1", plate_load_body(17, 1, 2, -3500.0))]),
        table(ec.EDGE_LOADS, [obj(1, "LF1", edge_load_body(21, 1, 3, 1, -100.0, -300.0, distribution=1)),
                              obj(2, "leuning1", edge_load_body(17, 4, 0, 2, -1000.0, -1000.0, internal=True))]),
        table(ec.FREE_LINE_LOADS, [obj(1, "LL1", free_line_body(1, 0, -111.0, -222.0, distribution=1))]),
    ]
    m = ec.read_contents(model(tmp_path, extra=extra, counts_override={ec.EDGE_LOADS: 2}))
    plate = m.plate_loads[0]
    assert (plate.case, plate.plate, plate.direction, plate.value, plate.system) == ("BG6 Perm", "E1", "Z", -3500.0, "GCS")
    edge, internal = m.edge_loads
    assert (edge.case, edge.plate, edge.edge, edge.direction, edge.distribution, edge.values) == (
        "BG6 Var", "E1", 4, "Y", "trapezoidal", (-100.0, -300.0))
    assert (internal.plate, internal.internal_edge, internal.edge) == ("leuning", True, None)
    line = m.free_line_loads[0]
    assert (line.case, line.direction, line.distribution, line.values) == ("BG1", "X", "trapezoidal", (-111.0, -222.0))


# --- answers --------------------------------------------------------------------------------------

def test_select_cases_names_globs_and_ranges():
    names = ["BG06-1", "BG06-2", "BG06-10", "BG06-18", "BG06-19", "BG07-1"]
    assert overview.select_cases("BG06-2..BG06-18", names) == (["BG06-2", "BG06-10", "BG06-18"], [])
    assert overview.select_cases("BG06-1 t/m BG06-10", names) == (["BG06-1", "BG06-2", "BG06-10"], [])
    assert overview.select_cases("bg07-*, BG06-19", names) == (["BG07-1", "BG06-19"], [])
    assert overview.select_cases(["BG99"], names) == ([], ["BG99"])


def test_combinations_answer_filters_and_leaves_out_scias_own(tmp_path):
    overview.forget()
    path = model(tmp_path)
    answer = overview.model_contents(path, "combinations", kind="UGT", cases="BG6*")
    assert [r["combination"] for r in answer["rows"]] == ["UGT1"]
    assert answer["rows"][0]["factors"] == {"BG6 Perm": 1.3, "BG6 Var": 0.43}
    assert answer["made_by_scia_left_out"] == 1
    bgt = overview.model_contents(path, "combinations", name="BGT1", cases="BG1, BG2")
    assert bgt["rows"][0]["cases_not_in_it"] == ["BG2"]


def test_overview_groups_combinations_by_kind(tmp_path):
    overview.forget()
    answer = overview.model_contents(model(tmp_path))
    assert answer["combinations"] == {"Envelope - ultimate": ["UGT1"], "Envelope - serviceability": ["BGT1"]}
    assert "combinations_made_by_scia" in answer
    assert answer["counts"]["combinations"] == 3


def test_a_large_table_is_cut_with_a_reason(tmp_path, monkeypatch):
    overview.forget()
    monkeypatch.setattr(overview, "MAX_CELLS", 5)
    answer = overview.model_contents(model(tmp_path), "combinations")
    assert [r["combination"] for r in answer["rows"]] == ["UGT1"]
    assert answer["left_out"]["names"] == ["BGT1"]
    assert answer["left_out"]["kinds"] == {"Envelope - serviceability": 1}
    assert answer["count_by_kind"] == {"Envelope - ultimate": 1, "Envelope - serviceability": 1}


def test_every_left_out_combination_is_named(tmp_path, monkeypatch):
    """Bridge N01 left 21 out and named 20: the chat then said a combination was missing."""
    overview.forget()
    monkeypatch.setattr(overview, "MAX_CELLS", 5)
    monkeypatch.setattr(overview, "MAX_LEFT_OUT_NAMES", 1)
    answer = overview.model_contents(model(tmp_path), "combinations")
    assert answer["left_out"]["count"] == 1 and answer["left_out"]["names"] == ["BGT1"]
    assert "names_shown" not in answer["left_out"]
    monkeypatch.setattr(overview, "MAX_CELLS", 0)
    answer = overview.model_contents(model(tmp_path), "combinations")
    assert answer["left_out"]["count"] == 2 and answer["left_out"]["names_shown"] == "the first 1 of 2"


def test_supports_answer_has_units(tmp_path):
    overview.forget()
    extra = [table(ec.POINT_SUPPORTS, [obj(1, "Sn1", point_support_body(5, [FREE, FREE, (FLEX, 2e8), FREE, FREE, FREE]))])]
    answer = overview.model_contents(model(tmp_path, extra=extra), "supports", name="Sn1")
    assert answer["rows"][0]["freedoms"]["Z"] == "200.0 MN/m"


def test_the_answers_say_where_along_the_edge_as_entered(tmp_path):
    overview.forget()
    extra = [
        table(ec.LINE_HINGES, [obj(1, "L5", line_hinge_body(1, 0, [RIGID] * 4, extent=(0.0, 0.48), origin=-1)),
                               obj(2, "L7", line_hinge_body(1, 1, [RIGID] * 4, extent=None, metres=(0.6, 2.7), origin=-1))]),
        table(ec.EDGE_LOADS, [obj(1, "Stootplaat", edge_load_body(1, 1, 1, 2, -29400.0, -29400.0, extent=None,
                                                                   metres=(0.6, 2.7), origin=-1)),
                              obj(2, "heel", edge_load_body(1, 1, 2, 2, -1000.0, -1000.0, extent=(0.0, 1.0), origin=-1))]),
    ]
    path = model(tmp_path, extra=extra, counts_override={ec.LINE_HINGES: 2, ec.EDGE_LOADS: 2})
    rows = {r["line_hinge"]: r for r in overview.model_contents(path, "supports", name="L*")["rows"] if "line_hinge" in r}
    assert rows["L5"]["extent"] == [0.52, 1.0] and rows["L5"]["entered_from"].startswith("end")
    assert rows["L7"]["extent_m"] == [0.6, 2.7] and rows["L7"]["measured_from"] == "end" and "extent" not in rows["L7"]
    loads = {r["load"]: r for r in overview.model_contents(path, "loads", cases="BG1")["rows"]}
    assert loads["Stootplaat"]["extent_m"] == [0.6, 2.7] and loads["Stootplaat"]["measured_from"] == "end"
    assert "extent" not in loads["heel"] and "entered_from" not in loads["heel"]  # the whole edge: nothing to say


def test_unknown_part_is_refused(tmp_path):
    answer = overview.model_contents(model(tmp_path), "everything")
    assert answer["ok"] is False and "parts" in answer


# --- review fixes ---------------------------------------------------------------------------------

def test_the_object_marker_inside_the_table_head_is_skipped(tmp_path):
    """The six marker bytes can occur before the first real object: the walk starts at a real one."""
    progid = ec.CASES
    header = utf16(f"^$C3 {{{CLASS[progid]}}} {progid}")
    block = header + b"\x00\x80\x01\x00\x00\x00" + bytes(12) + obj(0) + obj(1, "BG1", case_body()) + bytes(16)
    assert [o.name for o in ec.objects(block)] == ["BG1"]


def test_cases_that_match_nothing_are_refused_not_answered_empty(tmp_path):
    overview.forget()
    path = model(tmp_path)
    for part in ("combinations", "loads"):
        answer = overview.model_contents(path, part, cases="BG99..BG100")
        assert answer["ok"] is False and answer["unknown_cases"] == ["BG99..BG100"]
        assert "BG1" in answer["cases_in_model"]


def test_the_count_of_scias_own_combinations_left_out_follows_the_filters(tmp_path):
    overview.forget()
    combos = [
        (40, "UGT1", combination_body(0, [(1, 1.3)])),
        (41, "BGT1", combination_body(1, [(1, 1.0)])),
        (42, "UGT1.1", combination_body(0, [(1, 1.3)], parent=40)),
        (43, "BGT1.1", combination_body(1, [(1, 1.0)], parent=41)),
    ]
    path = model(tmp_path, combos=combos, classes=[(1, "K", class_body([40]))])
    assert overview.model_contents(path, "combinations", kind="BGT")["made_by_scia_left_out"] == 1
    assert overview.model_contents(path, "combinations")["made_by_scia_left_out"] == 2
    assert "made_by_scia_left_out" not in overview.model_contents(path, "combinations", include_generated=True)
    only_copy = overview.model_contents(path, "combinations", name="UGT1.1")
    assert only_copy["ok"] is False and "include_generated" in only_copy["problem"]


def test_factors_keep_six_significant_digits(tmp_path):
    overview.forget()
    path = model(tmp_path, combos=[(40, "C", combination_body(0, [(1, 1.23456)]))], classes=[(1, "K", class_body([40]))])
    assert overview.model_contents(path, "combinations")["rows"][0]["factors"] == {"BG1": 1.23456}


def test_two_questions_at_once_read_the_file_once(tmp_path, monkeypatch):
    import threading
    import time

    overview.forget()
    path = model(tmp_path)
    calls = []
    real = ec.read_contents

    def slow(p):
        calls.append(p)
        time.sleep(0.2)
        return real(p)

    monkeypatch.setattr(ec, "read_contents", slow)
    threads = [threading.Thread(target=overview.read, args=(path,)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1


def test_a_filter_the_part_does_not_take_is_said(tmp_path):
    overview.forget()
    path = model(tmp_path)
    answer = overview.model_contents(path, "loads", name="UGT1", cases="BG1")
    assert answer["filters_ignored"]["filters"] == ["name"]
    assert "filters_ignored" not in overview.model_contents(path, "combinations", name="UGT1", cases="BG1")


def test_the_cli_survives_a_name_outside_the_console_code_page(tmp_path, monkeypatch, capsys):
    import io
    import sys

    from llsm.contents import cli

    overview.forget()
    path = model(tmp_path, combos=[(40, "coördinaat ✓", combination_body(0, [(1, 1.3)]))],
                 classes=[(1, "K", class_body([40]))])
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    assert cli.main([str(path), "--part", "combinations"]) == 0
    sys.stdout.flush()
    assert b"co\xf6rdinaat ?" in raw.getvalue()


def test_empty_arguments_from_a_chat_are_no_filter(tmp_path):
    overview.forget()
    path = model(tmp_path)
    answer = overview.model_contents(path, "combinations", name="", kind=" ", cases="")
    assert answer["ok"] is True and [r["combination"] for r in answer["rows"]] == ["UGT1", "BGT1"]
    assert "filters_ignored" not in overview.model_contents(path, "overview", name="", cases=[])


def test_scias_generated_loads_are_counted_not_called_names_only(tmp_path):
    overview.forget()
    path = model(tmp_path, extra=[table(ec.GENERATED_LOADS, [obj(1, "GF1", bytes(40))])])
    answer = overview.model_contents(path)
    assert answer["counts"]["loads generated by SCIA"] == 1
    assert not any("generated" in note for note in answer.get("names_only", []))
