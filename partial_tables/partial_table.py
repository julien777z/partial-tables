from collections.abc import Mapping, Sequence
from dataclasses import replace
from sys import modules
from typing import Annotated, Optional, cast, get_args, get_origin, get_type_hints

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from sqlalchemy import Column, Constraint, ForeignKey
from sqlalchemy.event import listens_for
from sqlalchemy.orm import Mapped, Mapper
from sqlmodel.main import FieldInfoMetadata
from typing_extensions import Format, TypeForm, get_annotations


class PartialAllowed:
    """Marker for fields that are nullable in partial tables."""


class PartialTable:
    """Marker for tables whose PartialAllowed fields are nullable."""


def is_partial_allowed(annotation: object) -> bool:
    """Report whether an annotation carries the PartialAllowed marker."""

    return get_origin(annotation) is Annotated and any(
        isinstance(item, PartialAllowed) for item in get_args(annotation)[1:]
    )


def allow_null(name: str, options: Column[object] | FieldInfoMetadata) -> None:
    """Make a marked column nullable."""

    if options.primary_key is True:
        raise ValueError(f"Column {name} is a primary key and cannot be nullable")

    options.nullable = True


def resolve_annotations(cls: type, names: set[str]) -> dict[str, object]:
    """Resolve the annotations of the named attributes across a class and its bases."""

    resolved: dict[str, object] = {}

    for base in reversed(cls.__mro__):
        annotations = {
            name: annotation
            for name, annotation in get_annotations(base, format=Format.FORWARDREF).items()
            if name in names
        }

        resolved |= get_type_hints(
            type(base.__name__, (), {"__annotations__": annotations}),
            globalns=dict(vars(base)),
            localns=vars(modules[base.__module__]),
            include_extras=True,
        )

    return resolved


class PartialSQLAlchemyMixin:
    """Base for SQLAlchemy models that have partial tables."""


@listens_for(PartialSQLAlchemyMixin, "after_mapper_constructed", propagate=True)
def allow_marked_nulls(mapper: Mapper[object], cls: type) -> None:
    """Make the marked columns a partial table adds nullable."""

    if not issubclass(cls, PartialTable):
        return

    parent_columns = set(mapper.inherits.columns) if mapper.inherits else set[Column[object]]()
    columns = {name: column for name, column in mapper.columns.items() if column not in parent_columns}

    for name, annotation in resolve_annotations(cls, set(columns)).items():
        field = get_args(annotation)[0] if get_origin(annotation) is Mapped else annotation

        if is_partial_allowed(field):
            allow_null(name, columns[name])


def copy_schema_item(item: object) -> object:
    """Copy a SQLAlchemy item so that a table can own it."""

    return item._copy() if isinstance(item, Column | ForeignKey | Constraint) else item


def copy_column_options(options: FieldInfoMetadata) -> FieldInfoMetadata:
    """Copy a field's column options with SQLAlchemy items no table owns."""

    copied = replace(options)

    if isinstance(options.sa_column, Column):
        copied.sa_column = options.sa_column._copy()

    if isinstance(options.sa_column_args, Sequence):
        copied.sa_column_args = [copy_schema_item(item) for item in options.sa_column_args]

    return copied


def allow_null_field(name: str, field: FieldInfo) -> None:
    """Make a marked field and its column nullable."""

    field.annotation = cast(TypeForm[object], Optional[field.annotation])

    for options in field.metadata:
        if not isinstance(options, FieldInfoMetadata):
            continue

        allow_null(name, options.sa_column if isinstance(options.sa_column, Column) else options)

        if isinstance(options.sa_column_kwargs, Mapping):
            if options.sa_column_kwargs.get("primary_key"):
                raise ValueError(f"Column {name} is a primary key and cannot be nullable")

            options.sa_column_kwargs = {**options.sa_column_kwargs, "nullable": True}


class PartialSQLModelMixin(BaseModel):
    """Base for SQLModel models that have partial tables."""

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: object) -> None:
        """Give each table its own columns and make a partial table's marked ones nullable."""

        super().__pydantic_init_subclass__(**kwargs)

        for field in cls.model_fields.values():
            field.metadata = [
                copy_column_options(item) if isinstance(item, FieldInfoMetadata) else item
                for item in field.metadata
            ]

        if not issubclass(cls, PartialTable):
            return

        for name, field in cls.model_fields.items():
            if any(isinstance(item, PartialAllowed) for item in field.metadata):
                allow_null_field(name, field)

        cls.model_rebuild(force=True)
