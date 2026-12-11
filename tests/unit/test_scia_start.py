"""SCIA's start: its own answer is read, a start it gives up on is tried once more; LLSM's state folder moves.

docs/verify/scia-start.md: RunSCIAEngineer answers False when SCIA's own start limit (about 30 s) passes,
and its HubServer never comes after that.
"""
from pathlib import Path
import re
import threading

import pytest

from llsm import home
from llsm.scia import session as session_module
from llsm.scia import tools as scia_tools
from llsm.scia.session import SciaSession, SciaStartFailed


class FakeProcess:
    def __init__(self, name, pid=1):
        self._name, self.pid = name, pid

    def name(self):
        return self._name


class Started:
    """A session whose start runs on a plain thread against a fake SCIA that answers as told."""

    def __init__(self, monkeypatch, answers, foreign=(), on_run=None, on_make=None):
        paths = type("P", (), {"temp_folder": Path.cwd(), "install_folder": Path.cwd()})()
        monkeypatch.setattr(session_module.loader, "load", lambda: paths)
        monkeypatch.setattr(session_module.Path, "mkdir", lambda *a, **k: None)
        self.answers = list(answers)
        self.reason = "Server start timeout. SCIA Engineer Application\nmust be terminated manually!"
        self.made: list = []
        self.stopped = 0
        self.hub_waits = 0
        self.running: list[FakeProcess] = []
        started = self

        class Environment:
            class GuiMode:
                ShowWindowShow, ShowWindowShowMinNoActive = 1, 2

            def __init__(self, install, temp, version):
                self.disposed = False
                self.ErrorRepository = type("Errors", (), {"GetErrorsInfo": lambda _: started.reason})()
                self.ran = False
                started.made.append(self)
                if on_make is not None:
                    on_make(started)

            def RunSCIAEngineer(self, mode):
                self.ran = True
                ok = started.answers.pop(0)
                started.running = [FakeProcess("SciaEngineer.exe")]
                if ok:
                    started.running.append(FakeProcess("SciaTools.AdmToAdm.HubServer.exe"))
                if on_run is not None:
                    on_run(started)
                return ok

            def Dispose(self):
                self.disposed = True

        def kill(path=None, only_mine=False):
            assert only_mine  # only this session's own SCIA
            started.stopped += 1
            started.running = []
            return 1

        original_wait = SciaSession._wait_for_hubserver

        def wait(session):
            started.hub_waits += 1
            return original_wait(session)

        monkeypatch.setattr(session_module, "_environment_class", lambda: Environment)
        monkeypatch.setattr(session_module, "our_scia_processes", lambda: [] if foreign else list(started.running))
        monkeypatch.setattr(session_module, "remember_processes", lambda procs, path=None: None)
        monkeypatch.setattr(session_module, "kill_remembered", kill)
        monkeypatch.setattr(SciaSession, "_wait_for_hubserver", wait)
        self.session = SciaSession(kill_stale=False, verbose=False)
        self.session.foreign_at_start = list(foreign)
        self.session._launched_at = session_module.time.time()
        self.session._sta_thread = threading.Thread(target=self.session._sta_main, daemon=True)
        self.session._sta_thread.start()

    def close(self):
        self.session._shutdown.set()
        self.session._sta_thread.join(5)


def test_a_start_scia_gives_up_on_is_tried_once_more(monkeypatch):
    started = Started(monkeypatch, [False, True])
    try:
        started.session.start()
        assert started.session.ready and started.session.start_tries == 2
        assert started.stopped == 1  # the half-started SCIA, before the second start
        assert started.made[0].disposed and not started.made[1].disposed
        assert started.hub_waits == 1  # only after the start that worked
    finally:
        started.close()
    assert not started.session.ready  # closed


def test_two_starts_scia_gives_up_on_end_in_a_plain_message(monkeypatch):
    started = Started(monkeypatch, [False, False])
    try:
        with pytest.raises(SciaStartFailed) as caught:
            started.session.start()
        message = str(caught.value)
        assert "failed 2 times" in message and "by hand" in message
        assert "SCIA said \"Server start timeout. SCIA Engineer Application must be terminated manually!\"" in message
        assert started.session.start_tries == 2 and len(started.made) == 2
        assert started.stopped == 2 and started.running == []  # nothing of it left
        assert started.hub_waits == 0  # never a 3-minute wait for a HubServer that does not come
    finally:
        started.close()


def test_a_start_that_works_at_once_is_one_try(monkeypatch):
    started = Started(monkeypatch, [True])
    try:
        started.session.start()
        assert started.session.start_tries == 1 and started.stopped == 0 and started.hub_waits == 1
    finally:
        started.close()


def test_next_to_another_scia_a_start_without_our_scia_is_not_tried_again(monkeypatch):
    started = Started(monkeypatch, [False, True], foreign=[(1, "esa.exe")])
    try:
        with pytest.raises(RuntimeError, match="no SCIA was started.*another SCIA") as caught:
            started.session.start()
        assert not isinstance(caught.value, SciaStartFailed)
        assert len(started.made) == 1 and started.hub_waits == 0
    finally:
        started.close()


def test_a_session_closed_during_a_failed_start_does_not_start_again(monkeypatch):
    started = Started(monkeypatch, [False, True], on_run=lambda s: s.session._shutdown.set())
    started.session._sta_thread.join(5)
    assert len(started.made) == 1 and started.stopped == 1 and started.hub_waits == 0
    assert not started.session.ready and started.session._failure is None


def test_a_session_closed_while_the_second_start_is_made_starts_no_scia(monkeypatch):
    def close_at_the_second(started):
        if len(started.made) == 2:
            started.session._shutdown.set()

    started = Started(monkeypatch, [False, True], on_make=close_at_the_second)
    started.session._sta_thread.join(5)
    assert [env.ran for env in started.made] == [True, False]  # the second SCIA was never started
    assert started.stopped == 1 and started.running == [] and not started.session.ready


def test_a_new_start_listens_for_licence_notices_again():
    from llsm.scia.autoclick import AutoClicker
    clicker = AutoClicker(lambda: set())
    clicker._main_seen = True
    clicker.new_start()
    assert clicker._main_seen is False


# --- launch_scia says when SCIA needed a second start -----------------------------------------------------

class _Session:
    def __init__(self, tries, ready=False):
        self.start_tries, self.ready, self.foreign_at_start = tries, ready, []

    def start(self):
        self.ready = True


@pytest.mark.parametrize("tries, ready_before, said", [(2, False, True), (1, False, False), (2, True, False)])
def test_launch_scia_says_a_second_start_only_when_it_happened(monkeypatch, tries, ready_before, said):
    ctx = scia_tools.LlsmContext()
    ctx.session = _Session(tries, ready_before)
    out = scia_tools.launch_scia(ctx)
    assert out["ok"] is True and out.get("second_start", False) is said


def test_a_start_that_failed_closes_the_session(monkeypatch):
    closed = []

    class Failing(_Session):
        def start(self):
            raise SciaStartFailed("SCIA's own start gave up 2 times")

        def close(self):
            closed.append(True)

    ctx = scia_tools.LlsmContext()
    ctx.session = Failing(2)
    with pytest.raises(SciaStartFailed):
        scia_tools.launch_scia(ctx)
    assert closed == [True] and ctx.session is None


# --- LLSM's own state folder ---------------------------------------------------------------------------

def test_llsm_home_is_moved_by_its_variable(monkeypatch, tmp_path):
    monkeypatch.setenv(home.ENV, str(tmp_path / "state"))
    assert home.llsm_home() == tmp_path / "state"
    monkeypatch.delenv(home.ENV)
    assert home.llsm_home() == Path.home() / ".llsm"
    monkeypatch.setenv(home.ENV, "  ")
    assert home.llsm_home() == Path.home() / ".llsm"


def test_no_module_builds_the_state_folder_itself():
    built_by_hand = re.compile(r"""["']\.llsm(?:["'/\\])""")  # ".llsm", '.llsm', ".llsm/dialogs"
    source = Path(home.__file__).parent
    offenders = [str(p.relative_to(source)) for p in source.rglob("*.py")
                 if p.name != "home.py" and built_by_hand.search(p.read_text(encoding="utf-8"))]
    assert offenders == []
    assert built_by_hand.search("x = Path.home() / '.llsm/dialogs'")  # the check itself catches both quotes


def _env_saying(text):
    class Env:
        class ErrorRepository:
            @staticmethod
            def GetErrorsInfo():
                return text

    return Env()


def test_the_reason_is_read_from_scias_own_errors_and_kept_to_one_line():
    # the format SCIA 24 gave on 2026-12-11 (docs/verify/scia-start.md)
    seen = "Error 0: Msg: Server start timeout. SCIA Engineer Application must be terminated manually! Ex: \r\n"
    assert session_module._start_reason(_env_saying(seen)) == \
        "Server start timeout. SCIA Engineer Application must be terminated manually!"
    two = "Error 0: Msg: Failed calling ESAAppOpen - general error! Ex: COMException\r\nError 1: Msg: Other Ex: "
    assert session_module._start_reason(_env_saying(two)) == "Failed calling ESAAppOpen - general error! (COMException) Other"
    assert session_module._start_reason(_env_saying("Unable to create DCOM\r\nserver!")) == "Unable to create DCOM server!"
    assert session_module._start_reason(object()) == ""  # no error store: no reason, no crash

