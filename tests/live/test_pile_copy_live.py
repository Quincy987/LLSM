"""Copying a pile with SCIA's batch tool: written, checked against its source, and calculated. No SCIA window.

Needs LLSM_LIVE=1, SCIA 24 (ESA_XML) and no SCIA running. The model is the fixture of docs/verify/pile-copy.md: the
demo deck (Documents\\LLSM demo\\brugdek_llsm-01.esa, or LLSM_LIVE_CALC_DECK) whose column C2 gets three beddings and
a head hinge (its foot has the fixed support Sn2). It is taken from phase0/pile_copy/work/fixture.esa when present,
else built in a temporary folder the way phase0/pile_copy/spike.py builds it. The source is only read.
"""
import hashlib
import os
import shutil
import sys
from pathlib import Path

import pytest

from llsm.piles import PileCopyRequest, apply_copy, preview_copy
from llsm.scia import esa_file as ef
from llsm.scia import esa_xml
from llsm.scia.load_xml import build_case_classes_update
from llsm.scia.xmlio import parse_xmlio

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to run SCIA's batch tool")
ROOT = Path(__file__).resolve().parents[2]
DECK = Path(os.environ.get("LLSM_LIVE_CALC_DECK", Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"))
SPIKE_FIXTURE = ROOT / "phase0" / "pile_copy" / "work" / "fixture.esa"
CASES = ["BG1", "LLSM-ML TS L1A 01"]
TARGET = (3.0, 2.0)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def fixture(tmp_path_factory) -> Path:
    if esa_xml.running_scia():
        pytest.skip("a SCIA is running; never touch someone's session")
    folder = tmp_path_factory.mktemp("piles")
    if SPIKE_FIXTURE.is_file():
        shutil.copyfile(SPIKE_FIXTURE, folder / "fixture.esa")
        return folder / "fixture.esa"
    if not DECK.is_file():
        pytest.skip(f"{DECK} is not on this computer")
    sys.path.insert(0, str(ROOT / "phase0" / "pile_copy"))
    import spike  # noqa: PLC0415 - the spike's own fixture builder, so both use one fixture

    step = folder / "step1.esa"
    run = esa_xml.run_update(DECK, step, spike.project(spike.hinges_table([
        spike.hinge_obj(9201, "LLSM-H-C2", "C2", 2, 1, spike.HEAD_HINGE)])), def_file=spike.FULL_DEF)
    assert run.succeeded and step.exists(), run.message
    c2 = {m.name: m for m in ef.read_esa(step).members}["C2"]
    supports = [esa_xml.UpdateSupport(f"LLSM-LS{k}", "C2", c2.member_id, x1, x2, s)
                for k, (x1, x2, s) in enumerate(spike.BEDDINGS, start=1)]
    out = folder / "fixture.esa"
    run = esa_xml.run_update(step, out, esa_xml.build_update(supports))
    assert run.succeeded and out.exists(), run.message
    return out


def column_forces(model: Path, folder: Path) -> dict[str, dict[str, dict[float, tuple[float, float, float]]]]:
    """case -> member -> dx -> (N, My, Mz), after a linear calculation of a copy."""
    folder.mkdir(exist_ok=True)
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(CASES), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / f"{model.stem}.results.xml"
    run = esa_xml.run_on_copy(model, folder, "LIN", [str(update), f"-x{out}"], 1800)
    assert run.succeeded and out.exists(), run.message
    forces: dict = {}
    for table in parse_xmlio(out):
        if table.name.startswith("Interne 1D-krachten") and table.selection in CASES:
            for row in table.rows:
                c = dict(zip(table.columns, row))
                if c.get("N") not in (None, ""):
                    forces.setdefault(table.selection, {}).setdefault(c["Naam"], {})[float(c["dx"])] = (
                        float(c["N"]), float(c.get("M_y") or 0), float(c.get("M_z") or 0))
    return forces


def test_a_copied_pile_is_its_source_at_another_place_and_carries_load(fixture, tmp_path):
    before = digest(fixture)
    request = PileCopyRequest.of("C2", [TARGET])
    preview = preview_copy(fixture, request)
    assert preview["ok"], preview["problems"]
    new = preview["new_piles"][0]["name"]
    result = apply_copy(fixture, request, out_dir=tmp_path)
    assert result["ok"], (result["problems"], result["mismatches"], result["other_changes"])
    assert result["copied"] == {"piles": 1, "point_supports": 1, "hinges": 1, "beddings": 3}
    assert digest(fixture) == before

    base, copied = column_forces(fixture, tmp_path / "a"), column_forces(Path(result["output"]), tmp_path / "b")
    def foot_n(forces, case):  # N at each column's foot (dx 0)
        return {m: min(rows.items())[1][0] for m, rows in forces[case].items()}

    for case in CASES:
        assert new in foot_n(copied, case) and new not in foot_n(base, case)
        assert abs(foot_n(copied, case)[new]) > 1000.0, case  # the new pile carries load
        head = max(copied[case][new].items())[1]
        assert abs(head[1]) < 1.0 and abs(head[2]) < 1.0, head  # its head hinge: no moment there
    traffic = CASES[1]  # no self weight in it: the columns' sum is the load, shared and not lost or doubled
    assert abs(sum(foot_n(copied, traffic).values()) - sum(foot_n(base, traffic).values())) < 1.0


KADEMUUR = Path.home() / "Documents" / "LLSM demo" / "kademuur_kaal_llsm-01.esa"


def test_a_pile_of_a_model_drawn_in_scia_is_refused_with_what_was_measured():
    """The kademuur's piles were drawn in SCIA (32 buckling records): the batch tool, SCIA's OpenAPI and SCIA's own
    Copy and Multicopy were measured (docs/verify/pile-copy.md); none gives the same pile without SCIA's window. The
    preview refuses before anything is written, and the model is only read."""
    if not KADEMUUR.is_file():
        pytest.skip(f"{KADEMUUR} is not on this computer")
    before = digest(KADEMUUR)
    preview = preview_copy(KADEMUUR, PileCopyRequest.of("S4", [(1.5, 3.5)]))
    assert not preview["ok"]
    refusal = next(p for p in preview["problems"] if "buckling data (32 x)" in p)
    assert "SCIA's own copy commands cannot be run without its window" in refusal
    assert "Multicopy waits for a dialog filled in" in refusal
    assert digest(KADEMUUR) == before
