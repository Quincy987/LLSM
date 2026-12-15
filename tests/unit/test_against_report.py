"""The check of LLSM's reading against SCIA's printed report, on small PDFs drawn here the way SCIA draws its
tables (grey header cells, white body cells, the header repeated on every page). No real report needed."""
from __future__ import annotations

import pytest

pymupdf = pytest.importorskip("pymupdf")

from llsm.scia import esa_contents as ec  # noqa: E402
from llsm.verify.against_report import compare, render  # noqa: E402
from llsm.verify.scia_report_pdf import parse_number, read_report  # noqa: E402

GREY, WHITE = (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)
LINE = 10.0


def _height(cells: list[list[str]]) -> float:
    return max(len(c) for c in cells) * LINE + 2


def _cells(page, x0: float, y: float, widths, cells, fill) -> float:
    h = _height(cells)
    x = x0
    for w, lines in zip(widths, cells):
        page.draw_rect(pymupdf.Rect(x, y, x + w, y + h), color=None, fill=fill)
        for i, text in enumerate(lines):
            page.insert_text((x + 2, y + 8 + i * LINE), text, fontsize=7)
        x += w
    return y + h


def table(page, y: float, widths, header, rows, x0: float = 28.3) -> float:
    """header: per column its lines; rows: per row per column its lines."""
    y = _cells(page, x0, y, widths, header, GREY)
    for row in rows:
        y = _cells(page, x0, y, widths, row, WHITE)
    return y


def heading(page, y: float, text: str) -> float:
    page.insert_text((28.3, y + 9), text, fontsize=10)
    return y + 16


COMBI_HEADER = [["Naam"], ["Omschrijving"], ["Type"], ["Belastingsgevallen"], ["Coëff.", "[-]"]]
COMBI_W = (110, 110, 70, 120, 40)
CASES_HEADER = [["Naam"], ["Omschrijving", "Spec"], ["Actie type", "Belastingtype"], ["Lastgroep"]]
CASES_W = (40, 90, 70, 50)


def write_report(path, factor_bg2: str = "1,500", with_classes: bool = True) -> None:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    y = heading(p1, 30, "5.1. Overzicht belastingsgevallen")
    y = table(p1, y, CASES_W, CASES_HEADER, [
        [["BG1"], ["Eigen gewicht"], ["Permanent"], ["LG1"]],
        [[], [], ["Eigen gewicht"], []],
        [["BG2"], ["Verkeer op het", "brugdek"], ["Variabel"], ["LG2"]],
        [[], ["Standaard"], ["Statisch"], []],
    ])
    y = heading(p1, y + 10, "5.4. Combinaties")
    table(p1, y, COMBI_W, COMBI_HEADER, [
        [["UGT 6.10a lange", "naam"], ["Omschrijving"], ["Omhullend - UGT"], ["BG1 - Eigen gewicht"], ["1,350"]],
        [[], [], [], ["BG2 - Verkeer op het"], [factor_bg2]],
    ])
    # The table goes on over the next page: header again, and the case text of the last row goes on first.
    p2 = doc.new_page(width=595, height=842)
    y = table(p2, 30, COMBI_W, COMBI_HEADER, [
        [[], [], [], ["brugdek"], []],
        [["BGT kar"], [], ["Omhullend - BGT"], ["BG1 - Eigen gewicht"], ["1,000"]],
        [[], [], [], ["BG2 - Verkeer op het brugdek"], ["0,800"]],
    ])
    if with_classes:
        y = heading(p2, y + 10, "5.5. Resultaatklasses")
        table(p2, y, (80, 200), [["Naam"], ["Lijst"]], [
            [["Alle"], ["UGT 6.10a lange naam - Omhullend - UGT"]],
            [[], ["BGT kar - Omhullend - BGT"]],
        ])
    doc.save(str(path))
    doc.close()


def contents(factor_bg2: float = 1.5) -> ec.ModelContents:
    E = ec.Entry
    return ec.ModelContents(
        saved_by=None, cases={1: "BG1", 2: "BG2"}, case_actions={"BG1": 0, "BG2": 1}, groups=[],
        combinations=[
            ec.Combination("UGT 6.10a lange naam", 0, (E("BG1", 1.35), E("BG2", factor_bg2))),
            ec.Combination("BGT kar", 1, (E("BG1", 1.0), E("BG2", 0.8))),
            ec.Combination("BGT kar.1", 1, (E("BG1", 1.0), E("BG2", 0.8)), parent="BGT kar"),
        ],
        nonlinear=[], result_classes=[ec.ResultClass("Alle", ("UGT 6.10a lange naam", "BGT kar"))],
        point_supports=[], hinges=[], line_hinges=[], plate_loads=[], edge_loads=[], free_line_loads=[],
        point_moments=[], generated_loads=0,
    )


def test_numbers_as_scia_prints_them():
    assert parse_number("1,350").value == pytest.approx(1.35)
    assert parse_number("1,350").tolerance == pytest.approx(0.0005)
    assert parse_number("-2,40").value == pytest.approx(-2.4)
    assert parse_number("1,0000e+01").value == pytest.approx(10.0)
    assert parse_number("1,0000e+01").tolerance == pytest.approx(0.0005)
    assert parse_number("0.480").value == pytest.approx(0.48)
    assert parse_number("Vrij") is None and parse_number("") is None


def test_tables_over_two_pages_with_wrapped_text_read_as_records(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf)
    report = read_report(pdf)
    combis = [s for s in report.of_kind("combinations") if s.records]
    assert len(combis) == 1 and combis[0].pages == [1, 2]
    names = [r.get(combis[0].label("Naam")) for r in combis[0].records]
    assert names == ["UGT 6.10a lange naam", "BGT kar"]  # the name wrapped inside its cell
    first = combis[0].records[0]
    case = combis[0].label("Belastingsgevallen")
    # The row broken over the page is one row again, its text whole.
    assert [row[case.column] for row in first.rows] == ["BG1 - Eigen gewicht", "BG2 - Verkeer op het brugdek"]
    cases = [s for s in report.of_kind("cases") if s.records][0]
    assert cases.sub_rows == 2 and len(cases.records) == 2
    assert cases.records[1].get(cases.label("Omschrijving")) == "Verkeer op het brugdek"
    assert cases.records[1].get(cases.label("Belastingtype")) == "Statisch"


def test_agreeing_tables_pass(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf)
    result = compare(contents(), read_report(pdf), ["combinations", "result_classes", "cases"])
    by = {t.part: t for t in result.tables}
    assert by["combinations"].passed
    assert by["combinations"].extra == {"factors_compared": 4, "factors_equal": 4}
    assert (by["combinations"].report_rows, by["combinations"].llsm_rows) == (2, 2)  # SCIA's ".1" copy left out
    assert by["result_classes"].passed and by["cases"].passed
    assert result.passed
    assert "PASS" in render(result)


def test_a_changed_factor_is_a_difference_and_fails(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf, factor_bg2="1,500")
    result = compare(contents(factor_bg2=1.45), read_report(pdf), ["combinations"])
    t = result.tables[0]
    assert not t.passed and not result.passed
    assert t.extra == {"factors_compared": 4, "factors_equal": 3}
    assert t.different == ["UGT 6.10a lange naam: factor of BG2: report 1,500, LLSM 1.45"]


def test_a_value_within_the_printed_rounding_is_equal(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf, factor_bg2="1,500")
    assert compare(contents(factor_bg2=1.5004), read_report(pdf), ["combinations"]).passed
    assert not compare(contents(factor_bg2=1.5006), read_report(pdf), ["combinations"]).passed


def test_a_table_missing_from_the_report_is_not_compared_and_fails_when_asked(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf, with_classes=False)
    report = read_report(pdf)
    asked = compare(contents(), report, ["combinations", "result_classes"])
    classes = {t.part: t for t in asked.tables}["result_classes"]
    assert classes.status == "not compared" and not classes.passed and not asked.passed
    assert "NOT COMPARED" in render(asked)
    assert compare(contents(), report, ["combinations"]).passed  # not asked: no failure


def test_a_part_with_nothing_to_compare_never_passes(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf)
    bare = contents()
    bare.combinations = [ec.Combination(c.name, None, None) for c in bare.combinations if c.parent is None]
    t = compare(bare, read_report(pdf), ["combinations"]).tables[0]
    assert t.status == "not compared" and not t.passed


def test_a_line_hinge_measured_from_the_end_is_turned_around(tmp_path):
    pdf = tmp_path / "r.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = heading(page, 30, "4.6. Scharnieren op 2D-elementranden")
    table(page, y, (30, 50, 25, 35, 50, 35, 45, 35), [
        ["Naam"], ["2D-element"], ["Rand"], ["ux", "uy", "uz"], ["Stijf - ux", "[MN/m2]", "Stijf - uy", "[MN/m2]",
                                                                 "Stijf - uz", "[MN/m2]"],
        ["phix", "phiy", "phiz"], ["Coör", "Oors"], ["Pos x1", "Pos x2"]], [
        [["L5"], ["Dek"], ["6"], ["Verend"], ["1,0000e+01"], ["Vrij"], ["Rela"], ["0.000"]],
        [[], [], [], ["Vast"], [], [], ["Vanaf einde"], ["0.480"]],
        [[], [], [], ["Vast"], [], [], [], []],
    ])
    doc.save(str(tmp_path / "h.pdf"))
    doc.close()
    F = ec.Freedom
    free = (F("ux", "flexible", 1e7), F("uy", "rigid", None), F("uz", "rigid", None), F("fix", "free", None))
    m = contents()
    m.line_hinges = [ec.LineHinge("L5", "Dek", 6, free, (0.52, 1.0))]
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert t.passed, t.different
    m.line_hinges = [ec.LineHinge("L5", "Dek", 6, free, (0.0, 0.48))]  # the stored numbers, origin ignored
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert not t.passed and "x1: report 0.52" in t.different[0]


def write_hinge_table(path, coordinate: str, origin: str, x1: str, x2: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = heading(page, 30, "4.6. Scharnieren op 2D-elementranden")
    table(page, y, (30, 50, 25, 35, 50, 35, 45, 35), [
        ["Naam"], ["2D-element"], ["Rand"], ["ux", "uy", "uz"], ["Stijf - ux", "[MN/m2]", "Stijf - uy", "[MN/m2]",
                                                                 "Stijf - uz", "[MN/m2]"],
        ["phix", "phiy", "phiz"], ["Coör", "Oors"], ["Pos x1", "Pos x2"]], [
        [["L7"], ["Dek"], ["2"], ["Vast"], [], ["Vrij"], [coordinate], [x1]],
        [[], [], [], ["Vast"], [], [], [origin], [x2]],
        [[], [], [], ["Vast"], [], [], [], []],
    ])
    doc.save(str(path))
    doc.close()


RIGID3 = (ec.Freedom("ux", "rigid", None), ec.Freedom("uy", "rigid", None), ec.Freedom("uz", "rigid", None),
          ec.Freedom("fix", "free", None))


def test_a_position_in_metres_and_its_origin_are_compared(tmp_path):
    write_hinge_table(tmp_path / "h.pdf", "Abso", "Vanaf einde", "0,600", "2,700")
    m = contents()
    m.line_hinges = [ec.LineHinge("L7", "Dek", 2, RIGID3, None, origin="end", extent_m=(0.6, 2.7))]
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert t.passed, t.different
    assert t.values_compared == 9  # 2D member, edge, 4 freedoms, origin, x1, x2
    m.line_hinges = [ec.LineHinge("L7", "Dek", 2, RIGID3, None, origin="begin", extent_m=(0.6, 2.7))]
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert not t.passed and "origin: report 'end', LLSM 'begin'" in t.different[0]
    m.line_hinges = [ec.LineHinge("L7", "Dek", 2, RIGID3, None, origin="end", extent_m=(0.6, 2.75))]
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert not t.passed and "x2: report 2.7 m, LLSM 2.75 m" in t.different[0]
    m.line_hinges = [ec.LineHinge("L7", "Dek", 2, RIGID3, (0.1, 0.45), origin="end")]
    t = compare(m, read_report(tmp_path / "h.pdf"), ["line_hinges"]).tables[0]
    assert not t.passed and "coordinate definition: report absolute, LLSM relative" in t.different[0]


def write_plate_loads(path, value: str = "-2,40", with_value_column: bool = True) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = heading(page, 30, "5.1. Overzicht belastingsgevallen")
    y = table(page, y, CASES_W, CASES_HEADER, [[["BG1"], ["Eigen"], ["Permanent"], ["LG1"]],
                                               [[], [], ["Standaard"], []]])
    y = heading(page, y + 10, "5.2.1.1. Vlaklast")
    header = [["Rich"], ["Type"], ["Waarde", "[kN/m2]"], ["2D-element"], ["Belastingsgeval"], ["Systeem"]]
    rows = [[["Z"], ["Kracht"], [value], ["Dek"], ["BG1 - Eigen"], ["GCS"]],
            [["Z"], ["Kracht"], ["-1,00"], ["Dek"], ["BG1 - Eigen"], ["GCS"]]]
    widths = (30, 40, 50, 50, 120, 40)
    if not with_value_column:
        header, rows, widths = header[:2] + header[3:], [r[:2] + r[3:] for r in rows], widths[:2] + widths[3:]
    table(page, y, widths, header, rows)
    doc.save(str(path))
    doc.close()


def with_plate_loads(*values: float) -> ec.ModelContents:
    m = contents()
    m.plate_loads = [ec.PlateLoad(f"V{i}", "BG1", "Dek", "Z", v, "GCS") for i, v in enumerate(values)]
    return m


def test_loads_without_a_name_pair_on_their_values(tmp_path):
    write_plate_loads(tmp_path / "p.pdf")
    t = compare(with_plate_loads(-1000.0, -2400.0), read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert t.passed and (t.matched, t.equal, t.values_compared) == (2, 2, 8)
    t = compare(with_plate_loads(-1000.0, -2500.0), read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert not t.passed and (t.matched, t.equal) == (2, 1)
    assert "value: report -2,40 kN/m2, LLSM -2.5 kN/m2" in t.different[0]
    t = compare(with_plate_loads(-1000.0), read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert not t.passed and len(t.only_report) == 1


def test_a_missing_column_the_part_needs_is_not_compared(tmp_path):
    write_plate_loads(tmp_path / "p.pdf", with_value_column=False)
    t = compare(with_plate_loads(-1000.0, -2400.0), read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert t.status == "not compared" and not t.passed and "no column 'Waarde'" in t.reason


def test_a_printed_value_that_is_no_number_is_a_difference(tmp_path):
    write_plate_loads(tmp_path / "p.pdf", value="-2,4O")  # a letter O: what a bad print gives
    t = compare(with_plate_loads(-1000.0, -2400.0), read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert not t.passed and any("'-2,4O' is not a number" in d for d in t.different)


def test_a_value_llsm_does_not_have_is_said_and_never_counted_equal(tmp_path):
    write_plate_loads(tmp_path / "p.pdf")
    m = contents()
    m.plate_loads = [ec.PlateLoad(f"V{i}", "BG1", None, None, None, None) for i in range(2)]
    t = compare(m, read_report(tmp_path / "p.pdf"), ["plate_loads"]).tables[0]
    assert t.status == "not compared" and (t.equal, t.values_compared) == (0, 0)
    assert t.rows_without_values == 2
    assert any("value: not read by LLSM for 2" in n for n in t.not_read_by_llsm)


def test_a_name_llsm_reads_twice_is_a_difference(tmp_path):
    pdf = tmp_path / "r.pdf"
    write_report(pdf)
    m = contents()
    m.result_classes = m.result_classes * 2
    t = compare(m, read_report(pdf), ["result_classes"]).tables[0]
    assert t.llsm_rows == 2 and not t.passed and t.different == ["names LLSM reads twice: Alle"]
