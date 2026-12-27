import subprocess
from collections.abc import Iterator
from fcntl import LOCK_EX, flock
from pathlib import Path
from tempfile import gettempdir
from typing import Final

import pytest
from pytest_docker.plugin import Services
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel

from tests.integration.database.sqlalchemy_tables import SQLAlchemyBusinessBase
from tests.utils import clean_up_after_run

STACK_NAME: Final[str] = "partial-tables-tests"
STACK_LOCK_PATH: Final[Path] = Path(gettempdir()) / f"{STACK_NAME}.lock"


def remove_stack() -> None:
    """Remove the stack's container, network and volume."""

    subprocess.run(
        ["docker", "compose", "--project-name", STACK_NAME, "down", "--volumes"],
        check=True,
        start_new_session=True,
    )


@pytest.fixture(scope="session")
def docker_compose_project_name(pytestconfig: pytest.Config) -> str:
    """Name the stack, once no other run uses it and nothing of a killed run is left."""

    stack_lock = STACK_LOCK_PATH.open("w")
    pytestconfig.add_cleanup(stack_lock.close)

    flock(stack_lock, LOCK_EX)

    clean_up_after_run(pytestconfig.add_cleanup, remove_stack)

    remove_stack()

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
