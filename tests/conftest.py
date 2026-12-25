import signal
from types import FrameType

from tests.integration.database import *


def interrupt_on_terminate(signum: int, frame: FrameType | None) -> None:
    """Stop the run as an interrupt does, ignoring repeated signals while fixtures tear down."""

    signal.signal(signal.SIGTERM, signal.SIG_IGN)

    raise KeyboardInterrupt


def pytest_sessionstart() -> None:
    """Tear fixtures down when the run is terminated."""

    signal.signal(signal.SIGTERM, interrupt_on_terminate)
