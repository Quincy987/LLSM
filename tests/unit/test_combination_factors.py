"""Changing combination factors in a saved model: the plan, the XML, and the read-back that decides `ok`.

What SCIA does with the update is measured in docs/verify/combination-edit.md; these tests pin LLSM's side.
"""
from __future__ import annotations

import re
from dataclasses import replace

import pytest

from llsm.combinations.apply import apply_factors, preview_factors
from llsm.combinations.plan import FactorRequest, describe, plan
from llsm.scia import esa_contents as ec
from llsm.scia.esa_file import EsaFormatError
from llsm.scia.esa_xml import RunResult
from llsm.scia.load_xml import CombinationRow, build_combinations_update, factor_text

E = ec.Entry
OK = RunResult(0, "Succeeded", 1.0, "", "")
BG06 = [f"BG06-{i}" for i in range(1, 4)]
CASES = ["BG01", *BG06, "BG07"]


def combo(name, kind, factors, parent=None):
    return ec.Combination(name, kind, tuple(E(c, f) for c, f in factors), parent)


def model(**changes) -> ec.ModelContents:
    """N01 in small: three 'BGT-freq' envelopes with the BG06 cases at 1.0 / 0.8 / 0.64, their SCIA copies,
    a characteristic one, an EN code combination and a result class."""
    base = [("BG01", 1.0), *((c, 0.8) for c in BG06), ("BG07", 0.676)]
    combinations = [
        combo("BGT-freq gr1a", 1, [("BG01", 1.0), *((c, 1.0) for c in BG06), ("BG07", 1.0)]),
        combo("BGT-freq gr2", 1, base),
        combo("BGT-freq gr2 situatie 1", 1, [("BG01", 1.0), *((c, 0.64) for c in BG06), ("BG07", 0.676)]),
        combo("BGT-karakteristiek gr2", 1, base),
        combo("EN-freq", 9, [("BG01", 1.0), ("BG06-1", 1.0)]),
        combo("BGT-freq gr2.1", 1, base, parent="BGT-freq gr2"),
    ]
    contents = ec.ModelContents(
        saved_by="+D_344_24.0.3015.64", cases={i + 1: c for i, c in enumerate(CASES)},
        case_actions={c: 0 for c in CASES}, groups=[("LG1", 0, 0)], combinations=combinations, nonlinear=[],
        result_classes=[ec.ResultClass("Alle BGT", ("BGT-freq gr2", "BGT-karakteristiek gr2"))],
        point_supports=[], hinges=[], line_hinges=[], plate_loads=[], edge_loads=[], free_line_loads=[],
        point_moments=[], generated_loads=0)
    for k, v in changes.items():
        setattr(contents, k, v)
    return contents


GEERT = FactorRequest(cases="BG06-1 t/m BG06-3", factor=0.7, name="BGT-freq*")


# --- the plan ---------------------------------------------------------------------------------------

def test_the_frequent_combinations_by_name_with_every_factor_old_to_new():
    p = plan(model(), GEERT)
    assert not p.problems
    assert [c.combination.name for c in p.changes] == ["BGT-freq gr1a", "BGT-freq gr2", "BGT-freq gr2 situatie 1"]
    assert p.copies == 1  # SCIA's 'BGT-freq gr2.1' is never selected itself
    gr2 = p.changes[1].after
    assert gr2.entries == (("BG01", 1.0), ("BG06-1", 0.7), ("BG06-2", 0.7), ("BG06-3", 0.7), ("BG07", 0.676))
    d = describe(p)
    assert d["combinations"][1]["changes"] == ["BG06-1 .. BG06-3 (3): 0.8 -> 0.7"]
    assert d["factors_changed"] == 9
    assert "(0.64, 0.8, 1)" in d["note"]  # different old factors: the engineer is asked what is meant


def test_kind_frequent_alone_does_not_find_envelopes_named_frequent():
    """N01's frequent combinations are Envelope - serviceability; only the EN type is 'frequent'."""
    p = plan(model(), FactorRequest(cases="BG06-1", factor=0.7, kind="frequent"))
    assert [c.combination.name for c in p.changes] == []
    assert any("EN-freq" in r for r in p.refused)


def test_a_code_combination_is_refused_and_a_combination_without_the_cases_is_said():
    p = plan(model(), FactorRequest(cases="BG07", factor=0.5, kind="SLS"))
    assert any(r.startswith("EN-freq") for r in p.refused)
    p = plan(model(), FactorRequest(cases="BG06-1", factor=0.5, name="EN-freq"))
    assert p.problems and not p.changes


def test_nothing_is_cut_and_nothing_is_added():
    many = [f"BG{i:03d}" for i in range(400)]
    big = model(cases={i + 1: c for i, c in enumerate(many)},
                combinations=[combo(f"C{k}", 0, [(c, 1.35) for c in many]) for k in range(5)])
    p = plan(big, FactorRequest(cases="BG000..BG399", factor=1.5))
    assert len(p.changes) == 5 and sum(len(c.changed) for c in p.changes) == 2000
    p = plan(model(), FactorRequest(cases="BG06-1", factor=0.7, name="BGT-freq gr2"))
    assert all(len(c.after.entries) == len(c.combination.entries) for c in p.changes)


def test_refusals():
    assert plan(model(), replace(GEERT, factor=135.0)).problems  # 1,35 typed as 135
    assert plan(model(), replace(GEERT, cases="BG99")).problems
    assert plan(model(), replace(GEERT, name="nothing*")).names_in_model
    assert "only copies SCIA keeps" in plan(model(), replace(GEERT, name="BGT-freq gr2.1")).problems[0]
    unread = model(combinations=[ec.Combination("BGT-freq gr2", 1, None)])
    assert "could not be read in full" in plan(unread, GEERT).refused[0]
    twice = model(combinations=[combo("BGT-freq gr2", 1, [("BG06-1", 0.8), ("BG06-1", 0.8)])])
    assert "twice" in plan(twice, GEERT).refused[0]
    same_name = model(combinations=[combo("BGT-freq gr2", 1, [("BG06-1", 0.8)])] * 2)
    assert "share a name" in plan(same_name, GEERT).problems[0]
    done = plan(model(), replace(GEERT, factor=1.0, name="BGT-freq gr1a"))
    assert done.unchanged == ["BGT-freq gr1a"] and "already" in done.problems[0]


# --- the XML -----------------------------------------------------------------------------------------

def test_the_update_writes_every_entry_in_order_with_the_type_read():
    xml = build_combinations_update([CombinationRow("BGT-freq gr2", 1, (("BG01", 1.0), ("BG06-1", 0.7), ("BG07", 0.676)))])
    obj = xml.split('nm="BGT-freq gr2">')[1]
    assert '<p1 v="1"/>' in obj.split("<p2")[0]  # the type as read, never left out
    rows = re.findall(r'<row id="(\d+)"><p0 v="([^"]+)"/><p1 v="([^"]+)"/>', obj)
    assert rows == [("0", "BG01", "1"), ("1", "BG06-1", "0.7"), ("2", "BG07", "0.676")]


@pytest.mark.parametrize("value", [0.7, 0.676, 1.35, 0.0, 1 / 3, 0.1 + 0.2, 1e-5])
def test_a_factor_is_written_so_it_reads_back_as_the_same_number(value):
    text = factor_text(value)
    assert float(text) == value and "e" not in text.lower()


def test_the_writer_refuses_what_scia_would_store_wrongly():
    with pytest.raises(ValueError):
        build_combinations_update([CombinationRow("C", 1, (("BG01", 1.0), ("BG01", 0.7)))])
    with pytest.raises(ValueError):
        build_combinations_update([CombinationRow("C", 12, (("BG01", 1.0),))])
    with pytest.raises(ValueError):
        build_combinations_update([CombinationRow("C", 1, ())])


# --- apply: ok only from what the new file holds ----------------------------------------------------

class Fake:
    def __init__(self, tmp_path, after=None, run=OK):
        self.model_path = tmp_path / "brug.esa"
        self.model_path.write_bytes(b"original")
        self.before, self.after, self.run, self.xml = model(), after, run, None

    def reader(self, path):
        if path == self.model_path:
            return self.before
        if self.after is None:
            raise EsaFormatError("unreadable")
        return self.after

    def writer(self, source, output, xml, timeout=None, def_file=None):
        assert source == self.model_path
        self.xml = xml
        if self.run.exit_code == 0:
            output.write_bytes(b"written")
        return self.run


def written(contents: ec.ModelContents, request: FactorRequest) -> ec.ModelContents:
    """What a correct write reads back as: the planned entries, SCIA's copies rebuilt from them."""
    rows = {r.name: r for r in plan(contents, request).rows}
    out = []
    for c in contents.combinations:
        source = rows.get(c.name) or rows.get(c.parent)
        out.append(combo(c.name, c.kind, source.entries, c.parent) if source else c)
    return replace(contents, combinations=out)


def test_preview_writes_nothing(tmp_path):
    fake = Fake(tmp_path)
    result = preview_factors(fake.model_path, GEERT, reader=fake.reader)
    assert result["ok"] and result["factors_changed"] == 9 and fake.xml is None
    assert list(tmp_path.iterdir()) == [fake.model_path]


def test_a_good_write_is_ok_and_says_to_recalculate(tmp_path):
    fake = Fake(tmp_path)
    fake.after = written(fake.before, GEERT)
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert result["ok"], result
    assert result["output"].endswith("brug_llsm-01.esa") and result["written"] == 9
    assert any("Recalculate" in w for w in result["warnings"])
    assert result["copies_read_back"] == 1 and "('<name>.1', 1)" in result["checked"]
    assert fake.model_path.read_bytes() == b"original"


def test_a_wrong_factor_in_the_new_file_is_not_ok(tmp_path):
    fake = Fake(tmp_path)
    good = written(fake.before, GEERT)
    fake.after = replace(good, combinations=[combo(c.name, c.kind, [(e.case, 0.75 if e.factor == 0.7 else e.factor)
                                                                     for e in c.entries], c.parent)
                                             if c.name == "BGT-freq gr2" else c for c in good.combinations])
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and result["mismatches"]
    assert result["output"].endswith("_FAILED.esa")


def test_a_copy_left_with_the_old_factors_is_not_ok(tmp_path):
    fake = Fake(tmp_path)
    good = written(fake.before, GEERT)
    fake.after = replace(good, combinations=[c if c.parent is None else fake.before.combinations[-1]
                                             for c in good.combinations])
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and any("SCIA's copy" in m for m in result["mismatches"])


@pytest.mark.parametrize("change", [
    lambda m: replace(m, combinations=m.combinations + [combo("BGT-freq gr2", 1, [("BG01", 1.0)])]),
    lambda m: replace(m, combinations=[c if c.name != "BGT-karakteristiek gr2" else combo(c.name, 1, [("BG01", 2.0)])
                                       for c in m.combinations]),
    lambda m: replace(m, result_classes=[ec.ResultClass("Alle BGT", ("BGT-freq gr2",))]),
    lambda m: replace(m, groups=[("LG1", 1, 0)]),
])
def test_anything_else_changing_is_not_ok(tmp_path, change):
    fake = Fake(tmp_path)
    fake.after = change(written(fake.before, GEERT))
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and (result["mismatches"] or result["other_changes"])


def test_a_failed_save_or_an_unreadable_file_is_not_ok(tmp_path):
    fake = Fake(tmp_path, run=RunResult(7, "SCIA rejected the XML update", 1.0, "", ""))
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and "did not save" in result["problems"][0]
    fake = Fake(tmp_path)
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and result["output"].endswith("_FAILED.esa")


def test_an_untested_version_or_an_older_one(tmp_path):
    fake = Fake(tmp_path)
    fake.before = replace(fake.before, saved_by="+D_344_23.1.1.1")
    assert "untested" in preview_factors(fake.model_path, GEERT, reader=fake.reader)["problems"][0]
    fake.before = replace(fake.before, saved_by="+D_344_19.1.3030.32")
    result = preview_factors(fake.model_path, GEERT, reader=fake.reader)
    assert result["ok"] and any("older SCIA may not open it" in w for w in result["warnings"])


def test_one_reference_id_per_load_case_whatever_the_order():
    """Rows in another order must not let one id stand for two cases (SCIA resolves an unlisted id by name)."""
    xml = build_combinations_update([CombinationRow("A", 1, (("BG01", 1.0), ("BG07", 0.8))),
                                     CombinationRow("B", 1, (("BG07", 0.5), ("BG01", 0.9)))])
    refs = re.findall(r'<p2 i="(\d+)" n="([^"]+)"/>', xml)
    by_id: dict[str, set[str]] = {}
    for ref_id, name in refs:
        by_id.setdefault(ref_id, set()).add(name)
    assert len(refs) == 4 and all(len(names) == 1 for names in by_id.values())
    objects = set(re.findall(r'<obj id="(\d+)"', xml))
    assert not objects & set(by_id)  # a reference never takes the id of an object written here


def test_too_many_load_cases_for_the_id_range_is_refused():
    many = tuple((f"BG{i}", 1.0) for i in range(1001))
    with pytest.raises(ValueError, match="ids"):
        build_combinations_update([CombinationRow("C", 1, many)])


def test_written_is_counted_in_the_new_file(tmp_path):
    fake = Fake(tmp_path)
    good = written(fake.before, GEERT)
    fake.after = replace(good, combinations=[
        combo(c.name, c.kind, [(e.case, 0.75 if (e.case, c.name) == ("BG06-1", "BGT-freq gr2") else e.factor)
                               for e in c.entries], c.parent) for c in good.combinations])
    result = apply_factors(fake.model_path, GEERT, reader=fake.reader, writer=fake.writer)
    assert not result["ok"] and result["expected"] == 9 and result["written"] == 8
