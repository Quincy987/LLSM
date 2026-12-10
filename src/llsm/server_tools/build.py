"""Building a model in memory: materials, sections, nodes, members, supports, load groups, cases and loads."""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

from ..scia import tools as scia_tools
from ..scia.builder import ACTION_TYPE_BY_GROUP_KIND, ACTION_TYPES, DURATIONS

MATERIAL_KINDS = ["Steel", "Concrete", "Timber", "Aluminium"]
AXES = ["X", "Y", "Z"]
CASE_KINDS = ["Standard", "SelfWeight"]


def _one_of(values, description: str | None = None) -> Field:
    """The allowed values shown in the schema; the tool itself still answers a wrong one with its own message."""
    return Field(description=description, json_schema_extra={"enum": list(values)})


def register(add, ctx) -> None:
    def new_model(name: Annotated[str, Field(description="Human-readable model name.")] = "LLSM_Model") -> dict:
        """Start a fresh in-memory ADM model. Call this FIRST before adding anything."""
        return scia_tools.new_model(ctx, name=name)

    def add_material(
        name: str,
        grade: Annotated[str | None, Field(description="Grade as the engineer says it, e.g. C30/37 or S235.")] = None,
        kind: Annotated[str | None, _one_of(MATERIAL_KINDS)] = None,
    ) -> dict:
        """Add a material with the grade the engineer gives (C30/37, C20/25, S235, S355).

        SCIA then calculates with that grade's stiffness and weight from its library. A name that is a grade
        is its own grade (name='C30/37' is fine). kind (Steel, Concrete, Timber, Aluminium) follows from the
        grade; give it only for a material without a grade (then SCIA uses its default concrete).
        """
        return scia_tools.add_material(ctx, name=name, kind=kind, grade=grade)

    def add_rectangular_section(
        name: str,
        material: Annotated[str, Field(description="Name of previously-added material.")],
        width_mm: float,
        height_mm: float,
    ) -> dict:
        """Add a rectangular cross-section, width x height in mm ('300 x 500' = width 300, height 500).

        height is along the section's local z: vertical for a horizontal beam.
        """
        return scia_tools.add_rectangular_section(ctx, name=name, material=material,
                                                  width_mm=width_mm, height_mm=height_mm)

    def add_node(name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
        """Add a structural point (node). X/Y horizontal, Z vertical up."""
        return scia_tools.add_node(ctx, name=name, x_mm=x_mm, y_mm=y_mm, z_mm=z_mm)

    def add_beam(name: str, node_a: str, node_b: str, cross_section: str) -> dict:
        """Add a straight 1D beam between two existing nodes."""
        return scia_tools.add_beam(ctx, name=name, node_a=node_a, node_b=node_b, cross_section=cross_section)

    def add_fixed_support(name: str, node: str) -> dict:
        """Add a fully-restrained (all 6 DOFs) support on a node."""
        return scia_tools.add_fixed_support(ctx, name=name, node=node)

    def add_pinned_support(name: str, node: str) -> dict:
        """Add a pinned support — translations restrained, rotations free."""
        return scia_tools.add_pinned_support(ctx, name=name, node=node)

    def add_roller_support(name: str, node: str, direction: Annotated[str, _one_of(AXES)] = "Z") -> dict:
        """Add a roller — rigid only in direction (X, Y, or Z), free elsewhere."""
        return scia_tools.add_roller_support(ctx, name=name, node=node, direction=direction)

    def add_load_group(
        name: str,
        kind: Annotated[str, _one_of(ACTION_TYPE_BY_GROUP_KIND,
                                     "Moving for traffic. A load case takes its action type from this.")] = "Permanent",
    ) -> dict:
        """Add a load group. kind: Permanent, Variable, Accidental, Moving (traffic), Tensioning, Fire or Seismic."""
        return scia_tools.add_load_group(ctx, name=name, kind=kind)

    def add_load_case(
        name: str,
        group: str,
        kind: Annotated[str, _one_of(CASE_KINDS)] = "Standard",
        action_type: Annotated[str | None, _one_of(ACTION_TYPES, "Leave out: it follows the load group.")] = None,
        duration: Annotated[str | None, _one_of(DURATIONS, "Variable cases only; Short when left out.")] = None,
    ) -> dict:
        """Add a load case inside a group. kind: Standard or SelfWeight (permanent cases only).

        A variable or accidental Standard case is stored as SCIA's Static type (the result's kind says so).
        action_type follows the group (Permanent/Variable/...) unless given (Permanent, Variable or Accidental).
        duration (Long, Medium, Short, Instantaneous) is for a variable case only; Short when not given."""
        return scia_tools.add_load_case(ctx, name=name, group=group, kind=kind, action_type=action_type,
                                        duration=duration)

    def add_line_load(name: str, beam: str, load_case: str,
                      magnitude_kn_per_m: float, direction: Annotated[str, _one_of(AXES)] = "Z") -> dict:
        """Add a uniform line load on a beam, in kN/m. For gravity-downward, use direction='Z' with NEGATIVE magnitude."""
        return scia_tools.add_line_load(ctx, name=name, beam=beam, load_case=load_case,
                                        magnitude_kn_per_m=magnitude_kn_per_m, direction=direction)

    def get_node_position(name: str) -> dict:
        """Return (x, y, z) of a node in mm from the in-memory ADM model.

        Use this to verify update_node landed (or to inspect any node's
        coordinates without scrolling around in SCIA).
        """
        return scia_tools.get_node_position(ctx, name=name)

    def refresh_from_scia() -> dict:
        """Low-level: trigger SCIA's internal engine->store refresh.

        NOTE: the OpenAPI is push-only — this does NOT read SCIA's model back
        into the in-memory ADM (verified against v24). get_node_position /
        model_summary still reflect what was pushed, not an independent re-read.
        A model the API did not build cannot be read through it."""
        return scia_tools.refresh_from_scia(ctx)

    def model_summary() -> dict:
        """Return item count + names of everything currently in the in-memory ADM model."""
        return scia_tools.model_summary(ctx)

    for fn in (new_model, add_material, add_rectangular_section, add_node, add_beam,
               add_fixed_support, add_pinned_support, add_roller_support,
               add_load_group, add_load_case, add_line_load,
               get_node_position, refresh_from_scia, model_summary):
        add(fn)
