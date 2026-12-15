"""read_contents on files with known contents and on real models. Read-only: no SCIA, no licence.

Needs LLSM_LIVE=1. The fixtures are written by SCIA 24's batch tool with known values
(phase0/reader/kinds_fixture.py, objects_fixture_each.py, variation_fixture.py, variation2_fixture.py; they need
SCIA) into LLSM_LIVE_CONTENTS_FIXTURES (default phase0/reader/work). The real models are engineers' files that
are not in the repository; each test skips when its file is missing. docs/verify/model-contents.md.
"""
import os
from pathlib import Path

import pytest

from llsm.scia.esa_contents import COMBINATIONS, read_contents
from llsm.scia.esa_file import read_esa, read_loads

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(os.environ.get("LLSM_LIVE_CONTENTS_FIXTURES", ROOT / "phase0" / "reader" / "work"))
BRIDGE = Path(r"C:\Development\LLSM\phase0\xml_route\work\geert_brug_n01\model_ontwerpwijzigingv3.esa")
LBG = Path(r"C:\Development\Viktor\LBG_N1c_c0.1_kademuur (+1,94)_gem eindfase.esa")
HOUTMAN = Path(r"C:\Development\Viktor\Houtmanskade\Houtmankade (+1.0) eindfase-laag.esa")

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to read the test models")


def need(path: Path) -> Path:
    if not path.is_file():
        pytest.skip(f"{path} is not on this machine")
    return path


def freedoms(item):
    return [(f.direction, f.kind, f.stiffness) for f in item.freedoms]


def test_every_combination_type_reads_back_as_written():
    m = read_contents(need(FIXTURES / "kinds_fixture.esa"))
    cases = ["BG1", "LLSM-ML TS L1A 01", "LLSM-ML TS L1A 02"]
    by_name = {c.name: c for c in m.combinations}
    for kind in range(12):
        c = by_name[f"LLSM-K{kind}"]
        assert c.kind == kind
        assert [e.case for e in c.entries] == cases
        assert [e.factor for e in c.entries] == pytest.approx([1.35 + kind / 100, 0.5 + kind / 1000, 0.25])
    for kind in range(4):  # SCIA adds a copy of the envelope and linear ones
        assert by_name[f"LLSM-K{kind}.1"].parent == f"LLSM-K{kind}"
    assert next(r for r in m.result_classes if r.name == "LLSM-class").members == ("LLSM-K2", "LLSM-K3")


def test_supports_hinges_and_loads_read_back_as_written():
    m = read_contents(need(FIXTURES / "objects_fixture.esa"))
    ps = {s.name: s for s in m.point_supports}
    assert (ps["LLSM-PS1"].node, ps["LLSM-PS1"].system) == ("P1", "GCS")
    assert freedoms(ps["LLSM-PS1"]) == [("X", "rigid", None), ("Y", "free", None), ("Z", "flexible", 12_300_000),
                                        ("Rx", "flexible", 456_000), ("Ry", "rigid", None), ("Rz", "free", None)]
    hinges = {h.name: h for h in m.hinges}
    assert (hinges["LLSM-H1"].member, hinges["LLSM-H1"].position) == ("C1", "begin")
    assert (hinges["LLSM-H2"].position, hinges["LLSM-H3"].position) == ("end", "both")
    assert freedoms(hinges["LLSM-H2"])[1] == ("uy", "flexible", 1_100_000)
    lh = m.line_hinges[0]
    assert (lh.plate, lh.edge, lh.extent, lh.freedoms[3].stiffness) == ("D1", 2, (0.0, 1.0), 22_000)
    sf = m.plate_loads[0]
    assert (sf.case, sf.plate, sf.direction, sf.value, sf.system) == ("BG1", "D1", "Z", -3500, "GCS")
    lf = m.edge_loads[0]
    assert (lf.case, lf.edge, lf.direction, lf.distribution, lf.values) == ("LLSM-ML TS L1A 01", 3, "Z", "uniform", (-1250, -1250))
    ll = m.free_line_loads[0]
    assert (ll.case, ll.direction, ll.values) == ("BG1", "Z", (-2000, -2000))


def test_the_varied_fields_read_back_as_written():
    m = read_contents(need(FIXTURES / "variation_fixture.esa"))
    ps = next(s for s in m.point_supports if s.name == "LLSM-PS3")
    assert ps.system == "LCS of node"
    assert freedoms(ps)[0] == ("X", "flexible", 1111) and freedoms(ps)[5] == ("Rz", "flexible", 2222)
    lh = m.line_hinges[0]
    assert (lh.edge, lh.extent, freedoms(lh)[1]) == (3, (0.25, 0.6), ("uy", "flexible", 3333))
    sf = m.plate_loads[0]
    assert (sf.direction, sf.value, sf.system, sf.case) == ("X", 1234, "LCS", "LLSM-ML TS L1A 01")
    lf = m.edge_loads[0]
    assert (lf.edge, lf.direction, lf.distribution, lf.values, lf.extent) == (4, "Y", "trapezoidal", (-100, -300), (0.2, 0.7))
    ll = m.free_line_loads[0]
    assert (ll.direction, ll.distribution, ll.values) == ("X", "trapezoidal", (-111, -222))
    absolute = read_contents(need(FIXTURES / "variation2_fixture.esa"))
    lf3 = next(x for x in absolute.edge_loads if x.name == "LLSM-LF3")
    lh3 = next(x for x in absolute.line_hinges if x.name == "LLSM-LH3")
    assert (lf3.extent, lf3.extent_m, lf3.origin) == (None, (0.5, 2.5), "end")
    assert (lh3.extent, lh3.extent_m, lh3.origin) == (None, (1.0, 3.0), "end")


def test_positions_from_the_end_and_in_metres_read_back_as_written():
    """phase0/reader/variation3_fixture.py: relative from the end 0.2..0.7 is 0.3..0.8 from the start; metres from
    the start and from the end as written."""
    m = read_contents(need(FIXTURES / "variation3_fixture.esa"))
    hinges = {h.name: h for h in m.line_hinges}
    loads = {e.name: e for e in m.edge_loads}
    for item in (hinges["LLSM-LH4"], loads["LLSM-LF4"]):
        assert item.extent == pytest.approx((0.3, 0.8)) and item.origin == "end" and item.extent_m is None
    assert (hinges["LLSM-LH5"].extent_m, hinges["LLSM-LH5"].origin) == ((0.6, 2.2), "begin")
    assert (hinges["LLSM-LH6"].extent_m, hinges["LLSM-LH6"].origin) == ((1.0, 3.0), "end")
    assert (loads["LLSM-LF5"].extent_m, loads["LLSM-LF5"].origin) == ((0.4, 1.9), "begin")
    assert (loads["LLSM-LF6"].extent_m, loads["LLSM-LF6"].origin) == ((0.5, 2.5), "end")


def test_the_bridge_model_reads_whole():
    m = read_contents(need(BRIDGE))
    counts = {t.label: (t.status, t.found) for t in m.tables if t.status != "absent"}
    assert counts["combinations"] == ("read", 68) and counts["result classes"] == ("read", 12)
    assert counts["point supports"] == ("read", 26) and counts["hinges on members"] == ("read", 7)
    assert counts["line hinges on plate edges"] == ("read", 6) and counts["line loads on plate edges"] == ("read", 73)
    assert counts["surface loads on plates"] == ("read", 30) and counts["free surface loads"] == ("read", 150)
    assert counts["line supports on members"] == ("read", 338)
    engineer = [c for c in m.combinations if c.parent is None]
    assert len(engineer) == 34 and all(c.entries for c in m.combinations)
    freq = next(c for c in m.combinations if c.name == "BGT-freq gr2")
    assert {e.case: e.factor for e in freq.entries}["BG06-1"] == pytest.approx(0.8)
    l5 = next(h for h in m.line_hinges if h.name == "L5")
    assert l5.extent == pytest.approx((0.52, 1.0)) and l5.origin == "end"  # SCIA: 0..0.48 from the end
    assert all(e.extent is not None or e.extent_m is not None for e in m.edge_loads)


@pytest.mark.parametrize("path", [LBG, HOUTMAN])
def test_kademuur_combinations_are_physically_consistent(path):
    """A permanent case gets a partial factor (0.9 .. 1.3) in every ULS combination: proves each entry is tied to
    the right case (with the cases taken in record order instead of by own id, LBG's BG6 Perm got 0.43)."""
    m = read_contents(need(path))
    assert m.table(COMBINATIONS).status == "read"
    permanent = {name for name, action in m.case_actions.items() if action == 0}
    for c in m.combinations:
        if c.kind == 0 and c.name.startswith("UGT"):
            for e in c.entries:
                if e.case in permanent:
                    assert 0.9 <= e.factor <= 1.35, (c.name, e)


def test_the_other_readers_still_read_the_same_models():
    lbg = need(LBG)
    assert len(read_esa(lbg).supports) == len(read_contents(lbg).line_supports) == 319
    assert len(read_loads(lbg).cases) == 8
