"""Moving a whole saved model with SCIA's batch tool: written, read back, and calculated. No SCIA window.

Needs LLSM_LIVE=1, SCIA 24 (ESA_XML) and no SCIA running. The source is the spike's fixture (the demo deck with
supports, hinges, line supports, a line hinge, plate and edge loads and free surface loads of every distribution and
validity kind; ``python phase0/geometry/spike.py fixture <brugdek_llsm-01.esa>``) or, without it, the demo deck
itself: LLSM_LIVE_MOVE_MODEL overrides both. Every file is written in a temporary folder; the source is only read.
The refusal is checked on bridge N01's copy (as in test_against_report_live.py), read only. docs/verify/model-move.md.
"""
import hashlib
import importlib.util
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
    # 2026-12-15: 14 kinds. Measured 2026-12-17 (docs/verify/model-move.md): internal edges, intersections, boundaries
    # on plates and the tendon table follow the nodes; generated loads, 3D mesh data and buckling data are rebuilt by a
    # calculation; 7 kinds are left, each with what was measured.
    assert len(refused) == 7
    gone = ("internal edges", "intersections", "boundaries on plates", "tendon table", "generates from free loads",
            "3D mesh", "buckling")
    assert not any(g in k for k in refused for g in gone)
    assert refused[next(k for k in refused if k.startswith("averaging strips: they keep their old place"))] == 43
    follow = preview["follow_the_nodes"]
    assert (follow["internal edges of plates"], follow["intersections of 2D members"], follow["boundaries on plates"],
            follow["a prestressing tendon table"]) == (21, 39, 96, 1)
    assert preview["rebuilt_by_a_calculation"] == {"loads SCIA generates from free loads": 168, "3D mesh data": 51,
                                                   "buckling data of members": 28}
    assert digest(BRIDGE) == before


def test_a_deck_with_an_internal_edge_moves_through_the_tool_calculated_or_not(tmp_path):
    """The deck with an internal edge (phase0/move_kinds/spike.py builds it, so the test and the measurement use one
    model), moved by the tool: the edge checked by record, the forces the same after both are calculated. The same
    deck calculated holds what SCIA's calculation makes (intersections, boundaries on plates, a tendon table, generated
    loads, 3D mesh data, buckling data): it moves too, its buckling data checked record by record when the write keeps
    them, and the forces are the same. docs/verify/model-move.md."""
    if not DECK.is_file():
        pytest.skip(f"{DECK} is not on this computer")
    if esa_xml.running_scia():
        pytest.skip("a SCIA is running; never touch someone's session")
    # Loaded under its own name: phase0/pile_copy has a spike.py too, which test_pile_copy_live.py imports as "spike".
    found = importlib.util.spec_from_file_location("move_kinds_spike", ROOT / "phase0" / "move_kinds" / "spike.py")
    spike = importlib.util.module_from_spec(found)
    found.loader.exec_module(spike)
    spike.WORK = tmp_path / "work"
    model = spike.s6_fixture()
    before = digest(model)
    result = apply_move(model, MoveRequest(*VECTOR), out_dir=tmp_path)
    assert result["ok"], (result["problems"], result["mismatches"], result["other_changes"])
    assert result["moved"]["internal edges of plates"] == 1
    assert digest(model) == before
    original, moved = forces(model, tmp_path / "a"), forces(Path(result["output"]), tmp_path / "b")
    assert original and set(original) == set(moved)
    assert max(abs(v - moved[k][q]) for k, values in original.items() for q, v in values.items()) <= 1.0

    calculated = spike.calculated(model)
    before = digest(calculated)
    preview = preview_move(calculated, MoveRequest(*VECTOR))
    assert preview["ok"] and "cannot_be_moved" not in preview, preview["problems"]
    assert set(preview["rebuilt_by_a_calculation"]) == {"loads SCIA generates from free loads", "3D mesh data",
                                                       "buckling data of members"}
    follow = preview["follow_the_nodes"]
    assert all(follow.get(k) for k in ("internal edges of plates", "intersections of 2D members",
                                       "boundaries on plates", "a prestressing tendon table"))
    out = tmp_path / "calculated"
    out.mkdir()
    result = apply_move(calculated, MoveRequest(*VECTOR), out_dir=out)
    assert result["ok"], (result["problems"], result["mismatches"], result["other_changes"])
    # measured: the write removes generated loads and mesh data and keeps the 4 buckling records unchanged
    assert set(result["removed_until_a_calculation"]) == {"loads SCIA generates from free loads", "3D mesh data"}
    assert digest(calculated) == before
    original, moved = forces(calculated, out / "a"), forces(Path(result["output"]), out / "b")
    assert original and set(original) == set(moved)
    assert max(abs(v - moved[k][q]) for k, values in original.items() for q, v in values.items()) <= 1.0
