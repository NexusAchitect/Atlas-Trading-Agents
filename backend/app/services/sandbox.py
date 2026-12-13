import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BWRAP = shutil.which("bwrap", path="/usr/bin:/bin:/usr/local/bin") or "/usr/bin/bwrap"
_SYSTEM_LINKS = ("/bin", "/lib", "/lib64")
_SCRATCH = "/tmp"  # noqa: S108
_SCRATCH_BYTES = 16 * 1024 * 1024

_HEADER = r"""
import json, sys, resource
try:
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))
except Exception:
    sys.stderr.write("isolation unavailable\n")
    raise SystemExit(2)
class _Net:
    def __getattr__(self, _name):
        raise RuntimeError("network disabled")
for _name in ("socket", "http", "http.client", "urllib", "urllib.request"):
    sys.modules[_name] = _Net()
from decimal import Decimal
"""

_ONCE = (
    _HEADER
    + r"""
payload = json.loads(sys.stdin.read())
namespace = {"__name__": "strategy", "Decimal": Decimal}
exec(compile(payload["source"], "<strategy>", "exec"), namespace)  # noqa: S102
sys.stdout.write(json.dumps(namespace["on_bar"](payload["bars"], payload["position"])))
"""
)

_SERIES = (
    _HEADER
    + r"""
payload = json.loads(sys.stdin.read())
namespace = {"__name__": "strategy", "Decimal": Decimal}
exec(compile(payload["source"], "<strategy>", "exec"), namespace)  # noqa: S102
fn = namespace["on_bar"]
bars = payload["bars"]
quantity = Decimal("0")
outputs = []
for index in range(len(bars)):
    intents = fn(bars[: index + 1], {"quantity": str(quantity)})
    if not isinstance(intents, list):
        raise RuntimeError("on_bar must return a list")
    outputs.append(intents)
    for intent in intents:
        side = str(intent.get("side", ""))
        requested = Decimal(str(intent.get("quantity", "0")))
        if requested <= 0:
            continue
        if side == "BUY" and quantity == 0:
            quantity = requested
        elif side == "SELL" and quantity > 0:
            quantity -= min(requested, quantity)
sys.stdout.write(json.dumps(outputs))
"""
)


def _within(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _command(script: str) -> list[str]:
    """Empty root with /usr and the interpreter read-only, private /tmp, no network, no host env."""
    python = os.path.realpath(sys.executable)
    home = os.path.realpath(sys.base_prefix)
    if not (_within(python, "/usr") or _within(python, home)):
        raise RuntimeError("isolation unavailable")
    command = [BWRAP, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv"]
    command += ["--ro-bind", "/usr", "/usr"]
    if not _within(home, "/usr"):
        command += ["--ro-bind", home, home]
    for path in _SYSTEM_LINKS:
        if os.path.islink(path):
            command += ["--symlink", os.readlink(path), path]
        elif os.path.isdir(path):
            command += ["--ro-bind", path, path]
    command += ["--size", str(_SCRATCH_BYTES), "--tmpfs", _SCRATCH, "--remount-ro", "/"]
    command += ["--chdir", _SCRATCH, "--setenv", "PATH", "/usr/bin:/bin"]
    command += ["--setenv", "LD_LIBRARY_PATH", os.path.join(home, "lib")]
    return [*command, python, "-I", "-c", script]


def _spawn(script: str, payload: dict, timeout: float) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(  # noqa: S603
            _command(script),
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=timeout,
            cwd="/",
            env={"PATH": "/usr/bin:/bin"},
            check=False,
        )
    except OSError as error:
        raise RuntimeError("isolation unavailable") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("sandbox timeout") from error


def _finish(proc: subprocess.CompletedProcess[str]):
    if proc.returncode != 0:
        stderr = proc.stderr or ""
        detail = (stderr or proc.stdout or "sandbox failed").strip().splitlines()
        message = detail[-1][:300] if detail else "sandbox failed"
        if "isolation unavailable" in stderr or stderr.startswith("bwrap: "):
            raise RuntimeError("isolation unavailable")
        raise RuntimeError(message)
    return json.loads(proc.stdout or "[]")


def available() -> bool:
    try:
        return run_source("def on_bar(bars, position):\n    return []\n", [], {}) == []
    except (RuntimeError, ValueError):
        return False


def run_source(source: str, bars: list, position: dict, timeout: float = 5) -> list:
    if "def on_bar" not in source:
        raise ValueError("strategy source must define on_bar")
    result = _finish(_spawn(_ONCE, {"source": source, "bars": bars, "position": position}, timeout))
    if not isinstance(result, list):
        raise RuntimeError("on_bar must return a list")
    return result


def run_series(source: str, bars: list, timeout: float = 30) -> list[list]:
    """Run every prefix inside one sandboxed process."""
    if "def on_bar" not in source:
        raise ValueError("strategy source must define on_bar")
    result = _finish(_spawn(_SERIES, {"source": source, "bars": bars}, timeout))
    if not isinstance(result, list):
        raise RuntimeError("sandbox series must return a list")
    return result


def builtin_path() -> Path:
    return Path(__file__).resolve().parents[1] / "domain" / "strategy.py"
