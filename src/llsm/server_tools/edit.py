"""Editing the model that was built: move a node, delete, change a load, a section or a member's ends."""
from __future__ import annotations

from ..scia import tools as scia_tools


def register(add, ctx) -> None:
    def update_node(name: str, x_mm: float, y_mm: float, z_mm: float) -> dict:
        """Move an existing node to new coordinates. Best-effort rollback if the
        write throws; the new geometry is validated later when SCIA meshes.
        On failure the response includes `dependent_beams`: every beam that
        references this node, so you can plan a re-route or delete.
        After a successful call, just call run_analysis — the mesh re-generates
        automatically."""
        return scia_tools.update_node(ctx, name=name, x_mm=x_mm, y_mm=y_mm, z_mm=z_mm)

    def delete_object(name: str, cascade: bool = False) -> dict:
        """Delete an ADM object. Refuses if dependents exist (returns blockers).
        Pass cascade=True to delete dependents recursively."""
        return scia_tools.delete_object(ctx, name=name, cascade=cascade)

    def set_line_load_magnitude(name: str, magnitude_kn_per_m: float) -> dict:
        """Adjust the magnitude of an existing line load (kN/m)."""
        return scia_tools.set_line_load_magnitude(ctx, name=name, magnitude_kn_per_m=magnitude_kn_per_m)

    def set_member_cross_section(name: str, cross_section: str) -> dict:
        """Swap the cross-section of an existing curve member to one already in the model."""
        return scia_tools.set_member_cross_section(ctx, name=name, cross_section=cross_section)

    def set_member_endpoints(name: str, node_a: str, node_b: str) -> dict:
        """Re-route a beam between two existing nodes. Try-or-rollback."""
        return scia_tools.set_member_endpoints(ctx, name=name, node_a=node_a, node_b=node_b)

    for fn in (update_node, delete_object, set_line_load_magnitude,
               set_member_cross_section, set_member_endpoints):
        add(fn)
