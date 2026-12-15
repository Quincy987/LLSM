"""Which factors a change of combination factors touches in a saved model, worked out from the file alone.

Geert's ask (docs/14-wishes.md): "in alle BGT-frequente belastingcombinaties de combinatiefactor van
belastinggevallen {x} t/m {x} aanpassen naar {x}". The engineer names the combinations (by name, a glob
such as 'BGT-freq*', and/or a kind), the load cases (names, globs or a range) and the new factor. The plan
lists, per combination, every factor that changes, old -> new; the combinations of the selection that hold
none of the cases; SCIA's own copies; and what it refuses. Nothing is cut: a change must be seen whole.

Only Envelope and Linear combinations (SCIA types 0..3) are changed: in an EN code combination SCIA applies
its own factors from the load groups, and what a coefficient means there is not measured. A combination is
always written whole (SCIA replaces its list of cases, docs/verify/combination-edit.md), so one LLSM did not
read in full is refused rather than written with a part missing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..contents import overview
from ..scia import esa_contents as ec
from ..scia.load_xml import CombinationRow

EDITABLE_KINDS = (0, 1, 2, 3)  # Envelope ULS/SLS, Linear ULS/SLS
FACTOR_RANGE = (0.0, 10.0)  # a factor outside this is a typo (1,35 read as 135), not a load combination


@dataclass(frozen=True)
class FactorRequest:
    cases: str | list[str]  # names, globs or a range 'A..B' / 'A t/m B', comma-separated
    factor: float
    name: str | None = None  # part of a combination's name, or a glob
    kind: str | None = None  # ULS/UGT, SLS/BGT, linear, envelope, or a SCIA type name


@dataclass
class Change:
    """One combination as it is and as it will be written."""

    combination: ec.Combination
    after: CombinationRow
    changed: list[tuple[str, float]]  # (case, old factor) for every factor that changes
    already: list[str]  # chosen cases that already have the new factor
    missing: list[str]  # chosen cases this combination does not hold (not added)


@dataclass
class FactorPlan:
    request: FactorRequest
    cases: list[str] = field(default_factory=list)  # the chosen load cases, in the model's order
    changes: list[Change] = field(default_factory=list)  # combinations with at least one factor to change
    unchanged: list[str] = field(default_factory=list)  # selected, hold the cases, already at the factor
    hold_none: list[str] = field(default_factory=list)  # selected, but hold none of the cases
    refused: list[str] = field(default_factory=list)  # selected, but not changed, with the reason
    copies: int = 0  # SCIA's own copies of the combinations that change; never written, SCIA rebuilds them
    problems: list[str] = field(default_factory=list)
    names_in_model: list[str] = field(default_factory=list)  # when the selection matched nothing

    @property
    def rows(self) -> list[CombinationRow]:
        return [c.after for c in self.changes]


def _ranges(entries: list[tuple[str, float]], order: list[str], new: float | None = None) -> list[str]:
    """'BG06-1 .. BG06-18 (18): 0.8 -> 0.7': runs of cases next to each other in the combination with the
    same old factor, so 18 equal lines read as one."""
    out, run = [], []

    def close():
        if not run:
            return
        first, last, factor = run[0][0], run[-1][0], run[0][1]
        cases = first if len(run) == 1 else f"{first} .. {last} ({len(run)})"
        out.append(f"{cases}: {_fmt(factor)}" + (f" -> {_fmt(new)}" if new is not None else ""))
        run.clear()

    position = {c: i for i, c in enumerate(order)}
    for case, factor in entries:
        if run and (factor != run[-1][1] or position[case] != position[run[-1][0]] + 1):
            close()
        run.append((case, factor))
    close()
    return out


def _fmt(value: float) -> str:
    return f"{value:.6g}"


def plan(contents: ec.ModelContents, request: FactorRequest) -> FactorPlan:
    out = FactorPlan(request)
    factor = request.factor
    if factor is None or not FACTOR_RANGE[0] <= float(factor) <= FACTOR_RANGE[1]:
        out.problems.append(f"factor {factor!r} is outside {FACTOR_RANGE[0]:g} .. {FACTOR_RANGE[1]:g}")
        return out
    factor = float(factor)
    case_names = list(contents.cases.values())
    if not case_names:
        out.problems.append("the load cases of this model could not be read")
        return out
    chosen, unknown = overview.select_cases(request.cases, case_names)
    if unknown:
        out.problems.append(f"no load case matches {', '.join(unknown)}")
    if not chosen:
        if not unknown:
            out.problems.append("no load case given")
        return out
    out.cases = chosen

    exact = overview.is_a_name(request.name, (c.name for c in contents.combinations))
    matched = [c for c in contents.combinations
               if overview.name_match(request.name, c.name, exact) and overview.kind_match(request.kind, c)]
    own = [c for c in matched if c.parent is None]
    selected = {c.name for c in own}
    if not own:
        asked = (f" name '{request.name}'" if request.name else "") + (f" kind '{request.kind}'" if request.kind else "")
        out.problems.append(
            f"only copies SCIA keeps itself match{asked} ({', '.join(c.name for c in matched[:5])}): they follow "
            "the combination they come from; change that one" if matched else "no combination matches" + asked)
        out.names_in_model = [c.name for c in contents.combinations if c.parent is None]
        return out
    names = [c.name for c in contents.combinations]
    twice = sorted({n for n in selected if names.count(n) > 1})
    if twice:
        out.problems.append(f"two combinations share a name: {', '.join(twice)}; SCIA would not know which to change")
        return out

    wanted = set(chosen)
    for c in own:
        if c.kind not in EDITABLE_KINDS:
            out.refused.append(f"{c.name}: {c.kind_name or 'type not read'} (only Envelope and Linear "
                               "combinations are changed; SCIA sets the factors of a code combination itself)")
            continue
        if c.entries is None:
            out.refused.append(f"{c.name}: its load cases and factors could not be read in full, and it is "
                               "always written whole")
            continue
        listed = [e.case for e in c.entries]
        if len(set(listed)) != len(listed):
            out.refused.append(f"{c.name}: it holds a load case twice; check it in SCIA first")
            continue
        held = [e for e in c.entries if e.case in wanted]
        if not held:
            out.hold_none.append(c.name)
            continue
        changed = [(e.case, e.factor) for e in held if e.factor != factor]
        if not changed:
            out.unchanged.append(c.name)
            continue
        after = CombinationRow(c.name, c.kind, tuple((e.case, factor if e.case in wanted else e.factor)
                                                     for e in c.entries))
        out.changes.append(Change(c, after, changed, [e.case for e in held if e.factor == factor],
                                  [n for n in chosen if n not in {e.case for e in c.entries}]))
    changing = {ch.combination.name for ch in out.changes}
    out.copies = sum(1 for c in contents.combinations if c.parent in changing)
    if not out.changes and not out.problems:
        out.problems.append("nothing to change: " + (
            "the selected combinations already have this factor" if out.unchanged else
            "the selected combinations hold none of these cases, or are not changed"))
    return out


def describe(p: FactorPlan) -> dict:
    """The plan as the engineer reads it: per combination old -> new, the rest said, nothing left out."""
    out: dict = {"cases": p.cases, "factor": p.request.factor, "combinations": []}
    for c in p.changes:
        order = [e.case for e in c.combination.entries]
        row = {"combination": c.combination.name, "kind": c.combination.kind_name,
               "changes": _ranges(c.changed, order, p.request.factor), "factors_changed": len(c.changed)}
        if c.already:
            row["already_at_this_factor"] = c.already
        if c.missing:
            row["cases_not_in_it"] = c.missing  # not added: the change is to factors that exist
        out["combinations"].append(row)
    out["factors_changed"] = sum(len(c.changed) for c in p.changes)
    olds = sorted({f for c in p.changes for _, f in c.changed})
    if len(olds) > 1:
        out["note"] = (f"The cases have different factors now ({', '.join(_fmt(f) for f in olds)}); all become "
                       f"{_fmt(p.request.factor)}. Ask whether that is meant, or a factor per combination.")
    if p.unchanged:
        out["already_at_this_factor"] = p.unchanged
    if p.hold_none:
        out["hold_none_of_the_cases"] = p.hold_none
    if p.refused:
        out["not_changed"] = p.refused
    if p.copies:
        out["copies_by_scia"] = (f"{p.copies} copies SCIA keeps of these combinations ('<name>.1') are not "
                                 "written: SCIA rebuilds them from the changed combinations, and the apply reads "
                                 "them back")
    if p.names_in_model:
        out["combinations_in_model"] = p.names_in_model
    return out
