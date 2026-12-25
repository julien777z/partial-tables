import os
import signal
from contextlib import ExitStack, nullcontext

import pytest

from tests.utils import STOP_SIGNALS, clean_up_after_run


class TestCleanUpAfterRun:
    """Test that a stopped run still cleans up."""

    @pytest.mark.parametrize("stop_signal", STOP_SIGNALS)
    @pytest.mark.parametrize("stopped", [False, True], ids=["during_cleanup", "twice"])
    def test_signal_leaves_cleanup_running(self, stop_signal: signal.Signals, stopped: bool) -> None:
        """Test that a stop signal cannot interrupt a cleanup, whether or not one began it."""

        previous_handlers = [signal.getsignal(each) for each in STOP_SIGNALS]
        cleaned_up: list[bool] = []

        def _clean_up() -> None:
            """Receive the stop signal partway through."""

            os.kill(os.getpid(), stop_signal)

            cleaned_up.append(True)

        with pytest.raises(KeyboardInterrupt) if stopped else nullcontext(), ExitStack() as run:
            clean_up_after_run(run.callback, _clean_up)

            if stopped:
                os.kill(os.getpid(), stop_signal)

        assert cleaned_up == [True]
        assert [signal.getsignal(each) for each in STOP_SIGNALS] == previous_handlers
