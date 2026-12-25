from collections.abc import Sequence
from copy import deepcopy
from itertools import chain
from sys import modules
from typing import Annotated, Optional, get_args, get_origin, get_type_hints

from pydantic.fields import FieldInfo
from sqlalchemy import Column, Constraint, ForeignKey, inspect
from sqlalchemy.orm import Mapped
from sqlmodel import SQLModel
from sqlmodel.main import FieldInfoMetadata
from typing_extensions import Format, get_annotations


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

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Make the marked columns of a partial table nullable."""

        super().__init_subclass__(**kwargs)

        mapper = inspect(cls, raiseerr=False)

        if mapper is None or not issubclass(cls, PartialTable):
            return

        columns = {
            name: column
            for name, column in mapper.columns.items()
            if mapper.local_table.c.contains_column(column)
        }

        for name, annotation in resolve_annotations(cls, set(columns)).items():
            field = get_args(annotation)[0] if get_origin(annotation) is Mapped else annotation

            if is_partial_allowed(field):
                allow_null(name, columns[name])


def get_schema_items(field: FieldInfo) -> list[Column[object] | ForeignKey | Constraint]:
    """List the SQLAlchemy items a field gives its column."""

    items: list[object] = []

    for options in field.metadata:
        if isinstance(options, FieldInfoMetadata):
            items.append(options.sa_column)

            if isinstance(options.sa_column_args, Sequence):
                items.extend(options.sa_column_args)

    return [item for item in items if isinstance(item, Column | ForeignKey | Constraint)]


class PartialSQLModelMixin:
    """Base for SQLModel models that have partial tables."""

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Give each table its own columns and make a partial table's marked ones nullable."""

        annotations = dict(get_annotations(cls, format=Format.FORWARDREF))
        inherited = {
            name: field
            for base in reversed(cls.__bases__)
            if issubclass(base, SQLModel)
            for name, field in base.model_fields.items()
            if name not in annotations
        }

        copied = {name for name, field in inherited.items() if get_schema_items(field)}
        is_partial = issubclass(cls, PartialTable)

        for name, annotation in resolve_annotations(
            cls, {*annotations, *inherited} if is_partial else copied
        ).items():
            is_nullable = is_partial and is_partial_allowed(annotation)

            if not is_nullable and name not in copied:
                continue

            field_type, *metadata = (
                get_args(annotation) if get_origin(annotation) is Annotated else (annotation,)
            )

            default = inherited.get(name, cls.__dict__.get(name))
            fields = [item for item in (default, *metadata) if isinstance(item, FieldInfo)]
            items = {id(item): item._copy() for field in fields for item in get_schema_items(field)}

            default, metadata, fields = deepcopy((default, metadata, fields), items)

            if is_nullable:
                field_type = Optional[field_type]

                for options in chain.from_iterable(field.metadata for field in fields):
                    if isinstance(options, FieldInfoMetadata):
                        allow_null(
                            name, options.sa_column if isinstance(options.sa_column, Column) else options
                        )

            if isinstance(default, FieldInfo):
                setattr(cls, name, default)

            annotations[name] = Annotated[field_type, *metadata] if metadata else field_type

        cls.__annotations__ = annotations

        super().__init_subclass__(**kwargs)
