"""Changing combination factors with SCIA's batch tool: written, read back, and calculated. No SCIA window.

Needs LLSM_LIVE=1, SCIA 24 (ESA_XML) and no SCIA running. The source is the demo deck with traffic cases (a plate
on columns C1..C4, from the template that carries the XML results export), an engineer-side file that is not in the
repository: LLSM_LIVE_CALC_DECK, default Documents\\LLSM demo\\brugdek_llsm-01.esa; the test skips without it.
Every file is written in a temporary folder; the source is only read. docs/verify/combination-edit.md.
"""
import os
import shutil
from pathlib import Path

import pytest

from llsm.combinations import FactorRequest, apply_factors
from llsm.scia import esa_contents as ec
from llsm.scia import esa_xml
from llsm.scia.load_xml import CombinationRow, build_case_classes_update, build_combinations_update
from llsm.scia.xmlio import parse_xmlio

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to run SCIA's batch tool")
DECK = Path(os.environ.get("LLSM_LIVE_CALC_DECK", Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"))
CASES = ("BG1", "LLSM-ML TS L1A 01", "LLSM-ML TS L1A 02")
BEFORE = (1.35, 1.5, 1.2)


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    if not DECK.is_file():
        pytest.skip(f"{DECK} is not on this computer")
    if esa_xml.running_scia():
        pytest.skip("a SCIA is running; never touch someone's session")
    folder = tmp_path_factory.mktemp("factors")
    source = folder / "deck.esa"
    rows = [CombinationRow("LIVE-LU", 2, tuple(zip(CASES, BEFORE))), CombinationRow("LIVE-EU", 0, tuple(zip(CASES, BEFORE)))]
    run = esa_xml.run_update(DECK, source, build_combinations_update(rows, {"K-LIVE-LU": ["LIVE-LU"]}),
                             def_file=esa_xml.RESULT_CLASSES_DEF_FILE)
    assert run.succeeded and source.exists(), run.message
    return folder, source


def column_forces(model: Path, folder: Path) -> dict[str, dict[str, set[float]]]:
    """N in the columns per result class, after a linear calculation of a copy (one class per load case added)."""
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(list(CASES)), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / f"{model.stem}.results.xml"
    run = esa_xml.run_on_copy(model, folder, "LIN", [str(update), f"-x{out}"], 1800)
    assert run.succeeded and out.exists(), run.message
    forces: dict[str, dict[str, set[float]]] = {}
    for table in parse_xmlio(out):
        if table.name.startswith("Interne 1D-krachten") and "N" in table.columns:
            for row in table.rows:
                cells = dict(zip(table.columns, row))
                if cells.get("Naam", "").startswith("C") and cells.get("N"):
                    forces.setdefault(table.selection, {}).setdefault(cells["Naam"], set()).add(round(float(cells["N"]), 1))
    return forces


def test_apply_writes_reads_back_and_scia_calculates_with_the_new_factors(fixture):
    folder, source = fixture
    request = FactorRequest(cases="LLSM-ML TS L1A 01..LLSM-ML TS L1A 02", factor=0.7, name="LIVE-*")
    result = apply_factors(source, request, out_dir=folder)
    assert result["ok"], result
    assert result["written"] == 4 and not result["mismatches"] and not result["other_changes"]
    after = {c.name: c for c in ec.read_contents(Path(result["output"])).combinations}
    for name in ("LIVE-LU", "LIVE-EU", "LIVE-LU.1", "LIVE-EU.1"):
        assert [(e.case, e.factor) for e in after[name].entries] == list(zip(CASES, (1.35, 0.7, 0.7))), name
    assert source.exists()

    forces = column_forces(Path(result["output"]), folder)
    for column in ("C1", "C2", "C3", "C4"):
        g = forces["BG1"][column]  # self weight: the column's top and foot differ
        (q1,), (q2,) = forces[CASES[1]][column], forces[CASES[2]][column]
        expected = {round(1.35 * a + 0.7 * q1 + 0.7 * q2, 1) for a in g}
        got = forces["K-LIVE-LU"][column]
        assert all(any(abs(x - e) <= 0.2 for e in expected) for x in got), (column, got, expected)
