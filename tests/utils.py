import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import FrameType
from typing import Final

STOP_SIGNALS: Final[tuple[signal.Signals, ...]] = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


def ignore_stop_signals() -> None:
    """Ignore every signal that asks the run to stop."""

    for stop_signal in STOP_SIGNALS:
        signal.signal(stop_signal, signal.SIG_IGN)


def interrupt_once(signum: int, frame: FrameType | None) -> None:
    """Interrupt the run on its first stop signal and ignore the ones after it."""

    ignore_stop_signals()

    raise KeyboardInterrupt


def clean_up_after_run(
    add_cleanup: Callable[[Callable[[], None]], object], clean_up: Callable[[], None]
) -> None:
    """Register a cleanup no stop signal can interrupt, and stop the run on the first one it heeds."""

    previous_handlers = {stop_signal: signal.getsignal(stop_signal) for stop_signal in STOP_SIGNALS}

    for stop_signal, handler in previous_handlers.items():
        if handler is not signal.SIG_IGN:
            signal.signal(stop_signal, interrupt_once)

    def _clean_up() -> None:
        """Run the cleanup undisturbed, then hand the signals back."""

        ignore_stop_signals()

        try:
            clean_up()
        finally:
            for stop_signal, handler in previous_handlers.items():
                signal.signal(stop_signal, handler)

    add_cleanup(_clean_up)


@contextmanager
def hold_stop_signals() -> Iterator[None]:
    """Deliver stop signals only once the block has finished."""

    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)

    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_UNBLOCK, STOP_SIGNALS)
