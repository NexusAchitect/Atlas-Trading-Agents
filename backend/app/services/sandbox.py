import json
import subprocess
import sys
import tempfile
from pathlib import Path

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


def _spawn(script: str, payload: dict, timeout: float) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="atlas-sandbox-") as directory:
        return subprocess.run(  # noqa: S603
            [sys.executable, "-I", "-c", script],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=timeout,
            cwd=directory,
            env={"PATH": "/usr/bin:/bin", "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )


def _finish(proc: subprocess.CompletedProcess[str]):
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "sandbox failed").strip().splitlines()
        message = detail[-1][:300] if detail else "sandbox failed"
        if "isolation unavailable" in (proc.stderr or ""):
            raise RuntimeError("isolation unavailable")
        raise RuntimeError(message)
    return json.loads(proc.stdout or "[]")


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
