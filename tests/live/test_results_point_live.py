"""Results per load case at a point, with SCIA's batch tool: the tool against an export read on its own.

Needs LLSM_LIVE=1, SCIA 24 (ESA_XML) and no SCIA running. The model is the plain demo deck
(Documents\\LLSM demo\\brugdek_llsm-01.esa, or LLSM_LIVE_CALC_DECK); it is only read. docs/verify/results-at-point.md.
"""
import hashlib
import os
import shutil
from pathlib import Path

import pytest

from llsm.results import PointRequest, results_at_point
from llsm.scia import esa_xml
from llsm.scia.load_xml import CombinationRow, build_combinations_update
from llsm.scia.xmlio import parse_xmlio

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to run SCIA's batch tool")
DECK = Path(os.environ.get("LLSM_LIVE_CALC_DECK", Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"))
CASES = ["BG1", "LLSM-ML TS L1A 01", "LLSM-ML TS L1A 02"]
KEY = (("BG1", 1.2), ("LLSM-ML TS L1A 02", 1.5))
ENVELOPE = (("BG1", 1.2), ("LLSM-ML TS L1A 01", 1.5), ("LLSM-ML TS L1A 02", 1.5))


@pytest.fixture(scope="module")
def deck():
    if not DECK.is_file():
        pytest.skip(f"{DECK} is not on this computer")
    if esa_xml.running_scia():
        pytest.skip("a SCIA is running; never touch someone's session")
    return DECK


def independent_export(model: Path, folder: Path) -> list:
    """The same cases, and an Envelope of them, exported in one run and read with the parser alone."""
    folder.mkdir()
    combos = [CombinationRow(c, 3, ((c, 1.0),)) for c in CASES] + [CombinationRow("LIVE-ENV", 0, ENVELOPE)]
    update = folder / "classes.xml"
    update.write_text(build_combinations_update(combos, {c: [c] for c in CASES} | {"K-ENV": ["LIVE-ENV"]}),
                      encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / "results.xml"
    run = esa_xml.run_on_copy(model, folder, "LIN", [str(update), f"-x{out}"], 1800)
    assert run.succeeded and out.exists(), run.message
    return parse_xmlio(out)


def test_a_corner_per_case_equals_scias_own_rows(deck, tmp_path):
    before = hashlib.sha256(deck.read_bytes()).hexdigest()
    r = results_at_point(deck, PointRequest(6.0, 0.0, 0.0, cases=tuple(CASES)))
    assert r["ok"], r["problems"]
    tables = independent_export(deck, tmp_path / "independent")
    places = {p["member"]: p for p in r["places"]}
    checks = (("C2", "Interne 1D-krachten", lambda c: c["Naam"] == "C2" and float(c["dx"]) == 1.0),
              ("D1", "Interne 2D-krachten basis", lambda c: c["Net"] == "Element: 24; Knoop: 2"))
    compared = 0
    for member, name, match in checks:
        for t in tables:
            if t.name != name or t.selection not in CASES:
                continue
            for raw in t.rows:
                c = dict(zip(t.columns, raw))
                if match(c):
                    got = places[member]["per_case"][t.selection]
                    for q, (unit, factor) in t.units.items():
                        if f"{q} [{unit}]" in got:
                            assert got[f"{q} [{unit}]"] == pytest.approx(float(c[q]) * factor, abs=1e-3), (member, q)
                            compared += 1
    assert compared >= 3 * 6 + 3 * 8  # every quantity of the column end and the plate node, for each case
    assert hashlib.sha256(deck.read_bytes()).hexdigest() == before


def test_the_key_matches_an_envelope_row_at_both_places(deck, tmp_path):
    """SCIA printed LIVE-ENV rows at the column end and the plate corner; the key's sum equals one of them."""
    key = " + ".join(f"{f}*{c}" for c, f in KEY)
    r = results_at_point(deck, PointRequest(6.0, 0.0, 0.0, cases=tuple(CASES), key=key))
    assert r["ok"], r["problems"]
    tables = independent_export(deck, tmp_path / "independent")
    for place, name, match, columns in (
            (next(p for p in r["places"] if p["member"] == "C2"), "Interne 1D-krachten",
             lambda c: c["Naam"] == "C2" and float(c["dx"]) == 1.0, ("N", "V_y", "V_z", "M_x", "M_y", "M_z")),
            (next(p for p in r["places"] if p["member"] == "D1"), "Interne 2D-krachten basis",
             lambda c: c["Net"] == "Element: 24; Knoop: 2", ("m_x", "m_y", "m_xy", "v_x", "v_y", "n_x", "n_y", "n_xy"))):
        printed = [dict(zip(t.columns, raw)) for t in tables if t.name == name and t.selection == "K-ENV"
                   for raw in t.rows]
        units = next(t.units for t in tables if t.name == name and t.selection == "K-ENV")
        rows = [c for c in printed if match(c)]
        assert rows, f"SCIA printed no envelope row at {place['where']}"
        s = place["key"]["sum"]
        assert any(all(abs(s[f"{q} [{units[q][0]}]"] - float(c[q]) * units[q][1]) < 1e-3 for q in columns)
                   for c in rows), (place["where"], s, rows)


def test_a_point_without_a_row_and_an_envelope_without_a_key_are_refused(deck):
    r = results_at_point(deck, PointRequest(3.0, 2.0, 0.0, cases=("BG1",)))
    assert not r["ok"] and "SCIA printed no row at this point" in r["problems"][0]
    assert r["nearest_row"]["distance_m"] > 0.5
