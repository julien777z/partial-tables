from typing import Annotated, ClassVar

from pydantic import AfterValidator, BaseModel
from sqlalchemy import JSON, CheckConstraint, Column, ForeignKey, Integer, String, case
from sqlalchemy.orm import declared_attr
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

    business_name: Annotated[str, PartialAllowed()]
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
    """Redeclared fields of a base that is not a model."""

    city: int = Field(index=True)
    phone: str


class LocalizedBusinessDraft(LocalizedMixin, SQLModelBusinessBase, PartialTable, table=True):
    """Partial table whose field a base that is not a model redeclares."""

    __tablename__ = "localized_business_draft"


class LocalizedBusiness(LocalizedMixin, SQLModelBusinessBase, table=True):
    """Complete table whose field a base that is not a model redeclares."""

    __tablename__ = "localized_business"


class ArchivedBusinessDraft(OverrideBusinessBase, LocalizedMixin, PartialTable, table=True):
    """Partial table whose field a later base that is not a model also declares."""

    __tablename__ = "archived_business_draft"


business_id_column = Column(Integer, primary_key=True)
revision_column = Column(Integer, nullable=False)


class RevisedBusinessBase(PartialSQLModelMixin, SQLModel):
    """Fields and mapper options shared by both versioned tables."""

    __mapper_args__ = {
        "version_id_col": revision_column,
        "primary_key": [business_id_column],
        "polymorphic_on": case((revision_column > 1, "revised"), else_="new"),
        "polymorphic_identity": "new",
    }

    business_id: int = Field(sa_column=business_id_column)
    revision: int | None = Field(default=None, sa_column=revision_column)


class RevisedBusinessDraft(RevisedBusinessBase, PartialTable, table=True):
    """Partial table with an inherited version column."""

    __tablename__ = "revised_business_draft"


class RevisedBusiness(RevisedBusinessBase, table=True):
    """Complete table with an inherited version column."""

    __tablename__ = "revised_business"


audit_revision_column = Column(Integer, nullable=False)


class AuditBase(PartialSQLModelMixin, SQLModel):
    """Fields and mapper options a method declares for both audit tables."""

    audit_id: int = Field(primary_key=True)
    revision: int | None = Field(default=None, sa_column=audit_revision_column)

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, object]:
        """Declare the version column."""

        return {"version_id_col": audit_revision_column}


class RegionalAuditBase(AuditBase):
    """Base between the shared fields and the tables."""


class AuditDraft(RegionalAuditBase, PartialTable, table=True):
    """Partial table with a declared version column."""

    __tablename__ = "audit_draft"


class Audit(RegionalAuditBase, table=True):
    """Complete table with a declared version column."""

    __tablename__ = "audit"


own_revision_column = Column(Integer, nullable=False)


class RevisedOwner(PartialSQLModelMixin, SQLModel, table=True):
    """Table with its own version column."""

    __tablename__ = "revised_owner"
    __mapper_args__ = {"version_id_col": own_revision_column}

    owner_id: int = Field(primary_key=True)
    revision: int | None = Field(default=None, sa_column=own_revision_column)


class BranchBase(PartialSQLModelMixin, SQLModel):
    """Fields whose types are defined after the tables."""

    branch_id: int = Field(primary_key=True)
    city: Annotated[str, PartialAllowed()]
    location: "Location" = Field(sa_column=Column(JSON, nullable=False))
    mailing_location: Annotated["Location", PartialAllowed()] = Field(sa_column=Column(JSON, nullable=False))


class BranchDraft(BranchBase, PartialTable, table=True):
    """Partial table with field types defined later."""

    __tablename__ = "branch_draft"


class Branch(BranchBase, table=True):
    """Complete table with field types defined later."""

    __tablename__ = "branch"


class UnreadableBranchDraft(PartialSQLModelMixin, SQLModel, PartialTable, table=True):
    """Partial table with a marker its annotation hides until the type is defined."""

    __tablename__ = "unreadable_branch_draft"

    branch_id: int = Field(primary_key=True)
    location: "Annotated[Location, PartialAllowed()]" = Field(sa_column=Column(JSON, nullable=False))


class Location(BaseModel):
    """Location of a branch."""

    city: str
