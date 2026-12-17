"""Saved models (.esa) the engineer made: what is in them, beddings, traffic, combination factors, and SCIA's own report.

The writers never change the original: each writes a new file next to it (or prints from a copy).
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

from pydantic import Field

from .. import bedding as bedding_tools
from .. import combinations as combination_tools
from .. import move as move_tools
from .. import piles as pile_tools
from .. import results as result_tools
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


FACTORS_DOC = (
    "Change the factor of load cases in load combinations the engineer made in a SAVED SCIA model (.esa). "
    "preview writes nothing: per combination every factor old -> new, the combinations of the selection that "
    "hold none of the cases, the ones not changed and why. Always call it first, show it and ask once. "
    "cases: names, globs or a range 'BG06-1..BG06-18' / 'BG06-1 t/m BG06-18', comma-separated. factor: the new "
    "factor for each of those cases. name: part of the combinations' names or a glob; words like 'frequent', "
    "'freq', 'karakteristiek' usually sit in the NAME ('BGT-freq*'), not in the SCIA type: the engineer's "
    "frequent combinations are mostly Envelope - serviceability. kind: ULS/UGT, SLS/BGT, linear, envelope or a "
    "SCIA type name, to narrow further. Only Envelope and Linear combinations are changed; SCIA's own copies "
    "('<name>.1') follow by themselves. When `note` says the cases have different factors now (e.g. 0.8 in the "
    "basis and 0.64 in 'situatie 1/2'), say so and ask whether every one becomes the new factor."
)


# Arguments of the combination-factor tools (module level: the server evaluates annotations by name).
_cases = Annotated[str, Field(description="Load cases: names, globs or a range 'A..B' / 'A t/m B', comma-separated.")]
_factor = Annotated[float, Field(description="The new factor of each of these cases, e.g. 0.7.")]
_name = Annotated[str | None, Field(description="Part of the combinations' names, or a glob such as 'BGT-freq*'.")]
_kind = Annotated[str | None, Field(description="ULS/UGT, SLS/BGT, linear, envelope, or a SCIA type name.")]
_dx = Annotated[float, Field(description="Shift in global X, in m.")]
_dy = Annotated[float, Field(description="Shift in global Y, in m.")]
_dz = Annotated[float, Field(description="Shift in global Z (up), in m.")]
_pile = Annotated[str, Field(description="Name of the pile to copy: a 1D member of the model, e.g. 'S12'.")]
_targets = Annotated[list[list[float]], Field(
    description="Where each new pile's head goes: a list of [x, y] in m (global), e.g. [[3.0, 2.0], [4.5, 2.0]].")]
_x = Annotated[float, Field(description="x of the point in m (global).")]
_y = Annotated[float, Field(description="y of the point in m (global).")]
_z = Annotated[float, Field(description="z of the point in m (global, up positive).")]
_point_cases = Annotated[list[str] | None, Field(
    description="Load cases to give (default: the key's cases, else every load case of the model).")]
_key = Annotated[str | None, Field(
    description="A combination key to sum: its cases and factors as SCIA shows them at a peak, e.g. "
                "'1.35*BG1 + 1.5*BG06-3'. Never a label like 'NAME/3': its cases come from the engineer.")]
_point_combination = Annotated[str | None, Field(
    description="A Linear combination to sum whole, or the combination the key belongs to (to check it).")]
_hinged = Annotated[bool | None, Field(
    description="True: a hinge at each copy's head with the rotations free (axial force and shear pass, no "
                "moment) when the source pile has none there. Unset or false: the source's hinges are copied as "
                "they are.")]

MOVE_DOC = (
    "Move a whole SAVED SCIA model (.esa) by a vector in m, with its supports and loads: preview writes nothing. "
    "LLSM moves the nodes and the free surface loads; members, plates, supports, hinges and the loads on members, "
    "plates and edges follow the nodes, as do internal edges, intersections and boundaries on plates. What SCIA "
    "derives from the geometry (generated loads, 3D mesh data, buckling data of members; `rebuilt_by_a_calculation`) "
    "may be removed by the write and is made again by the next calculation; the apply's "
    "`removed_until_a_calculation` says what was removed: say so. A model that holds anything else (averaging "
    "strips, sections on plates, free point or line loads, ...) is refused, with what it holds and why; say so, "
    "nothing is moved. "
    "Always call this first, show the vector, what moves and the extent before and after, and ask once."
)

PILE_COPY_DOC = (
    "Copy a pile of a SAVED SCIA model (.esa) to new places: the same length, direction, section and layer, with "
    "copies of its beddings (line supports), the supports in its end nodes and its hinges; preview writes nothing. "
    "Each target is the x, y of a new head; the copy is the source moved sideways (the same head and toe level). "
    "Loads on the pile are not copied. A target is refused when the new head would not lie inside a horizontal "
    "plate (it would not be connected), or would touch something that is there. Always call this first, show the "
    "source pile, the new piles and their names, and ask once."
)

RESULTS_AT_POINT_DOC = (
    "Internal forces PER LOAD CASE at a point x, y, z (m) of a SAVED SCIA model, for IDEA: per 1D member N, Vy, Vz, "
    "Mx, My, Mz and per plate the basic mx, my, mxy, vx, vy, nx, ny, nxy. SCIA calculates a copy (linear) and exports "
    "the model's own XML document; only rows SCIA printed at that point are given, with their place and distance. "
    "With a key (cases and factors) or a Linear combination it also gives factor x case summed there; an Envelope "
    "combination without its key is refused (an envelope is not a sum). Waits up to 4 minutes; then status "
    "'running' with a `job`, and results_at_point_status(job). The engineer's file is not changed."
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

    # --- Factors in the engineer's combinations ---

    def combination_factors_preview(model_path: str, cases: _cases, factor: _factor, name: _name = None,
                                    kind: _kind = None) -> dict:
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        return combination_tools.preview_factors(
            path, combination_tools.FactorRequest(cases=cases, factor=factor, name=name, kind=kind))

    def combination_factors_apply(model_path: str, cases: _cases, factor: _factor, name: _name = None,
                                  kind: _kind = None, out_dir: str | None = None) -> dict:
        """Write the factors from combination_factors_preview to a NEW .esa next to the model and read it back.

        The original is never changed. SCIA must be closed. Same arguments as the preview. Waits up to 4 minutes;
        a large model takes longer: then status "running" with a `job`, and combination_factors_status(job)
        until "done". Trust only `ok`, `mismatches` and `other_changes`; report `output` to the engineer and that
        results must be recalculated in SCIA."""
        started = time.monotonic()
        path, refused = _find_model(model_path, "apply")
        if refused is not None:
            return refused
        request = combination_tools.FactorRequest(cases=cases, factor=factor, name=name, kind=kind)
        preview = combination_tools.preview_factors(path, request)  # up to a minute for a first read of 770 MB
        if not preview["ok"]:
            return {**preview, "action": "apply"}
        target = Path(out_dir) if out_dir else None
        try:
            job = combination_tools.jobs.start(str(path), lambda progress: combination_tools.apply_factors(
                path, request, out_dir=target, progress=progress))
        except RuntimeError as exc:
            return {**preview, "action": "apply", "ok": False, "problems": [str(exc)]}
        # One call may last 300 s in Claude Code: the read above counts against the wait.
        return combination_tools.jobs.wait(job.id, combination_tools.MAX_WAIT_S - (time.monotonic() - started))

    def combination_factors_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for a change started by combination_factors_apply, and return where it is.

        status "running": call again. status "done": the full result; trust only `ok`, `mismatches` and
        `other_changes`, and report `output`."""
        return combination_tools.jobs.wait(job, wait_s)

    combination_factors_preview.__doc__ = FACTORS_DOC

    # --- Move the whole model ---
    def model_move_preview(model_path: str, dx_m: _dx = 0.0, dy_m: _dy = 0.0, dz_m: _dz = 0.0) -> dict:
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        return move_tools.preview_move(path, move_tools.MoveRequest(dx_m, dy_m, dz_m))

    def model_move_apply(model_path: str, dx_m: _dx = 0.0, dy_m: _dy = 0.0, dz_m: _dz = 0.0,
                         out_dir: str | None = None) -> dict:
        """Write the move from model_move_preview to a NEW .esa next to the model and read it back.

        The original is never changed. SCIA must be closed. Same vector as the preview. Waits up to 4 minutes; then
        status "running" with a `job`, and model_move_status(job) until "done". Trust only `ok`, `mismatches` and
        `other_changes`; report `output` to the engineer and that the model must be calculated again."""
        started = time.monotonic()
        path, refused = _find_model(model_path, "apply")
        if refused is not None:
            return refused
        request = move_tools.MoveRequest(dx_m, dy_m, dz_m)
        preview = move_tools.preview_move(path, request)
        if not preview["ok"]:
            return {**preview, "action": "apply"}
        target = Path(out_dir) if out_dir else None
        try:
            job = move_tools.jobs.start(str(path), lambda progress: move_tools.apply_move(
                path, request, out_dir=target, progress=progress))
        except RuntimeError as exc:
            return {**preview, "action": "apply", "ok": False, "problems": [str(exc)]}
        return move_tools.jobs.wait(job.id, move_tools.MAX_WAIT_S - (time.monotonic() - started))

    def model_move_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for a move started by model_move_apply, and return where it is.

        status "running": call again. status "done": the full result; trust only `ok`, `mismatches` and
        `other_changes`, and report `output`."""
        return move_tools.jobs.wait(job, wait_s)

    model_move_preview.__doc__ = MOVE_DOC

    # --- Copy a pile ---
    def _pile_request(pile: str, targets: list[list[float]], hinged: bool | None):
        bad = [t for t in targets if len(t) != 2]
        if bad:
            raise ValueError(f"each target is [x, y] in m; got {bad[:3]}")
        return pile_tools.PileCopyRequest.of(pile, targets, hinged)

    def pile_copy_preview(model_path: str, pile: _pile, targets: _targets, hinged: _hinged = None) -> dict:
        path, refused = _find_model(model_path, "preview")
        if refused is not None:
            return refused
        try:
            request = _pile_request(pile, targets, hinged)
        except ValueError as exc:
            return {"ok": False, "action": "preview", "problems": [str(exc)]}
        return pile_tools.preview_copy(path, request)

    def pile_copy_apply(model_path: str, pile: _pile, targets: _targets, hinged: _hinged = None,
                        out_dir: str | None = None) -> dict:
        """Write the piles from pile_copy_preview to a NEW .esa next to the model and check every copy.

        The original is never changed. SCIA must be closed. Same arguments as the preview. Waits up to 4 minutes;
        then status "running" with a `job`, and pile_copy_status(job) until "done". Trust only `ok`, `mismatches`
        and `other_changes` (each copy is compared with its source record by record); report `output` to the
        engineer and that the model must be calculated again."""
        started = time.monotonic()
        path, refused = _find_model(model_path, "apply")
        if refused is not None:
            return refused
        try:
            request = _pile_request(pile, targets, hinged)
        except ValueError as exc:
            return {"ok": False, "action": "apply", "problems": [str(exc)]}
        preview = pile_tools.preview_copy(path, request)
        if not preview["ok"]:
            return {**preview, "action": "apply"}
        target = Path(out_dir) if out_dir else None
        try:
            job = pile_tools.jobs.start(str(path), lambda progress: pile_tools.apply_copy(
                path, request, out_dir=target, progress=progress))
        except RuntimeError as exc:
            return {**preview, "action": "apply", "ok": False, "problems": [str(exc)]}
        return pile_tools.jobs.wait(job.id, pile_tools.MAX_WAIT_S - (time.monotonic() - started))

    def pile_copy_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for a pile copy started by pile_copy_apply, and return where it is.

        status "running": call again. status "done": the full result; trust only `ok`, `mismatches` and
        `other_changes`, and report `output`."""
        return pile_tools.jobs.wait(job, wait_s)

    pile_copy_preview.__doc__ = PILE_COPY_DOC

    # --- Results at a point ---
    def results_at_point(model_path: str, x_m: _x, y_m: _y, z_m: _z, cases: _point_cases = None, key: _key = None,
                         combination: _point_combination = None) -> dict:
        started = time.monotonic()
        path, refused = _find_model(model_path, "results")
        if refused is not None:
            return refused
        request = result_tools.PointRequest(x_m, y_m, z_m, tuple(cases or ()), key, combination)
        checked, ready = result_tools.check(path, request)
        if ready is None:
            return checked
        try:
            job = result_tools.jobs.start(str(path), lambda progress: result_tools.results_at_point(
                path, request, progress=progress))
        except RuntimeError as exc:
            return {**checked, "problems": [str(exc)]}
        return result_tools.jobs.wait(job.id, result_tools.MAX_WAIT_S - (time.monotonic() - started))

    def results_at_point_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for results started by results_at_point, and return where they are.

        status "running": call again. status "done": the full result; give only the numbers in it, each with its
        place and distance, and a sum only where it has one."""
        return result_tools.jobs.wait(job, wait_s)

    results_at_point.__doc__ = RESULTS_AT_POINT_DOC

    for fn in (bedding_preview, bedding_apply, moving_load_preview, moving_load_apply,
               report_preview, report_write, combination_factors_preview, combination_factors_apply,
               model_move_preview, model_move_apply, pile_copy_preview, pile_copy_apply, results_at_point):
        add(fn)
    add(combination_factors_status, shared_worker=False)
    add(model_move_status, shared_worker=False)
    add(pile_copy_status, shared_worker=False)
    add(results_at_point_status, shared_worker=False)
    # Two status calls at once must not queue behind each other (2 x 240 s > the CLI's 300 s).
    add(report_status, shared_worker=False)
    # Reads a file only (up to a minute on a large model): it must not hold up the SCIA worker.
    model_contents.__doc__ = MODEL_CONTENTS_DOC
    add(model_contents, shared_worker=False)
