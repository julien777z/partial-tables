from collections.abc import Mapping, Sequence
from dataclasses import replace
from sys import modules
from typing import Annotated, Optional, cast, get_args, get_origin, get_type_hints
from weakref import WeakKeyDictionary

from pydantic import BaseModel
from sqlalchemy import Column, Constraint, ForeignKey, Table
from sqlalchemy.event import listens_for
from sqlalchemy.orm import Mapped, Mapper, declared_attr
from sqlalchemy.sql.expression import ClauseElement
from sqlalchemy.sql.visitors import replacement_traverse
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


# A copy of each column from before any table changed it, shared by the column and its later copies.
column_templates = WeakKeyDictionary[object, Column[object]]()


def has_table(column: object) -> bool:
    """Report whether a table owns a column."""

    return isinstance(getattr(column, "table", None), Table)


def copy_schema_item(item: object) -> object:
    """Copy a SQLAlchemy item so that a table can own it."""

    return item._copy() if isinstance(item, ForeignKey | Constraint) else item


def copy_column_options(options: FieldInfoMetadata, marked: bool) -> FieldInfoMetadata:
    """Copy inherited column options, keeping a column that is unmarked and that no table owns."""

    copied = replace(options)
    column = options.sa_column

    if column in column_templates and (marked or has_table(column)):
        copied.sa_column = column_templates[column]._copy()
        column_templates[copied.sa_column] = column_templates[column]

    if isinstance(options.sa_column_args, Sequence):
        copied.sa_column_args = [copy_schema_item(item) for item in options.sa_column_args]

    return copied


def save_column_template(column: object) -> None:
    """Save a copy of a column that no table has changed yet."""

    if column in column_templates or has_table(column):
        return

    if isinstance(column, Column):
        column_templates[column] = column._copy()


def replace_columns(value: object, columns: Mapping[object, object]) -> object:
    """Replace the columns a mapper option names, by the template each one shares."""

    if isinstance(value, list | tuple):
        return [replace_columns(item, columns) for item in cast(Sequence[object], value)]

    if isinstance(value, ClauseElement):
        return replacement_traverse(
            value, {}, lambda element, **_: columns.get(column_templates.get(element, element))
        )

    return value


class PartialSQLModelMixin(BaseModel):
    """Base for SQLModel models that have partial tables."""

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: object) -> None:
        """Copy the inherited columns that another table owns or that a partial table changes."""

        super().__pydantic_init_subclass__(**kwargs)

        own_names = get_annotations(cls, format=Format.FORWARDREF).keys()

        for name, field in cls.model_fields.items():
            for item in field.metadata:
                if isinstance(item, FieldInfoMetadata):
                    save_column_template(item.sa_column)

            if name in own_names:
                continue

            marked = issubclass(cls, PartialTable) and is_marked(cls, name)
            field.metadata = [
                copy_column_options(item, marked) if isinstance(item, FieldInfoMetadata) else item
                for item in field.metadata
            ]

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


@listens_for(PartialSQLModelMixin, "instrument_class", propagate=True)
def use_own_columns(mapper: Mapper[object], cls: type) -> None:
    """Point the mapper options that name a copied column at the table's own column."""

    columns: dict[object, object] = {
        column_templates.get(column, column): column for column in mapper.local_table.columns
    }

    for option in ("version_id_col", "polymorphic_on", "_primary_key_argument"):
        setattr(mapper, option, replace_columns(getattr(mapper, option), columns))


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
