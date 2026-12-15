"""Answers about what is in a saved model, with units, for the chat tool ``model_contents`` and ``llsm contents``.

Read-only: nothing is written and SCIA is not needed. Everything comes from
:func:`llsm.scia.esa_contents.read_contents`; what that reader could not read is said in the answer
(``not_read``, ``names_only``, ``warnings``), never filled in.

Units in the answers: forces kN, line loads kN/m, surface loads kN/m2, translation springs MN/m,
rotation springs MNm/rad, line springs (per metre) MN/m2 and MNm/rad/m, positions relative (0..1) or m.
"""
from __future__ import annotations

import fnmatch
import re
import threading
from collections import Counter, OrderedDict
from pathlib import Path

from ..scia import esa_contents as ec
from ..scia.esa_file import EsaFormatError

PARTS = ("overview", "combinations", "result_classes", "supports", "loads", "cases")
MAX_CELLS = 600  # combination x case factors in one answer
MAX_ROWS = 80  # supports, hinges, loads in one answer
MAX_LEFT_OUT_NAMES = 200  # names of combinations whose factors did not fit
_ULS = ("ultimate", "uls", "ugt", "uiterste")
_SLS = ("serviceability", "sls", "bgt", "bruikbaarheid")

_CACHE: OrderedDict[tuple, ec.ModelContents] = OrderedDict()
_CACHE_LOCK = threading.Lock()
_READING: dict[tuple, threading.Lock] = {}  # one lock per file being read
_CACHE_SIZE = 2

ACTIONS = {0: "permanent", 1: "variable"}
RELATIONS = {0: "standard", 1: "exclusive", 2: "together"}


def read(path: Path) -> ec.ModelContents:
    """The model's contents, remembered for the same file (path, size, time): a follow-up question on a
    770 MB model then costs nothing instead of half a minute. Two questions at once about one file (a chat
    may ask in parallel) read it once: the second waits for the first."""
    stat = Path(path).stat()
    key = (str(Path(path).resolve()).lower(), stat.st_size, stat.st_mtime_ns)
    with _CACHE_LOCK:
        file_lock = _READING.setdefault(key, threading.Lock())
    with file_lock:
        with _CACHE_LOCK:
            if key in _CACHE:
                _CACHE.move_to_end(key)
                return _CACHE[key]
        try:
            contents = ec.read_contents(Path(path))
            with _CACHE_LOCK:
                _CACHE[key] = contents
                while len(_CACHE) > _CACHE_SIZE:
                    _CACHE.popitem(last=False)
        finally:  # after caching, so a later caller finds the result instead of a fresh lock
            with _CACHE_LOCK:
                _READING.pop(key, None)
    return contents


def forget() -> None:
    """Drop remembered reads (tests)."""
    with _CACHE_LOCK:
        _CACHE.clear()


# --- helpers ------------------------------------------------------------------------------------

def _natural(text: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def _round(value: float | None, digits: int = 5) -> float | None:
    if value is None:
        return None
    rounded = float(f"{value:.{digits}g}")
    return 0.0 if rounded == 0 else rounded


def select_cases(spec: str | list[str] | None, names: list[str]) -> tuple[list[str], list[str]]:
    """The model's load cases an engineer means, and what matched nothing.

    ``spec``: a list or a comma-separated string of names, globs (``BG06-*``) and ranges (``BG06-1..BG06-18``,
    ``BG06-1 t/m BG06-18``, ``BG06-1 tm BG06-18``: every case between the two in natural order, ends included)."""
    if spec is None:
        return list(names), []
    parts = spec if isinstance(spec, list) else [p for p in re.split(r"[,;]", spec)]
    ordered = sorted(names, key=_natural)
    chosen: list[str] = []
    unknown: list[str] = []
    for part in (p.strip() for p in parts):
        if not part:
            continue
        span = re.split(r"\s*(?:\.\.|\bt/m\b|\btm\b|\btot en met\b)\s*", part, flags=re.I)
        if len(span) == 2:
            lo, hi = (next((n for n in names if n.lower() == s.lower()), None) for s in span)
            if lo is None or hi is None:
                unknown.append(part)
                continue
            a, b = sorted((ordered.index(lo), ordered.index(hi)))
            hits = ordered[a:b + 1]
        elif any(ch in part for ch in "*?["):
            hits = [n for n in names if fnmatch.fnmatchcase(n.lower(), part.lower())]
        else:
            hits = [n for n in names if n.lower() == part.lower()]
        if not hits:
            unknown.append(part)
        chosen.extend(h for h in hits if h not in chosen)
    return chosen, unknown


def name_match(pattern: str | None, name: str, exact: bool = False) -> bool:
    """A glob, or part of the name; ``exact`` when the pattern is one of the names itself (then 'S1' is S1,
    not also S12)."""
    if not pattern:
        return True
    p = pattern.lower().strip()
    if any(ch in p for ch in "*?["):
        return fnmatch.fnmatchcase(name.lower(), p)
    return name.lower() == p if exact else p in name.lower()


def is_a_name(pattern: str | None, names) -> bool:
    return bool(pattern) and any(n and n.lower() == pattern.lower().strip() for n in names)


def kind_match(kind: str | None, combination: ec.Combination) -> bool:
    if not kind:
        return True
    k = kind.lower().strip()
    name = (combination.kind_name or "").lower()
    if k in _ULS:
        return "ultimate" in name or "uls" in name or "accidental" in name or "seismic" in name
    if k in _SLS:
        return "serviceability" in name or "sls" in name
    if k in ("linear", "lineair"):
        return name.startswith("linear")
    if k in ("envelope", "omhullende"):
        return name.startswith("envelope")
    return k in name


def _freedoms(freedoms: tuple[ec.Freedom, ...] | None, per_metre: bool = False) -> dict | None:
    """{direction: "rigid" | "free" | spring with unit}."""
    if freedoms is None:
        return None
    out = {}
    for f in freedoms:
        if f.kind != "flexible":
            out[f.direction] = f.kind
            continue
        rotation = f.direction.startswith(("R", "fi"))
        unit = ("MNm/rad/m" if rotation else "MN/m2") if per_metre else ("MNm/rad" if rotation else "MN/m")
        out[f.direction] = f"{_round(f.stiffness / 1e6)} {unit}"
    return out


def _table_notes(contents: ec.ModelContents, progids: tuple[str, ...]) -> dict:
    """not_read / names_only for these tables, so an answer never looks complete when it is not."""
    not_read, names_only = [], []
    for read in contents.tables:
        if read.progid not in progids:
            continue
        if read.status == "not read":
            not_read.append(f"{read.label}: {read.reason}")
        elif read.status in ("names only", "partly read"):
            known = read.found - read.decoded
            names_only.append(f"{read.label}: {known} of {read.found} by name only"
                              + (f" ({read.reason})" if read.reason else ""))
    return {k: v for k, v in (("not_read", not_read), ("names_only", names_only)) if v}


def _groups(contents: ec.ModelContents) -> list[dict]:
    return [{"name": n, "relation": RELATIONS.get(rel, rel), "load": ACTIONS.get(load, load)}
            for n, rel, load in contents.groups]


def _edge_position(item) -> dict:
    """Where a line hinge or line load sits along its edge: relative from the edge's start (said when it was
    entered from the end), or in m from the start or the end as entered (the edge's length is not read)."""
    if item.extent is not None:
        out: dict = {"extent": [_round(x) for x in item.extent]}
        if item.origin == "end":
            out["entered_from"] = "end (turned around: extent is from the start)"
        return out
    if item.extent_m is not None:
        return {"extent_m": [_round(x) for x in item.extent_m], "measured_from": item.origin}
    return {"extent": "not read"}


def _line_value(distribution: str, values: tuple[float, float]):
    """kN/m: one number for a uniform load, start and end for a trapezoidal one."""
    if distribution == "trapezoidal":
        return [_round(v / 1e3) for v in values]
    return _round(values[0] / 1e3)


def _no_case_matches(out: dict, cases, unknown: list[str], names: list[str]) -> dict:
    out.update(ok=False, problem=f"no load case matches {cases!r}", unknown_cases=unknown,
               cases_in_model=sorted(names, key=_natural))
    return out


def _base(path: Path, contents: ec.ModelContents) -> dict:
    """What every answer carries, so a part never looks complete when the model as a whole is not (an untested
    SCIA version, references that do not resolve)."""
    out = {"ok": True, "model": str(path), "saved_by": contents.saved_by,
           "source": "read from the saved file; SCIA not needed, nothing written"}
    if contents.warnings:
        out["warnings"] = list(contents.warnings)
    return out


# --- parts --------------------------------------------------------------------------------------

def overview(path: Path, contents: ec.ModelContents) -> dict:
    engineer = [c for c in contents.combinations if c.parent is None]
    made = [c for c in contents.combinations if c.parent is not None]
    by_kind: dict[str, list[str]] = {}
    for c in engineer:
        by_kind.setdefault(c.kind_name or "kind not read", []).append(c.name)
    counts = {r.label: r.declared for r in contents.tables if r.declared}
    counts.update({label: n for label, n in contents.counts.items() if n})
    out = _base(path, contents)
    out.update({
        "counts": counts,
        "combinations": by_kind,
        "result_classes": [{"name": r.name, "combinations": len(r.members) if r.members is not None else None}
                           for r in contents.result_classes],
        "load_groups": _groups(contents),
    })
    if made:
        kinds = {c.name: c.kind for c in contents.combinations}
        expanded = sum(1 for c in made if (kinds.get(c.parent) or 0) >= 4)  # from an EN code combination
        parts = [f"{len(made) - expanded} copies named '<name>.1'" if len(made) > expanded else "",
                 f"{expanded} from expanding EN code combinations" if expanded else ""]
        out["combinations_made_by_scia"] = (
            f"{len(made)} more combinations SCIA made itself from the ones above ({' and '.join(p for p in parts if p)}); "
            "left out here, ask with include_generated")
    # SCIA's generated loads are counted (in counts), never listed: not a table read by name
    out.update(_table_notes(contents, tuple(p for p in ec.LABELS if p != ec.GENERATED_LOADS)))
    out["ask_next"] = ("part='combinations' (name, kind, cases filters) for factors; 'result_classes'; 'supports'; "
                       "'loads' (cases filter) for loads per case; 'cases' for the load cases")
    return out


def _count_kinds(combinations: list[ec.Combination]) -> dict[str, int]:
    return dict(Counter(c.kind_name or "not read" for c in combinations))


def combinations(path: Path, contents: ec.ModelContents, name: str | None = None, kind: str | None = None,
                 cases: str | list[str] | None = None, include_generated: bool = False) -> dict:
    """Factor per load case for the matching combinations. With ``cases``: those cases only, and a case a
    combination does not hold is listed as such (it is not in that combination, factor 0 in effect)."""
    out = _base(path, contents)
    out.update(_table_notes(contents, (ec.COMBINATIONS, ec.CASES)))
    case_names = list(contents.cases.values())
    chosen, unknown = select_cases(cases, case_names)
    if cases is not None and not chosen:
        return _no_case_matches(out, cases, unknown, case_names)
    if unknown:
        out["unknown_cases"] = unknown
    exact = is_a_name(name, (c.name for c in contents.combinations))
    selected = [c for c in contents.combinations if name_match(name, c.name, exact) and kind_match(kind, c)]
    matches = [c for c in selected if include_generated or c.parent is None]
    if not matches:
        out["ok"] = False
        asked = (f" name '{name}'" if name else "") + (f" kind '{kind}'" if kind else "")
        if selected:  # only SCIA's own copies or expansions match
            out["problem"] = (f"only combinations SCIA made itself match{asked}: "
                              f"{', '.join(c.name for c in selected[:10])}; ask again with include_generated")
        else:
            out["problem"] = "no combination matches" + asked
            out["combinations_in_model"] = [c.name for c in contents.combinations if c.parent is None]
        return out
    rows, cells, left_out = [], 0, []
    for c in matches:
        if c.entries is None:
            rows.append({"combination": c.name, "kind": c.kind_name, "factors": None,
                         "note": "known by name only: its contents are not in the measured layout"})
            continue
        factors = {e.case: _round(e.factor, 6) for e in c.entries if cases is None or e.case in chosen}
        size = max(1, len(factors))
        if cells + size > MAX_CELLS:
            left_out.append(c)
            continue
        cells += size
        row = {"combination": c.name, "kind": c.kind_name, "factors": factors}
        if cases is not None:
            missing = [n for n in chosen if n not in factors]
            if missing:
                row["cases_not_in_it"] = missing
        if c.parent:
            row["made_by_scia_from"] = c.parent
        rows.append(row)
    out["rows"] = rows
    if cases is not None:
        out["cases"] = chosen
    out["count_by_kind"] = _count_kinds(matches)
    if left_out:
        # Every name (a list cut short reads as a missing combination), with the kinds counted.
        out["left_out"] = {"count": len(left_out), "names": [c.name for c in left_out[:MAX_LEFT_OUT_NAMES]],
                           "kinds": _count_kinds(left_out),
                           "why": f"more than {MAX_CELLS} factors in one answer: ask with name, kind or cases"}
        if len(left_out) > MAX_LEFT_OUT_NAMES:
            out["left_out"]["names_shown"] = f"the first {MAX_LEFT_OUT_NAMES} of {len(left_out)}"
    if not include_generated:  # the same name and kind filters, so the count is of what was really left out
        generated = sum(1 for c in selected if c.parent is not None)
        if generated:
            out["made_by_scia_left_out"] = generated
    return out


def result_classes(path: Path, contents: ec.ModelContents, name: str | None = None) -> dict:
    out = _base(path, contents)
    out.update(_table_notes(contents, (ec.CLASSES,)))
    exact = is_a_name(name, (r.name for r in contents.result_classes))
    out["rows"] = [{"result_class": r.name, "combinations": list(r.members) if r.members is not None else None}
                   for r in contents.result_classes if name_match(name, r.name, exact)]
    return out


def supports(path: Path, contents: ec.ModelContents, name: str | None = None) -> dict:
    """Point supports, hinges, line hinges, and the line supports on members grouped per member."""
    out = _base(path, contents)
    out.update(_table_notes(contents, (ec.POINT_SUPPORTS, ec.HINGES, ec.LINE_HINGES, ec.LINE_SUPPORTS)))
    rows = []
    known = [s.name for s in contents.point_supports] + [s.node for s in contents.point_supports]
    known += [h.name for h in contents.hinges] + [h.member for h in contents.hinges]
    known += [h.name for h in contents.line_hinges] + [h.plate for h in contents.line_hinges]
    known += [m.name for m in contents.members] + [s.name for s in contents.line_supports]
    exact = is_a_name(name, known)

    def match(*names: str | None) -> bool:
        return any(name_match(name, n or "", exact) for n in names)

    for s in contents.point_supports:
        if match(s.name, s.node):
            rows.append({"point_support": s.name, "node": s.node, "system": s.system,
                         "freedoms": _freedoms(s.freedoms)})
    for h in contents.hinges:
        if match(h.name, h.member):
            rows.append({"hinge": h.name, "member": h.member, "end": h.position, "freedoms": _freedoms(h.freedoms)})
    for h in contents.line_hinges:
        if match(h.name, h.plate):
            row = {"line_hinge": h.name, ("internal_edge" if h.internal_edge else "plate"): h.plate,
                   "freedoms": _freedoms(h.freedoms, per_metre=True)}
            if not h.internal_edge:
                row["edge"] = h.edge
            row.update(_edge_position(h))
            rows.append(row)
    out["rows"], out["left_out"] = rows[:MAX_ROWS], max(0, len(rows) - MAX_ROWS) or None
    per_member: dict[str, list] = {}
    names_by_id = {m.member_id: m.name for m in contents.members if m.member_id is not None}
    for s in contents.line_supports:
        per_member.setdefault(names_by_id.get(s.member_id, f"member id {s.member_id}"), []).append(s)
    lines = []
    for member, items in sorted(per_member.items(), key=lambda kv: _natural(kv[0])):
        if not (match(member) or any(match(s.name) for s in items)):
            continue
        positioned = [s for s in items if s.x1 is not None]
        lines.append({
            "member": member, "line_supports": len(items),
            "ky_kN_m2": sorted({_round(s.stiffness_y / 1e3) for s in items}),
            "kz_kN_m2": sorted({_round(s.stiffness_z / 1e3) for s in items}),
            "positions": [[_round(s.x1, 3), _round(s.x2, 3)] for s in sorted(positioned, key=lambda s: s.x1)]
            if len(positioned) == len(items) else f"read for {len(positioned)} of {len(items)}",
        })
    read = contents.table(ec.LINE_SUPPORTS)
    if read is not None and read.status == "read" and read.reason:
        out["line_supports_note"] = read.reason
    if lines:
        out["line_supports_per_member"] = lines[:MAX_ROWS]
        if len(lines) > MAX_ROWS:
            out["line_supports_left_out"] = len(lines) - MAX_ROWS
    out = {k: v for k, v in out.items() if v is not None}
    return out


def _load_rows(contents: ec.ModelContents, chosen: set[str]) -> list[dict]:
    rows = []
    for f in contents.point_forces:
        if f.case in chosen:
            row = {"case": f.case, "load": f.name, "kind": "point force", "value_kN": _round(f.value / 1e3)}
            if f.member:
                row.update(member=f.member, position=_round(f.position, 3))
            else:
                row.update(x_m=_round(f.x), y_m=_round(f.y))
            rows.append(row)
    for s in contents.free_surface_loads:
        if s.case in chosen:
            rows.append({"case": s.case, "load": s.name, "kind": "free surface load",
                         "value_kN_m2": _round(s.value / 1e3), "corners": len(s.corners)})
    for p in contents.plate_loads:
        if p.case in chosen:
            rows.append({"case": p.case, "load": p.name, "kind": "surface load on plate", "plate": p.plate,
                         "direction": f"{p.direction} ({p.system})", "value_kN_m2": _round(p.value / 1e3)})
    for e in contents.edge_loads:
        if e.case in chosen:
            row = {"case": e.case, "load": e.name, "kind": "line load on " + ("internal edge" if e.internal_edge else "plate edge"),
                   ("internal_edge" if e.internal_edge else "plate"): e.plate, "direction": e.direction,
                   "value_kN_m": _line_value(e.distribution, e.values)}
            if not e.internal_edge:
                row["edge"] = e.edge
            if e.extent != (0.0, 1.0):  # along the whole edge: nothing to say
                row.update(_edge_position(e))
            rows.append(row)
    for line in contents.free_line_loads:
        if line.case in chosen:
            rows.append({"case": line.case, "load": line.name, "kind": "free line load", "direction": line.direction,
                         "value_kN_m": _line_value(line.distribution, line.values)})
    order = {n: i for i, n in enumerate(sorted(chosen, key=_natural))}
    return sorted(rows, key=lambda r: (order[r["case"]], r["kind"], _natural(r["load"])))


def loads(path: Path, contents: ec.ModelContents, cases: str | list[str] | None = None) -> dict:
    """Without ``cases``: per load case how many loads of each kind. With ``cases``: every load of those cases."""
    out = _base(path, contents)
    out.update(_table_notes(contents, (ec.POINT_MOMENTS, ec.PLATE_LOADS, ec.EDGE_LOADS,
                                       ec.FREE_LINE_LOADS, ec.FREE_SURFACE_LOADS, ec.FREE_POINT_FORCES,
                                       ec.BEAM_POINT_FORCES)))
    names = list(contents.cases.values())
    chosen, unknown = select_cases(cases, names)
    if cases is not None and not chosen:
        return _no_case_matches(out, cases, unknown, names)
    if unknown:
        out["unknown_cases"] = unknown
    if cases is None:
        summary: dict[str, dict[str, int]] = {n: {} for n in sorted(names, key=_natural)}
        for row in _load_rows(contents, set(names)):
            summary[row["case"]][row["kind"]] = summary[row["case"]].get(row["kind"], 0) + 1
        out["per_case"] = [{"case": n, "action": ACTIONS.get(contents.case_actions.get(n)),
                            "loads": kinds or "none of the kinds read (self weight is a setting of the case, not a load)"} for n, kinds in summary.items()]
        out["ask_next"] = "cases='<name>' (or a range 'A..B', or 'BG06-*') for every load with its value"
    else:
        rows = _load_rows(contents, set(chosen))
        out["rows"] = rows[:MAX_ROWS]
        if len(rows) > MAX_ROWS:
            out["left_out"] = {"count": len(rows) - MAX_ROWS, "why": f"more than {MAX_ROWS} loads: ask for fewer cases"}
    if contents.point_moments:
        out["point_moments_by_name"] = contents.point_moments
    if contents.generated_loads:
        out["generated_by_scia"] = (f"{contents.generated_loads} loads SCIA generated itself from other loads; "
                                    "not listed")
    return out


def load_cases(path: Path, contents: ec.ModelContents) -> dict:
    out = _base(path, contents)
    out.update(_table_notes(contents, (ec.CASES, ec.GROUPS)))
    out["rows"] = [{"case": n, "action": ACTIONS.get(contents.case_actions.get(n))}
                   for n in sorted(contents.cases.values(), key=_natural)]
    out["load_groups"] = _groups(contents)
    return out


def model_contents(path: Path, part: str | None = None, name: str | None = None, kind: str | None = None,
                   cases: str | list[str] | None = None, include_generated: bool = False) -> dict:
    """One answer about the saved model at ``path`` (already resolved)."""
    # A chat often fills an optional argument it does not need with "" or [] : that is no filter, not a filter
    # on nothing (cases="" would otherwise match no case and refuse the question).
    name, kind = (v.strip() or None if isinstance(v, str) else v for v in (name, kind))
    if isinstance(cases, str):
        cases = cases.strip() or None
    elif isinstance(cases, list):
        cases = [c for c in cases if isinstance(c, str) and c.strip()] or None
    part = (part or "overview").strip().lower().replace(" ", "_")
    aliases = {"combinaties": "combinations", "combis": "combinations", "classes": "result_classes",
               "resultaatklassen": "result_classes", "opleggingen": "supports", "scharnieren": "supports",
               "hinges": "supports", "belastingen": "loads", "lasten": "loads", "load_cases": "cases",
               "belastinggevallen": "cases"}
    part = aliases.get(part, part)
    if part not in PARTS:
        return {"ok": False, "model": str(path), "problem": f"unknown part '{part}'", "parts": list(PARTS)}
    try:
        contents = read(path)
    except (EsaFormatError, OSError) as error:
        return {"ok": False, "model": str(path), "problem": str(error)}
    if part == "combinations":
        answer = combinations(path, contents, name, kind, cases, include_generated)
    elif part == "result_classes":
        answer = result_classes(path, contents, name)
    elif part == "supports":
        answer = supports(path, contents, name)
    elif part == "loads":
        answer = loads(path, contents, cases)
    elif part == "cases":
        answer = load_cases(path, contents)
    else:
        answer = overview(path, contents)
    given = {"name": name, "kind": kind, "cases": cases, "include_generated": include_generated or None}
    ignored = [f for f, value in given.items() if value is not None and f not in _FILTERS[part]]
    if ignored:  # the answer must not look filtered when it is not
        answer["filters_ignored"] = {"filters": ignored, "why": f"part '{part}' takes {', '.join(_FILTERS[part]) or 'none'}"}
    return answer


_FILTERS = {  # which filters each part applies
    "overview": (),
    "combinations": ("name", "kind", "cases", "include_generated"),
    "result_classes": ("name",),
    "supports": ("name",),
    "loads": ("cases",),
    "cases": (),
}
