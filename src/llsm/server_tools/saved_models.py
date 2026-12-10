"""Saved models (.esa) the engineer made: what is in them, beddings, traffic, and SCIA's own report.

The writers never change the original: each writes a new file next to it (or prints from a copy).
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import Field

from .. import bedding as bedding_tools
from .. import moving_load as moving_load_tools
from .. import report as report_tools
from ..scia import model_lookup
from ..scia import tools as scia_tools

CONTENTS_PARTS = ("overview", "combinations", "result_classes", "supports", "loads", "cases")

MODEL_CONTENTS_DOC = (
    "What is in a SAVED SCIA model (.esa) the engineer made, read from the file: SCIA not needed, nothing written. "
    "Use it for questions like 'welke combinaties zitten er in brug.esa', 'met welke factor zit BG06-3 in de "
    "BGT-freq combinaties', 'welke opleggingen/scharnieren', 'wat staat er in BG13'. part: overview (default: "
    "counts, combination names per kind, result classes, groups), combinations (factor per load case; filters "
    "name = part of the name or a glob, kind = ULS/UGT, SLS/BGT, linear, envelope or a SCIA type name, cases = "
    "names, globs like 'BG06-*' or a range 'BG06-1..BG06-18' / 'BG06-1 t/m BG06-18'), result_classes, supports "
    "(point supports, hinges, line hinges, line supports per member; name filters), loads (per case counts; with "
    "cases: every load and its value), cases. Combinations SCIA made itself ('<name>.1' copies, expanded EN "
    "combinations) are left out unless include_generated. Answer only from what it returns: say what it lists "
    "under not_read, names_only, warnings, left_out and filters_ignored. A model of several hundred MB takes up to "
    "a minute the first time; follow-up questions on the same file are instant."
)


def _find_model(model_path: str, action: str) -> tuple[Path | None, dict | None]:
    """The engineer's model from a path or a bare file name; or the result that says why not (and the candidates)."""
    found = model_lookup.resolve_model(model_path)
    if found.path is not None:
        return found.path, None
    return None, {
        "ok": False, "action": action, "model": model_path, "saved_by": None, "candidates": found.candidates,
        "problems": [found.problem], "warnings": [],
    }


def register(add, ctx) -> None:
    def bedding_preview(
        model_path: str,
        layers: list[dict],
        piles: str = "*",
        diameter_m: float | None = None,
        variant: str | None = None,
        start_level_nap: float | None = None,
        datum_offset: float = 0.0,
        alpha: float | None = None,
        groepsfactor: float | None = None,
        replace: bool = False,
        allow_existing: bool = False,
    ) -> dict:
        """Work out which springs a soil-layer table puts on the piles of a saved .esa. Changes nothing.

        Always call this first and show the engineer the table. Each layer is
        {top, bottom, value, unit, description} with top and bottom in m NAP, listed top down.
        unit is exactly one of: kh_kN_m3 (needs diameter_m), E_menard_MPa (needs diameter_m, alpha,
        groepsfactor) or k_line_kN_m2. piles is a comma-separated list of names and globs.
        datum_offset is the model z of NAP 0. replace and allow_existing mean the same as in bedding_apply."""
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        return bedding_tools.preview_bedding(
            path,
            layers,
            bedding_tools.PlanRequest(
                piles=piles, diameter_m=diameter_m, variant=variant, start_level_nap=start_level_nap,
                datum_offset=datum_offset, alpha=alpha, groepsfactor=groepsfactor,
                replace=replace, allow_existing=allow_existing,
            ),
        )

    def bedding_apply(
        model_path: str,
        layers: list[dict],
        piles: str = "*",
        diameter_m: float | None = None,
        variant: str | None = None,
        start_level_nap: float | None = None,
        datum_offset: float = 0.0,
        alpha: float | None = None,
        groepsfactor: float | None = None,
        replace: bool = False,
        allow_existing: bool = False,
        out_dir: str | None = None,
    ) -> dict:
        """Write the springs from bedding_preview to a NEW .esa next to the model and read them back.

        The original is never changed. SCIA must be closed. Same units as bedding_preview.
        Trust only `ok`, `mismatches` and `other_changes` in the result; report `output` to the engineer.
        replace overwrites supports this tool wrote earlier; allow_existing adds to piles that
        already carry other line supports, which adds up their stiffness."""
        path, refused = _find_model(model_path, "apply")
        if refused is not None:
            return refused
        return bedding_tools.apply_bedding(
            path,
            layers,
            bedding_tools.PlanRequest(
                piles=piles, diameter_m=diameter_m, variant=variant, start_level_nap=start_level_nap,
                datum_offset=datum_offset, alpha=alpha, groepsfactor=groepsfactor,
                replace=replace, allow_existing=allow_existing,
            ),
            out_dir=Path(out_dir) if out_dir else None,
        )

    # --- Moving load positions on a saved model ---
    def moving_load_preview(
        model_path: str,
        rule: str | None = None,
        path_mm: list[list[float]] | None = None,
        step_mm: float | None = None,
        vehicle_preset: str | None = None,
        axles: list[dict] | None = None,
        track_mm: float | None = None,
        alpha: float = 1.0,
        deck: str = "plate",
        member: str | None = None,
        name: str | None = None,
        lateral_offset_mm: float = 0.0,
        last_step: str = "exact",
        replace: bool = False,
        allow_many: bool = False,
        deck_outline_mm: list[list[float]] | None = None,
        deck_z_mm: float = 0.0,
        contact: str | None = None,
        configurations: str = "ABC",
        lanes: str = "theoretical",
        thickness_mm: float | None = None,
        deck_edges_mm: list[float] | None = None,
        carriageway_mm: list[float] | None = None,
        supports_mm: list | None = None,
    ) -> dict:
        """Traffic on a saved .esa: what would be written. Changes nothing. Always call this first.

        Default for any traffic request on a plate deck: rule="toetsmodel" with only model_path (a file name
        is enough). That puts the LM1 tandem in every notional lane at the plaatbruggen toetsmodel's
        positions (start 0.9 x deck thickness from the deck end, steps of 1 m, 0.5 m near supports, every
        mid-span), one exclusive group "LLSM-ML <name> L<lane><conf>" per lane and configuration (A: BG8000
        lanes from the right-hand edge, B: BG9000 from the left, C: BG10000 lane 1 in the middle), wheels as
        0.4 x 0.4 m surface loads. The axis is the deck plate's long axis and the thickness is read from the
        plate (rule.axis_mm, rule.thickness_mm in the result); path_mm and thickness_mm override them. The deck
        edges come from the plate (or deck_edges_mm [right, left] offsets from the axis). lanes "real" lays the
        lanes over the carriageway, carriageway_mm [right kerb, left kerb]. supports_mm: chainages along the
        axis, or support lines [[x, y], [x, y]] for a skewed deck, every support including the deck ends;
        default the deck ends only. Wheels off the deck are left out, as in the toetsmodel. Show
        rule.lanes_laid_out and notes. vehicle_preset, axles, step_mm, lateral_offset_mm and last_step are
        refused with a rule.

        Only for an explicit step or a custom vehicle (no rule): one load case per position of the front axle
        in one exclusive group "LLSM-ML <name>". path_mm is the road axis in plan, [[x, y], ...] in mm; the
        wheels sit square to it. step_mm is how far the front axle moves per case. Vehicle: vehicle_preset
        LM1-TS1/LM1-TS2/LM1-TS3 (alpha multiplies the axle load), or axles [{load_kn, offset_mm}] with offset
        behind the front axle and optionally track_mm. deck "plate" puts the wheels on the 2D members; "beam"
        one load per axle on member. lateral_offset_mm moves the vehicle left (+) of the path. last_step
        "short" adds a final position at the path end. contact "surface" (default for an LM1 preset on a
        plate) or "point" (default for custom axles)."""
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        return moving_load_tools.preview_moving_load(
            path,
            moving_load_tools.MovingLoadRequest(
                path_mm=path_mm, step_mm=step_mm, vehicle_preset=vehicle_preset, axles=axles, track_mm=track_mm,
                alpha=alpha, deck=deck, member=member, name=name, lateral_offset_mm=lateral_offset_mm,
                last_step=last_step, replace=replace, allow_many=allow_many,
                deck_outline_mm=deck_outline_mm, deck_z_mm=deck_z_mm, contact=contact, rule=rule,
                configurations=configurations, lanes=lanes, thickness_mm=thickness_mm, deck_edges_mm=deck_edges_mm,
                carriageway_mm=carriageway_mm, supports_mm=supports_mm,
            ),
        )

    def moving_load_apply(
        model_path: str,
        rule: str | None = None,
        path_mm: list[list[float]] | None = None,
        step_mm: float | None = None,
        vehicle_preset: str | None = None,
        axles: list[dict] | None = None,
        track_mm: float | None = None,
        alpha: float = 1.0,
        deck: str = "plate",
        member: str | None = None,
        name: str | None = None,
        lateral_offset_mm: float = 0.0,
        last_step: str = "exact",
        replace: bool = False,
        allow_many: bool = False,
        deck_outline_mm: list[list[float]] | None = None,
        deck_z_mm: float = 0.0,
        contact: str | None = None,
        configurations: str = "ABC",
        lanes: str = "theoretical",
        thickness_mm: float | None = None,
        deck_edges_mm: list[float] | None = None,
        carriageway_mm: list[float] | None = None,
        supports_mm: list | None = None,
        out_dir: str | None = None,
    ) -> dict:
        """Write the load cases from moving_load_preview to a NEW .esa next to the model and read them back.

        The original is never changed. SCIA must be closed. Same arguments as moving_load_preview.
        Trust only `ok`, `mismatches` and `other_changes` in the result; report `output` to the engineer.
        replace overwrites what this tool wrote earlier under the same name, nothing else."""
        path, refused = _find_model(model_path, "apply")
        if refused is not None:
            return refused
        return moving_load_tools.apply_moving_load(
            path,
            moving_load_tools.MovingLoadRequest(
                path_mm=path_mm, step_mm=step_mm, vehicle_preset=vehicle_preset, axles=axles, track_mm=track_mm,
                alpha=alpha, deck=deck, member=member, name=name, lateral_offset_mm=lateral_offset_mm,
                last_step=last_step, replace=replace, allow_many=allow_many,
                deck_outline_mm=deck_outline_mm, deck_z_mm=deck_z_mm, contact=contact, rule=rule,
                configurations=configurations, lanes=lanes, thickness_mm=thickness_mm, deck_edges_mm=deck_edges_mm,
                carriageway_mm=carriageway_mm, supports_mm=supports_mm,
            ),
            out_dir=Path(out_dir) if out_dir else None,
        )

    # --- Results report of a saved model ---
    def report_preview(model_path: str, report_name: str | None = None, formats: list[str] | None = None,
                       calculate: bool = False, cases_group: str | None = None) -> dict:
        """What report_write would print from a saved .esa, from the file alone. Starts no SCIA, changes nothing.

        Always call this first. Lists the engineering reports stored in the model, whether results
        are stored, the planned output files and the time it takes (several minutes per format).
        Whether the report's results items really print results is only known after report_write."""
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        return report_tools.preview_report(
            path, report_tools.ReportRequest(report_name, formats or ["pdf"], calculate, cases_group)
        )

    def report_write(model_path: str, report_name: str | None = None, formats: list[str] | None = None,
                     calculate: bool = False, cases_group: str | None = None, out_dir: str | None = None) -> dict:
        """Start printing the engineering report stored in a saved .esa (SCIA's own report), checked for results.

        Returns at once with a `job`: the print takes 5-15 minutes. Then call report_status(job) until
        its status is "done" (each call waits up to 4 minutes); tell the engineer it is printing meanwhile.
        SCIA must be closed. Prints on a copy: the model is never changed. formats: pdf (default), xlsx,
        rtf; the XLSX is always made, because the check reads it. report_name: needed when the model has
        several reports. calculate: a linear calculation (LIN) of a copy first, for a model without
        (fresh) results. cases_group: a chapter per load case of that group (LLSM's moving-load groups,
        "LLSM-ML <name>"); needs calculate; its result classes exist on the copy only. Problems found
        from the file alone come back at once, without a job."""
        path, refused = _find_model(model_path, "write")
        if refused is not None:
            return refused
        request = report_tools.ReportRequest(report_name, formats or ["pdf"], calculate, cases_group)
        preview = report_tools.preview_report(path, request, out_dir=Path(out_dir) if out_dir else None)
        if not preview["ok"]:
            return preview
        try:
            job = report_tools.jobs.start(str(path), lambda progress: report_tools.write_report(
                path, request, out_dir=Path(out_dir) if out_dir else None, progress=progress))
        except RuntimeError as exc:
            return {**preview, "ok": False, "problems": [str(exc)]}
        return {**job.status(), "model": preview["model"], "saved_by": preview["saved_by"],
                "report": preview["report"], "formats": preview["formats"],
                "minutes_estimated": preview.get("minutes_estimated"), "outputs_planned": preview.get("outputs_planned")}

    def model_contents(
        model_path: Annotated[str, Field(description="The model's file name (e.g. brugdek.esa) or full path.")],
        part: Annotated[str | None, Field(json_schema_extra={"enum": list(CONTENTS_PARTS)})] = None,
        name: Annotated[str | None, Field(
            description="Part of a name, or a glob, of the combinations, classes or supports to show.")] = None,
        kind: Annotated[str | None, Field(
            description="Combination kind: ULS/UGT, SLS/BGT, linear, envelope, or a SCIA type name.")] = None,
        cases: Annotated[str | None, Field(
            description="Load cases: names, globs or a range 'A..B' / 'A t/m B', comma-separated.")] = None,
        include_generated: Annotated[bool, Field(description="Also the combinations SCIA made itself.")] = False,
    ) -> dict:
        return scia_tools.model_contents(ctx, model_path, part=part, name=name, kind=kind, cases=cases,
                                         include_generated=include_generated)

    def report_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for a print started by report_write, and return where it is.

        status "running" (ok is null: not known yet): call again. status "done": the full result. Trust only `ok`, `chapters`
        (results tables written / expected / empty / old type, and classes without combinations) and
        `problems`; report `outputs` to the engineer. A report made before SCIA 17 prints no results:
        then `ok` is false and the problems say what to do."""
        return report_tools.jobs.wait(job, wait_s)

    for fn in (bedding_preview, bedding_apply, moving_load_preview, moving_load_apply,
               report_preview, report_write):
        add(fn)
    # Two status calls at once must not queue behind each other (2 x 240 s > the CLI's 300 s).
    add(report_status, shared_worker=False)
    # Reads a file only (up to a minute on a large model): it must not hold up the SCIA worker.
    model_contents.__doc__ = MODEL_CONTENTS_DOC
    add(model_contents, shared_worker=False)
