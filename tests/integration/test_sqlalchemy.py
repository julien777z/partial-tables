from typing import Annotated

import pytest
from sqlalchemy import Column, Integer, Table
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from partial_tables import PartialAllowed, PartialSQLAlchemyMixin, PartialTable
from tests.integration.database.sqlalchemy_tables import (
    Business,
    BusinessApplication,
    BusinessDraft,
    DecoratedDraft,
    FranchiseDraft,
)


class TestSQLAlchemyPartialTable:
    """Test the SQLAlchemy partial table integration."""

    @pytest.mark.parametrize("column", ["city", "address", "region_code", "slogan", "website"])
    def test_marked_column_nullable_only_on_partial(self, column: str) -> None:
        """Test that a marked column is nullable on the partial table alone."""

        assert BusinessDraft.__table__.c[column].nullable is True
        assert Business.__table__.c[column].nullable is False

    def test_marked_list_element_keeps_column_required(self) -> None:
        """Test that a marker on a list's element leaves the column required."""

        assert BusinessDraft.__table__.c.tags.nullable is False

    def test_joined_partial_table_changes_only_its_own_columns(self) -> None:
        """Test that a joined partial table leaves its parent's columns required."""

        assert FranchiseDraft.__table__.c.franchisor.nullable is True
        assert Business.__table__.c.city.nullable is False

    def test_partial_model_keeps_shared_table_required(self) -> None:
        """Test that a partial model stored in a complete table leaves that table's columns required."""

        assert BusinessApplication.__table__ is Business.__table__
        assert Business.__table__.c.applicant.nullable is True
        assert Business.__table__.c.city.nullable is False

    def test_table_mapped_by_decorator_is_partial(self) -> None:
        """Test that a partial table mapped after its class exists has nullable marked columns."""

        assert DecoratedDraft.__table__.c.city.nullable is True

    @pytest.mark.parametrize("model", [BusinessDraft, Business])
    def test_preserves_column_options(self, model: type[BusinessDraft | Business]) -> None:
        """Test that both tables keep the base's column options."""

        assert model.__table__.c.city.unique is True
        assert model.__table__.c.address.index is True

    def test_marked_primary_key_raises(self) -> None:
        """Test that a primary key cannot be marked."""

        class Base(DeclarativeBase):
            """Declarative base of the rejected table."""

        with pytest.raises(ValueError, match="business_id is a primary key"):

            class Draft(PartialSQLAlchemyMixin, Base, PartialTable):
                """Partial table with a marked primary key."""

                __tablename__ = "draft"

                business_id: Mapped[Annotated[int, PartialAllowed()]] = mapped_column(primary_key=True)

    def test_unresolvable_annotation_raises(self) -> None:
        """Test that an annotation of a column that cannot be resolved is refused."""

        class Base(DeclarativeBase):
            """Declarative base of the rejected table."""

        with pytest.raises(NameError, match="UnavailableType"):

            class Draft(PartialSQLAlchemyMixin, Base, PartialTable):
                """Partial model of a table declared by hand."""

                __table__ = Table("draft", Base.metadata, Column("business_id", Integer, primary_key=True))

                business_id: Mapped["UnavailableType"]

    def test_partial_table_stores_missing_fields(self, sqlalchemy_session: Session) -> None:
        """Test that the partial table stores a business without its marked fields."""

        sqlalchemy_session.add(BusinessDraft(business_id=1, business_name="Business 1", tags=[]))
        sqlalchemy_session.commit()

        business = sqlalchemy_session.get_one(BusinessDraft, 1)

        assert business.business_name == "Business 1"
        assert business.city is None
        assert business.address is None

    def test_complete_table_rejects_missing_fields(self, sqlalchemy_session: Session) -> None:
        """Test that the complete table refuses a business without its marked fields."""

        sqlalchemy_session.add(Business(business_id=2, business_name="Business 2", tags=[]))

        with pytest.raises(IntegrityError):
            sqlalchemy_session.commit()
