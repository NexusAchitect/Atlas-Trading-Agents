import signal
import threading
import time

import pytest

from app.workers import loop
from app.workers.shutdown import stop_on_signals


@pytest.fixture(autouse=True)
def restore_signals():
    saved = {signum: signal.getsignal(signum) for signum in (signal.SIGTERM, signal.SIGINT)}
    yield
    for signum, handler in saved.items():
        signal.signal(signum, handler)


@pytest.fixture
def desk(monkeypatch):
    """The fast pass records its steps; the slow job hangs like a model call in flight."""
    steps: list[str] = []
    hung = threading.Event()
    monkeypatch.setattr(loop, "SLOW_GRACE_SECONDS", 0.2)
    monkeypatch.setattr(loop, "autonomous", lambda: steps.append("autonomous") or 0)
    monkeypatch.setattr(loop, "run_execution", lambda: steps.append("execution") or 0)
    monkeypatch.setattr(loop, "background", lambda: hung.wait(30))
    yield steps
    hung.set()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_signal_only_sets_the_event(signum):
    stop = threading.Event()
    stop_on_signals(stop)
    signal.raise_signal(signum)
    assert stop.is_set()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_signal_finishes_the_pass_and_leaves_the_slow_job(monkeypatch, desk, signum):
    def tick():
        desk.append("tick")
        if desk.count("tick") == 2:
            signal.raise_signal(signum)
        return 0

    monkeypatch.setattr(loop, "tick", tick)
    started = time.monotonic()
    loop.run()
    assert time.monotonic() - started < 3
    assert desk == ["tick", "autonomous", "execution"] * 2


def test_failed_pass_still_stops(monkeypatch, desk):
    def tick():
        signal.raise_signal(signal.SIGTERM)
        raise RuntimeError("database away")

    monkeypatch.setattr(loop, "tick", tick)
    loop.run()
    assert desk == []
