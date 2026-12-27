import subprocess
from collections.abc import Iterator
from fcntl import LOCK_EX, flock
from pathlib import Path
from typing import Final

import pytest
from pytest_docker.plugin import Services
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel

from tests.integration.database.sqlalchemy_tables import SQLAlchemyBusinessBase
from tests.utils import clean_up_after_run, hold_stop_signals

STACK_NAME: Final[str] = "partial-tables-tests"
STACK_LOCK_PATH: Final[Path] = Path("/tmp") / f"{STACK_NAME}.lock"


def run_compose(*arguments: str) -> None:
    """Run a Compose command on the stack, out of reach of signals sent to this run's process group."""

    subprocess.run(
        ["docker", "compose", "--project-name", STACK_NAME, *arguments],
        check=True,
        start_new_session=True,
    )


def remove_stack() -> None:
    """Remove the stack's container, network and volume."""

    run_compose("down", "--volumes")


@pytest.fixture(scope="session")
def docker_compose_project_name(pytestconfig: pytest.Config, docker_compose_file: str) -> str:
    """Create the stack, once no other run uses it and nothing of a killed run is left, and name it."""

    stack_lock = STACK_LOCK_PATH.open("w")
    pytestconfig.add_cleanup(stack_lock.close)

    flock(stack_lock, LOCK_EX)

    clean_up_after_run(pytestconfig.add_cleanup, remove_stack)

    remove_stack()

    run_compose("--file", docker_compose_file, "pull", "--policy", "missing")

    # Docker goes on creating what an interrupted client asked for, after the cleanup has looked for it.
    with hold_stop_signals():
        run_compose("--file", docker_compose_file, "create")

    return STACK_NAME


@pytest.fixture(scope="session")
def docker_cleanup() -> list[str]:
    """Leave removing the stack to the run's own cleanup."""

    return []


@pytest.fixture(scope="session")
def sqlalchemy_connect_url() -> str:
    """Return the SQLAlchemy connection URL."""

    return "postgresql+psycopg2://admin:admin123@localhost:5433/partial_table"


@pytest.fixture
def sqlalchemy_session(engine: Engine, docker_services: Services) -> Iterator[Session]:
    """Open a session against empty SQLAlchemy tables."""

    SQLAlchemyBusinessBase.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    SQLAlchemyBusinessBase.metadata.drop_all(engine)


@pytest.fixture
def sqlmodel_session(engine: Engine, docker_services: Services) -> Iterator[Session]:
    """Open a session against empty SQLModel tables."""

    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    SQLModel.metadata.drop_all(engine)
