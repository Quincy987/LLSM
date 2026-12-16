"""Results per load case at a point of a saved model, from a linear calculation of a copy.

One ESA_XML run (llsm.scia.calc.lin_with_case_classes): a combination and a result class per load case are added to a
copy, the copy is calculated (LIN) and the model's own XML IO document is exported. Only rows SCIA printed are
answered, each with where it is and how far from the asked point; a key's sum is given only as llsm.results.combine
allows. The engineer's file is only read. Measured: docs/verify/results-at-point.md.
"""
from __future__ import annotations

import math
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..scia import calc
from ..scia import esa_contents as ec
from ..scia import esa_file as ef
from ..scia import esa_xml
from ..scia.esa_file import EsaFormatError
from ..scia.xmlio import parse_xmlio
from . import combine
from .rows import Row, per_member_2d, read_rows

TOLERANCE_M = 0.001  # a printed row this close to the point is at the point
MAX_COORDINATE_M = 5000.0
MAX_CASES = 300
NO_DOCUMENT = "standaard document wordt gemist"
GUI_STEP = (
    "Once, in SCIA, on the model: Tabel > XML-document, add a document with the table 'Interne 2D-krachten' (basic "
    "magnitudes) for all 2D members and 'Interne 1D-krachten' for all members, with Extreem = Geen (every mesh node, "
    "not only extremes) and the location you use for IDEA; save the model. LLSM exports that document; not yet tried "
    "with such a document (docs/verify/results-at-point.md).")


@dataclass(frozen=True)
class PointRequest:
    x_m: float
    y_m: float
    z_m: float
    cases: tuple[str, ...] = ()  # empty: the key's cases, else every case of the model
    key: str | None = None  # "1.35*BG1 + 1.5*BG06-3"
    combination: str | None = None

    @property
    def point(self) -> tuple[float, float, float]:
        return (float(self.x_m), float(self.y_m), float(self.z_m))


def _base(model_path: Path, request: PointRequest) -> dict:
    return {"ok": False, "model": str(model_path), "saved_by": None,
            "request": {"point_m": list(request.point), "cases": list(request.cases), "key": request.key,
                        "combination": request.combination},
            "problems": [], "warnings": [], "notes": []}


def check(model_path: Path, request: PointRequest, reader=ec.read_contents) -> tuple[dict, dict | None]:
    """Everything that can be refused before SCIA runs; with the cases to calculate and the members' places."""
    result = _base(model_path, request)
    if any(not math.isfinite(v) for v in request.point):
        result["problems"].append("the point is not a number")
        return result, None
    if any(abs(v) > MAX_COORDINATE_M for v in request.point):
        result["problems"].append(f"a coordinate over {MAX_COORDINATE_M:g} m: the point is in metres (mm?)")
        return result, None
    try:
        contents = reader(model_path)
    except (EsaFormatError, OSError) as exc:
        result["problems"].append(f"The model could not be read: {exc}")
        return result, None
    result["saved_by"] = contents.saved_by
    version = (contents.saved_by or "").split("_")
    if len(version) < 3 or not version[2].startswith(ef.TESTED_VERSIONS):
        result["problems"].append(f"saved by an untested SCIA ({contents.saved_by})")
    names = set(contents.cases.values())
    summing = combine.plan(request.key, request.combination, contents.combinations, names)
    result["problems"] += summing.problems
    result["notes"] += summing.notes
    unknown = [c for c in request.cases if c not in names]
    if unknown:
        result["problems"].append(f"no load case named {', '.join(unknown)} in the model")
    cases = list(request.cases) or (summing.key.cases if summing.key else sorted(names))
    if summing.key:
        cases += [c for c in summing.key.cases if c not in cases]
    if len(cases) > MAX_CASES:
        result["problems"].append(f"{len(cases)} load cases: at most {MAX_CASES} per calculation (name the cases)")
    if result["problems"]:
        return result, None
    members = {m.name: (m.begin, m.end) for m in contents.members}
    return result, {"cases": cases, "members": members, "key": summing.key, "key_source": summing.source}


def answer(rows: list[Row], point: tuple[float, float, float], cases: list[str]) -> dict:
    """The rows at the point per case; else the nearest printed row and what the document prints.

    Only the asked cases count: the export also holds the model's own result classes ("Alle UGT", ...), whose rows
    are no case's. A place is a member with SCIA's own location label; a plate node printed under another element
    label for another case is named, not merged (per element the values may differ)."""
    rows = [r for r in rows if r.case in cases]
    at = [r for r in rows if r.point is not None and math.dist(r.point, point) <= TOLERANCE_M]
    out: dict = {}
    if not at:
        placed = [r for r in rows if r.point is not None]
        if placed:
            near = min(placed, key=lambda r: math.dist(r.point, point))
            out["nearest_row"] = {"member": near.member, "where": near.where,
                                  "point_m": [round(v, 4) for v in near.point],
                                  "distance_m": round(math.dist(near.point, point), 4)}
        out["printed_2d_rows_per_case"] = per_member_2d(rows)
        return out
    by_place: dict[tuple, dict] = {}
    for r in at:
        place = by_place.setdefault((r.kind, r.member, r.where), {
            "kind": r.kind, "member": r.member, "where": r.where, "point_m": [round(v, 4) for v in r.point],
            "distance_m": round(math.dist(r.point, point), 4), "per_case": {}})
        place["per_case"][r.case] = {f"{q} [{r.units[q]}]": round(v, 3) for q, v in r.values.items()}
    for place in by_place.values():
        missing = [c for c in cases if c not in place["per_case"]]
        place["cases_without_a_row"] = missing
        elsewhere = {c: sorted({r.where for r in at if r.case == c and r.kind == place["kind"]
                                and r.member == place["member"] and r.where != place["where"]}) for c in missing}
        elsewhere = {c: w for c, w in elsewhere.items() if w}
        if elsewhere:
            place["printed_here_under_another_label"] = elsewhere
    out["places"] = list(by_place.values())
    return out


def results_at_point(model_path: Path, request: PointRequest, runner=esa_xml.run_on_copy, reader=ec.read_contents,
                     progress: Callable[[str], None] = lambda step: None) -> dict:
    model_path = Path(model_path).resolve()
    progress("reading the model")
    result, ready = check(model_path, request, reader)
    if ready is None:
        return result
    cases = ready["cases"]
    started = time.time()
    progress(f"SCIA checks the model's XML document, then calculates a copy (LIN) with {len(cases)} load cases")
    with tempfile.TemporaryDirectory(prefix="llsm-results-", ignore_cleanup_errors=True) as temp:
        out = Path(temp) / "results.xml"
        try:
            # First, without calculating: a model with no XML document is said in seconds (N01: 40 s), not after
            # a calculation of the whole model.
            probe = runner(model_path, Path(temp), "NONE", [f"-x{Path(temp) / 'probe.xml'}"],
                           calc.calc_timeout(model_path))
            if NO_DOCUMENT in probe.log:
                result["seconds"] = round(time.time() - started, 1)
                result["problems"].append("The model has no XML document for SCIA to export results with "
                                          "('standaard document wordt gemist'). " + GUI_STEP)
                return result
            run = calc.lin_with_case_classes(model_path, Path(temp), cases, [f"-x{out}"],
                                             calc.calc_timeout(model_path), runner)
        except (esa_xml.EsaXmlError, OSError, ValueError) as exc:
            result["problems"].append(str(exc))
            return result
        result["seconds"] = round(time.time() - started, 1)
        if not run.succeeded or not out.exists():
            if NO_DOCUMENT in run.log:
                result["problems"].append("The model has no XML document for SCIA to export results with ('standaard "
                                          "document wordt gemist'). " + GUI_STEP)
            else:
                tail = [line.strip() for line in run.log.splitlines() if line.strip()][-3:]
                result["problems"].append(f"SCIA's batch calculation failed: {run.message}."
                                          + (f" ESA_XML log: {' | '.join(tail)}" if tail else ""))
            return result
        progress("reading the rows at the point")
        rows = read_rows(parse_xmlio(out), ready["members"])
    found = answer(rows, request.point, cases)
    result.update(found)
    result["calculated"] = "linear, on a copy (the model itself is not changed)"
    if "places" not in found:
        printed = found.get("printed_2d_rows_per_case", {})
        result["problems"].append(
            "SCIA printed no row at this point. The model's XML document prints only the rows it is set to"
            + (f" (per case at most {', '.join(f'{n} for {m}' for m, n in printed.items())})" if printed else "")
            + ": for a plate that is its extremes, not every point. " + GUI_STEP)
        return result
    key = ready["key"]
    if key is not None:
        for place in found["places"]:
            raw = {r.case: r.values for r in rows if r.point is not None and r.member == place["member"]
                   and r.where == place["where"] and r.case in key.cases}
            summed, missing = combine.total(key, raw)
            units = next((r.units for r in rows if r.member == place["member"] and r.where == place["where"]), {})
            place["key"] = {"key": key.text(), "from": ready["key_source"]}
            if summed is None:
                place["key"]["not_summed"] = f"no row for {', '.join(missing)} here"
            else:
                place["key"]["sum"] = {f"{q} [{units.get(q, '')}]": round(v, 3) for q, v in summed.items()}
    for place in found["places"]:
        if place["cases_without_a_row"]:
            result["warnings"].append(f"{place['member']} {place['where']}: SCIA printed no row for "
                                      f"{', '.join(place['cases_without_a_row'])} here; those cases have no value here.")
    result["ok"] = True
    result["warnings"].append("Rows are what SCIA printed at that place for each load case, from a linear calculation "
                              "of a copy; a key's sum is factor x case per quantity, as SCIA forms a linear combination.")
    return result
