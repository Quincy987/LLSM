"""A model route's connection to LLSM's tool server: the one MCP server every route uses.

The panel's chat-window backends (Anthropic API, OpenAI, Gemini, local models) reach the panel's HTTP
server with ``ToolClient.http``; a program without the panel (the ``llsm "..."`` command, the local-model
trial, tests) hosts its own server in-process with ``ToolClient.in_process``. Either way the tools, their
descriptions and the instructions come from the server, so every route offers the same ones.

Synchronous on the outside: the MCP session lives on its own asyncio loop in a daemon thread. A call
never raises into the chat loop; a server that cannot be reached is a plain ``{"ok": False, "error"}``.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import copy
import json
import socket
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, AsyncContextManager, Callable

SNAPSHOT_URI = "llsm://model/snapshot"
SNAPSHOT_KEYS = ("materials", "sections", "nodes", "beams", "supports", "load_groups", "load_cases", "loads")

# run_analysis and report_status each wait up to 240 s on the server.
CALL_TIMEOUT_S = 300.0
CONNECT_TIMEOUT_S = 30.0
SNAPSHOT_TIMEOUT_S = 15.0
# While a call waits, how often to check that the server is still there. The MCP HTTP transport does not
# fail a request whose server went away: without this the call would wait for CALL_TIMEOUT_S.
ALIVE_CHECK_S = 3.0

UNREACHABLE = ("LLSM's tool server is not reachable ({detail}). Restart it with Tools > Restart MCP server, "
               "or restart the panel.")


def empty_snapshot() -> dict:
    """The sidebar's shape with nothing in it."""
    return {k: [] for k in SNAPSHOT_KEYS}


class ToolServerUnavailable(RuntimeError):
    """The tool server could not be reached; the message says why."""


@dataclass(frozen=True)
class ToolSpec:
    """One tool as a provider gets it: name, description and a plain JSON schema of its arguments."""
    name: str
    description: str
    input_schema: dict


def normalise_schema(schema: dict) -> dict:
    """A FastMCP argument schema in the plain shape every provider takes.

    No `title`; ``anyOf [X, {"type": "null"}]`` becomes X (an optional argument is simply not required);
    ``"default": null`` goes. Enums, descriptions and other defaults stay.
    """
    def walk(node):
        if isinstance(node, list):
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        out: dict = {}
        for key, value in node.items():
            if key == "title":
                continue
            if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
                out[key] = {name: walk(sub) for name, sub in value.items()}
            else:
                out[key] = walk(value)
        options = out.get("anyOf")
        if isinstance(options, list):
            real = [o for o in options if not (isinstance(o, dict) and o.get("type") == "null")]
            if len(real) == 1 and len(real) < len(options):
                del out["anyOf"]
                out = {**real[0], **out}
        if "default" in out and out["default"] is None:
            del out["default"]
        return out

    return walk(copy.deepcopy(schema or {"type": "object", "properties": {}}))


def _load_mcp() -> None:
    """Import the MCP client modules on the calling thread (cheap after the first time)."""
    import anyio  # noqa: F401
    import httpx  # noqa: F401
    import mcp  # noqa: F401
    import mcp.client.streamable_http  # noqa: F401
    import mcp.shared.memory  # noqa: F401


def _cause(exc: BaseException) -> str:
    """The error an engineer can read: anyio wraps a refused connection in task-group exceptions."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return f"{type(exc).__name__}: {exc}"


def _result_dict(result) -> dict:
    """An MCP CallToolResult as the tool's own dict."""
    texts = [getattr(c, "text", "") for c in (result.content or []) if getattr(c, "type", "") == "text"]
    text = "\n".join(t for t in texts if t)
    if result.isError:
        return {"ok": False, "error": text or "the tool failed without a message"}
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict) and not (set(structured) == {"result"} and text):
        return structured
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"ok": True, "text": text}
    return data if isinstance(data, dict) else {"ok": True, "result": data}


class ToolClient:
    """Tools, instructions, calls and the model snapshot of one tool server."""

    def __init__(self, opener: Callable[[], AsyncContextManager], *, label: str,
                 on_close: Callable[[], None] | None = None,
                 alive: Callable[[], bool] | None = None) -> None:
        self._opener = opener
        self.label = label
        self._on_close = on_close
        self._alive = alive or (lambda: True)
        self._lock = threading.RLock()  # connecting and dropping the connection
        self._pending_lock = threading.Lock()  # the calls in flight: cancel must never wait on a connect
        self.context = None  # an in-process server's LlsmContext
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._hold: concurrent.futures.Future | None = None
        self._stop: asyncio.Event | None = None
        self._session = None
        self._instructions = ""
        self._tools: list[ToolSpec] = []
        self._pending: set[concurrent.futures.Future] = set()
        self._closed = False

    # --- construction ---

    @classmethod
    def http(cls, url: str, token: str) -> "ToolClient":
        """The panel's tool server. Connects on first use."""
        from ..mcp_guard import TOKEN_HEADER

        @asynccontextmanager
        async def opener():
            import httpx
            from mcp.client.streamable_http import streamable_http_client
            timeout = httpx.Timeout(CONNECT_TIMEOUT_S, read=CALL_TIMEOUT_S + 30)
            async with httpx.AsyncClient(headers={TOKEN_HEADER: token}, timeout=timeout,
                                         follow_redirects=True) as http_client:
                async with streamable_http_client(url, http_client=http_client) as (read, write, _sid):
                    yield read, write

        from urllib.parse import urlparse
        where = urlparse(url)

        def alive() -> bool:
            """Something still listens on the server's port (on Windows a closed local port times out)."""
            try:
                socket.create_connection((where.hostname, where.port), timeout=1.0).close()
                return True
            except OSError:
                return False

        return cls(opener, label=url, alive=alive)

    @classmethod
    def in_process(cls, mode: str = "one-shot", ctx=None) -> "ToolClient":
        """A tool server of its own, in this process, on a fresh model. ``close()`` closes its SCIA.

        The caller loads SCIA's libraries first (``llsm.scia.loader.load``) when tools will build models.
        """
        from .. import mcp_server
        from ..scia.tools import LlsmContext
        own = ctx if ctx is not None else LlsmContext()
        server = mcp_server.build_server(mode, own, log_level="WARNING")

        @asynccontextmanager
        async def opener():
            import anyio
            from mcp.shared.memory import create_client_server_memory_streams
            low = server._mcp_server
            async with create_client_server_memory_streams() as (client_streams, server_streams):
                async with anyio.create_task_group() as tg:
                    tg.start_soon(lambda: low.run(server_streams[0], server_streams[1],
                                                  low.create_initialization_options(), raise_exceptions=False))
                    try:
                        yield client_streams
                    finally:
                        tg.cancel_scope.cancel()

        client = cls(opener, label=f"in-process ({mode})",
                     on_close=lambda: mcp_server.close_context(own, "in-process client closed"))
        client.context = own
        return client

    # --- the connection ---

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            loop = asyncio.new_event_loop()
            ready = threading.Event()

            def run():
                asyncio.set_event_loop(loop)
                loop.call_soon(ready.set)
                loop.run_forever()

            self._thread = threading.Thread(target=run, name="llsm-tool-client", daemon=True)
            self._thread.start()
            ready.wait(5)
            self._loop = loop
        return self._loop

    async def _hold_connection(self, ready: asyncio.Future, stop: asyncio.Event) -> None:
        """Open the transport and the session in one task (anyio needs that) and keep them until stopped."""
        from mcp import ClientSession
        session = None
        try:
            async with self._opener() as (read, write):
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    specs: list[ToolSpec] = []
                    cursor = None
                    while True:
                        listing = await session.list_tools(cursor) if cursor else await session.list_tools()
                        specs += [ToolSpec(t.name, t.description or "", normalise_schema(t.inputSchema))
                                  for t in listing.tools]
                        cursor = getattr(listing, "nextCursor", None)
                        if not cursor:
                            break
                    self._session = session
                    if not ready.done():
                        ready.set_result((init.instructions or "", specs))
                    await stop.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc if isinstance(exc, Exception) else RuntimeError(repr(exc)))
            if not isinstance(exc, Exception):
                raise
        finally:
            if session is not None and self._session is session:  # a newer connection is not this one's to clear
                self._session = None

    def _connected(self) -> bool:
        return self._session is not None and self._hold is not None and not self._hold.done()

    def _connect(self):
        """The live session; connects when there is none. Raises ToolServerUnavailable."""
        with self._lock:
            if self._closed:
                raise ToolServerUnavailable("the connection to the tool server was closed")
            if self._connected():
                return self._session
            self._drop()
            _load_mcp()  # here, not on the loop: a first import takes seconds and would stall the loop
            loop = self._ensure_loop()

            async def open_connection():
                ready = loop.create_future()
                stop = asyncio.Event()
                task = asyncio.ensure_future(self._hold_connection(ready, stop))
                try:
                    instructions, specs = await asyncio.wait_for(asyncio.shield(ready), CONNECT_TIMEOUT_S)
                except BaseException:
                    stop.set()
                    task.cancel()
                    raise
                return stop, task, instructions, specs

            try:
                stop, task, instructions, specs = asyncio.run_coroutine_threadsafe(
                    open_connection(), loop).result(CONNECT_TIMEOUT_S + 5)
            except (concurrent.futures.TimeoutError, asyncio.TimeoutError):
                raise ToolServerUnavailable(f"no answer from {self.label} within {CONNECT_TIMEOUT_S:.0f} s") from None
            except Exception as exc:
                raise ToolServerUnavailable(_cause(exc)) from exc
            self._stop = stop
            self._hold = asyncio.run_coroutine_threadsafe(self._await_task(task), loop)
            self._instructions, self._tools = instructions, specs
            return self._session

    @staticmethod
    async def _await_task(task):
        try:
            await task
        except BaseException:
            pass

    def _drop_if(self, hold) -> None:
        """Close the connection `hold` belongs to, unless another thread already opened a newer one."""
        with self._lock:
            if self._hold is hold:
                self._drop()

    def _drop(self) -> None:
        """Close the current connection, if any (keeps the loop for the next one)."""
        stop, hold = self._stop, self._hold
        self._stop, self._hold, self._session = None, None, None
        if stop is not None and self._loop is not None:
            try:
                self._loop.call_soon_threadsafe(stop.set)
            except RuntimeError:
                pass
        if hold is not None:
            try:
                hold.result(5)
            except Exception:
                pass

    # --- what a route uses ---

    @property
    def instructions(self) -> str:
        """The server's instructions for the model (from its handshake). Raises ToolServerUnavailable."""
        self._connect()
        return self._instructions

    def tools(self) -> list[ToolSpec]:
        """Every tool the server offers, in provider-neutral form. Raises ToolServerUnavailable."""
        self._connect()
        return list(self._tools)

    def tool_names(self) -> set[str]:
        return {t.name for t in self.tools()}

    def call(self, name: str, args: dict | None = None) -> dict:
        """Run one tool and return its result dict. Never raises.

        A connection found dead before the call is opened again once (`_connect`); a call whose server
        goes away while it runs is not sent again: it ends at once with a plain "not reachable".
        """
        try:
            with self._lock:  # session, loop and connection of one moment: close() may run meanwhile
                session = self._connect()
                loop, hold = self._loop, self._hold
            fut = asyncio.run_coroutine_threadsafe(
                session.call_tool(name, args or {}, read_timeout_seconds=timedelta(seconds=CALL_TIMEOUT_S)),
                loop)
        except ToolServerUnavailable as exc:
            return {"ok": False, "error": UNREACHABLE.format(detail=exc)}
        except Exception as exc:  # the client was closed between the two steps
            return {"ok": False, "error": UNREACHABLE.format(detail=_cause(exc))}
        with self._pending_lock:
            self._pending.add(fut)
        try:
            deadline = time.monotonic() + CALL_TIMEOUT_S + 15
            next_check = time.monotonic() + ALIVE_CHECK_S
            while True:
                try:
                    return _result_dict(fut.result(0.5))
                except concurrent.futures.TimeoutError:
                    pass
                now = time.monotonic()
                lost = hold is None or hold.done()
                if not lost and now >= next_check:
                    next_check = now + ALIVE_CHECK_S
                    lost = not self._alive()
                if lost:
                    fut.cancel()
                    self._drop_if(hold)
                    return {"ok": False, "error": UNREACHABLE.format(detail=f"the connection was lost during {name}")}
                if now >= deadline:
                    fut.cancel()
                    return {"ok": False, "error": f"{name} gave no answer within {CALL_TIMEOUT_S:.0f} s."}
        except concurrent.futures.CancelledError:
            return {"ok": False, "cancelled": True,
                    "error": "Stopped by the engineer. A step that SCIA had already started may still finish."}
        except Exception as exc:
            from mcp.shared.exceptions import McpError
            if isinstance(exc, McpError):  # the server answered with an error (e.g. its own time-out)
                return {"ok": False, "error": str(exc)}
            self._drop_if(hold)
            return {"ok": False, "error": UNREACHABLE.format(detail=_cause(exc))}
        finally:
            with self._pending_lock:
                self._pending.discard(fut)

    def snapshot(self) -> dict:
        """The loaded model in the sidebar's shape; the empty shape when it cannot be read."""
        try:
            from pydantic import AnyUrl
            with self._lock:
                session = self._connect()
                loop = self._loop
            fut = asyncio.run_coroutine_threadsafe(session.read_resource(AnyUrl(SNAPSHOT_URI)), loop)
            result = fut.result(SNAPSHOT_TIMEOUT_S)
            data = json.loads(result.contents[0].text)
        except Exception:
            return empty_snapshot()
        return data if isinstance(data, dict) else empty_snapshot()

    def cancel_pending(self) -> bool:
        """Stop waiting for the tool call in progress. The server may still finish that step."""
        with self._pending_lock:
            pending = [f for f in self._pending if not f.done()]
        for fut in pending:
            fut.cancel()
        return bool(pending)

    def close(self) -> None:
        """Close the connection and the loop; an in-process server also closes its SCIA."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._drop()
            loop, self._loop = self._loop, None
        if loop is not None:
            loop.call_soon_threadsafe(loop.stop)
            if self._thread is not None:
                self._thread.join(5)
        if self._on_close is not None:
            try:
                self._on_close()
            except Exception:
                pass

    def __enter__(self) -> "ToolClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
