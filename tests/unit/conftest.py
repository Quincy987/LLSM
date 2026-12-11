"""Shared pytest fixtures for the unit tests."""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile

# The unit tests never write into the engineer's own LLSM folder: importing the panel opens its logs there and
# copies all output into them. Set before any llsm module is imported (their paths are fixed at import).
_STATE = tempfile.mkdtemp(prefix="llsm_unit_state_")
os.environ["LLSM_HOME"] = _STATE
atexit.register(shutil.rmtree, _STATE, ignore_errors=True)

# Make `import llsm.*` work without an editable install.
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src"))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


import pytest


@pytest.fixture
def fake_keyring(monkeypatch):
    """In-memory replacement for the keyring package.

    Lets credential roundtrip tests run without touching Windows Credential
    Manager (and without requiring `keyring` to be installed at all).
    """
    store: dict[tuple[str, str], str] = {}

    class _FakeKeyring:
        def get_password(self, service, name):
            return store.get((service, name))

        def set_password(self, service, name, value):
            store[(service, name)] = value

        def delete_password(self, service, name):
            try:
                del store[(service, name)]
            except KeyError:
                from keyring.errors import PasswordDeleteError  # type: ignore
                raise PasswordDeleteError(name)

    fake = _FakeKeyring()

    # Stub the entire keyring module so `import keyring` returns our fake.
    monkeypatch.setitem(sys.modules, "keyring", fake)
    # Real PasswordDeleteError lives in keyring.errors; stub that too.
    class _PasswordDeleteError(Exception):
        pass
    fake_errors = type(sys)("keyring.errors")  # type: ignore
    fake_errors.PasswordDeleteError = _PasswordDeleteError
    monkeypatch.setitem(sys.modules, "keyring.errors", fake_errors)
    return store


@pytest.fixture(scope="session")
def server_specs():
    """The tools LLSM's tool server offers (persistent mode), as every chat-window route gets them."""
    pytest.importorskip("mcp")
    from llsm.llm.tool_client import ToolClient
    client = ToolClient.in_process("persistent")
    try:
        yield client.tools()
    finally:
        client.close()


class FakeTools:
    """A stand-in for llm.tool_client.ToolClient: two tools, fixed instructions, records calls."""

    instructions = "SERVER INSTRUCTIONS"

    def __init__(self, names=("new_model", "add_material")):
        from llsm.llm.tool_client import ToolSpec
        self.specs = [ToolSpec(n, f"{n} tool", {"type": "object", "properties": {}}) for n in names]
        self.calls = []
        self.cancelled = 0

    def tools(self):
        return list(self.specs)

    def tool_names(self):
        return {t.name for t in self.specs}

    def call(self, name, args=None):
        self.calls.append((name, args))
        return {"ok": True}

    def snapshot(self):
        from llsm.llm.tool_client import empty_snapshot
        return empty_snapshot()

    def cancel_pending(self):
        self.cancelled += 1
        return False


@pytest.fixture
def fake_tools():
    return FakeTools
