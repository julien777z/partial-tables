from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from sys import modules
from typing import Annotated, Optional, get_args, get_origin, get_type_hints

from pydantic.fields import FieldInfo
from sqlalchemy import Column, Constraint, ForeignKey
from sqlalchemy.event import listens_for
from sqlalchemy.orm import Mapped, Mapper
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


def copy_schema_items(fields: Iterable[FieldInfo]) -> dict[int, Column[object] | ForeignKey | Constraint]:
    """Copy the SQLAlchemy items the fields give their columns, keyed by each original's identity."""

    items: dict[int, object] = {}

    for field in fields:
        for options in field.metadata:
            if isinstance(options, FieldInfoMetadata):
                arguments = options.sa_column_args if isinstance(options.sa_column_args, Sequence) else ()
                items |= {id(item): item for item in (options.sa_column, *arguments)}

    return {
        identity: item._copy()
        for identity, item in items.items()
        if isinstance(item, Column | ForeignKey | Constraint)
    }


def allow_null_field(name: str, field: FieldInfo) -> None:
    """Make the column a marked field describes nullable."""

    for options in field.metadata:
        if not isinstance(options, FieldInfoMetadata):
            continue

        allow_null(name, options.sa_column if isinstance(options.sa_column, Column) else options)

        if isinstance(options.sa_column_kwargs, Mapping):
            if options.sa_column_kwargs.get("primary_key"):
                raise ValueError(f"Column {name} is a primary key and cannot be nullable")

            options.sa_column_kwargs = {**options.sa_column_kwargs, "nullable": True}


class PartialSQLModelMixin:
    """Base for SQLModel models that have partial tables."""

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Give each table its own columns and make a partial table's marked ones nullable."""

        annotations = dict(get_annotations(cls, format=Format.FORWARDREF))
        is_partial = issubclass(cls, PartialTable)
        inherited = {
            name: field
            for base in reversed(cls.__bases__)
            if issubclass(base, SQLModel)
            for name, field in base.model_fields.items()
            if name not in annotations
        }

        for name, field in inherited.items():
            items = copy_schema_items([field])
            is_nullable = is_partial and any(isinstance(item, PartialAllowed) for item in field.metadata)

            if not items and not is_nullable:
                continue

            copied = deepcopy(field, items)
            annotations[name] = copied.annotation

            if is_nullable:
                allow_null_field(name, copied)
                annotations[name] = Optional[copied.annotation]

            setattr(cls, name, copied)

        if is_partial:
            declared = {
                name for base in cls.__mro__ for name in get_annotations(base, format=Format.FORWARDREF)
            }

            for name, annotation in resolve_annotations(cls, declared - inherited.keys()).items():
                if not is_partial_allowed(annotation):
                    continue

                field_type, *metadata = get_args(annotation)
                default = getattr(cls, name, None)
                fields = [item for item in (default, *metadata) if isinstance(item, FieldInfo)]

                default, metadata, fields = deepcopy((default, metadata, fields), copy_schema_items(fields))

                for field in fields:
                    allow_null_field(name, field)

                if isinstance(default, FieldInfo):
                    setattr(cls, name, default)

                annotations[name] = Annotated[Optional[field_type], *metadata]

        cls.__annotations__ = annotations

        super().__init_subclass__(**kwargs)
