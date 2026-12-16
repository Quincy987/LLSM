"""The rows of internal forces SCIA's XML export prints, per load case, with where each row is.

Measured in phase0/results_point/spike.py (docs/verify/results-at-point.md): the export holds what the model's XML IO
document asks for. A 1D row names its member and ``dx`` (m from the member's begin; docs/verify/calc-run.md read it
the same way on a 24 m beam); a 2D row names its member, its mesh element and node ("Element: 12; Knoop: 25") and
the node's x, y, z. On the demo deck the document prints every member end for 1D forces, but only extremes for 2D
forces (6 to 10 rows for the whole plate per case): a row is a place SCIA printed, never an interpolation.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..scia.xmlio import Table

FORCES_1D = "Interne 1D-krachten"
FORCES_2D = "Interne 2D-krachten basis"
QUANTITIES_1D = ("N", "V_y", "V_z", "M_x", "M_y", "M_z")
QUANTITIES_2D = ("m_x", "m_y", "m_xy", "v_x", "v_y", "n_x", "n_y", "n_xy")


@dataclass(frozen=True)
class Row:
    kind: str  # "1D" or "2D"
    member: str
    where: str  # "dx 0.5 m" or "Element: 12; Knoop: 25"
    point: tuple[float, float, float] | None  # m; None when the row cannot be placed
    case: str  # the selection the row was printed for: a load case (one result class per case)
    load: str  # SCIA's "Belasting" label, e.g. "BG1/1"
    values: dict[str, float] = field(default_factory=dict)  # in ``units``
    units: dict[str, str] = field(default_factory=dict)


def _on_member(begin, end, dx: float) -> tuple[float, float, float] | None:
    length = math.dist(begin, end)
    if length <= 0 or not -1e-9 <= dx <= length + 1e-9:
        return None
    t = dx / length
    return tuple(b + t * (e - b) for b, e in zip(begin, end))


def read_rows(tables: list[Table], members: dict[str, tuple[tuple, tuple]]) -> list[Row]:
    """Every row of 1D and basic 2D internal forces in ``tables``, in kN, kNm, kN/m and kNm/m (the export is SI;
    the units are the parser's, by column name). ``members``: 1D member name -> (begin, end) in m."""
    out: list[Row] = []
    for t in tables:
        if t.name.startswith(FORCES_1D):
            kind, quantities = "1D", QUANTITIES_1D
        elif t.name == FORCES_2D:
            kind, quantities = "2D", QUANTITIES_2D
        else:
            continue
        for raw in t.rows:
            c = dict(zip(t.columns, raw))
            values, units = {}, {}
            for q in quantities:
                if c.get(q, "") != "" and q in t.units:
                    unit, factor = t.units[q]
                    values[q], units[q] = float(c[q]) * factor, unit
            if kind == "1D":
                try:
                    dx = float(c["dx"])
                except (KeyError, ValueError):
                    continue
                ends = members.get(c.get("Naam", ""))
                point = _on_member(*ends, dx) if ends else None
                where = f"dx {dx:g} m"
            else:
                try:
                    point = (float(c["x"]), float(c["y"]), float(c["z"]))
                except (KeyError, ValueError):
                    point = None
                where = c.get("Net", "")
            out.append(Row(kind, c.get("Naam", ""), where, point, t.selection, c.get("Belasting", ""), values, units))
    return out


def per_member_2d(rows: list[Row]) -> dict[str, int]:
    """How many 2D rows each plate has, per case at most: what the document prints of a plate."""
    counts: dict[tuple[str, str], int] = {}
    for r in rows:
        if r.kind == "2D":
            counts[(r.member, r.case)] = counts.get((r.member, r.case), 0) + 1
    out: dict[str, int] = {}
    for (member, _), n in counts.items():
        out[member] = max(out.get(member, 0), n)
    return out
