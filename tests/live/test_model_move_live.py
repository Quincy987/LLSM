"""Moving a whole saved model with SCIA's batch tool: written, read back, and calculated. No SCIA window.

Needs LLSM_LIVE=1, SCIA 24 (ESA_XML) and no SCIA running. The source is the spike's fixture (the demo deck with
supports, hinges, line supports, a line hinge, plate and edge loads and free surface loads of every distribution and
validity kind; ``python phase0/geometry/spike.py fixture <brugdek_llsm-01.esa>``) or, without it, the demo deck
itself: LLSM_LIVE_MOVE_MODEL overrides both. Every file is written in a temporary folder; the source is only read.
The refusal is checked on bridge N01's copy (as in test_against_report_live.py), read only. docs/verify/model-move.md.
"""
import hashlib
import os
import shutil
from pathlib import Path

import pytest

from llsm.move import MoveRequest, apply_move, preview_move
from llsm.scia import esa_xml
from llsm.scia.load_xml import build_case_classes_update
from llsm.scia.xmlio import parse_xmlio

pytestmark = pytest.mark.skipif(os.environ.get("LLSM_LIVE") != "1", reason="set LLSM_LIVE=1 to run SCIA's batch tool")
ROOT = Path(__file__).resolve().parents[2]
SPIKE = ROOT / "phase0" / "geometry" / "work" / "fixture.esa"
DECK = Path.home() / "Documents" / "LLSM demo" / "brugdek_llsm-01.esa"
MODEL = Path(os.environ["LLSM_LIVE_MOVE_MODEL"]) if os.environ.get("LLSM_LIVE_MOVE_MODEL") else (
    SPIKE if SPIKE.is_file() else DECK)
BRIDGE = Path(r"C:\Development\LLSM\phase0\xml_route\work\geert_brug_n01\model_ontwerpwijzigingv3.esa")
CASES = ["BG1", "LLSM-ML TS L1A 01"]
VECTOR = (1.5, -2.0, 0.75)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def forces(model: Path, folder: Path) -> dict[str, dict[str, float]]:
    """Every 1D force per load case, member and position, after a linear calculation of a copy."""
    folder.mkdir(exist_ok=True)
    update = folder / "classes.xml"
    update.write_text(build_case_classes_update(CASES), encoding="utf-8")
    shutil.copyfile(esa_xml.RESULT_CLASSES_DEF_FILE, folder / esa_xml.RESULT_CLASSES_DEF_FILE.name)
    out = folder / f"{model.stem}.results.xml"
    run = esa_xml.run_on_copy(model, folder, "LIN", [str(update), f"-x{out}"], 1800)
    assert run.succeeded and out.exists(), run.message
    rows: dict[str, dict[str, float]] = {}
    for table in parse_xmlio(out):
        if table.name.startswith("Interne 1D-krachten") and table.selection in CASES:
            for row in table.rows:
                c = dict(zip(table.columns, row))
                rows[f"{table.selection}|{c.get('Naam')}|{c.get('dx')}"] = {
                    k: float(c[k]) for k in ("N", "V_y", "V_z", "M_x", "M_y", "M_z") if c.get(k) not in (None, "")}
    return rows


def test_a_moved_model_reads_back_shifted_and_calculates_the_same(tmp_path):
    if not MODEL.is_file():
        pytest.skip(f"{MODEL} is not on this computer")
    if esa_xml.running_scia():
        pytest.skip("a SCIA is running; never touch someone's session")
    before = digest(MODEL)
    request = MoveRequest(*VECTOR)
    preview = preview_move(MODEL, request)
    assert preview["ok"], preview["problems"]
    result = apply_move(MODEL, request, out_dir=tmp_path)
    assert result["ok"], (result["problems"], result["mismatches"], result["other_changes"])
    assert result["moved"]["nodes"] == preview["moved_by_llsm"]["nodes"]
    assert result["moved"]["free_surface_loads"] == preview["moved_by_llsm"].get("free surface loads", 0)
    assert digest(MODEL) == before

    original, moved = forces(MODEL, tmp_path / "a"), forces(Path(result["output"]), tmp_path / "b")
    assert original and set(original) == set(moved)
    worst = max(abs(v - moved[k][q]) for k, values in original.items() for q, v in values.items())
    assert worst <= 1.0, worst  # N or Nm; the spike measured 0


def test_bridge_n01_is_refused_with_what_it_holds():
    if not BRIDGE.is_file():
        pytest.skip(f"{BRIDGE} is not on this computer")
    before = digest(BRIDGE)
    preview = preview_move(BRIDGE, MoveRequest(dz_m=2))
    assert not preview["ok"]
    refused = preview["cannot_be_moved"]
    # 2026-12-15: 14 kinds. Measured 2026-12-17 (docs/verify/model-move.md): internal edges follow the nodes, generated
    # loads and 3D mesh data are rebuilt by a calculation; 11 kinds are left, each with what was measured.
    assert len(refused) == 11
    assert not any("internal edges" in k or "generates from free loads" in k or "3D mesh" in k for k in refused)
    assert refused[next(k for k in refused if k.startswith("buckling data of members"))] == 28
    assert refused[next(k for k in refused if k.startswith("averaging strips: they keep their old place"))] == 43
    assert preview["follow_the_nodes"]["internal edges of plates"] == 21
    assert preview["removed_until_a_calculation"] == {"loads SCIA generates from free loads": 168, "3D mesh data": 51}
    assert digest(BRIDGE) == before
