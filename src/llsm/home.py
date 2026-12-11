"""Where LLSM keeps its own state: chats, settings, logs, credentials, the start model, the SCIA process ledger.

``LLSM_HOME`` moves all of it, for a test or a check that must leave the engineer's own state alone.
Never redirect ``USERPROFILE`` or ``HOME`` for that: SCIA, started by LLSM, inherits them and then runs in an
empty Windows profile, with its first-run setup and default licence selection (docs/verify/scia-start.md).
"""
from __future__ import annotations

import os
from pathlib import Path

ENV = "LLSM_HOME"


def llsm_home() -> Path:
    """The folder in ``LLSM_HOME`` when set (made absolute), else ``~/.llsm``."""
    value = os.environ.get(ENV, "").strip()
    if value:
        return Path(value).expanduser().absolute()
    return Path.home() / ".llsm"
