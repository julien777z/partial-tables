import asyncio
import signal
import tempfile
from collections.abc import Iterator
from fcntl import LOCK_EX, flock
from pathlib import Path
from typing import Final
import pytest
import pytest_asyncio
from pytest_docker.plugin import DockerComposeExecutor, Services
from sqlalchemy_utils import database_exists, create_database
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import Engine
from tests.integration.database.sqlalchemy_tables import SQLAlchemyBusinessBase
from tests.integration.database.sqlmodel_tables import SQLModelBusinessBase

STACK_NAME: Final[str] = "partial-tables-tests"
STACK_LOCK_PATH: Final[Path] = Path(tempfile.gettempdir()) / f"{STACK_NAME}.lock"


@pytest_asyncio.fixture(scope="session")
def event_loop(request):
    """Create an instance of the default event loop for each test case."""

    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def docker_compose_project_name(docker_compose_command: str, docker_compose_file: str) -> Iterator[str]:
    """Name the stack, removing what a killed run left and what this run starts."""

    stack = DockerComposeExecutor(docker_compose_command, docker_compose_file, STACK_NAME)

    with STACK_LOCK_PATH.open("w") as stack_lock:
        flock(stack_lock, LOCK_EX)

        stack.execute("down -v")

        yield STACK_NAME

        signal.signal(signal.SIGTERM, signal.SIG_IGN)

        stack.execute("down -v")


@pytest.fixture(scope="session")
def docker_cleanup() -> list[str]:
    """Leave removing the stack to the project name's fixture."""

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
