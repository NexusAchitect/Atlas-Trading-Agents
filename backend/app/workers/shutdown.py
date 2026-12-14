import logging
import signal
import threading

log = logging.getLogger("atlas.worker")


def stop_on_signals(stop: threading.Event) -> None:
    """In the container the worker is PID 1, and the kernel drops every signal PID 1 leaves at
    its default action: without a handler SIGTERM waits for SIGKILL. The handler only sets the
    event, so no transaction is cut in the middle the way KeyboardInterrupt would cut it."""

    def handle(signum: int, _frame: object) -> None:
        log.info("Received %s; stopping after the current pass", signal.Signals(signum).name)
        stop.set()

    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, handle)
