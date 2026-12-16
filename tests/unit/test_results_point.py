"""Results per load case at a point: the rows, the point, the key, and what is refused.

The export fragment is a real one: the demo deck calculated per case with an Envelope of the same cases
(tests/unit/data/results_point_deck.xml, cut from phase0/results_point/work/deck_key.results.xml;
docs/verify/results-at-point.md).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from llsm.results import combine
from llsm.results.point import GUI_STEP, PointRequest, answer, check, results_at_point
from llsm.results.rows import per_member_2d, read_rows
from llsm.scia import esa_contents as ec
from llsm.scia import esa_file as ef
from llsm.scia.esa_xml import RunResult
from llsm.scia.xmlio import parse_xmlio

DATA = Path(__file__).parent / "data" / "results_point_deck.xml"
MEMBERS = {"C1": ((0.0, 0.0, -1.0), (0.0, 0.0, 0.0)), "C2": ((6.0, 0.0, -1.0), (6.0, 0.0, 0.0)),
           "C3": ((6.0, 4.0, -1.0), (6.0, 4.0, 0.0)), "C4": ((0.0, 4.0, -1.0), (0.0, 4.0, 0.0))}
CASES = ["BG1", "LLSM-ML TS L1A 02"]
SAVED_BY = "+D_344_24.0.3015.64"
E = ec.Entry


@pytest.fixture(scope="module")
def rows():
    return read_rows(parse_xmlio(DATA), MEMBERS)


# --- the rows ----------------------------------------------------------------------------------------------

def test_rows_are_placed_and_in_kn(rows):
    head = [r for r in rows if r.case == "BG1" and r.member == "C2" and r.where == "dx 1 m"]
    assert len(head) == 1 and head[0].point == (6.0, 0.0, 0.0)
    assert head[0].values["N"] == pytest.approx(-44.145) and head[0].units["N"] == "kN"
    assert head[0].units["M_y"] == "kNm"
    plate = [r for r in rows if r.case == "BG1" and r.kind == "2D" and r.point == (6.0, 0.0, 0.0)]
    assert plate[0].where == "Element: 24; Knoop: 2" and plate[0].units["m_x"] == "kNm/m"
    assert plate[0].units["v_x"] == "kN/m" and plate[0].values["m_x"] == pytest.approx(-101.050796875)


def test_the_document_prints_only_extremes_of_the_plate(rows):
    assert per_member_2d(rows) == {"D1": 7}  # at most 7 rows per case for a plate of hundreds of elements


def test_rows_of_other_result_classes_are_no_case(rows):
    """The envelope class prints rows at (1, 0.25, 0), where no case does: that is no answer for a case."""
    out = answer(rows, (1.0, 0.25, 0.0), CASES)
    assert "places" not in out and out["printed_2d_rows_per_case"] == {"D1": 7}
    assert out["nearest_row"]["distance_m"] > 0


def test_a_node_under_another_element_label_is_named_not_merged():
    from llsm.results.rows import Row
    a = Row("2D", "D1", "Element: 1; Knoop: 5", (1.0, 1.0, 0.0), "A", "A/1", {"m_x": 1.0}, {"m_x": "kNm/m"})
    b = Row("2D", "D1", "Element: 2; Knoop: 5", (1.0, 1.0, 0.0), "B", "B/1", {"m_x": 2.0}, {"m_x": "kNm/m"})
    out = answer([a, b], (1.0, 1.0, 0.0), ["A", "B"])
    first = next(p for p in out["places"] if p["where"] == "Element: 1; Knoop: 5")
    assert first["cases_without_a_row"] == ["B"]
    assert first["printed_here_under_another_label"] == {"B": ["Element: 2; Knoop: 5"]}


# --- the point ---------------------------------------------------------------------------------------------

def test_a_corner_gives_the_column_end_and_the_plate_node_per_case(rows):
    out = answer(rows, (6.0, 0.0, 0.0), CASES)
    places = {(p["kind"], p["member"]): p for p in out["places"]}
    assert set(places) == {("1D", "C2"), ("2D", "D1")}
    column = places[("1D", "C2")]
    assert column["distance_m"] == 0 and column["cases_without_a_row"] == []
    assert column["per_case"]["BG1"]["N [kN]"] == pytest.approx(-44.145)


def test_a_point_without_a_row_names_the_nearest_and_what_is_printed(rows):
    out = answer(rows, (3.0, 2.0, 0.0), CASES)
    assert "places" not in out
    assert out["nearest_row"]["distance_m"] > 1.0
    assert out["printed_2d_rows_per_case"] == {"D1": 7}


# --- the key -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, terms", [
    ("1.2*BG1 + 1.5*LLSM-ML TS L1A 02", (("BG1", 1.2), ("LLSM-ML TS L1A 02", 1.5))),
    ("1,35 x BG1 + BG06-3", (("BG1", 1.35), ("BG06-3", 1.0))),
    ("0.7·BG06-1 + 0.7·BG06-2", (("BG06-1", 0.7), ("BG06-2", 0.7))),
])
def test_a_key_is_read(text, terms):
    assert combine.parse_key(text).terms == terms


def test_a_key_with_a_case_twice_or_without_spaces_is_refused():
    with pytest.raises(ValueError):
        combine.parse_key("1.2*BG1 + 1.5*BG1")
    with pytest.raises(ValueError, match="a space on each side"):
        combine.parse_key("1.2*BG1+1.5*BG2")


def test_the_key_summed_equals_scias_own_envelope_rows(rows):
    """At the column end and the plate node (6, 0, 0) SCIA printed LLSM-ENV rows; 1.2 BG1 + 1.5 L1A 02 gives them."""
    key = combine.parse_key("1.2*BG1 + 1.5*LLSM-ML TS L1A 02")
    for member, where, scia in (("C2", "dx 1 m", "LLSM-ENV/3"), ("D1", "Element: 24; Knoop: 2", "LLSM-ENV/1")):
        per_case = {r.case: r.values for r in rows if r.member == member and r.where == where and r.case in CASES}
        summed, missing = combine.total(key, per_case)
        printed = next(r for r in rows if r.case == "K-ENV" and r.member == member and r.where == where
                       and r.load == scia)
        assert missing == []
        for q, v in printed.values.items():
            assert summed[q] == pytest.approx(v, abs=5e-5), (member, q)  # kN, kNm, kN/m: 0.05 N


def test_a_case_without_a_row_gives_no_sum():
    summed, missing = combine.total(combine.parse_key("BG1 + X"), {"BG1": {"N": 1.0}})
    assert summed is None and missing == ["X"]


COMBINATIONS = [
    ec.Combination("ENV", 0, (E("BG1", 1.2), E("LLSM-ML TS L1A 02", 1.5))),
    ec.Combination("LIN", 2, (E("BG1", 1.35), E("LLSM-ML TS L1A 02", 1.5))),
    ec.Combination("EN-UGT", 4, (E("BG1", 1.0),)),
]
NAMES = {"BG1", "LLSM-ML TS L1A 02", "BG2"}


def test_an_envelope_without_a_key_is_refused_with_its_cases():
    p = combine.plan(None, "ENV", COMBINATIONS, NAMES)
    assert p.key is None and "an envelope is not a sum" in p.problems[0] and "BG1 x 1.2" in p.problems[0]


def test_a_linear_combination_is_summed_whole():
    p = combine.plan(None, "LIN", COMBINATIONS, NAMES)
    assert not p.problems and p.key.terms == (("BG1", 1.35), ("LLSM-ML TS L1A 02", 1.5))
    assert p.source == "linear combination LIN"


@pytest.mark.parametrize("key, combination, expected", [
    ("BG1 + BG2", "ENV", "the key holds cases ENV does not: BG2"),
    (None, "EN-UGT", "SCIA applies its own factors"),
    ("1*NOPE", None, "load cases the model does not have: NOPE"),
    (None, "MISSING", "no combination named 'MISSING'"),
])
def test_refused_sums(key, combination, expected):
    p = combine.plan(key, combination, COMBINATIONS, NAMES)
    assert p.key is None and any(expected in x for x in p.problems), p.problems


def test_a_key_factor_other_than_the_combinations_is_said():
    p = combine.plan("1.35*BG1", "ENV", COMBINATIONS, NAMES)
    assert p.key.terms == (("BG1", 1.35),) and "BG1: the key's factor 1.35 is used; ENV has 1.2" in p.notes


# --- the whole request, SCIA stood in ------------------------------------------------------------------------

def contents(saved_by=SAVED_BY):
    return ec.ModelContents(saved_by, {1: "BG1", 2: "LLSM-ML TS L1A 02"}, {}, [], COMBINATIONS, [], [], [], [], [],
                            [], [], [], [], 0, members=[ef.Member(n, i + 1, *ends) for i, (n, ends) in
                                                         enumerate(MEMBERS.items())])


def run_with(export_text: str | None, log: str = "", calls: list | None = None):
    def runner(source, folder, calc, switches, timeout):
        out = next(s[2:] for s in switches if s.startswith("-x"))
        if calls is not None:
            calls.append(calc)
        if export_text is not None:
            Path(out).write_text(export_text, encoding="utf-8")
            return RunResult(0, "Succeeded", 1.0, "", log)
        return RunResult(9, "Error while creating XML outputs", 1.0, "", log)
    return runner


def test_a_place_without_every_case_is_warned(tmp_path):
    model = tmp_path / "deck.esa"
    model.write_bytes(b"x")
    text = DATA.read_text(encoding="utf-8")
    # L1A 02's plate table taken out: the plate node at (6, 0, 0) then has a row for BG1 only
    tables = list(re.finditer(r'(?s)<container [^>]*>\s*<table [^>]*name="([^"]+)"[^>]*>.*?</table>\s*</container>', text))
    selection, cut = None, None
    for m in tables:
        if m.group(1).startswith("Resultaatklasses - "):
            selection = m.group(1).split(" - ", 1)[1]
        elif selection == "LLSM-ML TS L1A 02" and m.group(1) == "Interne 2D-krachten basis":
            cut = m
    text = text[:cut.start()] + text[cut.end():]
    r = results_at_point(model, PointRequest(6.0, 0.0, 0.0, cases=tuple(CASES)), runner=run_with(text),
                         reader=lambda p: contents())
    assert r["ok"]
    plate = next(p for p in r["places"] if p["member"] == "D1")
    assert plate["cases_without_a_row"] == ["LLSM-ML TS L1A 02"]
    assert any(w.startswith("D1 Element: 24; Knoop: 2: SCIA printed no row for LLSM-ML TS L1A 02") for w in r["warnings"])


def test_a_request_answers_per_case_and_sums_the_key(tmp_path):
    model = tmp_path / "deck.esa"
    model.write_bytes(b"x")
    r = results_at_point(model, PointRequest(6.0, 0.0, 0.0, key="1.2*BG1 + 1.5*LLSM-ML TS L1A 02"),
                         runner=run_with(DATA.read_text(encoding="utf-8")), reader=lambda p: contents())
    assert r["ok"], r["problems"]
    column = next(p for p in r["places"] if p["member"] == "C2")
    assert column["key"]["sum"]["N [kN]"] == pytest.approx(-75.692, abs=1e-3)
    assert set(column["per_case"]) == set(CASES)


def test_no_document_and_no_row_are_said_with_the_step(tmp_path):
    model = tmp_path / "n01.esa"
    model.write_bytes(b"x")
    calls = []
    r = results_at_point(model, PointRequest(6.0, 0.0, 0.0, cases=("BG1",)),
                         runner=run_with(None, "n01.esa  - standaard document wordt gemist", calls),
                         reader=lambda p: contents())
    assert not r["ok"] and "has no XML document" in r["problems"][0] and GUI_STEP in r["problems"][0]
    assert calls == ["NONE"]  # said before any calculation
    r = results_at_point(model, PointRequest(3.0, 2.0, 0.0, cases=("BG1",)),
                         runner=run_with(DATA.read_text(encoding="utf-8")), reader=lambda p: contents())
    assert not r["ok"] and "SCIA printed no row at this point" in r["problems"][0] and "6 for D1" in r["problems"][0]


@pytest.mark.parametrize("request_, model, expected", [
    (PointRequest(float("nan"), 0, 0), {}, "not a number"),
    (PointRequest(6000, 0, 0), {}, "in metres"),
    (PointRequest(0, 0, 0, cases=("NOPE",)), {}, "no load case named NOPE"),
    (PointRequest(0, 0, 0, combination="ENV"), {}, "an envelope is not a sum"),
    (PointRequest(0, 0, 0), {"saved_by": "+D_344_17.1.1.1"}, "untested SCIA"),
])
def test_refused_before_scia_runs(request_, model, expected):
    result, ready = check(Path("m.esa"), request_, reader=lambda p: contents(**model))
    assert ready is None and any(expected in x for x in result["problems"]), result["problems"]


def test_the_cases_calculated_are_the_keys_else_all():
    _, ready = check(Path("m.esa"), PointRequest(0, 0, 0, key="BG1"), reader=lambda p: contents())
    assert ready["cases"] == ["BG1"]
    _, ready = check(Path("m.esa"), PointRequest(0, 0, 0), reader=lambda p: contents())
    assert ready["cases"] == ["BG1", "LLSM-ML TS L1A 02"]
