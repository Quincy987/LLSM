"""Closing SCIA: offered to the model only where it owns SCIA's lifecycle (the legacy stdio server)."""
from __future__ import annotations

from ..scia import tools as scia_tools


def register(add, ctx) -> None:
    def close_scia() -> dict:
        """Close SCIA and clean up. Call at end of workflow or on fatal error."""
        return scia_tools.close_scia(ctx)

    add(close_scia)
