"""LLM-callable tool functions.

Each tool is a thin wrapper that:
- runs on the main thread for ADM building (off-SCIA)
- marshals SCIA-touching calls onto the session's STA thread via session.submit()

All tools return a JSON-serializable dict for the LLM to consume.
"""
from __future__ import annotations
from pathlib import Path
import shutil
import tempfile
import threading
import time

from . import calc, esa_file, stability, start_model
from .builder import DuplicateNameError, ModelBuilder, ReservedNameError
from .grades import GradeError
from .autoclick import OLD_SECTIONS_QUESTION, ScopedAnswer, SciaDialogPending
from .session import SciaSession
from ..jobs import MAX_WAIT_S, JobBoard

# One calculation at a time: a running one is polled by calling run_analysis again.
calc_jobs = JobBoard(
    "calc",
    busy_message="SCIA is already calculating (job {id}); call run_analysis again to wait for it.",
    running_message=("SCIA is still calculating a copy of the model. Call run_analysis again to wait for it "
                     "(each call waits up to 4 minutes); an edit meanwhile makes this result void."),
    failed_message="The calculation failed: {exc}",
)


class LlsmContext:
    """Holds the live SciaSession + the in-progress ModelBuilder.

    One context per LLM conversation. Tools mutate state on it.

    mesh_dirty tracks whether the FE mesh is stale relative to the ADM model:
    set after every successful push or edit; cleared after run_analysis remeshes.
    model_version goes up on every push and edit; results carry the version they were calculated
    for, so a calculation that finishes after an edit is thrown away, never shown.
    """
    def __init__(self) -> None:
        self.session: SciaSession | None = None
        self.builder: ModelBuilder | None = None
        self.project_opened: bool = False
        self.last_calc_ok: bool = False
        self.calc_checked: bool = False  # run_analysis has run for this project (found results or not)
        self.mesh_dirty: bool = False
        self.model_name: str | None = None
        self.model_version: int = 0
        self.results: dict | None = None  # {"version": int, "cases": {case: {member: {"forces", "deformations"}}}}
        self.start_copy: Path | None = None  # the start-model copy the open project is; None: SCIA's empty file
        self.pushed_items: int = 0
        self.calc_job: str | None = None  # the last calculation job of this context
        self.lock = threading.Lock()  # results are stored from the calculation's thread
        self.stability: stability.Stability | None = None  # the last check (push, edit, run_analysis)
        self.synced_extras: dict | None = None  # the extra restraints SCIA has (push or edit sync)
        self.stability_changed: bool = False  # the last edit changed the extras: its answer says so

    def model_changed(self) -> None:
        """A push or an edit: earlier results no longer describe the model."""
        with self.lock:
            self.model_version += 1
            self.results = None
            self.last_calc_ok = False

    def current_results(self) -> dict | None:
        """The last calculation's results if they describe the model as it is now, else None."""
        with self.lock:
            results = self.results
            return results if results is not None and results["version"] == self.model_version else None

    def ensure_session(self, visible: bool = False) -> SciaSession:
        if self.session is None:
            self.session = SciaSession(visible=visible)
        try:
            self.session.start()
        except SciaDialogPending:
            raise  # keep the launch: the user answers, the caller retries
        except Exception:
            failed, self.session = self.session, None
            failed.close()
            raise
        return self.session

    def ensure_builder(self, name: str = "LLSM_Model") -> ModelBuilder:
        if self.builder is None:
            self.builder = _new_builder(name)
            self.model_name = name
        return self.builder

    def close_session(self) -> None:
        """Close LLSM's SCIA and forget its project; the model being built stays."""
        self.model_changed()  # a calculation still running must not store into a closed context
        self.project_opened, self.calc_checked = False, False
        if self.session is not None:
            self.session.close()
            self.session = None
        if self.start_copy is not None:
            self.start_copy.unlink(missing_ok=True)
            self.start_copy = None

    def close(self) -> None:
        if self.builder is not None:
            self.builder.dispose()
            self.builder = None
        self.close_session()


def _new_builder(name: str) -> ModelBuilder:
    """A builder that refuses the names of the start model the model will be pushed into."""
    builder = ModelBuilder(name=name)
    found = start_model.find()
    if found is not None:
        builder.reserved = start_model.owned_names(found)
        builder.library = start_model.material_grades(found)
    return builder


# ===================================================================
# Tools: model building (off-SCIA, pure builder operations)
# ===================================================================


def _refused(name: str, exc: ValueError) -> dict:
    """A refused add (duplicate name, unknown kind, a case ADM will not take): nothing was added."""
    out = {"ok": False, "error": str(exc), "name": name}
    if isinstance(exc, GradeError):
        out["grade_refused"] = True  # an unknown grade, or a kind against it: say the error, ask the engineer
    elif isinstance(exc, ReservedNameError):
        out["reserved"] = True
    elif isinstance(exc, DuplicateNameError):
        out["duplicate"] = True
    return out


def new_model(ctx: LlsmContext, name: str = "LLSM_Model") -> dict:
    """Start a fresh in-memory ADM model."""
    if ctx.builder is not None:
        ctx.builder.dispose()
    ctx.builder = _new_builder(name)
    ctx.model_name = name
    return {"ok": True, "model_name": name, "items": ctx.builder.item_count()}


UNGRADED = ("This material has no grade from SCIA's library, so SCIA calculates it with its default concrete "
            "(E about 27 GPa): deflections are not given. Give a grade, e.g. C30/37 or S235.")
UNVALIDATED = ("There is no start model on this computer, so the grade is not checked against SCIA's library "
               "and the model cannot be calculated from the chat.")
UNPROVEN = ("SCIA is only shown to calculate with LLSM's concrete and steel grades (C30/37, S235); for {grade} "
            "it may use a default, so deflections are not given and forces are right only when every member "
            "has this material.")


def add_material(ctx: LlsmContext, name: str, kind: str | None = None, grade: str | None = None) -> dict:
    """A material. Its grade ("C30/37", "S235", or the name itself when that is a grade) is looked up in
    SCIA's library; SCIA then calculates with that grade's stiffness and weight."""
    ctx.ensure_builder()
    try:
        ctx.builder.add_material(name, kind=kind, grade=grade)
    except ValueError as exc:
        return _refused(name, exc)
    info = ctx.builder.grades[name]
    out = {"ok": True, "name": name, "kind": info["kind"], "grade": info["grade"]}
    if info["grade"] is None:
        out["warning"] = UNGRADED
    elif not info["validated"]:
        known = bool(getattr(ctx.builder, "library", ()))
        out["warning"] = UNPROVEN.format(grade=info["grade"]) if known else UNVALIDATED
    return out


def add_rectangular_section(ctx: LlsmContext, name: str, material: str, width_mm: float, height_mm: float) -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_rectangular_section(name, material, width_mm, height_mm)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "material": material, "size_mm": [width_mm, height_mm]}


def add_node(ctx: LlsmContext, name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_node(name, x_mm, y_mm, z_mm)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "xyz_mm": [x_mm, y_mm, z_mm]}


def add_beam(ctx: LlsmContext, name: str, node_a: str, node_b: str, cross_section: str) -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_beam(name, node_a, node_b, cross_section)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "between": [node_a, node_b], "section": cross_section}


def add_fixed_support(ctx: LlsmContext, name: str, node: str) -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_fixed_support(name, node)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "node": node, "type": "fixed"}


def add_pinned_support(ctx: LlsmContext, name: str, node: str) -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_pinned_support(name, node)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "node": node, "type": "pinned"}


def add_roller_support(ctx: LlsmContext, name: str, node: str, direction: str = "Z") -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_roller_support(name, node, direction=direction)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "node": node, "type": f"roller_{direction}"}


def add_load_group(ctx: LlsmContext, name: str, kind: str = "Permanent") -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_load_group(name, kind=kind)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "kind": kind}


def add_load_case(ctx: LlsmContext, name: str, group: str, kind: str = "Standard",
                  action_type: str | None = None, duration: str | None = None) -> dict:
    """action_type follows the group (Permanent/Variable/...) unless given; duration for variable cases."""
    ctx.ensure_builder()
    try:
        case = ctx.builder.add_load_case(name, group, kind=kind, action_type=action_type, duration=duration)
    except ValueError as exc:
        return _refused(name, exc)
    # Read back from the stored case, so the result says what landed, not what was asked for.
    out = {"ok": True, "name": name, "group": group, "kind": str(getattr(case, "LoadType", kind)),
           "action_type": str(case.ActionType)}
    if out["action_type"] == "Variable":
        out["duration"] = str(case.Duration)
    return out


def add_line_load(ctx: LlsmContext, name: str, beam: str, load_case: str, magnitude_kn_per_m: float, direction: str = "Z") -> dict:
    ctx.ensure_builder()
    try:
        ctx.builder.add_line_load(name, beam, load_case, magnitude_kn_per_m, direction=direction)
    except ValueError as exc:
        return _refused(name, exc)
    return {"ok": True, "name": name, "beam": beam, "load_case": load_case, "q_kNpm": magnitude_kn_per_m, "direction": direction}


def model_summary(ctx: LlsmContext) -> dict:
    if ctx.builder is None:
        return {"ok": True, "items": 0, "names": []}
    return {"ok": True, "items": ctx.builder.item_count(), "names": ctx.builder.names()}


# ===================================================================
# Tools: SCIA operations (STA thread via session.submit)
# ===================================================================

def launch_scia(ctx: LlsmContext, visible: bool = False) -> dict:
    was_ready = ctx.session is not None and ctx.session.ready
    session = ctx.ensure_session(visible=visible)
    result = {"ok": True, "visible": visible}
    if session.foreign_at_start:
        result["warning"] = "Another SCIA is running on this computer; LLSM leaves it alone."
    if not was_ready and session.start_tries > 1:
        result["second_start"] = True  # SCIA's own start gave up once; the next one worked
    return result


def _members_and_cases(ctx: LlsmContext) -> tuple[list[str], list[str]]:
    snap = ctx.builder.snapshot() if ctx.builder is not None else {}
    return [b["name"] for b in snap.get("beams") or []], [c["name"] for c in snap.get("load_cases") or []]


def _check_stability(ctx: LlsmContext) -> stability.Stability:
    """Find free motions, hold the unloaded ones with extra support restraints (stability.check)."""
    report = stability.check(**ctx.builder.stability_input())
    ctx.builder.apply_extras(report.extras)
    ctx.stability = report
    return report


def _stability_fields(report: stability.Stability) -> dict:
    out: dict = {}
    if report.sentence():
        out["also_held"] = {k: sorted(v) for k, v in report.extras.items()}
        out["stability_note"] = report.sentence()
    if report.refusals:
        out["cannot_calculate"] = report.refusals
    if report.warnings:
        out["stability_warning"] = " ".join(report.warnings)
    return out


NOT_LANDED = (
    "SCIA did not take the model in: load case(s) {missing} are not in its project. SCIA's receiver started the "
    "push and did not finish it (seen now and then; docs/verify/calc-run.md). LLSM closed its SCIA and kept the "
    "model: call launch_scia, then push_model again."
)


def _missing_cases(path: Path, cases: list[str]) -> list[str]:
    """The model's load cases that a saved SCIA project does not have: the push did not land."""
    found = esa_file.names_by_table(Path(path).read_bytes(), (esa_file.CASE_TABLE,))[esa_file.CASE_TABLE]
    return [c for c in cases if c not in found]


def _check_landed(ctx: LlsmContext, cases: list[str]) -> list[str]:
    """Save a probe copy of SCIA's project and look for the model's load cases. [] when they are all there
    (or there is nothing to look for, or the probe could not be saved: then run_analysis checks again)."""
    if not cases:
        return []
    probe = ctx.session.temp_folder / f"llsm-probe-{time.time_ns()}.esa"
    try:
        if not ctx.session.save_project_as(probe, timeout_s=300) or not probe.is_file():
            return []
        return _missing_cases(probe, cases)
    finally:
        probe.unlink(missing_ok=True)


def push_model(ctx: LlsmContext) -> dict:
    """Open a copy of the start model (or SCIA's empty file without one) and push the ADM model into it."""
    if ctx.builder is None:
        return {"ok": False, "error": "no builder initialized — call new_model first"}
    sess = ctx.ensure_session()
    report = _check_stability(ctx)  # before the push: SCIA gets the supports with their extra restraints
    ctx.builder.validate()

    import SCIA.OpenAPI.Utils as SciaUtils
    from SCIA.OpenAPI import SaveMode
    from SciaTools.Kernel.ModelExchangerExtension.Models.Exchange import AdmChangeStatus
    model = ctx.builder.model
    temp = sess.temp_folder
    start = start_model.find()

    def _open_and_push():
        if sess.project is not None:  # one project at a time; it also frees the previous start-model copy
            try:
                sess.project.CloseProject(SaveMode.SaveChangesNo)
            except Exception:
                pass
        if start is not None:
            template = temp / f"llsm-start-{time.time_ns()}.esa"
            shutil.copyfile(start, template)
        else:
            template = Path(SciaUtils.SciaFileGetter().PrepareBasicEmptyFile(str(temp)))
        proj = sess.env.OpenProject(str(template))
        sess.set_project(proj)

        errors = []
        for elem in model:
            r = proj.Model.CreateAdmObject(elem)
            if r.PartialAddResult.Status != AdmChangeStatus.Ok:
                errors.append({"name": elem.Name, "errors": [str(e) for e in r.PartialAddResult.Errors]})
        proj.Model.RefreshModel_ToSCIAEngineer()
        return template, errors

    # 5 minutes is generous for big models; the failure mode we care about
    # (AdmToAdm eErrFail) hangs forever, so any finite cap recovers cleanly.
    try:
        with ScopedAnswer(lambda: set(sess.own_pids), OLD_SECTIONS_QUESTION):
            template, errors = sess.submit(_open_and_push, timeout_s=300)
    except TimeoutError as e:
        return {"ok": False, "error": str(e), "wedged": True}
    ctx.project_opened = True
    ctx.mesh_dirty = True
    ctx.calc_checked = False
    ctx.start_copy = template if start is not None else None
    _remove_old_start_copies(temp, keep=ctx.start_copy)
    ctx.pushed_items = ctx.builder.item_count()
    ctx.synced_extras = ctx.builder.extras
    ctx.model_changed()
    members, cases = _members_and_cases(ctx)
    try:
        missing = _check_landed(ctx, cases) if not errors else []
    except TimeoutError as e:
        return {"ok": False, "error": str(e), "wedged": True}
    if missing:  # SCIA's hub is left unable to take these objects again: a fresh SCIA is needed
        ctx.close_session()
        return {"ok": False, "not_landed": True, "error": NOT_LANDED.format(missing=", ".join(missing))}
    out = {"ok": not errors, "errors": errors, "items_pushed": ctx.pushed_items, "mesh_dirty": ctx.mesh_dirty,
           "start_model": start is not None}
    if start is not None:
        out["calc_estimate_s"] = calc.estimate_seconds(len(members), len(cases))
    else:
        out["warning"] = NO_START_MODEL
    out.update(_stability_fields(report))
    return out


def _remove_old_start_copies(folder: Path, keep: Path | None) -> None:
    """Start-model copies (36 MB each) of earlier pushes; one SCIA still has open is locked and stays."""
    for old in Path(folder).glob("llsm-start-*.esa"):
        if keep is None or old.resolve() != Path(keep).resolve():
            try:
                old.unlink()
            except OSError:
                pass


# Said by run_analysis and both result tools when the project is SCIA's empty file. Measured 2026-11-23 on
# SCIA 24.0.3015.64 (docs/verify/calc-run.md): the OpenAPI's RunCalculation sends SCIA's "hidden linear
# calculation", which SCIA's configuration allows for SCIA's internal use only; it calculates nothing.
NOT_CALCULATED = (
    "The model is in SCIA with a mesh, but SCIA made no results, so there is nothing to read. "
    "The calculation command LLSM can send is reserved for SCIA's own internal use and did nothing "
    "on this licence. Calculate the model in SCIA itself to see the results there; LLSM cannot read them back yet."
)
NO_START_MODEL = (
    "This computer has no LLSM start model, so the model is pushed into SCIA's empty file and cannot be "
    "calculated from the chat. Once: `llsm start-model <template.esa>` (docs/verify/calc-run.md)."
)
NO_ROWS = (
    "SCIA calculated a copy but gave no results for these members. LLSM found no free motion in the model, "
    "so the cause is unknown: check the model in SCIA (supports, members that do not share a node)."
)
STALE = ("The model was changed while SCIA calculated, so that result is thrown away. "
         "Call run_analysis again to calculate the model as it is now.")
FROM_A_COPY = ("These numbers come from a calculated copy of the model; the SCIA window itself is not "
               "calculated. SCIA exports the member ends and the extremes per member, not every section.")
COPY_CALCULATED = "SCIA calculated a copy of the model; the SCIA window itself is not calculated."
# A small model's forces and deflections come with run_analysis's own answer: a model that skips the result
# tools then has SCIA's numbers anyway (a local model made a table up instead, docs/verify/tool-parity.md).
RESULTS_IN_ANSWER_MAX_ROWS = 12  # load cases x members
READING_WITH_RESULTS = (
    "Report forces and deflections only from `results` (SCIA's numbers for this model), or for another member "
    "or case from get_beam_inner_forces / get_beam_deflection. Do not estimate, interpolate or compute a value; "
    "a hand check may be added only when it is called a hand check."
)
READING_WITHOUT_RESULTS = (
    "This answer holds no forces or deflections ({members} members x {cases} load cases). Call "
    "get_beam_inner_forces(beam, load_case) and get_beam_deflection(beam, load_case) for what the engineer "
    "asks and report only what they return."
)
MATERIAL_NOTE = ("Material {names} has no grade SCIA is known to calculate with (none, or one of an unclear kind): "
                 "SCIA may use a default for it (concrete: E about 27 GPa, 2500 kg/m3). Forces are right only when "
                 "all members share one material; deflections are not given. Give a concrete or steel grade "
                 "(e.g. C30/37, S235).")


def _material_note(ctx: LlsmContext) -> str | None:
    ungraded = ctx.builder.ungraded_in_use() if ctx.builder is not None else []
    return MATERIAL_NOTE.format(names=", ".join(ungraded)) if ungraded else None


def _calc_status(job_id: str, wait_s: float | None = None) -> dict:
    status = calc_jobs.wait(job_id, MAX_WAIT_S if wait_s is None else wait_s)
    status.setdefault("calculated", None if status.get("status") == "running" else False)
    if status.get("ok") is False and "error" not in status and status.get("problems"):
        status["error"] = status["problems"][0]  # a crashed job: the same key every other failure uses
    return status


def _store_results(ctx: LlsmContext, version: int, run: dict, members: list[str], cases: list[str]) -> dict:
    """Keep a finished calculation's results, if the model is still the one that was calculated."""
    base = {"seconds": run.get("seconds"), "esa_xml": run.get("esa_xml")}
    without = sorted(m for m in members if not any(m in run["results"].get(c, {}) for c in cases))
    with ctx.lock:
        if ctx.model_version != version:
            return {**base, "ok": False, "calculated": False, "stale": True, "error": STALE}
        if not run["ok"] or len(without) == len(members):  # rows, but none for this model's members, is no result
            error = run["problems"][0] if run["problems"] else NO_ROWS
            return {**base, "ok": False, "calculated": False, "error": error, "problems": run["problems"]}
        ctx.results = {"version": version, "cases": run["results"]}
        ctx.last_calc_ok = True
    out = {**base, "ok": True, "calculated": True, "load_cases": cases, "members": len(members), "note": FROM_A_COPY}
    note = _material_note(ctx)
    if note:
        out["material_note"] = note
    if without:
        out["members_without_results"] = without
        out["warning"] = NO_ROWS
    return out


def _with_numbers(ctx: LlsmContext, status: dict) -> dict:
    """A calculated answer with SCIA's numbers for a small model, or else the way to get them.

    Every path of run_analysis that says calculated true goes through here, so the answer never says
    "these numbers" without numbers. The numbers are what the result tools give for the same member and case.
    """
    if status.get("calculated") is not True:
        return status
    out = dict(status)
    members, cases = _members_and_cases(ctx)
    results = ctx.current_results()
    if results is not None and len(members) * len(cases) <= RESULTS_IN_ANSWER_MAX_ROWS:
        stored = list(results["cases"])
        out["results"], refusal = _results_in_answer(ctx, results, [c for c in cases if c in stored] or stored)
        if refusal:
            out["deflections_not_given"] = refusal
        out["reading"], out["note"] = READING_WITH_RESULTS, FROM_A_COPY
    else:
        out["reading"] = READING_WITHOUT_RESULTS.format(members=len(members), cases=len(cases))
        out["note"] = COPY_CALCULATED
    return out


def _results_in_answer(ctx: LlsmContext, results: dict, cases: list[str]) -> tuple[dict, str | None]:
    """Per load case and member: positions and the non-zero forces (kN, kNm), deflections (mm), the case's
    largest deflection. Built from get_beam_inner_forces / get_beam_deflection, in their display units only."""
    out: dict = {}
    refusal = None
    for case in cases:
        entry: dict = {"members": {}}
        for member in sorted(results["cases"].get(case, {})):
            got: dict = {}
            forces = get_beam_inner_forces(ctx, member, case)
            if forces.get("ok"):
                got["forces"] = {"positions_m": forces["positions_m"], "values_kN_kNm": forces["values_kN_kNm"]}
            bend = get_beam_deflection(ctx, member, case)
            if bend.get("ok"):
                if bend["positions_m"]:
                    got["deflection"] = {"positions_m": bend["positions_m"], "uz_mm": bend["uz_mm"]}
                if "model_extreme" in bend:
                    entry["model_extreme"] = bend["model_extreme"]
            elif bend.get("reliable") is False:
                refusal = bend["error"]
            if got:
                entry["members"][member] = got
        out[case] = entry
    return out, refusal


def run_analysis(ctx: LlsmContext, confirm: bool = False) -> dict:
    """Calculate the pushed model: mesh it in SCIA, save a copy, let SCIA's batch program calculate it.

    ok is True only when SCIA's results came back for this model. A calculation that outlasts one call
    keeps running: call run_analysis again to wait for it. Above ``calc.CONFIRM_ABOVE_S`` estimated,
    nothing happens without ``confirm``. Without a start model nothing can be calculated.
    """
    if not ctx.project_opened:
        return {"ok": False, "error": "no project open — call push_model first"}
    running = calc_jobs.running()
    if running is not None:
        return _with_numbers(ctx, _calc_status(running.id))
    if ctx.current_results() is not None and ctx.calc_job is not None and calc_jobs.get(ctx.calc_job) is not None:
        # nothing changed since the last calculation (an edit or push drops results): give that one again
        return _with_numbers(ctx, {**_calc_status(ctx.calc_job, 0), "already_calculated": True})
    sess = ctx.session
    needs_mesh = ctx.mesh_dirty

    def _mesh():
        if needs_mesh:
            sess.project.CreateMesh()

    if ctx.start_copy is None:
        try:
            sess.submit(_mesh, timeout_s=600)
        except TimeoutError as e:
            return {"ok": False, "error": str(e), "wedged": True}
        ctx.mesh_dirty, ctx.calc_checked = False, True
        return {"ok": False, "calculated": False, "remeshed": needs_mesh, "error": NOT_CALCULATED, "hint": NO_START_MODEL}

    if ctx.builder.item_count() != ctx.pushed_items:
        return {"ok": False, "calculated": False,
                "error": "Objects were added after push_model and are not in SCIA yet: call push_model again, then run_analysis."}
    members, cases = _members_and_cases(ctx)
    if not members or not cases:
        return {"ok": False, "calculated": False, "error": "The model has no member or no load case: nothing to calculate."}
    report = _check_stability(ctx)
    if report.refusals:  # SCIA would calculate for half a minute and give nothing
        return {"ok": False, "calculated": False, "unstable": True, "error": " ".join(report.refusals)}
    if ctx.builder.extras != ctx.synced_extras:
        return {"ok": False, "calculated": False, **_stability_fields(report),
                "error": "The supports LLSM holds extra changed since SCIA got the model: call push_model again, "
                         "then run_analysis."}
    estimate = calc.estimate_seconds(len(members), len(cases))
    if estimate > calc.CONFIRM_ABOVE_S and not confirm:
        return {"ok": False, "calculated": False, "needs_confirmation": True, "calc_estimate_s": estimate,
                "message": f"Calculating takes about {estimate} s. Ask the engineer, then call run_analysis(confirm=true)."}

    try:
        sess.submit(_mesh, timeout_s=600)
    except TimeoutError as e:
        return {"ok": False, "error": str(e), "wedged": True}
    ctx.mesh_dirty, ctx.calc_checked = False, True
    folder = Path(tempfile.mkdtemp(prefix="llsm-calc-"))
    saved = folder / "model.esa"
    with ctx.lock:
        version = ctx.model_version
    try:
        if not sess.save_project_as(saved, timeout_s=300) or not saved.is_file():
            shutil.rmtree(folder, ignore_errors=True)
            return {"ok": False, "calculated": False, "error": "SCIA did not save a copy of the model to calculate."}
    except TimeoutError as e:
        shutil.rmtree(folder, ignore_errors=True)
        return {"ok": False, "error": str(e), "wedged": True}
    missing = _missing_cases(saved, cases)
    if missing:  # an edit or the push did not reach SCIA: the batch run would refuse the case classes
        shutil.rmtree(folder, ignore_errors=True)
        ctx.close_session()
        return {"ok": False, "calculated": False, "not_landed": True,
                "error": NOT_LANDED.format(missing=", ".join(missing))}
    allow = sess.own_pids

    def work(progress) -> dict:
        try:
            run = calc.calculate(saved, cases, folder, allow, progress=progress)
        finally:
            shutil.rmtree(folder, ignore_errors=True)  # a 36 MB copy per calculation
        return _store_results(ctx, version, run, members, cases)

    job = calc_jobs.start(ctx.model_name or "model", work)
    ctx.calc_job = job.id
    return _with_numbers(ctx, {**_calc_status(job.id), "calc_estimate_s": estimate, "remeshed": needs_mesh})


def close_scia(ctx: LlsmContext) -> dict:
    ctx.close()
    return {"ok": True}


# ===================================================================
# Tools: model edits (in-memory ADM mutation + auto re-sync to SCIA)
# ===================================================================

def _propagate_edit(ctx: LlsmContext) -> str | None:
    """Auto-push the in-memory ADM change to SCIA's data server.

    Returns None on success, or a short error string the caller should attach
    as `sync_warning` in the tool response. We never raise: the ADM mutation
    has already happened and the LLM needs a structured result, not an
    exception bubbling out of a successful edit path.

    Sets mesh_dirty unconditionally so the next run_analysis re-meshes —
    even when the SCIA-side sync fails, the ADM is now ahead of the mesh.

    Skips the SCIA sync when no project is open yet: edits live in the
    builder and the next push_model will carry them across.

    Diagnosed bug (q-388): bare RefreshModel_ToSCIAEngineer() does NOT push
    in-place mutations of existing ADM objects to SCIA's data store. It only
    appears to flush newly-created objects (the push_model path queues them
    via CreateAdmObject before refreshing). For updates, we use
    TrySynchronizeModel(adm_model) which does a diff-aware full-model sync
    and can propagate changes to existing items. RefreshModel is still
    called as a belt-and-suspenders flush after.
    """
    ctx.mesh_dirty = True
    ctx.model_changed()  # earlier results no longer describe the model
    if ctx.builder is not None:
        before = ctx.builder.extras
        _check_stability(ctx)  # an edit can free or hold a motion: the extras follow the model
        ctx.stability_changed = ctx.builder.extras != before
    if not ctx.project_opened or ctx.session is None:
        return None
    sess = ctx.session
    proj = sess.project
    if proj is None:
        return None
    if ctx.builder is None:
        return None
    adm_model = ctx.builder.model
    def _sync():
        # TrySynchronizeModel does a diff-and-sync of the WHOLE model to
        # SCIA's data store, including in-place mutations. Returns Boolean
        # indicating success.
        ok = proj.Model.TrySynchronizeModel(adm_model)
        # Belt-and-suspenders: flush any pending changes to the UI as well.
        proj.Model.RefreshModel_ToSCIAEngineer()
        return ok
    try:
        ok = sess.submit(_sync)
    except Exception as e:
        return f"ADM updated but SCIA sync failed: {type(e).__name__}: {e}"
    if ok is False:
        return "TrySynchronizeModel returned False — SCIA may not have applied the edit"
    ctx.synced_extras = ctx.builder.extras
    return None


def _attach_warning(ctx: LlsmContext, result: dict, warn: str | None) -> dict:
    if warn:
        result["sync_warning"] = warn
    report = ctx.stability
    if report is not None and (ctx.stability_changed or report.refusals or report.warnings):
        result.update(_stability_fields(report))  # an edit that makes a mechanism says so at once
        if ctx.stability_changed and not report.extras:
            result["also_held"] = {}  # what LLSM held extra before is released again
    ctx.stability_changed = False
    return result


def update_node(ctx: LlsmContext, name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
    """Move an existing node to new coordinates.

    The builder rolls back the X/Y/Z assignment if the .NET property write
    throws (rare for in-memory ADM); the resulting model is not validated
    here, so structural problems surface later when SCIA meshes the model.
    On failure we return the list of beams that reference this node, so the
    LLM has context about what's coupled to the move (it may want to delete
    or re-route them).
    """
    if ctx.builder is None:
        return {"ok": False, "error": "no builder — call new_model first"}
    try:
        ctx.builder.update_node(name, x_mm, y_mm, z_mm)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        deps: list[str] = []
        try:
            deps = ctx.builder.find_dependents(name)
        except Exception:
            pass
        return {"ok": False, "error": f"update rejected: {type(e).__name__}: {e}",
                "rolled_back": True, "dependent_beams": deps}
    warn = _propagate_edit(ctx)
    return _attach_warning(
        ctx,
        {"ok": True, "name": name, "xyz_mm": [x_mm, y_mm, z_mm], "mesh_dirty": True},
        warn,
    )


def refresh_from_scia(ctx: LlsmContext) -> dict:
    """Trigger SCIA's internal engine->store refresh. Does NOT read ADM back.

    IMPORTANT (verified, phase0/spike_open_readback.py against SCIA v24):
    the OpenAPI is push-only. RefreshModel_FromSCIAEngineer() returns void and
    there is no way to read SCIA's model back into the in-memory ADM — the
    Structure exposes no AnalysisModel, and TrySynchronizeModel does not fill a
    passed-in model either. So this call does NOT update the builder; an
    immediately-following get_node_position / model_summary still reflects the
    in-memory ADM (what we pushed), not independently re-read SCIA truth.

    Kept only as a low-level pass-through to SCIA's refresh routine. A model the
    OpenAPI did not itself build cannot be inspected or edited through this API;
    see docs/verify/phase0-route.md for the file route.
    """
    if ctx.session is None or ctx.session.project is None:
        return {"ok": False, "error": "no project open"}
    sess = ctx.session
    proj = sess.project
    try:
        sess.submit(lambda: proj.Model.RefreshModel_FromSCIAEngineer())
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "info": "SCIA engine->store refresh triggered; "
            "in-memory ADM is unchanged (OpenAPI read-back is not supported)"}


def get_node_position(ctx: LlsmContext, name: str) -> dict:
    """Read the (x, y, z) position of a node from the in-memory ADM model.

    Useful for the LLM to verify its own edits ('did update_node actually
    land?') and for human/diagnostic introspection without leaving SCIA's
    UI as the only source of truth.
    """
    if ctx.builder is None:
        return {"ok": False, "error": "no builder - call new_model first"}
    try:
        x, y, z = ctx.builder.get_node_position(name)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "name": name, "xyz_mm": [x, y, z]}


def delete_object(ctx: LlsmContext, name: str, cascade: bool = False) -> dict:
    """Delete an ADM object by name.

    Without cascade, refuses if dependents exist and returns the blocker list.
    With cascade=True, recursively removes dependents first.
    """
    if ctx.builder is None:
        return {"ok": False, "error": "no builder — call new_model first"}
    try:
        deleted = ctx.builder.delete_object(name, cascade=cascade)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except ValueError as e:
        # The builder packs blocker names into args[0] when dependents exist
        blockers = e.args[0] if e.args and isinstance(e.args[0], list) else []
        return {"ok": False, "error": "dependents exist — pass cascade=True or delete them first",
                "blockers": blockers}
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}
    warn = _propagate_edit(ctx)
    return _attach_warning(ctx, {"ok": True, "deleted": deleted, "mesh_dirty": True}, warn)


def set_line_load_magnitude(ctx: LlsmContext, name: str, magnitude_kn_per_m: float) -> dict:
    """Adjust the magnitude of an existing line load (kN/m)."""
    if ctx.builder is None:
        return {"ok": False, "error": "no builder — call new_model first"}
    try:
        ctx.builder.set_line_load_magnitude(name, magnitude_kn_per_m)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    warn = _propagate_edit(ctx)
    return _attach_warning(
        ctx,
        {"ok": True, "name": name, "q_kNpm": magnitude_kn_per_m, "mesh_dirty": True},
        warn,
    )


def set_member_cross_section(ctx: LlsmContext, name: str, cross_section: str) -> dict:
    """Swap the cross-section of an existing curve member."""
    if ctx.builder is None:
        return {"ok": False, "error": "no builder — call new_model first"}
    try:
        ctx.builder.set_member_cross_section(name, cross_section)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    warn = _propagate_edit(ctx)
    return _attach_warning(
        ctx,
        {"ok": True, "name": name, "section": cross_section, "mesh_dirty": True},
        warn,
    )


def set_member_endpoints(ctx: LlsmContext, name: str, node_a: str, node_b: str) -> dict:
    """Re-route a beam between two existing nodes. Try-or-rollback."""
    if ctx.builder is None:
        return {"ok": False, "error": "no builder — call new_model first"}
    try:
        ctx.builder.set_member_endpoints(name, node_a, node_b)
    except KeyError as e:
        return {"ok": False, "error": str(e)}
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": f"endpoint reroute rejected: {type(e).__name__}: {e}",
                "rolled_back": True}
    warn = _propagate_edit(ctx)
    return _attach_warning(
        ctx,
        {"ok": True, "name": name, "between": [node_a, node_b], "mesh_dirty": True},
        warn,
    )


# ===================================================================
# Tools: results (from the last run_analysis of this model version)
# ===================================================================

RESULT_KINDS = ("inner_forces", "deformation")
# Display units for the SI values the export gives (N, Nm, m, rad).
_DISPLAY = {"N": ("kN", 1e-3), "Vy": ("kN", 1e-3), "Vz": ("kN", 1e-3),
            "Mx": ("kNm", 1e-3), "My": ("kNm", 1e-3), "Mz": ("kNm", 1e-3)}
DEFLECTION_NOT_GIVEN = (
    "Deflections are not given for this model: material {names} has no grade SCIA is known to calculate with, "
    "so its stiffness may be SCIA's default. Give every material a concrete or steel grade (e.g. C30/37, S235), "
    "push and calculate again."
)
DEFLECTION_NOTE = (
    "Displacements in the global axes (uz up positive). SCIA's export gives a few sections per member (its "
    "ends and extremes; a member can miss some), not every section; model_extreme is the largest vertical "
    "deflection of the whole model in this case."
)


def _results_or_error(ctx: LlsmContext) -> tuple[dict | None, dict | None]:
    results = ctx.current_results()
    if results is not None:
        return results, None
    if ctx.project_opened and ctx.calc_checked and ctx.start_copy is None:
        return None, {"ok": False, "calculated": False, "error": NOT_CALCULATED, "hint": NO_START_MODEL}
    return None, {"ok": False, "error": "no analysis results available — call run_analysis first"}


def _load_beam_result(ctx, beam_name: str, load_case: str, result_kind: str) -> dict:
    """One member's rows of one load case from the last calculation: positions and SI values per magnitude."""
    if result_kind not in RESULT_KINDS:
        return {"ok": False, "error": f"unknown result_kind {result_kind!r}; use 'inner_forces' or 'deformation'"}
    results, error = _results_or_error(ctx)
    if error is not None:
        return error
    case = results["cases"].get(load_case)
    if case is None:
        return {"ok": False, "error": f"no results for load case {load_case!r}; calculated cases: {sorted(results['cases'])}"}
    if result_kind == "deformation":
        return _deflection(ctx, beam_name, load_case, case)
    member = case.get(beam_name)
    if member is None or not member["forces"]:
        return {"ok": False, "error": f"no results for member {beam_name!r} in {load_case!r}; members with results: {sorted(case)}"}
    rows = member["forces"]
    magnitudes = {name: [r.get(name, 0.0) for r in rows] for name in _DISPLAY}
    summary = {name: {"min": min(v), "max": max(v), "abs_max": max(abs(x) for x in v)} for name, v in magnitudes.items()}
    shown = {
        f"{name} ({unit})": [round(v * factor, 2) for v in magnitudes[name]]
        for name, (unit, factor) in _DISPLAY.items() if any(abs(v) > 1e-9 for v in magnitudes[name])
    }
    out = {
        "ok": True,
        "beam": beam_name,
        "load_case": load_case,
        "kind": result_kind,
        "sections": len(rows),
        "positions_m": [round(r["dx_m"], 3) for r in rows],
        "magnitudes": magnitudes,
        "summary_per_magnitude": summary,
        "values_kN_kNm": shown,
        "note": FROM_A_COPY,
    }
    note = _material_note(ctx)
    if note:
        out["material_note"] = note
    return out


def _deflection(ctx, beam_name: str, load_case: str, case: dict) -> dict:
    """Deflections of one member in one case from the export, with the model's extreme (DEFLECTION_NOTE)."""
    ungraded = ctx.builder.ungraded_in_use() if ctx.builder is not None else []
    if ungraded:
        return {"ok": False, "calculated": True, "reliable": False,
                "error": DEFLECTION_NOT_GIVEN.format(names=", ".join(ungraded))}
    if beam_name not in ctx.builder.member_names():
        return {"ok": False, "error": f"no member named {beam_name!r}; members: {sorted(ctx.builder.member_names())}"}
    extreme = None
    for member, entry in case.items():
        for r in entry["deformations"]:
            if "Uz" in r and (extreme is None or abs(r["Uz"]) > abs(extreme["uz"])):
                extreme = {"uz": r["Uz"], "member": member, "dx_m": r["dx_m"]}
    rows = case.get(beam_name, {}).get("deformations", [])
    out = {
        "ok": True, "beam": beam_name, "load_case": load_case, "kind": "deformation", "reliable": True,
        "positions_m": [round(r["dx_m"], 3) for r in rows],
        "uz_mm": [round(r.get("Uz", 0.0) * 1e3, 3) for r in rows],
        "rotations_mrad": {name: [round(r.get(name, 0.0) * 1e3, 4) for r in rows] for name in ("Fix", "Fiy", "Fiz")},
        "note": DEFLECTION_NOTE,
    }
    if extreme is not None:
        out["model_extreme"] = {"uz_mm": round(extreme["uz"] * 1e3, 3), "member": extreme["member"],
                                "position_m": round(extreme["dx_m"], 3)}
    if not rows:
        out["no_rows"] = (f"SCIA's export has no deflection for {beam_name} in this case; model_extreme is the "
                          "largest in the model.")
    return out


def get_beam_inner_forces(ctx: LlsmContext, beam: str, load_case: str) -> dict:
    """Read beam internal forces (N, Vy, Vz, Mx, My, Mz) for a load case, from the last run_analysis.

    Positions in metres along the member; ``magnitudes`` in N and N·m, ``values_kN_kNm`` the same in kN
    and kNm. The sections are the ones SCIA exports: member ends and extremes.
    """
    return _load_beam_result(ctx, beam_name=beam, load_case=load_case, result_kind="inner_forces")


def model_contents(ctx: LlsmContext, model_path: str, part: str | None = None, name: str | None = None,
                   kind: str | None = None, cases: str | None = None, include_generated: bool = False) -> dict:
    """What is in a saved model (combinations, result classes, supports, loads); read-only, no SCIA needed.

    ``ctx`` is unused: the answer comes from the file, not from the model being built in the chat."""
    from ..contents import overview
    from . import model_lookup

    found = model_lookup.resolve_model(model_path)
    if found.path is None:
        return {"ok": False, "model": model_path, "candidates": found.candidates, "problem": found.problem}
    return overview.model_contents(found.path, part, name, kind, cases, include_generated)


def get_beam_deflection(ctx: LlsmContext, beam: str, load_case: str) -> dict:
    """Deflections (mm) and rotations (mrad) of a member, with the model's largest deflection in that case.

    Given only when every material a member uses has a grade from SCIA's library (DEFLECTION_NOT_GIVEN).
    """
    return _load_beam_result(ctx, beam_name=beam, load_case=load_case, result_kind="deformation")
