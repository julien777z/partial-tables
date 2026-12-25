import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

TERMINATED_RUN_MODULE: Final[str] = """
import os
import signal

import pytest


@pytest.fixture(scope="session")
def resource():
    yield

    os.kill(os.getpid(), signal.SIGTERM)

    print("resource removed")


def test_terminated(resource):
    os.kill(os.getpid(), signal.SIGTERM)
"""


class TestTermination:
    """Test how the suite stops when its process is terminated."""

    def test_terminated_run_tears_down(self, pytestconfig: pytest.Config, tmp_path: Path) -> None:
        """Test that a terminated run removes its session fixtures, though the signal arrives twice."""

        module = tmp_path / "test_terminated.py"
        module.write_text(TERMINATED_RUN_MODULE)

        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-s",
                "-p",
                "tests.conftest",
                "-p",
                "no:cacheprovider",
                str(module),
            ],
            capture_output=True,
            text=True,
            cwd=pytestconfig.rootpath,
            check=False,
        )

        assert result.returncode == pytest.ExitCode.INTERRUPTED, result.stdout + result.stderr
        assert "resource removed" in result.stdout
