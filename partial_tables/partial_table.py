from collections.abc import Hashable, Mapping, Sequence
from dataclasses import replace
from inspect import getattr_static
from sys import modules
from typing import Annotated, Optional, cast, get_args, get_origin, get_type_hints

from pydantic import BaseModel
from sqlalchemy import Column, Constraint, ForeignKey
from sqlalchemy.event import listens_for
from sqlalchemy.orm import Mapped, Mapper, declared_attr
from sqlmodel.main import FieldInfoMetadata
from typing_extensions import Format, TypeForm, get_annotations


class PartialAllowed:
    """Marker for fields that are nullable in partial tables."""


class PartialTable:
    """Marker for tables whose PartialAllowed fields are nullable."""


def is_partial_allowed(annotation: object) -> bool:
    """Report whether an annotation carries the PartialAllowed marker."""

    field = get_args(annotation)[0] if get_origin(annotation) is Mapped else annotation
    field = getattr(field, "__value__", field)

    return get_origin(field) is Annotated and any(
        isinstance(item, PartialAllowed) for item in get_args(field)[1:]
    )


def resolve_annotation(cls: type, name: str) -> object:
    """Resolve the annotation of an attribute where a class or its nearest base declares it."""

    for base in cls.__mro__:
        attribute = vars(base).get(name)
        annotations = get_annotations(base, format=Format.FORWARDREF)

        if isinstance(attribute, declared_attr):
            annotations = {name: get_annotations(attribute.fget, format=Format.FORWARDREF).get("return")}

        if name in annotations:
            return get_type_hints(
                type(base.__name__, (), {"__annotations__": {name: annotations[name]}}),
                globalns=dict(vars(base)),
                localns=vars(modules[base.__module__]),
                include_extras=True,
            )[name]

    return None


def is_marked(cls: type, name: str) -> bool:
    """Report whether a class declares an attribute with the PartialAllowed marker."""

    try:
        return is_partial_allowed(resolve_annotation(cls, name))
    except NameError:
        if not issubclass(cls, BaseModel):
            raise

        return any(isinstance(item, PartialAllowed) for item in cls.model_fields[name].metadata)


def own_columns(mapper: Mapper[object]) -> dict[str, Column[object]]:
    """Find the columns a mapped class adds to those of the class it inherits from."""

    parent_columns = set(mapper.inherits.columns) if mapper.inherits else set[Column[object]]()

    return {name: column for name, column in mapper.columns.items() if column not in parent_columns}


class PartialSQLAlchemyMixin:
    """Base for SQLAlchemy models that have partial tables."""


def replace_columns(value: object, copies: Mapping[object, object]) -> object:
    """Replace the copied columns a mapper argument names."""

    if isinstance(value, list | tuple):
        return [copies.get(item, item) for item in cast(Sequence[object], value)]

    return copies.get(value, value) if isinstance(value, Hashable) else value


def copy_schema_item(item: object) -> object:
    """Copy a SQLAlchemy item so that a table can own it."""

    return item._copy() if isinstance(item, Column | ForeignKey | Constraint) else item


def copy_column_options(options: FieldInfoMetadata, copies: dict[object, object]) -> FieldInfoMetadata:
    """Copy a field's column options with SQLAlchemy items no table owns, recording its copied column."""

    copied = replace(options)

    if isinstance(options.sa_column, Column):
        copied.sa_column = copies[options.sa_column] = options.sa_column._copy()

    if isinstance(options.sa_column_args, Sequence):
        copied.sa_column_args = [copy_schema_item(item) for item in options.sa_column_args]

    return copied


class PartialSQLModelMixin(BaseModel):
    """Base for SQLModel models that have partial tables."""

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: object) -> None:
        """Give each table its own copy of the columns it inherits."""

        super().__pydantic_init_subclass__(**kwargs)

        copies: dict[object, object] = {}

        for name in cls.model_fields.keys() - get_annotations(cls, format=Format.FORWARDREF).keys():
            field = cls.model_fields[name]
            field.metadata = [
                copy_column_options(item, copies) if isinstance(item, FieldInfoMetadata) else item
                for item in field.metadata
            ]

        arguments: Mapping[str, object] | declared_attr[object] | None = getattr_static(
            cls, "__mapper_args__", None
        )

        if copies and isinstance(arguments, Mapping):
            cls.__mapper_args__ = {key: replace_columns(value, copies) for key, value in arguments.items()}

    @classmethod
    def __pydantic_on_complete__(cls) -> None:
        """Let a partial model's marked fields hold None once every field's type is known."""

        super().__pydantic_on_complete__()

        if not issubclass(cls, PartialTable):
            return

        mapper: Mapper[object] | None = vars(cls).get("__mapper__")
        columns = own_columns(mapper) if mapper else {}

        for name, field in cls.model_fields.items():
            if not is_marked(cls, name):
                continue

            if name in columns and not columns[name].nullable:
                raise ValueError(f"Column {name} is marked, but its type was not defined before its table")

            field.annotation = cast(TypeForm[object], Optional[field.annotation])

        cls.model_rebuild(force=True)


@listens_for(PartialSQLAlchemyMixin, "after_mapper_constructed", propagate=True)
@listens_for(PartialSQLModelMixin, "after_mapper_constructed", propagate=True)
def allow_marked_nulls(mapper: Mapper[object], cls: type) -> None:
    """Make the marked columns a partial table adds nullable."""

    if not issubclass(cls, PartialTable):
        return

    for name, column in own_columns(mapper).items():
        if not is_marked(cls, name):
            continue

        if column.primary_key:
            raise ValueError(f"Column {name} is a primary key and cannot be nullable")

        column.nullable = True
