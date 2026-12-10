"""The panel finds the server's port even when Windows briefly refuses the port file."""
from __future__ import annotations

import pytest


def test_a_refused_or_half_written_port_file_is_not_there_yet(tmp_path, monkeypatch):
    from llsm import mcp_supervisor
    port_file = tmp_path / "mcp.port"
    assert mcp_supervisor._read_port(port_file) is None  # missing
    port_file.write_text("", encoding="utf-8")
    assert mcp_supervisor._read_port(port_file) is None  # empty
    port_file.write_text("8765\n", encoding="utf-8")
    assert mcp_supervisor._read_port(port_file) == 8765

    def refused(self, *a, **k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(type(port_file), "read_text", refused)
    assert mcp_supervisor._read_port(port_file) is None  # the server is swapping it in: try again


def test_the_server_tries_the_swap_again_while_the_panel_reads(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    import llsm.mcp_server as server
    calls = []
    real = server.os.replace

    def busy_twice(src, dst):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(13, "Permission denied")
        real(src, dst)

    monkeypatch.setattr(server.os, "replace", busy_twice)
    target = tmp_path / "mcp.port"
    server._atomic_write(target, "8765")
    assert target.read_text(encoding="utf-8") == "8765" and len(calls) == 3
