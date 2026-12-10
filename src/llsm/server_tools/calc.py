"""Driving SCIA for a model built in the chat: launch, push, calculate, read forces and deflections."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

from ..scia import tools as scia_tools


def register(add, ctx) -> None:
    def launch_scia(
        visible: Annotated[bool, Field(description="If true, SCIA window is shown normally instead of minimized.")] = False,
    ) -> dict:
        """Launch SCIA Engineer. visible=false (default) runs it minimized without stealing focus."""
        return scia_tools.launch_scia(ctx, visible=visible)

    def push_model() -> dict:
        """Open a copy of LLSM's start model in SCIA and push the current in-memory ADM model into it.

        Returns calc_estimate_s: tell the engineer roughly how long run_analysis takes. Without a start model
        on this computer the model goes into SCIA's empty file and cannot be calculated (warning says how).
        stability_note: LLSM holds a support in more directions so the model cannot twist or swing (no load
        acts there, the forces do not change); say it in one sentence. cannot_calculate: a mechanism.
        not_landed: SCIA did not take the model in; LLSM closed its SCIA and kept the model: call launch_scia,
        then push_model again (also from run_analysis).
        After edits, do NOT call this again — the edit tools auto-propagate; just call run_analysis."""
        return scia_tools.push_model(ctx)

    def run_analysis(
        confirm: Annotated[bool, Field(description="true after the engineer agreed to a long calculation.")] = False,
    ) -> dict:
        """Calculate the pushed model: SCIA meshes it and its batch program calculates a saved copy.

        ok is true only when SCIA's results came back. status "running" (ok null): call run_analysis again,
        each call waits up to 4 minutes. needs_confirmation: the calculation is long; ask the engineer, then
        call again with confirm=true. ok false with calculated false: tell the engineer the error text and do
        not call the result tools. unstable: the model can move (a mechanism); say what can move and ask which
        support to add. stale: the model changed meanwhile; call run_analysis again."""
        return scia_tools.run_analysis(ctx, confirm=confirm)

    def get_beam_inner_forces(beam: str, load_case: str) -> dict:
        """Internal forces (N, Vy, Vz, Mx, My, Mz) of a member for a load case, from the last run_analysis.

        values_kN_kNm: per magnitude in kN / kNm at positions_m (metres along the member). The sections are
        those SCIA exports: the member ends and the extremes, not every section. Show them as a table.
        """
        return scia_tools.get_beam_inner_forces(ctx, beam=beam, load_case=load_case)

    def get_beam_deflection(beam: str, load_case: str) -> dict:
        """Deflections of a member for a load case, from the last run_analysis.

        uz_mm (global Z, up positive) and rotations_mrad at positions_m, the sections SCIA exports; model_extreme
        is the largest vertical deflection in the model for that case. Given only when every material has a
        grade; otherwise the answer names the material without one.
        """
        return scia_tools.get_beam_deflection(ctx, beam=beam, load_case=load_case)

    for fn in (launch_scia, push_model, run_analysis, get_beam_inner_forces, get_beam_deflection):
        add(fn)
