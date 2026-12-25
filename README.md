# SQLAlchemy Partial Tables

Define a table once and derive a partial copy of it whose chosen columns are nullable, for SQLAlchemy and SQLModel.

[![Coverage](https://img.shields.io/codecov/c/github/julien777z/partial-tables?branch=main&label=Coverage)](https://codecov.io/gh/julien777z/partial-tables)

## Features

- One set of fields for a complete table and its partial table
- Fields marked with `PartialAllowed` are nullable in the partial table and required in the complete one
- Other column options, such as `unique` and `index`, are the same in both tables
- A partial table can redeclare a field or add its own
- A marked primary key is refused with a `ValueError`

## Installation

```bash
pip install partial-tables
```

Install the driver for your database separately, such as `psycopg2-binary` for PostgreSQL.

## Scenario

Let's say you have 2 tables, `business_draft` and `business`.

`business_draft` and `business` have the same fields, but `business_draft` should allow most fields to be nullable.

Any business can freely update its draft, but only approved modifications get copied over to `business`.

How can we implement this and reduce redundancy?

## Usage

1. Add the mixin for your library to a shared base class.
2. Mark fields with `PartialAllowed()`, directly on the field's type.
3. Subclass the base with `PartialTable` for the partial table, and without it for the complete one.

## Example (SQLAlchemy Declarative)

```python
from typing import Annotated

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from partial_tables import PartialAllowed, PartialSQLAlchemyMixin, PartialTable


class Base(DeclarativeBase):
    __abstract__ = True


class BusinessBase(PartialSQLAlchemyMixin, Base):
    """Base class for all business models."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    business_name: Mapped[str] = mapped_column()
    # Mark fields that may be nullable in the partial table
    city: Mapped[Annotated[str, PartialAllowed()]] = mapped_column()
    address: Mapped[Annotated[str, PartialAllowed()]] = mapped_column()


class BusinessDraft(BusinessBase, PartialTable):
    __tablename__ = "business_draft"


class Business(BusinessBase):
    __tablename__ = "business"
```

## Example (SQLModel)

```python
from typing import Annotated

from sqlmodel import Field, SQLModel

from partial_tables import PartialAllowed, PartialSQLModelMixin, PartialTable


class BusinessBase(PartialSQLModelMixin, SQLModel):
    id: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": True})
    business_name: str
    city: Annotated[str, PartialAllowed()] = Field()
    address: Annotated[str, PartialAllowed()] = Field()


class BusinessDraft(BusinessBase, PartialTable, table=True):
    __tablename__ = "business_draft"


class Business(BusinessBase, table=True):
    __tablename__ = "business"
```

## Local Development

```bash
poetry install --all-extras           # install with the development dependencies
poetry run pytest                     # run the tests
poetry run black . && poetry run isort .  # format and sort imports
poetry run pyright                    # check types
```

The tests start PostgreSQL in Docker on port 5433, so Docker must be running.

## License

MIT
