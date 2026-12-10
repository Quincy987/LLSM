"""LLSM MCP server — exposes the SCIA tool surface to any MCP client.

Every route is a client of this server: Claude Code through its CLI, the chat-window backends
(Anthropic API, OpenAI, Gemini, local models) through `llm.tool_client`. The tools live per topic in
`llsm.server_tools`, the instructions in `llsm.instructions`; `build_server(mode)` puts them together
for the persistent (HTTP), stdio and one-shot (hosted in-process by one program) lifecycles.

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

from . import report as report_tools
from . import server_tools
from .instructions import server_instructions
from .llm.tool_client import SNAPSHOT_URI, empty_snapshot
from .mcp_guard import GuardMiddleware
from .scia import esa_xml
from .scia.autoclick import SciaDialogPending
from .scia.loader import load as load_scia
from .scia import tools as scia_tools
from .scia.tools import LlsmContext


# Single-worker executor for tool bodies. FastMCP runs sync tools directly on
# its asyncio event loop, which means a long SCIA call (launch_scia takes
# 30-60 s, push_model can hang on AdmToAdm errors) blocks /admin/ping too —
# the panel watchdog then false-trips and force-kills the server mid-launch.
# Offloading to a worker thread keeps the loop responsive. max_workers=1 so
# tool calls serialise around the shared LlsmContext (claude rarely fires
# parallel MCP calls but we don't rely on that).
_TOOL_EXEC = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llsm-tool")

def _state_block(result: dict, ctx: LlsmContext) -> dict:
    """What the model is working on, attached to every tool result."""
    if "saved_by" in result:  # a bedding or moving-load result: the model is a file
        return {"model": result.get("model"), "saved_by": result.get("saved_by")}
    session = ctx.session
    if session is None:
        scia = "not launched"
    elif session.pending_dialog is not None:
        scia = "waiting for an answer in SCIA"
    elif ctx.last_calc_ok:
        scia = "analysed"
    elif ctx.project_opened:
        scia = "pushed"
    else:
        scia = "launched"
    items = ctx.builder.item_count() if ctx.builder is not None else 0
    return {"model": ctx.model_name, "counts": {"items": items}, "scia": scia}


def _run_tool(fn: Callable, args: tuple, kwargs: dict, ctx: LlsmContext):
    """Run a tool body: a dialog SCIA waits on becomes a clear result, and every result carries the state."""
    try:
        result = fn(*args, **kwargs)
    except SciaDialogPending as exc:
        result = exc.as_result()
    if not isinstance(result, dict):
        return result
    pending = ctx.session.pending_dialog if ctx.session is not None else None
    if pending is not None and not result.get("ok", True) and not isinstance(result.get("error"), dict):
        result = SciaDialogPending(pending).as_result()  # a tool body caught it and flattened it to text
    try:
        result["state"] = _state_block(result, ctx)
    except Exception as exc:  # the state is a courtesy; it must not cost the result
        print(f"[mcp] state block failed: {exc}", file=sys.stderr)
    return result


def _async_tool(mcp: FastMCP, fn: Callable, ctx: LlsmContext,
                executor: ThreadPoolExecutor | None = _TOOL_EXEC):
    """Register `fn` as an MCP tool that runs in the worker executor.

    ``executor=None`` runs it on the loop's default pool instead: for a tool that only waits or reads a file
    (report_status, model_contents), so it neither blocks nor queues behind the one worker the others share.

    Preserves the function's signature (via functools.wraps) so FastMCP can
    derive the JSON schema from the original type hints — verified against
    mcp 1.27 FuncMetadata which follows __wrapped__.
    """
    @functools.wraps(fn)
    async def _wrapped(*args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            executor, lambda: _run_tool(fn, args, kwargs, ctx)
        )
    mcp.tool()(_wrapped)
    return _wrapped


def _snapshot(ctx: LlsmContext) -> dict:
    """The loaded model in the sidebar's shape (eight lists); an "error" key when it could not be read."""
    builder = ctx.builder
    if builder is None:
        return empty_snapshot()
    try:
        return builder.snapshot()
    except Exception as exc:
        return {**empty_snapshot(), "error": f"snapshot failed: {type(exc).__name__}: {exc}"}


def build_server(mode: str, ctx: LlsmContext | None = None, **settings) -> FastMCP:
    """The server every route talks to: all tools, the instructions of `mode`, and the model snapshot.

    mode: "persistent" (the panel's HTTP server: the panel owns SCIA, no close_scia), "stdio" (the legacy
    one-server-per-turn flow: close_scia offered) or "one-shot" (hosted inside one program that closes SCIA
    when it ends). `ctx` defaults to this process's context; a host that runs its own server passes its own.
    The snapshot is a resource, not a tool: the sidebar reads it, no model is offered it.
    """
    ctx = _ctx if ctx is None else ctx
    mcp = FastMCP("llsm", instructions=server_instructions(mode), **settings)

    def add(fn: Callable, shared_worker: bool = True) -> None:
        _async_tool(mcp, fn, ctx, _TOOL_EXEC if shared_worker else None)

    server_tools.register_all(add, ctx, model_closes_scia=(mode == "stdio"))

    async def model_snapshot() -> str:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: json.dumps(_snapshot(ctx), default=str))

    mcp.resource(SNAPSHOT_URI, name="model_snapshot", mime_type="application/json",
                 description="The model LLSM has loaded, for the panel's sidebar.")(model_snapshot)
    return mcp


# --- Context and lifecycle (shared) ---

_ctx = LlsmContext()
_teardown_lock = threading.Lock()
_teardown_done = False


def close_context(ctx: LlsmContext, reason: str = "exit") -> None:
    """Close SCIA and the model of `ctx`, and stop the ESA_XML runs this process started. Never raises."""
    try:
        ctx.close()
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


def _teardown(reason: str = "exit") -> None:
    """Close SCIA + dispose builder. Idempotent. Safe from any thread."""
    global _teardown_done
    with _teardown_lock:
        if _teardown_done:
            return
        _teardown_done = True
    close_context(_ctx, reason)


atexit.register(lambda: _teardown("atexit"))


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


def _atomic_write(path: Path, payload: str, attempts: int = 40) -> None:
    """Write to <path>.tmp then os.replace — readers see either old or full new.

    On Windows the replace fails while the panel has the old file open for its poll: try again shortly.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    for _ in range(attempts - 1):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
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

    # close_scia and shutdown are not tools here: the LLM must not be able to kill the persistent session.
    mcp = build_server("persistent", host="127.0.0.1", port=port)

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
    build_server("stdio").run()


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
