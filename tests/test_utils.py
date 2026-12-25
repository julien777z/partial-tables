import os
import signal
from contextlib import ExitStack, nullcontext

import pytest

from tests.utils import STOP_SIGNALS, clean_up_after_run, hold_stop_signals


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

    def test_ignored_signal_stays_ignored(self) -> None:
        """Test that a run started to outlive its terminal is not stopped when the terminal closes."""

        previous_handler = signal.signal(signal.SIGHUP, signal.SIG_IGN)

        try:
            with ExitStack() as run:
                clean_up_after_run(run.callback, lambda: None)

                os.kill(os.getpid(), signal.SIGHUP)

            assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN
        finally:
            signal.signal(signal.SIGHUP, previous_handler)


class TestHoldStopSignals:
    """Test that a step is finished before a stop signal is heeded."""

    @pytest.mark.parametrize("stop_signal", STOP_SIGNALS)
    def test_signal_waits_for_block(self, stop_signal: signal.Signals) -> None:
        """Test that a stop signal interrupts the run only once the block has finished."""

        finished: list[bool] = []

        with pytest.raises(KeyboardInterrupt), ExitStack() as run:
            clean_up_after_run(run.callback, lambda: None)

            with hold_stop_signals():
                os.kill(os.getpid(), stop_signal)

                finished.append(True)

        assert finished == [True]
