from typing import Annotated

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, Column, ForeignKeyConstraint, Integer, PrimaryKeyConstraint, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import registry
from sqlmodel import Field, Session, SQLModel

from partial_tables import PartialAllowed, PartialSQLModelMixin, PartialTable
from tests.integration.database.sqlmodel_tables import (
    ArchivedBusinessDraft,
    Audit,
    AuditDraft,
    Branch,
    BranchDraft,
    Business,
    BusinessDraft,
    Contact,
    ContactDraft,
    LaterBusinessDraft,
    LocalizedBusiness,
    LocalizedBusinessDraft,
    OverrideBusiness,
    OverrideBusinessDraft,
    Owner,
    RegionalBusiness,
    RegionalBusinessDraft,
    RevisedBusiness,
    RevisedBusinessDraft,
    RevisedOwner,
    UnreadableBranchDraft,
    audit_revision_column,
)


class TestSQLModelPartialTable:
    """Test the SQLModel partial table integration."""

    @pytest.mark.parametrize(
        "column", ["city", "address", "region", "website", "phone", "owner_id", "founder_id", "code"]
    )
    def test_marked_column_nullable_only_on_partial(self, column: str) -> None:
        """Test that a marked column is nullable on the partial table alone."""

        assert BusinessDraft.__table__.c[column].nullable is True
        assert LaterBusinessDraft.__table__.c[column].nullable is True
        assert Business.__table__.c[column].nullable is False

    @pytest.mark.parametrize("column", ["city", "website"])
    def test_second_base_markers_apply(self, column: str) -> None:
        """Test that a table with several bases applies the markers of each."""

        assert RegionalBusinessDraft.__table__.c[column].nullable is True
        assert RegionalBusiness.__table__.c[column].nullable is False

    @pytest.mark.parametrize(("model", "nullable"), [(ContactDraft, True), (Contact, False)])
    def test_non_model_base_fields_apply(self, model: type[ContactDraft | Contact], nullable: bool) -> None:
        """Test that tables apply the markers and options of a base that is not a model."""

        columns = model.__table__.c

        assert columns.email.nullable is nullable
        assert columns.business_name.nullable is nullable
        assert columns.support_id.nullable is nullable
        assert columns.support_id.references(Owner.__table__.c.owner_id)

    @pytest.mark.parametrize("model", [BusinessDraft, Business])
    def test_field_validators_run_once(self, model: type[BusinessDraft | Business]) -> None:
        """Test that a field's validators run once on each table."""

        values = dict.fromkeys(model.model_fields, "1")
        business = model.model_validate({**values, "slogan": "Fresh", "motto": "Local"})

        assert (business.slogan, business.motto) == ("Fresh!", "Local!")

    @pytest.mark.parametrize("model", [BusinessDraft, LaterBusinessDraft, Business])
    def test_preserves_column_options(
        self, model: type[BusinessDraft | LaterBusinessDraft | Business]
    ) -> None:
        """Test that both tables keep the base's column options."""

        assert model.__table__.c.city.unique is True
        assert model.__table__.c.address.index is True

    @pytest.mark.parametrize("model", [BusinessDraft, LaterBusinessDraft, Business])
    def test_preserves_column_constraints(
        self, model: type[BusinessDraft | LaterBusinessDraft | Business]
    ) -> None:
        """Test that every table keeps the base's foreign keys and checks."""

        table = model.__table__
        targets = {key.parent.name: key.column for key in table.foreign_keys}

        assert targets == {"owner_id": Owner.__table__.c.owner_id, "founder_id": Owner.__table__.c.owner_id}
        assert len(table.foreign_key_constraints) == 2
        assert [type(item) for item in table.c.owner_id.constraints] == [CheckConstraint]

    def test_redeclared_field_overrides_base(self) -> None:
        """Test that a field redeclared on the partial table keeps its own options."""

        draft = OverrideBusinessDraft.__table__.c
        full = OverrideBusiness.__table__.c

        assert (draft.city.nullable, draft.city.index, draft.city.unique) == (True, True, False)
        assert (draft.address.nullable, draft.address.unique) == (True, False)
        assert (full.city.nullable, full.city.unique) == (False, True)
        assert (full.address.nullable, full.address.unique) == (False, True)

    @pytest.mark.parametrize("model", [LocalizedBusinessDraft, LocalizedBusiness])
    def test_non_model_base_overrides_field(
        self, model: type[LocalizedBusinessDraft | LocalizedBusiness]
    ) -> None:
        """Test that a field a base that is not a model redeclares keeps that base's options."""

        city = model.__table__.c.city

        assert (city.type.python_type, city.index, city.nullable) == (int, True, False)

    def test_nearest_declaration_decides_marker(self) -> None:
        """Test that the first base to declare a field decides whether it is marked."""

        assert ArchivedBusinessDraft.__table__.c.city.nullable is True
        assert LocalizedBusinessDraft.__table__.c.phone.nullable is False

    @pytest.mark.parametrize(
        "model", [RevisedBusinessDraft, RevisedBusiness, AuditDraft, Audit, RevisedOwner]
    )
    def test_mapper_options_name_own_columns(
        self, model: type[RevisedBusinessDraft | RevisedBusiness | AuditDraft | Audit | RevisedOwner]
    ) -> None:
        """Test that a column named in the mapper options is the table's own."""

        mapper = inspect(model)

        assert mapper.version_id_col is model.__table__.c.revision
        assert mapper.primary_key == tuple(model.__table__.primary_key)

    @pytest.mark.parametrize(
        "constraints",
        [
            (PrimaryKeyConstraint("contract_id", "owner_id"),),
            (
                PrimaryKeyConstraint("contract_id"),
                ForeignKeyConstraint(["branch_id", "owner_id"], ["contract.branch_id", "contract.owner_id"]),
            ),
        ],
    )
    def test_table_constraints_stay_on_their_table(
        self, constraints: tuple[PrimaryKeyConstraint | ForeignKeyConstraint, ...]
    ) -> None:
        """Test that a constraint one table declares does not reach the next table of the same base."""

        class ContractBase(PartialSQLModelMixin, SQLModel, registry=registry()):
            """Fields shared by both contract tables."""

            contract_id: int
            branch_id: int = Field(sa_column=Column(Integer, nullable=False))
            owner_id: Annotated[int, PartialAllowed()] = Field(sa_column=Column(Integer, nullable=False))

        class Contract(ContractBase, table=True):
            """Complete table with its own constraint."""

            __table_args__ = constraints

        class ContractDraft(ContractBase, PartialTable, table=True):
            """Partial table with its own primary key."""

            __tablename__ = "contract_draft"
            __table_args__ = (PrimaryKeyConstraint("contract_id"),)

        draft = ContractDraft.__table__

        assert Contract.__table__.constraints.issuperset(constraints)
        assert draft.primary_key.columns.keys() == ["contract_id"]
        assert not draft.foreign_keys

    def test_first_table_keeps_base_column(self) -> None:
        """Test that only a table that finds the base's column taken gets a copy."""

        assert AuditDraft.__table__.c.revision is audit_revision_column
        assert Audit.__table__.c.revision is not audit_revision_column

    @pytest.mark.parametrize("model", [RevisedBusinessDraft, RevisedBusiness])
    def test_mapper_expressions_name_own_columns(
        self, model: type[RevisedBusinessDraft | RevisedBusiness]
    ) -> None:
        """Test that an expression in the mapper options reads the table's own column."""

        assert f"{model.__tablename__}.revision > " in str(inspect(model).polymorphic_on)

    def test_field_types_defined_later_apply(self) -> None:
        """Test that markers apply when a field's type is defined after the tables."""

        columns = BranchDraft.__table__.c
        location = {"city": "Austin"}
        values = {"branch_id": 1, "city": None, "location": location, "mailing_location": None}

        assert (columns.location.nullable, columns.mailing_location.nullable) == (False, True)
        assert Branch.__table__.c.mailing_location.nullable is False
        assert BranchDraft.model_validate(values).mailing_location is None

        with pytest.raises(ValidationError, match="mailing_location"):
            Branch.model_validate({**values, "city": "Austin"})

    def test_marker_unreadable_before_type_raises(self) -> None:
        """Test that a marker inside an annotation the table could not resolve is refused."""

        with pytest.raises(ValueError, match="location is marked"):
            UnreadableBranchDraft.model_rebuild()

    def test_field_new_on_partial_table_is_nullable(self) -> None:
        """Test that a marked field only the partial table declares is nullable."""

        assert OverrideBusinessDraft.__table__.c.note.nullable is True

    @pytest.mark.parametrize(
        ("options", "constraints"),
        [
            ({"primary_key": True}, ()),
            ({"sa_column_kwargs": {"primary_key": True}}, ()),
            ({}, (PrimaryKeyConstraint("business_id"),)),
        ],
    )
    def test_marked_primary_key_raises(
        self, options: dict[str, object], constraints: tuple[PrimaryKeyConstraint, ...]
    ) -> None:
        """Test that a primary key cannot be marked."""

        class Base(SQLModel, registry=registry()):
            """Base of the rejected table."""

        with pytest.raises(ValueError, match="business_id is a primary key"):

            class Draft(PartialSQLModelMixin, Base, PartialTable, table=True):
                """Partial table with a marked primary key."""

                __table_args__ = constraints

                business_id: Annotated[int, PartialAllowed()] = Field(**options)

    def test_partial_table_stores_missing_fields(self, sqlmodel_session: Session) -> None:
        """Test that the partial table stores a business without its marked fields."""

        sqlmodel_session.add(BusinessDraft(business_id=1, business_name="Business 1"))
        sqlmodel_session.commit()

        business = sqlmodel_session.get_one(BusinessDraft, 1)

        assert business.business_name == "Business 1"
        assert business.city is None
        assert business.address is None

    def test_complete_table_rejects_missing_fields(self, sqlmodel_session: Session) -> None:
        """Test that the complete table refuses a business without its marked fields."""

        sqlmodel_session.add(Business(business_id=2, business_name="Business 2"))

        with pytest.raises(IntegrityError):
            sqlmodel_session.commit()
