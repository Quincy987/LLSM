"""LLSM's reading of bridge N01 against the engineering report SCIA printed of it. Read-only: no SCIA, no licence.

Needs LLSM_LIVE=1, PyMuPDF, and the two files, which are an engineer's and not in the repository (each test skips
when one is missing): the model as in test_model_contents_live.py and the PDF next to it on the project drive,
copied to LLSM_LIVE_N01_REPORT (default below). docs/verify/model-contents.md, "Against SCIA itself".
"""
import os
from pathlib import Path

import pytest

pytest.importorskip("pymupdf")

from llsm.verify.against_report import PARTS, check_against_report  # noqa: E402

BRIDGE = Path(r"C:\Development\LLSM\phase0\xml_route\work\geert_brug_n01\model_ontwerpwijzigingv3.esa")
REPORT = Path(os.environ.get("LLSM_LIVE_N01_REPORT",
                             r"C:\Development\LLSM\phase0\xml_route\work\geert_n01_report\scia_engineering_report.pdf"))

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to read the test models")


@pytest.fixture(scope="module")
def result():
    for path in (BRIDGE, REPORT):
        if not path.is_file():
            pytest.skip(f"{path} is not on this machine")
    return check_against_report(BRIDGE, REPORT)


def test_every_table_is_found_and_compared(result):
    by = {t.part: t for t in result.tables}
    assert set(by) == set(PARTS)
    for t in result.tables:
        assert t.status == "compared", (t.part, t.reason)
        assert t.values_compared > 0 and t.report_rows == t.llsm_rows, t.part


def test_combinations_equal_scias_own_table(result):
    t = {t.part: t for t in result.tables}["combinations"]
    assert t.passed, t.different
    assert (t.report_rows, t.matched, t.equal) == (34, 34, 34)
    assert t.extra == {"factors_compared": 1652, "factors_equal": 1652}


@pytest.mark.parametrize("part", list(PARTS))
def test_table_agrees(result, part):
    t = {t.part: t for t in result.tables}[part]
    assert t.passed, (t.different, t.only_report, t.only_llsm)


def test_every_position_on_an_edge_is_read(result):
    """Line hinge L5 and 14 line loads are entered from the edge's end, 27 line loads in m: all compared."""
    for part in ("line_hinges", "edge_loads"):
        t = {t.part: t for t in result.tables}[part]
        assert not any("extent" in note for note in t.not_read_by_llsm), (part, t.not_read_by_llsm)
