"""LLSM MCP server — exposes the SCIA tool surface to any MCP client.

Two transports:

* **stdio** (default): legacy mode, used by the original `.mcp.json` flow where
  Claude Code spawns one server per chat turn. SCIA is launched lazily on first
  tool call and torn down at process exit. Backwards compatible.

* **HTTP** (--http): persistent server. Started ONCE by the panel for the whole
  session; SCIA + the in-memory ADM model survive across LLM turns so the
  engineer can chat iteratively (e.g. "now move the support 1 m left").

  Lifecycle in HTTP mode is owned by the **panel**, not the LLM:
  - close_scia is NOT registered as an MCP tool (the LLM never sees it).
  - shutdown_server is NOT an MCP tool either.
  - Teardown happens via POST /admin/shutdown (token-gated) or signal.

Usage
-----
    # Standalone debug, stdio:
    python -m llsm.mcp_server

    # Persistent HTTP (called by panel.py):
    python -m llsm.mcp_server --http \
        --port-file C:/path/port.txt \
        --pid-file C:/path/mcp.pid
"""
from __future__ import annotations
import argparse
import asyncio
import atexit
import functools
import json
import os
import secrets
import signal
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import anyio
import uvicorn
from mcp.server.fastmcp import FastMCP

from . import bedding as bedding_tools
from . import moving_load as moving_load_tools
from . import report as report_tools
from .answer_rules import ANSWER_RULES
from .llm.tools import TOOL_DEFS as _TOOL_DEFS
from .mcp_guard import GuardMiddleware
from .scia import esa_xml
from .scia.autoclick import SciaDialogPending
from .scia.loader import load as load_scia
from .scia import tools as scia_tools
from .scia import model_lookup
from .scia.tools import LlsmContext


# Single-worker executor for tool bodies. FastMCP runs sync tools directly on
# its asyncio event loop, which means a long SCIA call (launch_scia takes
# 30-60 s, push_model can hang on AdmToAdm errors) blocks /admin/ping too —
# the panel watchdog then false-trips and force-kills the server mid-launch.
# Offloading to a worker thread keeps the loop responsive. max_workers=1 so
# tool calls serialise around the shared LlsmContext (claude rarely fires
# parallel MCP calls but we don't rely on that).
_TOOL_EXEC = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llsm-tool")


def _find_model(model_path: str, action: str) -> tuple[Path | None, dict | None]:
    """The engineer's model from a path or a bare file name; or the result that says why not (and the candidates)."""
    found = model_lookup.resolve_model(model_path)
    if found.path is not None:
        return found.path, None
    return None, {
        "ok": False, "action": action, "model": model_path, "saved_by": None, "candidates": found.candidates,
        "problems": [found.problem], "warnings": [],
    }


def _state_block(result: dict) -> dict:
    """What the model is working on, attached to every tool result."""
    if "saved_by" in result:  # a bedding or moving-load result: the model is a file
        return {"model": result.get("model"), "saved_by": result.get("saved_by")}
    session = _ctx.session
    if session is None:
        scia = "not launched"
    elif session.pending_dialog is not None:
        scia = "waiting for an answer in SCIA"
    elif _ctx.last_calc_ok:
        scia = "analysed"
    elif _ctx.project_opened:
        scia = "pushed"
    else:
        scia = "launched"
    items = _ctx.builder.item_count() if _ctx.builder is not None else 0
    return {"model": _ctx.model_name, "counts": {"items": items}, "scia": scia}


def _run_tool(fn: Callable, args: tuple, kwargs: dict):
    """Run a tool body: a dialog SCIA waits on becomes a clear result, and every result carries the state."""
    try:
        result = fn(*args, **kwargs)
    except SciaDialogPending as exc:
        result = exc.as_result()
    if not isinstance(result, dict):
        return result
    pending = _ctx.session.pending_dialog if _ctx.session is not None else None
    if pending is not None and not result.get("ok", True) and not isinstance(result.get("error"), dict):
        result = SciaDialogPending(pending).as_result()  # a tool body caught it and flattened it to text
    try:
        result["state"] = _state_block(result)
    except Exception as exc:  # the state is a courtesy; it must not cost the result
        print(f"[mcp] state block failed: {exc}", file=sys.stderr)
    return result


def _async_tool(mcp: FastMCP, fn: Callable, executor: ThreadPoolExecutor | None = _TOOL_EXEC):
    """Register `fn` as an MCP tool that runs in the worker executor.

    ``executor=None`` runs it on the loop's default pool instead: for a tool that only waits
    (report_status), so it neither blocks nor queues behind the one worker the other tools share.

    Preserves the function's signature (via functools.wraps) so FastMCP can
    derive the JSON schema from the original type hints — verified against
    mcp 1.27 FuncMetadata which follows __wrapped__.
    """
    @functools.wraps(fn)
    async def _wrapped(*args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            executor, lambda: _run_tool(fn, args, kwargs)
        )
    mcp.tool()(_wrapped)
    return _wrapped


_MODEL_CONTENTS_DOC = next(t["description"] for t in _TOOL_DEFS if t["name"] == "model_contents")

# --- Shared instructions string (used by both transports) ---
INSTRUCTIONS_BASE = (
    "LLSM drives SCIA Engineer to build structural models from natural language.\n\n"
    "Strict workflow:\n"
    "  1. new_model(name=...)\n"
    "  2. add_material -> add_rectangular_section -> add_node(s) -> add_beam(s)\n"
    "     -> add_*_support -> add_load_group -> add_load_case -> add_line_load\n"
    "  3. launch_scia -> push_model -> run_analysis\n\n"
    "Units: lengths in mm; line loads in kN/m. Z axis is vertical (up positive); "
    "for gravity-like downward loads use direction='Z' with a NEGATIVE magnitude.\n\n"
    "Names must be unique per model; a duplicate is refused, use another name or delete_object first.\n\n"
    "To put soil beddings on the piles of an existing saved model, use bedding_preview, then bedding_apply.\n\n"
    "The engineer names a saved model by its file name (e.g. brugdek.esa): pass that name as model_path; the "
    "tools find it under the Documents folders (or LLSM_MODEL_DIRS). Never ask for a full path first; ask only "
    "when a tool lists several candidates.\n\n"
    "Traffic on a saved model with a plate deck (verkeer, verkeersbelasting, LM1, tandem, rijdende belasting, "
    "wiellasten): call moving_load_preview with model_path and rule='toetsmodel' and nothing else: no path_mm, "
    "step_mm or thickness_mm unless the engineer gives them; the axis and the thickness come from the model. Show "
    "the preview (groups, cases, rule.axis_mm, rule.thickness_mm) and ask once whether to write (not when the "
    "engineer already asked to write it); then moving_load_apply with the same arguments. The even-step route "
    "(path_mm and step_mm, no rule) is only for an explicit step or a custom axle list.\n\n"
    "For a results report of an existing saved model: report_preview, then report_write, "
    "then report_status until it is done.\n\n"
    "Questions about what is in a saved model (combinations and their factors, result classes, supports, "
    "hinges, the loads of a case): model_contents with the file name; narrow it with part, name, kind and "
    "cases instead of asking for everything. Say what it lists under not_read, names_only, left_out and filters_ignored.\n\n"
    "Calculating a model built in the chat: push_model gives calc_estimate_s. Before run_analysis tell the "
    "engineer in their language that you calculate it and roughly how long it takes (e.g. 'ik reken het door, dat duurt ongeveer 40 s'). run_analysis may answer needs_confirmation (a long calculation): ask the engineer "
    "once, then call run_analysis(confirm=true). status running: call run_analysis again. With the results, say "
    "they come from a calculated copy and the SCIA window itself is not calculated. Support reactions are not "
    "available. Give every material the grade the engineer names (add_material grade, or name 'C30/37', 'S235'); "
    "without a grade deflections are not given. push_model may say LLSM holds a support in more directions "
    "(stability_note): tell the engineer in one sentence. When run_analysis is refused as a mechanism, say what "
    "can move and ask which support to add. A name refused as reserved belongs to LLSM's start model: pick another.\n\n"
    + ANSWER_RULES
)

INSTRUCTIONS_PERSISTENT = (
    INSTRUCTIONS_BASE
    + "\n\nThis is a PERSISTENT session. SCIA and the in-memory model survive between "
    "turns. Treat each user message as a continuation of the same project. "
    "Do NOT attempt to close SCIA — the panel manages its lifecycle.\n\n"
    "Prefer edit primitives (update_node, delete_object, set_line_load_magnitude, "
    "set_member_cross_section, set_member_endpoints) over rebuilding from scratch.\n\n"
    "Edit semantics:\n"
    "  - delete_object refuses if dependents exist and returns the blocker list. "
    "Pass cascade=True to remove dependents automatically, or delete them first.\n"
    "  - update_node failure responses include `dependent_beams`: beams that "
    "reference the moved node. Use that list to decide whether to also reroute "
    "or delete those beams. Don't retry blindly.\n"
    "  - set_member_endpoints rolls back its curve change on failure.\n"
    "  - After ANY edit, just call run_analysis — the mesh is regenerated "
    "automatically. You do NOT need to call push_model again."
)

INSTRUCTIONS_STDIO = INSTRUCTIONS_BASE + "\n\n  4. close_scia at the end (or on error)"


# --- Context and lifecycle (shared) ---

_ctx = LlsmContext()
_teardown_lock = threading.Lock()
_teardown_done = False


def _teardown(reason: str = "exit") -> None:
    """Close SCIA + dispose builder. Idempotent. Safe from any thread."""
    global _teardown_done
    with _teardown_lock:
        if _teardown_done:
            return
        _teardown_done = True
    try:
        _ctx.close()
    except Exception as e:
        print(f"[mcp] teardown error ({reason}): {e}", file=sys.stderr)
    try:
        stopped = esa_xml.stop_all()  # a report print must not outlive the server that started it
        if stopped:
            print(f"[mcp] teardown ({reason}): stopped {stopped} ESA_XML run(s) of this server", file=sys.stderr)
            for job in (report_tools.jobs.running(), scia_tools.calc_jobs.running()):
                if job is not None:  # let it delete its working copy (tens of MB) before the hard exit
                    job.done.wait(10)
    except Exception as e:
        print(f"[mcp] teardown error stopping ESA_XML ({reason}): {e}", file=sys.stderr)


atexit.register(lambda: _teardown("atexit"))


# --- Tool registration ---

def _register_common_tools(mcp: FastMCP) -> None:
    """Tools available in BOTH transports.

    Every tool is registered via `_async_tool` so its sync body runs on a
    worker thread instead of FastMCP's event loop. Without this, a 60 s
    launch_scia call blocks /admin/ping and the panel's watchdog false-trips.
    """

    def new_model(name: str = "LLSM_Model") -> dict:
        """Start a fresh in-memory ADM model. Call this FIRST before adding anything."""
        return scia_tools.new_model(_ctx, name=name)

    def add_material(name: str, grade: str | None = None, kind: str | None = None) -> dict:
        """Add a material with the grade the engineer gives (C30/37, C20/25, S235, S355).

        SCIA then calculates with that grade's stiffness and weight from its library. A name that is a grade
        is its own grade (name='C30/37' is fine). kind (Steel, Concrete, Timber, Aluminium) follows from the
        grade; give it only for a material without a grade (then SCIA uses its default concrete).
        """
        return scia_tools.add_material(_ctx, name=name, kind=kind, grade=grade)

    def add_rectangular_section(name: str, material: str, width_mm: float, height_mm: float) -> dict:
        """Add a rectangular cross-section, width x height in mm ('300 x 500' = width 300, height 500).

        height is along the section's local z: vertical for a horizontal beam.
        """
        return scia_tools.add_rectangular_section(_ctx, name=name, material=material,
                                                  width_mm=width_mm, height_mm=height_mm)

    def add_node(name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
        """Add a structural point (node). X/Y horizontal, Z vertical up."""
        return scia_tools.add_node(_ctx, name=name, x_mm=x_mm, y_mm=y_mm, z_mm=z_mm)

    def add_beam(name: str, node_a: str, node_b: str, cross_section: str) -> dict:
        """Add a straight 1D beam between two existing nodes."""
        return scia_tools.add_beam(_ctx, name=name, node_a=node_a, node_b=node_b, cross_section=cross_section)

    def add_fixed_support(name: str, node: str) -> dict:
        """Add a fully-restrained (all 6 DOFs) support on a node."""
        return scia_tools.add_fixed_support(_ctx, name=name, node=node)

    def add_pinned_support(name: str, node: str) -> dict:
        """Add a pinned support — translations restrained, rotations free."""
        return scia_tools.add_pinned_support(_ctx, name=name, node=node)

    def add_roller_support(name: str, node: str, direction: str = "Z") -> dict:
        """Add a roller — rigid only in direction (X, Y, or Z), free elsewhere."""
        return scia_tools.add_roller_support(_ctx, name=name, node=node, direction=direction)

    def add_load_group(name: str, kind: str = "Permanent") -> dict:
        """Add a load group. kind: Permanent, Variable, Accidental, Moving (traffic), Tensioning, Fire or Seismic."""
        return scia_tools.add_load_group(_ctx, name=name, kind=kind)

    def add_load_case(name: str, group: str, kind: str = "Standard", action_type: str | None = None,
                      duration: str | None = None) -> dict:
        """Add a load case inside a group. kind: Standard or SelfWeight (permanent cases only).

        A variable or accidental Standard case is stored as SCIA's Static type (the result's kind says so).
        action_type follows the group (Permanent/Variable/...) unless given (Permanent, Variable or Accidental).
        duration (Long, Medium, Short, Instantaneous) is for a variable case only; Short when not given."""
        return scia_tools.add_load_case(_ctx, name=name, group=group, kind=kind, action_type=action_type,
                                        duration=duration)

    def add_line_load(name: str, beam: str, load_case: str,
                      magnitude_kn_per_m: float, direction: str = "Z") -> dict:
        """Add a uniform line load on a beam, in kN/m. For gravity-downward, use direction='Z' with NEGATIVE magnitude."""
        return scia_tools.add_line_load(_ctx, name=name, beam=beam, load_case=load_case,
                                        magnitude_kn_per_m=magnitude_kn_per_m, direction=direction)

    def get_node_position(name: str) -> dict:
        """Return (x, y, z) of a node in mm from the in-memory ADM model.

        Use this to verify update_node landed (or to inspect any node's
        coordinates without scrolling around in SCIA).
        """
        return scia_tools.get_node_position(_ctx, name=name)

    def refresh_from_scia() -> dict:
        """Low-level: trigger SCIA's internal engine->store refresh.

        NOTE: the OpenAPI is push-only — this does NOT read SCIA's model back
        into the in-memory ADM (verified against v24). get_node_position /
        model_summary still reflect what was pushed, not an independent re-read.
        A model the API did not build cannot be read through it."""
        return scia_tools.refresh_from_scia(_ctx)

    def model_summary() -> dict:
        """Return item count + names of everything currently in the in-memory ADM model."""
        return scia_tools.model_summary(_ctx)

    # --- Edit primitives ---
    def update_node(name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
        """Move an existing node to new coordinates. Best-effort rollback if the
        write throws; the new geometry is validated later when SCIA meshes.
        On failure the response includes `dependent_beams`: every beam that
        references this node, so you can plan a re-route or delete.
        After a successful call, just call run_analysis — the mesh re-generates
        automatically."""
        return scia_tools.update_node(_ctx, name=name, x_mm=x_mm, y_mm=y_mm, z_mm=z_mm)

    def delete_object(name: str, cascade: bool = False) -> dict:
        """Delete an ADM object. Refuses if dependents exist (returns blockers).
        Pass cascade=True to delete dependents recursively."""
        return scia_tools.delete_object(_ctx, name=name, cascade=cascade)

    def set_line_load_magnitude(name: str, magnitude_kn_per_m: float) -> dict:
        """Adjust the magnitude of an existing line load (kN/m)."""
        return scia_tools.set_line_load_magnitude(_ctx, name=name, magnitude_kn_per_m=magnitude_kn_per_m)

    def set_member_cross_section(name: str, cross_section: str) -> dict:
        """Swap the cross-section of an existing curve member to one already in the model."""
        return scia_tools.set_member_cross_section(_ctx, name=name, cross_section=cross_section)

    def set_member_endpoints(name: str, node_a: str, node_b: str) -> dict:
        """Re-route a beam between two existing nodes. Try-or-rollback."""
        return scia_tools.set_member_endpoints(_ctx, name=name, node_a=node_a, node_b=node_b)

    # --- SCIA-drive ---
    def launch_scia(visible: bool = False) -> dict:
        """Launch SCIA Engineer. visible=false (default) runs it minimized without stealing focus."""
        return scia_tools.launch_scia(_ctx, visible=visible)

    def push_model() -> dict:
        """Open a copy of LLSM's start model in SCIA and push the current in-memory ADM model into it.

        Returns calc_estimate_s: tell the engineer roughly how long run_analysis takes. Without a start model
        on this computer the model goes into SCIA's empty file and cannot be calculated (warning says how).
        stability_note: LLSM holds a support in more directions so the model cannot twist or swing (no load
        acts there, the forces do not change); say it in one sentence. cannot_calculate: a mechanism.
        not_landed: SCIA did not take the model in; LLSM closed its SCIA and kept the model: call launch_scia,
        then push_model again (also from run_analysis).
        After edits, do NOT call this again — the edit tools auto-propagate; just call run_analysis."""
        return scia_tools.push_model(_ctx)

    def run_analysis(confirm: bool = False) -> dict:
        """Calculate the pushed model: SCIA meshes it and its batch program calculates a saved copy.

        ok is true only when SCIA's results came back. status "running" (ok null): call run_analysis again,
        each call waits up to 4 minutes. needs_confirmation: the calculation is long; ask the engineer, then
        call again with confirm=true. ok false with calculated false: tell the engineer the error text and do
        not call the result tools. unstable: the model can move (a mechanism); say what can move and ask which
        support to add. stale: the model changed meanwhile; call run_analysis again."""
        return scia_tools.run_analysis(_ctx, confirm=confirm)

    # --- Results ---
    def get_beam_inner_forces(beam: str, load_case: str) -> dict:
        """Internal forces (N, Vy, Vz, Mx, My, Mz) of a member for a load case, from the last run_analysis.

        values_kN_kNm: per magnitude in kN / kNm at positions_m (metres along the member). The sections are
        those SCIA exports: the member ends and the extremes, not every section. Show them as a table.
        """
        return scia_tools.get_beam_inner_forces(_ctx, beam=beam, load_case=load_case)

    def get_beam_deflection(beam: str, load_case: str) -> dict:
        """Deflections of a member for a load case, from the last run_analysis.

        uz_mm (global Z, up positive) and rotations_mrad at positions_m, the sections SCIA exports; model_extreme
        is the largest vertical deflection in the model for that case. Given only when every material has a
        grade; otherwise the answer names the material without one.
        """
        return scia_tools.get_beam_deflection(_ctx, beam=beam, load_case=load_case)

    # --- Beddings on a saved model ---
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

    def model_contents(model_path: str, part: str | None = None, name: str | None = None, kind: str | None = None,
                       cases: str | None = None, include_generated: bool = False) -> dict:
        """What is in a saved model; see the description in llsm.llm.tools (same text)."""
        return scia_tools.model_contents(_ctx, model_path, part=part, name=name, kind=kind, cases=cases,
                                         include_generated=include_generated)

    def report_status(job: str, wait_s: float = 240) -> dict:
        """Wait (at most 4 minutes) for a print started by report_write, and return where it is.

        status "running" (ok is null: not known yet): call again. status "done": the full result. Trust only `ok`, `chapters`
        (results tables written / expected / empty / old type, and classes without combinations) and
        `problems`; report `outputs` to the engineer. A report made before SCIA 17 prints no results:
        then `ok` is false and the problems say what to do."""
        return report_tools.jobs.wait(job, wait_s)

    for _fn in (
        bedding_preview, bedding_apply,
        moving_load_preview, moving_load_apply,
        report_preview, report_write,
        new_model, add_material, add_rectangular_section, add_node, add_beam,
        add_fixed_support, add_pinned_support, add_roller_support,
        add_load_group, add_load_case, add_line_load,
        get_node_position, refresh_from_scia, model_summary,
        update_node, delete_object, set_line_load_magnitude,
        set_member_cross_section, set_member_endpoints,
        launch_scia, push_model, run_analysis,
        get_beam_inner_forces, get_beam_deflection,
    ):
        _async_tool(mcp, _fn)
    # Two status calls at once must not queue behind each other (2 x 240 s > the CLI's 300 s).
    _async_tool(mcp, report_status, executor=None)
    # Reads a file only (up to a minute on a large model): it must not hold up the SCIA worker.
    model_contents.__doc__ = _MODEL_CONTENTS_DOC
    _async_tool(mcp, model_contents, executor=None)


def _register_stdio_only_tools(mcp: FastMCP) -> None:
    """Tools that exist ONLY in the legacy stdio transport.

    close_scia stays here because the original `.mcp.json` flow has the LLM
    own SCIA's lifecycle. In HTTP mode, the panel owns it instead, so this
    tool is deliberately NOT registered.
    """

    def close_scia() -> dict:
        """Close SCIA and clean up. Call at end of workflow or on fatal error."""
        return scia_tools.close_scia(_ctx)
    _async_tool(mcp, close_scia)


# --- HTTP transport: port discovery, pid-file, admin route ---

def _find_free_port(start: int = 8765, count: int = 100) -> int:
    """Bind-and-release sweep to find an open localhost port.

    Small TOCTOU window before FastMCP rebinds, but acceptable for single-user
    desktop scope.
    """
    for p in range(start, start + count):
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", p))
            return p
        except OSError:
            continue
        finally:
            try:
                s.close()
            except Exception:
                pass
    raise RuntimeError(f"no free port in range {start}-{start + count}")


def _atomic_write(path: Path, payload: str) -> None:
    """Write to <path>.tmp then os.replace — readers see either old or full new."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)


def _install_signal_handlers() -> None:
    """Install graceful-shutdown handlers for SIGINT and (Windows) SIGBREAK.

    Without these the panel's CTRL_BREAK_EVENT escalation step is a no-op,
    leaving the layered shutdown with a hole in the middle.
    """
    def _sig_handler(signum, _frame):
        print(f"[mcp] signal {signum} received - shutting down", file=sys.stderr)
        _teardown(f"signal-{signum}")
        os._exit(0)

    try:
        signal.signal(signal.SIGINT, _sig_handler)
    except Exception:
        pass
    if hasattr(signal, "SIGBREAK"):
        try:
            signal.signal(signal.SIGBREAK, _sig_handler)  # type: ignore[attr-defined]
        except Exception:
            pass


def _run_http(port_file: Path, pid_file: Path) -> None:
    """Persistent HTTP transport. Owns SCIA across the whole panel session."""
    port = _find_free_port()
    token = secrets.token_urlsafe(32)

    mcp = FastMCP(
        "llsm",
        instructions=INSTRUCTIONS_PERSISTENT,
        host="127.0.0.1",
        port=port,
    )

    _register_common_tools(mcp)
    # NOTE: close_scia + shutdown_server are intentionally NOT registered here.
    # The LLM must not be able to kill the persistent session.

    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response

    @mcp.custom_route("/admin/shutdown", methods=["POST"])
    async def admin_shutdown(_request: Request) -> Response:
        # Respond first, then schedule teardown so the response actually flushes.
        def _delayed_exit():
            time.sleep(0.2)
            _teardown("admin-route")
            os._exit(0)

        threading.Thread(target=_delayed_exit, daemon=True).start()
        return JSONResponse({"ok": True})

    @mcp.custom_route("/admin/ping", methods=["GET"])
    async def admin_ping(_request: Request) -> Response:
        return JSONResponse({"ok": True, "transport": "http", "port": port})

    pid_payload = json.dumps({
        "pid": os.getpid(),
        "port": port,
        "token": token,
        "shutdown_token": token,  # older name; drop after one release
        "cmdline_marker": "llsm.mcp_server",
        "started_at": time.time(),
    })
    _atomic_write(pid_file, pid_payload)
    _atomic_write(port_file, str(port))

    _install_signal_handlers()

    print(f"[mcp] http transport on http://127.0.0.1:{port}/mcp", file=sys.stderr)
    try:
        app = mcp.streamable_http_app()
        app.add_middleware(GuardMiddleware, token=token, port=port)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info"))
        anyio.run(server.serve)
    finally:
        for f in (port_file, pid_file):
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass
        _teardown("http-exit")


def _run_stdio() -> None:
    """Legacy stdio transport — backward-compat with the original .mcp.json flow."""
    mcp = FastMCP("llsm", instructions=INSTRUCTIONS_STDIO)
    _register_common_tools(mcp)
    _register_stdio_only_tools(mcp)
    mcp.run()


def main() -> None:
    ap = argparse.ArgumentParser(prog="llsm.mcp_server")
    ap.add_argument("--http", action="store_true",
                    help="Run as a persistent HTTP MCP server (used by the panel).")
    ap.add_argument("--port-file", type=Path, default=None,
                    help="Path to write the bound port to (HTTP mode).")
    ap.add_argument("--pid-file", type=Path, default=None,
                    help="Path to write the JSON pid-file payload to (HTTP mode).")
    args = ap.parse_args()

    # SCIA DLLs are imported lazily by tools, but loading the resolver early
    # lets us fail fast if the install path is wrong.
    load_scia()

    if args.http:
        if args.port_file is None or args.pid_file is None:
            ap.error("--http requires --port-file and --pid-file")
        _run_http(args.port_file, args.pid_file)
    else:
        _run_stdio()


if __name__ == "__main__":
    main()
