"""Every tool LLSM offers a model, once, per topic. The MCP server registers them; every route is its client.

Each topic module has ``register(add, ctx)``: ``add(fn, shared_worker=True)`` registers ``fn`` as a tool
(``shared_worker=False``: it only reads or waits and must not queue behind SCIA), ``ctx`` is the
``LlsmContext`` the tools work on. A wrapper calls ``scia_tools.<name>`` by attribute at call time, so a
replaced function (the local-model trial's stubs) is the one that runs.
"""
from __future__ import annotations

from typing import Callable

from . import build, calc, edit, lifecycle, saved_models

TOPICS = (build, edit, calc, saved_models)


def register_all(add: Callable, ctx, *, model_closes_scia: bool) -> None:
    """All topics; ``close_scia`` only where the model owns SCIA's lifecycle (the legacy stdio server)."""
    for topic in TOPICS:
        topic.register(add, ctx)
    if model_closes_scia:
        lifecycle.register(add, ctx)
