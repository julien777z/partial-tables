from typing import Annotated, ClassVar

from pydantic import AfterValidator
from sqlalchemy import CheckConstraint, Column, ForeignKey, String
from sqlmodel import Field, SQLModel

from partial_tables import PartialAllowed, PartialSQLModelMixin, PartialTable


class Owner(SQLModel, table=True):
    """Owner of a business."""

    owner_id: int = Field(primary_key=True)


class SQLModelBusinessBase(PartialSQLModelMixin, SQLModel):
    """Fields shared by both business tables."""

    display_name: ClassVar["UnavailableType"]

    business_id: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": True})
    business_name: str
    city: Annotated[str, PartialAllowed()] = Field(unique=True)
    address: Annotated[str, PartialAllowed()] = Field(index=True)
    region: Annotated[str, PartialAllowed()] = Field(nullable=False)
    website: Annotated[str, PartialAllowed()] = Field(sa_column=Column(String, nullable=False))
    phone: Annotated[str, PartialAllowed(), Field(nullable=False)]
    owner_id: Annotated[int, PartialAllowed()] = Field(
        sa_column=Column(
            ForeignKey(Owner.__table__.c.owner_id), CheckConstraint("owner_id > 0"), nullable=False
        )
    )
    founder_id: Annotated[int, PartialAllowed()] = Field(sa_column_args=[ForeignKey("owner.owner_id")])
    code: Annotated[str, PartialAllowed()] = Field(sa_column_kwargs={"nullable": False})
    slogan: Annotated[str | None, AfterValidator(lambda value: f"{value}!")] = Field(sa_column=Column(String))
    motto: Annotated[str, PartialAllowed(), AfterValidator(lambda value: f"{value}!")]


class BusinessDraft(SQLModelBusinessBase, PartialTable, table=True):
    """Partial business table."""

    __tablename__ = "business_draft"


class Business(SQLModelBusinessBase, table=True):
    """Complete business table."""

    __tablename__ = "business"


class LaterBusinessDraft(SQLModelBusinessBase, PartialTable, table=True):
    """Partial business table defined after the complete one."""

    __tablename__ = "later_business_draft"


class OverrideBusinessBase(PartialSQLModelMixin, SQLModel):
    """Fields the partial table redeclares."""

    business_id: int = Field(primary_key=True, sa_column_kwargs={"autoincrement": True})
    city: Annotated[str, PartialAllowed()] = Field(unique=True)
    address: Annotated[str, PartialAllowed()] = Field(unique=True)
    website: Annotated[str, PartialAllowed()] = Field(sa_column=Column(String, nullable=False))


class OverrideBusinessDraft(OverrideBusinessBase, PartialTable, table=True):
    """Partial table with its own fields."""

    __tablename__ = "override_business_draft"

    city: Annotated[str, PartialAllowed()] = Field(index=True)
    address: Annotated[str, PartialAllowed()]
    note: Annotated[str, PartialAllowed()]


class OverrideBusiness(OverrideBusinessBase, table=True):
    """Complete table with the base's fields."""

    __tablename__ = "override_business"


class ContactMixin:
    """Marked fields of a base that is not a model."""

    email: Annotated[str, PartialAllowed()]
    support_id: Annotated[int, PartialAllowed()] = Field(
        sa_column=Column(ForeignKey(Owner.__table__.c.owner_id), nullable=False)
    )


class Contact(ContactMixin, SQLModelBusinessBase, table=True):
    """Complete table with fields from a base that is not a model."""

    __tablename__ = "contact"


class ContactDraft(ContactMixin, SQLModelBusinessBase, PartialTable, table=True):
    """Partial table with fields from a base that is not a model."""

    __tablename__ = "contact_draft"


class RegionBase(SQLModel):
    """Fields of a second base."""

    region: str


class RegionalBusinessDraft(RegionBase, OverrideBusinessBase, PartialTable, table=True):
    """Partial table with two bases."""

    __tablename__ = "regional_business_draft"


class RegionalBusiness(RegionBase, OverrideBusinessBase, table=True):
    """Complete table with two bases."""

    __tablename__ = "regional_business"


class LocalizedMixin:
    """Redeclared field of a base that is not a model."""

    city: int = Field(index=True)


class LocalizedBusinessDraft(LocalizedMixin, SQLModelBusinessBase, PartialTable, table=True):
    """Partial table whose field a base that is not a model redeclares."""

    __tablename__ = "localized_business_draft"


class LocalizedBusiness(LocalizedMixin, SQLModelBusinessBase, table=True):
    """Complete table whose field a base that is not a model redeclares."""

    __tablename__ = "localized_business"
