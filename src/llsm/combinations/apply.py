"""Preview and apply a change of combination factors in a saved model; the apply writes a NEW file and reads it back.

What SCIA does with the update was measured on a fixture and on bridge N01 (docs/verify/combination-edit.md):
- a combination written under the name of an existing one IS that combination (same own id, no second one);
- its "Load cases" rows are replaced row by row by their position, so every entry is always written, in the
  order the file holds them: writing only the changed rows left a case twice and dropped none;
- SCIA's own copy "<name>.1" is rebuilt from the changed combination, with the new factors;
- the result classes, the other combinations and everything else stay as they were.
The read-back checks all of that; anything else marks the output failed.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from ..contents import overview
from ..scia import esa_contents as ec
from ..scia import esa_xml
from ..scia.esa_file import TESTED_VERSIONS, EsaFormatError
from ..scia.load_xml import build_combinations_update
from ..scia.output_files import mark_failed, next_output_path
from .plan import FactorPlan, FactorRequest, describe, plan

Reader = Callable[[Path], ec.ModelContents]
# Fields of the model that a factor change must leave exactly as they were.
_KEPT = ("cases", "case_actions", "groups", "nonlinear", "result_classes", "point_supports", "hinges",
         "line_hinges", "plate_loads", "edge_loads", "free_line_loads", "point_moments", "generated_loads",
         "point_forces", "free_surface_loads", "members", "line_supports")


def _base(action: str, model_path: Path, contents: ec.ModelContents | None, request: FactorRequest) -> dict:
    return {"ok": False, "action": action, "model": str(model_path),
            "saved_by": contents.saved_by if contents else None,
            "request": {"cases": request.cases, "factor": request.factor, "name": request.name, "kind": request.kind},
            "problems": [], "warnings": list(contents.warnings) if contents else []}


def _prepare(action: str, model_path: Path, request: FactorRequest, reader: Reader
             ) -> tuple[dict, ec.ModelContents | None, FactorPlan | None]:
    try:
        contents = reader(model_path)
    except (EsaFormatError, OSError) as exc:
        result = _base(action, model_path, None, request)
        result["problems"] = [f"The model could not be read: {exc}"]
        return result, None, None
    result = _base(action, model_path, contents, request)
    version = _version(contents)
    if version is None or not version.startswith(TESTED_VERSIONS):
        result["problems"].append(f"Saved by an untested SCIA ({contents.saved_by}): combinations are not changed")
        return result, contents, None
    p = plan(contents, request)
    result.update(describe(p))
    result["problems"] += p.problems
    if not version.startswith("24."):
        result["warnings"].append(f"Saved by SCIA {version}; the new file is saved by SCIA 24 (LLSM's batch tool), "
                                  "and an older SCIA may not open it.")
    return result, contents, p


def preview_factors(model_path: Path, request: FactorRequest, reader: Reader = overview.read) -> dict:
    """What would change, per combination old -> new. Writes nothing."""
    result, _, p = _prepare("preview", Path(model_path), request, reader)
    result["ok"] = p is not None and not result["problems"]
    if result["ok"]:
        result["next"] = ("Show this table to the engineer and ask once; then combination_factors_apply with the "
                          "same arguments writes a NEW file and reads it back.")
    return result


def _confirmed(p: FactorPlan, after: ec.ModelContents) -> int:
    """How many of the planned changes the new file holds: (combination, case) at the new factor."""
    read = {c.name: dict((e.case, e.factor) for e in c.entries or ()) for c in after.combinations if c.parent is None}
    return sum(1 for ch in p.changes for case, _ in ch.changed
               if read.get(ch.combination.name, {}).get(case) == p.request.factor)


def _after_matches(p: FactorPlan, after: ec.ModelContents) -> list[str]:
    """Every changed combination, and SCIA's copy of it, holds exactly the planned entries."""
    planned = {r.name: [(c, f) for c, f in r.entries] for r in p.rows}
    found: dict[str, list[ec.Combination]] = {}
    for c in after.combinations:
        found.setdefault(c.name, []).append(c)
    mismatches = []
    for name, entries in planned.items():
        got = found.get(name, [])
        if len(got) != 1:
            mismatches.append(f"{name}: {len(got)} combinations with this name after the write")
            continue
        if got[0].entries is None:
            mismatches.append(f"{name}: could not be read back")
        elif [(e.case, e.factor) for e in got[0].entries] != entries:
            mismatches.append(f"{name}: {[(e.case, e.factor) for e in got[0].entries]} instead of {entries}")
        kind = next(r.kind for r in p.rows if r.name == name)
        if got[0].kind != kind:
            mismatches.append(f"{name}: type {got[0].kind_name} instead of {ec.COMBINATION_KINDS.get(kind)}")
        for copy in (c for c in after.combinations if c.parent == name):
            if copy.entries is None or [(e.case, e.factor) for e in copy.entries] != entries:
                mismatches.append(f"{copy.name} (SCIA's copy of {name}) does not hold the new factors")
    return mismatches


def _other_changes(before: ec.ModelContents, after: ec.ModelContents, p: FactorPlan) -> list[str]:
    """Anything that differs apart from the changed combinations and SCIA's copies of them."""
    touched = {r.name for r in p.rows}
    mine = lambda c: c.name in touched or c.parent in touched  # noqa: E731
    old = [c for c in before.combinations if not mine(c)]
    new = [c for c in after.combinations if not mine(c)]
    changes = []
    a, b = {c.name: c for c in old}, {c.name: c for c in new}
    changes += [f"combination {n} is gone" for n in sorted(a.keys() - b.keys())]
    changes += [f"combination {n} appeared" for n in sorted(b.keys() - a.keys())]
    changes += [f"combination {n} changed" for n in sorted(a.keys() & b.keys()) if a[n] != b[n]]
    if len(old) != len(new):
        changes.append(f"{len(old)} other combinations before, {len(new)} after")
    for name in _KEPT:
        if getattr(before, name) != getattr(after, name):
            changes.append(f"{name.replace('_', ' ')} changed")
    return changes


def apply_factors(model_path: Path, request: FactorRequest, out_dir: Path | None = None,
                  reader: Reader = overview.read,
                  writer: Callable[..., esa_xml.RunResult] = esa_xml.run_update,
                  progress: Callable[[str], None] = lambda step: None) -> dict:
    """Write the planned factors to a new file version and report what is really in it."""
    model_path = Path(model_path).resolve()  # ESA_XML runs from its install folder
    progress("reading the model")
    result, before, p = _prepare("apply", model_path, request, reader)
    result.update(output=None, written=0, expected=0, mismatches=[], other_changes=[], seconds=None, esa_xml=None)
    if p is None or before is None or result["problems"]:
        return result
    if out_dir is not None and not Path(out_dir).is_dir():
        result["problems"] = [f"Output folder not found: {out_dir}"]
        return result
    output = next_output_path(model_path, Path(out_dir).resolve() if out_dir else None)
    result["expected"] = sum(len(c.changed) for c in p.changes)
    progress(f"SCIA's batch tool writes {len(p.changes)} combinations to {output.name}")
    started = time.time()
    try:
        run = writer(model_path, output, build_combinations_update(p.rows), timeout=_timeout(model_path),
                     def_file=esa_xml.RESULT_CLASSES_DEF_FILE)
    except (esa_xml.EsaXmlError, OSError, ValueError) as exc:
        result["problems"] = [str(exc)]
        return result
    result["seconds"] = round(time.time() - started, 1)
    result["esa_xml"] = run.message
    if not run.succeeded or not output.exists():
        result["problems"] = [f"SCIA did not save the model: {run.message}. {run.stderr.strip()}".strip()]
        return result
    progress("reading the new file back")
    try:
        after = reader(output)
    except (EsaFormatError, OSError) as exc:
        result["problems"] = [f"The saved file could not be read back: {exc}"]
        result["output"] = str(mark_failed(output))
        return result
    result["mismatches"] = _after_matches(p, after)
    result["other_changes"] = _other_changes(before, after, p)
    result["written"] = _confirmed(p, after)  # counted in the new file, never taken from the plan
    changed = {r.name for r in p.rows}
    result["copies_read_back"] = sum(1 for c in after.combinations if c.parent in changed)
    result["ok"] = not result["mismatches"] and not result["other_changes"]
    if result["ok"]:
        result["output"] = str(output)
        if result["copies_read_back"]:
            result["checked"] = (f"Read back: every changed factor; SCIA's own copies of these combinations "
                                 f"('<name>.1', {result['copies_read_back']}), rebuilt by SCIA with the new factors; "
                                 "and everything else in the model, unchanged.")
        result["warnings"].append("Recalculate in SCIA before using results of these combinations: the file keeps "
                                  "the results stored before the change, and whether SCIA shows the combinations "
                                  "with the new factors without a new calculation is not checked. The original "
                                  "model is unchanged.")
    else:
        result["output"] = str(mark_failed(output))
    return result


def _timeout(model_path: Path) -> float:
    """Seconds for the batch tool: 32 s on a 40 MB model; the bridge's 770 MB measured in
    docs/verify/combination-edit.md. Generous, so a slow disk does not fail a good run."""
    return 600 + 3 * Path(model_path).stat().st_size / 1e6


def _version(contents: ec.ModelContents) -> str | None:
    """'24.0.3015.64' from SCIA's stamp '+D_344_24.0.3015.64'."""
    parts = (contents.saved_by or "").split("_")
    return parts[2] if len(parts) > 2 else None
