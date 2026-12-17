"""Drive the real LLSM panel (Claude Code backend) with Geert's sentence and screenshot it. Demo helper, not a test.

  python panel_demo.py <model.esa>[;<other.esa>=<name>.esa ...] "<message 1>" ["<message 2>" ...]

The model is copied into phase0/geometry/work/panel/<stamp>/models (LLSM_MODEL_DIRS); LLSM_HOME is a fresh empty
folder there, so no earlier chat or setting plays a part. This checkout's code runs (PYTHONPATH=src, set by
re-starting itself). The panel is the real one, started as ``llsm-panel`` starts it; each message goes in through
the panel's own input box and send (keyboard input from a background session does not reach a window), the script
waits until the panel is idle and its chat log has the answer, then captures the window (PrintWindow, so it need not
be in front). The panel and its tool server are closed at the end; the source model is only read.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = HERE / "work" / "panel"
ANSWER_TIMEOUT_S = 900
CLOSE_GRACE_S = 60


def capture(hwnd: int, path: Path) -> None:
    import win32gui
    import win32ui
    from PIL import Image

    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    w, h = right - left, bottom - top
    src = win32gui.GetWindowDC(hwnd)
    dc = win32ui.CreateDCFromHandle(src)
    mem = dc.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(dc, w, h)
    mem.SelectObject(bmp)
    ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 2)  # PW_RENDERFULLCONTENT
    info = bmp.GetInfo()
    Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1).save(path)
    win32gui.DeleteObject(bmp.GetHandle())
    mem.DeleteDC()
    dc.DeleteDC()
    win32gui.ReleaseDC(hwnd, src)


def log_lines(home: Path) -> list[str]:
    log = home / "chat.log"
    return log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []


def drive(panel, home: Path, run: Path, messages: list[str], report: dict) -> None:
    """On a worker thread: every Tk call goes through root.after onto the Tk thread."""
    def on_tk(fn):
        done = threading.Event()
        box = {}

        def call():
            try:
                box["value"] = fn()
            finally:
                done.set()
        panel.root.after(0, call)
        done.wait(30)
        return box.get("value")

    try:
        deadline = time.time() + 120
        while not any("MCP server up" in x for x in log_lines(home)) and time.time() < deadline:
            time.sleep(1)
        time.sleep(3)
        hwnd = on_tk(lambda: int(panel.root.wm_frame(), 16))
        for k, message in enumerate(messages, 1):
            sent = len(log_lines(home))
            started = time.time()

            def send(text=message):
                panel._clear_placeholder()
                panel.input_text.delete("1.0", "end")
                panel.input_text.insert("1.0", text)
                panel._send()
            on_tk(send)
            while time.time() - started < ANSWER_TIMEOUT_S:
                time.sleep(2)
                new = log_lines(home)[sent:]
                if not panel.busy and any(" LLSM: " in x or " ERR: " in x for x in new):
                    break
            time.sleep(2)
            seconds = round(time.time() - started, 1)
            picture = run / f"turn{k}.png"
            capture(hwnd, picture)
            report["turns"].append({"message": message, "seconds": seconds, "log": log_lines(home)[sent:],
                                    "screenshot": str(picture)})
            print(json.dumps(report["turns"][-1], ensure_ascii=False, indent=1), flush=True)
    except Exception as exc:  # noqa: BLE001 - a demo: say what broke, close the panel
        report["error"] = repr(exc)
    finally:
        (run / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        # The panel's close, asked from here, did not always finish (2026-12-15, 2026-12-16; not looked into), and a
        # Tk call from this thread may itself block: the hard stop is armed first.
        stop = threading.Timer(CLOSE_GRACE_S, lambda: os._exit(0))
        stop.daemon = True  # a clean close is not held up by it
        stop.start()
        panel.root.after(0, panel._on_close)


def inside(model: str, messages: list[str]) -> int:
    run = Path(os.environ["LLSM_DEMO_RUN"])
    home = Path(os.environ["LLSM_HOME"])
    from llsm import panel as panel_mod

    panel_mod.load_scia()
    panel = panel_mod.LlsmPanel(model=None, backend_kind="claude-code", connect_existing=False,
                                always_on_top=False, dev_mode=False)
    report = {"model": model, "home": str(home), "turns": []}
    threading.Thread(target=drive, args=(panel, home, run, messages, report), daemon=True).start()
    panel.run()
    return 0


def main(model: str, messages: list[str]) -> int:
    import psutil

    run = WORK / time.strftime("%Y%m%d-%H%M%S")
    models, home = run / "models", run / "home"
    models.mkdir(parents=True)
    home.mkdir()
    copy = models
    for one in model.split(os.pathsep):  # several models: "a.esa;b.esa", each "path=name" to copy it under a name
        source, _, name = one.partition("=")
        copy = models / (name or Path(source).name)
        shutil.copyfile(source, copy)
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), LLSM_HOME=str(home), LLSM_MODEL_DIRS=str(models),
               LLSM_DEMO_RUN=str(run), LLSM_DEMO_INSIDE="1")
    proc = subprocess.Popen([sys.executable, __file__, str(copy), *messages], cwd=str(ROOT), env=env)
    seen: set[int] = set()
    deadline = time.time() + 180 + len(messages) * ANSWER_TIMEOUT_S + CLOSE_GRACE_S
    try:
        reported = None
        while proc.poll() is None and time.time() < deadline:
            try:
                seen |= {c.pid for c in psutil.Process(proc.pid).children(recursive=True)}
            except psutil.NoSuchProcess:
                pass
            if reported is None and (run / "report.json").exists():
                reported = time.time()
            if reported is not None and time.time() - reported > CLOSE_GRACE_S + 30:
                break  # the inner stop did not happen either: end it from here
            time.sleep(2)
    finally:
        time.sleep(5)
        for pid in seen | {proc.pid}:  # never leave the panel or its tool server running
            try:
                psutil.Process(pid).kill()
            except psutil.NoSuchProcess:
                pass
    print(run)
    return proc.returncode or 0


if __name__ == "__main__":
    if os.environ.get("LLSM_DEMO_INSIDE") == "1":
        raise SystemExit(inside(sys.argv[1], sys.argv[2:]))
    raise SystemExit(main(sys.argv[1], sys.argv[2:]))
