"""SciaSession — manages the SCIA Engineer process lifecycle.

Usage:
    with SciaSession() as sess:
        sess.new_project()
        sess.push_model(adm_model)
        sess.run_analysis()
        result = sess.query_result(...)

SCIA operations run on an internal STA thread (OpenAPI requires this).
All public methods marshal calls onto that thread.
"""
from __future__ import annotations
import json
import os
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import psutil

from .autoclick import AutoClicker, PendingDialog, SciaDialogPending
from .esa_xml import SCIA_PROCESSES, running_scia
from . import loader
from ..home import llsm_home

SESSIONS_FILE = llsm_home() / "scia_sessions.json"
# A start SCIA gives up on returns after about 30 s (measured 31.6 s, docs/verify/scia-start.md); two tries and
# the HubServer wait normally fit inside this (the slowest measured: 160 s) and inside the tool client's 300 s.
_LAUNCH_LIMIT_S = 420
_DIALOG_GRACE_S = 5.0  # a window that goes away by itself interrupts nothing
_START_TRIES = 2  # SCIA's own start gives up now and then; the next start right after it worked each time seen
_HUBSERVER_WAIT_S = 180

START_FAILED = (
    "SCIA's start failed {tries} times, after about {seconds:.0f} s each; SCIA said \"{reason}\". SCIA has to "
    "reach its licence check within about 30 s; a first start in a new Windows profile, a busy PC or a slow "
    "licence server can take longer. Try again; if it keeps failing, start SCIA once by hand and close it."
)


class SciaStartFailed(RuntimeError):
    """SCIA said its start failed every time LLSM tried (RunSCIAEngineer answered False)."""


def _environment_class():
    """SCIA's OpenAPI ``Environment``; a function so the start can be tested without SCIA."""
    from SCIA.OpenAPI import Environment

    return Environment


# SCIA's OpenAPI lists its errors as "Error 0: Msg: <message> Ex: <exception>" (seen 2026-12-11).
_ERROR_ENTRY = re.compile(r"Error \d+:\s*Msg:\s*(.*?)\s*Ex:\s*(.*?)\s*(?=Error \d+:|$)", re.S)


def _start_reason(env) -> str:
    """Why SCIA's start failed, as its OpenAPI recorded it (e.g. "Server start timeout. ..."), on one line."""
    try:
        text = str(env.ErrorRepository.GetErrorsInfo() or "")
    except Exception:
        return ""
    entries = [message + (f" ({exception})" if exception else "") for message, exception in _ERROR_ENTRY.findall(text)]
    return " ".join((" ".join(entries) if entries else text).split())[:300]


def our_scia_processes() -> list[psutil.Process]:
    """SCIA processes started from this process. A SCIA someone opened by hand is never one."""
    return [p for p in psutil.Process().children(recursive=True) if _name_of(p) in SCIA_PROCESSES]


def _name_of(proc: psutil.Process) -> str:
    try:
        return proc.name().lower()
    except psutil.Error:  # it exited while we looked
        return ""


def _load_records(path: Path) -> list[dict]:
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return records if isinstance(records, list) else []


def remember_processes(procs: list[psutil.Process], path: Path | None = None) -> None:
    """Add these processes to the ledger of SCIAs we may stop later."""
    path = path or SESSIONS_FILE
    records = _load_records(path)
    known = {(r.get("pid"), r.get("create_time")) for r in records}
    changed = False
    for proc in procs:
        try:
            record = {"pid": proc.pid, "name": proc.name().lower(), "create_time": proc.create_time(), "owner": os.getpid()}
        except psutil.Error:
            continue
        if (record["pid"], record["create_time"]) not in known:
            records.append(record)
            changed = True
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(records, indent=1), encoding="utf-8")


def kill_remembered(path: Path | None = None, only_mine: bool = False) -> int:
    """Stop only processes in the ledger that are still the same process.

    ``only_mine`` limits it to this process's own SCIAs (closing a session). Otherwise it
    takes those of LLSM processes that are gone (cleaning up after a crash). Either way,
    a SCIA that another running LLSM started is left to it.
    """
    path = path or SESSIONS_FILE
    me = os.getpid()
    killed = 0
    kept = []
    for record in _load_records(path):
        owner = record.get("owner")
        if owner != me and (only_mine or (owner is not None and psutil.pid_exists(owner))):
            kept.append(record)
            continue
        try:
            proc = psutil.Process(record["pid"])
            same = proc.name().lower() == record["name"] and abs(proc.create_time() - record["create_time"]) < 1.0
            if same:
                proc.kill()
                killed += 1
        except (psutil.Error, KeyError, TypeError):
            pass
    if kept:
        path.write_text(json.dumps(kept, indent=1), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
    if killed:
        time.sleep(3)
    return killed


class SciaSession:
    """Manages a single SCIA Engineer instance plus the auto-clicker.

    Construct + enter as context manager. All SCIA calls go through submit()
    so they run on the STA thread.
    """

    def __init__(
        self,
        *,
        temp_subfolder: str = "llsm",
        visible: bool = False,  # False = minimized/no-focus; True = normal window
        verbose: bool = True,
        kill_stale: bool = True,
    ) -> None:
        self._paths = loader.load()
        self._our_temp = self._paths.temp_folder / temp_subfolder
        self._our_temp.mkdir(parents=True, exist_ok=True)

        self._visible = visible
        self._verbose = verbose
        self._kill_stale = kill_stale

        self._clicker = AutoClicker(self._owned_pids, verbose=verbose)
        self.foreign_at_start: list[tuple[int, str]] = []
        self.start_tries = 0  # how many starts this session needed (SCIA's own start gives up now and then)
        self._failure: str | None = None
        self._failure_type: type[RuntimeError] = RuntimeError
        self._launched_at = 0.0

        self._call_q: queue.Queue[tuple[Callable[[], Any], queue.Queue]] = queue.Queue()
        self._sta_thread: threading.Thread | None = None
        self._started = threading.Event()
        self._shutdown = threading.Event()
        # When a submit() times out the STA thread is still running the wedged
        # call (we can't safely abort native .NET code), so accepting a new
        # submit would just queue behind it and hang forever. Flip this flag
        # and fail fast on subsequent submits until the panel restarts MCP.
        # Typical trigger: SCIA's AdmToAdm service fails with eErrFail and
        # push_model never returns from CreateAdmObject / RefreshModel.
        self._wedged: bool = False
        self._wedge_reason: str = ""

        self._env: Any = None  # SCIA.OpenAPI.Environment instance
        self._proj: Any = None  # current EsaProject

    # --- Lifecycle ---------------------------------------------------------

    def __enter__(self) -> "SciaSession":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _owned_pids(self) -> set[int]:
        """Our SCIA processes right now; every one seen goes into the ledger."""
        procs = our_scia_processes()
        remember_processes(procs)
        return {p.pid for p in procs}

    @property
    def pending_dialog(self) -> PendingDialog | None:
        return self._clicker.pending

    @property
    def ready(self) -> bool:
        """SCIA has started and takes calls (not after close)."""
        return self._started.is_set() and not self._shutdown.is_set()

    def start(self) -> None:
        """Launch SCIA, or keep waiting for a launch already under way.

        Raises SciaDialogPending while SCIA waits for the user; calling it again
        after they have answered carries on with the same launch. Raises SciaStartFailed
        when SCIA's own start gave up on every try.
        """
        if self._sta_thread is None:
            self._launch()
        while not self._started.wait(timeout=1.0):
            if self._failure:
                raise self._failure_type(self._failure)
            if self._clicker.pending is not None:
                raise SciaDialogPending(self._clicker.pending)
            if time.time() - self._launched_at > _LAUNCH_LIMIT_S:
                raise RuntimeError(f"SCIA did not finish starting within {_LAUNCH_LIMIT_S} s")

    def _launch(self) -> None:
        if self._kill_stale:
            n = kill_remembered()
            if n and self._verbose:
                print(f"[scia] stopped {n} processes left by an earlier LLSM session")
        self.foreign_at_start = running_scia()
        self._launched_at = time.time()
        self._clicker.start()

        import clr  # noqa: F401
        import System.Threading as T

        thread_start = T.ThreadStart(self._sta_main)
        t = T.Thread(thread_start)
        t.SetApartmentState(T.ApartmentState.STA)
        t.Start()
        self._sta_thread = t

    def _sta_main(self) -> None:
        try:
            self._sta_loop()
        except Exception as e:
            self._log(f"STA thread crashed: {e}")
            detail = f"SCIA did not start: {e}"
            if self.foreign_at_start:
                detail += " (another SCIA is already running on this computer; close it and try again)"
            self._failure_type = SciaStartFailed if isinstance(e, SciaStartFailed) else RuntimeError
            self._failure = detail

    def _start_scia(self) -> bool:
        """Start SCIA, at most _START_TRIES times. True: SCIA said it started; False: the session was closed.

        RunSCIAEngineer answers False when the start failed, mostly because SCIA did not reach its licence
        check within its own limit of about 30 s; its HubServer never comes after that, so the half-started
        SCIA is stopped and started once more right away.
        """
        environment = _environment_class()
        mode = environment.GuiMode.ShowWindowShow if self._visible else environment.GuiMode.ShowWindowShowMinNoActive
        failed: list[float] = []
        reason = ""
        for attempt in range(1, _START_TRIES + 1):
            if self._shutdown.is_set():  # closed meanwhile (also while the last failed start was stopped)
                return False
            self.start_tries = attempt
            self._clicker.new_start()
            self._env = environment(str(self._paths.install_folder), str(self._our_temp), "1.0.0.0")
            if self._shutdown.is_set():  # closed while the environment was made: a SCIA started now stays behind
                return False
            self._log(f"launching SCIA Engineer (visible={self._visible})"
                      + (f", try {attempt} of {_START_TRIES}" if attempt > 1 else "") + "...")
            began = time.time()
            ok = bool(self._env.RunSCIAEngineer(mode))
            if self.foreign_at_start and not our_scia_processes():
                raise RuntimeError("no SCIA was started")  # no point waiting or trying again
            if ok:
                return True
            failed.append(time.time() - began)
            reason = _start_reason(self._env) or "no reason given"
            self._log(f"SCIA's start failed after {failed[-1]:.0f} s (try {attempt} of {_START_TRIES}): {reason}")
            self._drop_failed_start()
        raise SciaStartFailed(START_FAILED.format(tries=len(failed), seconds=sum(failed) / len(failed), reason=reason))

    def _drop_failed_start(self) -> None:
        """Let go of a start SCIA gave up on: dispose its environment, stop the processes it left."""
        try:
            self._env.Dispose()  # 0.14 s on a half-started SCIA (docs/verify/scia-start.md)
        except Exception as e:
            self._log(f"Dispose after a failed start: {e}")
        self._env = None
        self._owned_pids()  # into the ledger, so the next line finds them
        kill_remembered(only_mine=True)

    def _wait_for_hubserver(self) -> bool:
        """SCIA is fully ready when its HubServer runs. False: the session was closed meanwhile."""
        self._log("waiting for HubServer...")
        deadline = time.time() + _HUBSERVER_WAIT_S
        while time.time() < deadline:
            if self._shutdown.is_set():
                return False
            if any("hubserver" in _name_of(p) for p in our_scia_processes()):
                self._log("HubServer ready")
                return True
            time.sleep(1)
        raise RuntimeError(f"HubServer did not spawn within {_HUBSERVER_WAIT_S // 60} minutes")

    def _sta_loop(self) -> None:
        if not self._start_scia() or not self._wait_for_hubserver():
            return

        self._started.set()

        # Dispatch loop — pull callables from queue, run on STA thread
        while not self._shutdown.is_set():
            try:
                fn, reply = self._call_q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                result = fn()
                reply.put(("ok", result))
            except Exception as e:
                reply.put(("err", e))

        # Teardown on STA thread
        try:
            if self._env is not None:
                self._env.Dispose()
        except Exception as e:
            self._log(f"Dispose error: {e}")

    def close(self) -> None:
        self._shutdown.set()
        if self._sta_thread is not None:
            # give STA loop time to drain + dispose env
            for _ in range(20):
                if not self._sta_thread.IsAlive:
                    break
                time.sleep(0.2)
        self._clicker.stop()
        time.sleep(1)
        kill_remembered(only_mine=True)

    # --- Call marshalling --------------------------------------------------

    def submit(self, fn: Callable[[], Any], *, timeout_s: float | None = None) -> Any:
        """Run `fn` on the STA thread, block until result.

        If `timeout_s` is set and the call doesn't complete within that window,
        raise TimeoutError and mark the session as wedged. Subsequent submits
        fail fast — the STA thread is still running the original call (we can't
        safely abort native .NET) so queueing new work behind it would just hang.
        """
        if self._wedged:
            raise RuntimeError(
                f"SCIA session wedged ({self._wedge_reason}) — restart MCP to recover"
            )
        if self._shutdown.is_set():
            raise RuntimeError("session is closed")
        if self._clicker.pending is not None:
            raise SciaDialogPending(self._clicker.pending)
        if not self._started.is_set():
            raise RuntimeError("SCIA is still starting; call launch_scia again")
        reply: queue.Queue = queue.Queue()
        self._call_q.put((fn, reply))
        waited = 0.0
        while True:
            try:
                status, payload = reply.get(timeout=1.0)
                break
            except queue.Empty:
                waited += 1.0
            dialog = self._clicker.pending
            if dialog is not None and time.time() - dialog.seen_at >= _DIALOG_GRACE_S:
                self._wedged = True
                self._wedge_reason = f"a dialog interrupted the call: {dialog.message}"
                raise SciaDialogPending(dialog, mid_call=True)
            if timeout_s is not None and waited >= timeout_s:
                self._wedged = True
                self._wedge_reason = f"call did not return within {timeout_s}s"
                raise TimeoutError(
                    f"SCIA call did not return within {timeout_s}s — likely AdmToAdm hang; "
                    "restart MCP from the panel to recover"
                )
        if status == "err":
            raise payload
        return payload

    @property
    def is_wedged(self) -> bool:
        return self._wedged

    # --- Convenience accessors --------------------------------------------

    @property
    def env(self):
        return self._env

    @property
    def project(self):
        return self._proj

    def set_project(self, proj) -> None:
        self._proj = proj

    @property
    def temp_folder(self) -> Path:
        return self._our_temp

    @property
    def own_pids(self) -> frozenset[int]:
        """This session's SCIA processes: the ones a batch run may run alongside."""
        return frozenset(self._owned_pids())

    def save_project_as(self, target: Path, timeout_s: float = 300) -> bool:
        """Save the open project to ``target`` (SCIA's IEnvESAProject.SaveToFile); the open project stays as it is.

        A project made in an older SCIA asks "Gegevens converteren?" first: answered "Ja" here, for
        this save only (it saves nothing otherwise). Returns SCIA's answer.
        """
        from .autoclick import CONVERT_QUESTION, ScopedAnswer

        def _save() -> bool:
            import clr
            import EnvESA80
            from System.Reflection import BindingFlags as BF
            flags = BF.Public | BF.NonPublic | BF.Instance
            wrapper = clr.GetClrType(type(self._proj)).GetField("ServiceWrapper", flags).GetValue(self._proj)
            env = wrapper.GetType().GetField("MyEnvEsa", flags).GetValue(wrapper)
            app = EnvESA80.IEnvESAApp(EnvESA80.IEnvESA(env).ESAApp)
            project = EnvESA80.IEnvESAProject(app.get_ProjectByID(app.ActiveProjectID))
            return bool(project.SaveToFile(str(target)))

        with ScopedAnswer(self._owned_pids, CONVERT_QUESTION):
            return self.submit(_save, timeout_s=timeout_s)

    def _log(self, msg: str) -> None:
        if self._verbose:
            print(f"[scia] {msg}")
