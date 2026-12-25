from copy import deepcopy
from itertools import chain
from sys import modules
from typing import Annotated, ClassVar, get_args, get_origin, get_type_hints

from pydantic.fields import FieldInfo
from sqlalchemy import Column, inspect
from sqlalchemy.orm import Mapped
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


class PartialSQLModelMixin:
    """Base for SQLModel models that have partial tables."""

    model_fields: ClassVar[dict[str, FieldInfo]]

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Make the marked fields of a partial table nullable."""

        if issubclass(cls, PartialTable):
            annotations = dict(cls.__annotations__)

            for name, annotation in get_type_hints(cls, include_extras=True).items():
                if not is_partial_allowed(annotation):
                    continue

                if name not in annotations:
                    setattr(cls, name, deepcopy(cls.model_fields[name]))

                field_type, *metadata = get_args(annotation)
                metadata = deepcopy(metadata)

                fields = [item for item in (cls.__dict__.get(name), *metadata) if isinstance(item, FieldInfo)]

                for options in chain.from_iterable(field.metadata for field in fields):
                    if not isinstance(options, FieldInfoMetadata):
                        continue

                    if isinstance(options.sa_column, Column):
                        options.sa_column = options.sa_column._copy()
                        allow_null(name, options.sa_column)
                    else:
                        allow_null(name, options)

                annotations[name] = Annotated[field_type | None, *metadata]

            cls.__annotations__ = annotations

        super().__init_subclass__(**kwargs)
