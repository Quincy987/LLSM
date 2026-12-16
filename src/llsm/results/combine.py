"""A combination key expanded linearly at one place: the sum of factor x load case per quantity.

Measured (docs/verify/results-at-point.md, phase0/results_point/spike.py): at every row SCIA printed for an Envelope
and for a Linear combination of three cases, the sum of factor x case from the per-case rows at that same row equals
SCIA's value to 0.002 N (1D) and 0.026 Nm/m (2D), the rounding of the printed numbers. SCIA prints a key only as
"NAME/n", and n does not name the same cases everywhere (on the deck "/1" was 1.2 BG1 on the columns and
1.2 BG1 + 1.5 L1A 02 on the plate): so the cases and factors of a key come from the engineer, never from its label.

Never summed: an Envelope combination as a whole (each case counts by SCIA's envelope rule, not as a sum; on the
deck its keys never held both traffic positions together), EN code combinations and nonlinear ones (not measured).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..scia import esa_contents as ec

ENVELOPE_KINDS = (0, 1)
LINEAR_KINDS = (2, 3)
_TERM = re.compile(r"^\s*(?:([-+]?\d+(?:[.,]\d+)?)\s*[*x×·]\s*)?(.+?)\s*$")


@dataclass(frozen=True)
class Key:
    terms: tuple[tuple[str, float], ...]  # (load case, factor)

    @property
    def cases(self) -> list[str]:
        return [c for c, _ in self.terms]

    def text(self) -> str:
        return " + ".join(f"{f:g}*{c}" for c, f in self.terms)


def parse_key(text: str) -> Key:
    """"1.35*BG1 + 1.5*BG06-3" (also 1,35 and x or ·; a case without a factor counts once). A case name may hold
    spaces and hyphens, so terms are split on " + " only."""
    terms = []
    for part in re.split(r"\s\+\s|^\+\s", " " + text.strip() + " "):
        if not part.strip():
            continue
        m = _TERM.match(part)
        factor = float(m.group(1).replace(",", ".")) if m.group(1) else 1.0
        terms.append((m.group(2).strip(), factor))
    if not terms:
        raise ValueError("an empty key: give it as 1.35*BG1 + 1.5*BG06-3")
    if any("+" in c for c, _ in terms):
        raise ValueError(f"separate the terms of the key with ' + ' (a space on each side): {text}")
    names = [c for c, _ in terms]
    if len(set(names)) != len(names):
        raise ValueError(f"a case twice in the key: {text}")
    return Key(tuple(terms))


def key_of(combination: ec.Combination) -> Key:
    return Key(tuple((e.case, e.factor) for e in combination.entries or ()))


@dataclass
class Plan:
    """What will be summed, and why not when it is refused."""
    key: Key | None = None
    source: str = ""  # "key" or "linear combination <name>"
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def plan(key_text: str | None, combination: str | None, combinations: list[ec.Combination],
         cases: set[str]) -> Plan:
    out = Plan()
    key = None
    if key_text:
        try:
            key = parse_key(key_text)
        except ValueError as exc:
            out.problems.append(str(exc))
            return out
        unknown = [c for c in key.cases if c not in cases]
        if unknown:
            out.problems.append(f"the key names load cases the model does not have: {', '.join(unknown)}")
    found = None
    if combination:
        found = next((c for c in combinations if c.name == combination), None)
        if found is None:
            out.problems.append(f"no combination named {combination!r} in the model")
            return out
        if found.entries is None or found.kind is None:
            out.problems.append(f"{combination}: its type or cases are not read, so nothing is summed")
            return out
        listed = ", ".join(f"{e.case} x {e.factor:g}" for e in found.entries)
        if found.kind not in ENVELOPE_KINDS + LINEAR_KINDS:
            out.problems.append(f"{combination} is a {found.kind_name} combination: SCIA applies its own factors there, "
                                "not measured, so nothing is summed")
            return out
        if key is None and found.kind in ENVELOPE_KINDS:
            out.problems.append(f"{combination} is an envelope ({found.kind_name}): an envelope is not a sum. Give the "
                                f"key SCIA shows at the peak (its cases and factors); this combination holds: {listed}")
            return out
        if key is not None:
            entries = {e.case: e.factor for e in found.entries}
            outside = [c for c in key.cases if c not in entries]
            if outside:
                out.problems.append(f"the key holds cases {combination} does not: {', '.join(outside)}")
            for case, factor in key.terms:
                if case in entries and abs(entries[case] - factor) > 1e-9:
                    out.notes.append(f"{case}: the key's factor {factor:g} is used; {combination} has {entries[case]:g}")
    if out.problems:
        return out
    if key is not None:
        out.key, out.source = key, "key"
    elif found is not None:
        out.key, out.source = key_of(found), f"linear combination {found.name}"
    return out


def total(key: Key, values_per_case: dict[str, dict[str, float]]) -> tuple[dict[str, float] | None, list[str]]:
    """(factor x case summed per quantity, cases without values). No sum when a case lacks values."""
    missing = [c for c in key.cases if not values_per_case.get(c)]
    if missing:
        return None, missing
    quantities = set.intersection(*(set(values_per_case[c]) for c in key.cases))
    return {q: sum(f * values_per_case[c][q] for c, f in key.terms) for q in sorted(quantities)}, []
