import os
import socket
import sys
from pathlib import Path

import pytest

from app.domain.approval import DEFAULT_POLICY
from app.domain.backtest import walk_forward
from app.services import sandbox
from app.services.sandbox import available, run_series, run_source

REPO = Path(__file__).resolve().parents[2]
SELL = "def on_bar(bars, position):\n    return [{'side': 'SELL', 'quantity': '1'}]\n"
SNOOP = """
import os

def read(path):
    try:
        with open(path) as stream:
            return stream.read()
    except OSError as error:
        return "ERROR " + type(error).__name__

def listing(path):
    try:
        return sorted(os.listdir(path))
    except OSError as error:
        return "ERROR " + type(error).__name__

def on_bar(bars, position):
    target = bars[-1]
    return [{
        "files": {path: read(path) for path in target["files"]},
        "dirs": {path: listing(path) for path in target["dirs"]},
        "env": sorted(os.environ),
        "cwd": os.getcwd(),
    }]
"""
DIAL = """
import _socket

def on_bar(bars, position):
    client = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    client.settimeout(2)
    try:
        client.connect(("127.0.0.1", bars[-1]["port"]))
        return [{"connected": True}]
    except OSError as error:
        return [{"connected": False, "error": type(error).__name__}]
    finally:
        client.close()
"""


def _unsandboxed(source: str, bars: list) -> list:
    namespace: dict = {}
    exec(source, namespace)  # noqa: S102
    return namespace["on_bar"](bars, {"quantity": "0"})


def _interpreter_ancestors_in_home() -> set[str]:
    home = Path.home().resolve()
    interpreter = Path(os.path.realpath(sys.base_prefix))
    if home not in interpreter.parents:
        return set()
    return {interpreter.relative_to(home).parts[0]}


def test_sandbox_cannot_read_host_files(tmp_path, monkeypatch):
    secret = tmp_path / "secret.env"
    secret.write_text("ENCRYPTION_KEY=host-only")
    project = REPO / "backend" / "pyproject.toml"
    home = Path.home().resolve()
    monkeypatch.setenv("ATLAS_SANDBOX_PROBE", "host-only")
    target = {
        "files": [str(secret), str(project)],
        "dirs": [str(tmp_path), str(REPO), str(home)],
    }

    exposed = _unsandboxed(SNOOP, [target])[0]
    assert exposed["files"][str(secret)] == "ENCRYPTION_KEY=host-only"
    assert exposed["files"][str(project)].startswith("[project]")
    assert "backend" in exposed["dirs"][str(REPO)]
    assert "ATLAS_SANDBOX_PROBE" in exposed["env"]

    inside = run_source(SNOOP, [target], {"quantity": "0"})[0]
    assert inside["files"] == {
        str(secret): "ERROR FileNotFoundError",
        str(project): "ERROR FileNotFoundError",
    }
    assert inside["dirs"][str(tmp_path)] == "ERROR FileNotFoundError"
    assert inside["dirs"][str(REPO)] == "ERROR FileNotFoundError"
    seen_home = inside["dirs"][str(home)]
    assert seen_home == "ERROR FileNotFoundError" or set(seen_home) <= (
        _interpreter_ancestors_in_home()
    )
    assert "ATLAS_SANDBOX_PROBE" not in inside["env"]
    assert set(inside["env"]) <= {"PATH", "PWD", "LD_LIBRARY_PATH", "LC_CTYPE"}
    assert inside["cwd"] == "/tmp"  # noqa: S108

    series = run_series(SNOOP, [target])[0][0]
    assert series["files"][str(secret)] == "ERROR FileNotFoundError"


def test_sandbox_has_no_network_through_raw_socket():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(2)
        server.settimeout(2)
        bars = [{"port": server.getsockname()[1]}]

        assert _unsandboxed(DIAL, bars) == [{"connected": True}]
        server.accept()[0].close()

        inside = run_source(DIAL, bars, {"quantity": "0"})
        assert inside[0]["connected"] is False
        server.settimeout(0.3)
        with pytest.raises(TimeoutError):
            server.accept()


def test_sandbox_root_is_read_only_and_scratch_is_capped():
    source = (
        "def attempt(path, size):\n"
        "    try:\n"
        "        with open(path, 'wb') as stream:\n"
        "            stream.write(b'0' * size)\n"
        "        return 'written'\n"
        "    except OSError as error:\n"
        "        return type(error).__name__\n"
        "def on_bar(bars, position):\n"
        "    return [{\n"
        "        'root': attempt('/escape', 1),\n"
        "        'usr': attempt('/usr/escape', 1),\n"
        "        'scratch': attempt('/tmp/small', 1024),\n"
        "        'flood': attempt('/tmp/flood', 64 * 1024 * 1024),\n"
        "    }]\n"
    )
    found = run_source(source, [], {})[0]
    assert found == {"root": "OSError", "usr": "OSError", "scratch": "written", "flood": "OSError"}
    assert not Path("/tmp/small").exists()  # noqa: S108


def test_sandbox_fails_closed_without_bwrap(monkeypatch, tmp_path):
    marker = tmp_path / "ran-without-isolation"
    source = f"open({str(marker)!r}, 'w').close()\n{SELL}"
    monkeypatch.setattr(sandbox, "BWRAP", str(tmp_path / "missing-bwrap"))
    with pytest.raises(RuntimeError, match="^isolation unavailable$"):
        run_source(source, [], {})
    with pytest.raises(RuntimeError, match="^isolation unavailable$"):
        run_series(source, [{"close": "1"}])
    assert available() is False
    assert not marker.exists()

    denied = tmp_path / "bwrap"
    denied.write_text(
        "#!/bin/sh\necho 'bwrap: No permissions to create new namespace' >&2\nexit 1\n"
    )
    denied.chmod(0o755)
    monkeypatch.setattr(sandbox, "BWRAP", str(denied))
    with pytest.raises(RuntimeError, match="^isolation unavailable$"):
        run_source(source, [], {})
    assert available() is False
    assert not marker.exists()


def test_builtin_strategy_runs_without_the_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "BWRAP", str(tmp_path / "missing-bwrap"))
    bars = [{"close": str(100 + index % 7)} for index in range(40)]
    report = walk_forward(bars, DEFAULT_POLICY)
    assert report["windows"] == 2
    assert "MIN_TRADES" in report["reasons"]


def test_sandbox_timeout_is_a_runtime_error():
    source = "import time\ndef on_bar(bars, position):\n    time.sleep(30)\n    return []\n"
    with pytest.raises(RuntimeError, match="^sandbox timeout$"):
        run_source(source, [], {}, timeout=1)
