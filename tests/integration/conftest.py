import asyncio
import subprocess
import tempfile
from fcntl import LOCK_EX, flock
from pathlib import Path
from typing import Final
import pytest
import pytest_asyncio
from pytest_docker.plugin import Services
from sqlalchemy_utils import database_exists, create_database
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import Engine
from tests.integration.database.sqlalchemy_tables import SQLAlchemyBusinessBase
from tests.integration.database.sqlmodel_tables import SQLModelBusinessBase
from tests.utils import clean_up_after_run

STACK_NAME: Final[str] = "partial-tables-tests"
STACK_LOCK_PATH: Final[Path] = Path(tempfile.gettempdir()) / f"{STACK_NAME}.lock"


@pytest_asyncio.fixture(scope="session")
def event_loop(request):
    """Create an instance of the default event loop for each test case."""

    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


def remove_stack() -> None:
    """Remove the stack's container, network and volume."""

    subprocess.run(
        ["docker", "compose", "--project-name", STACK_NAME, "down", "--volumes"],
        check=True,
        capture_output=True,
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


@pytest.fixture(scope="session", autouse=True)
def sqlalchemy_connect_url() -> str:
    """Return the SQLAlchemy connection URL."""

    return "postgresql://admin:admin123@localhost:5433/partial_table"


@pytest.fixture(scope="function")
def create_session(
    engine: Engine,
    sqlalchemy_connect_url: str,
    docker_services: Services,
) -> Session:
    """Create the database and tables."""

    sessionmaker_ = sessionmaker(bind=engine)
    session = sessionmaker_()

    if not database_exists(sqlalchemy_connect_url):
        create_database(sqlalchemy_connect_url)

    return session


@pytest.fixture(scope="function")
def sqlalchemy_session(
    create_session: Session,
    engine: Engine,
) -> Session:
    """Create a SQLAlchemy engine."""

    SQLAlchemyBusinessBase.metadata.drop_all(engine)  # start from scratch
    SQLAlchemyBusinessBase.metadata.create_all(engine)  # create tables

    yield create_session

    create_session.close()


@pytest.fixture(scope="function")
def sqlmodel_session(
    create_session: Session,
    engine: Engine,
) -> Session:
    """Create a SQLModel engine."""

    SQLModelBusinessBase.metadata.drop_all(engine)  # start from scratch
    SQLModelBusinessBase.metadata.create_all(engine)  # create tables

    yield create_session

    create_session.close()
