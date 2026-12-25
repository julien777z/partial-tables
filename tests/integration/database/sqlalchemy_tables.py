from __future__ import annotations

import uuid
from typing import Annotated

from sqlalchemy import ARRAY, ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from partial_tables import PartialAllowed, PartialSQLAlchemyMixin, PartialTable


class SQLAlchemyBusinessBase(DeclarativeBase):
    """Declarative base of the SQLAlchemy tables."""


class BusinessBase(PartialSQLAlchemyMixin, SQLAlchemyBusinessBase):
    """Columns shared by both business tables."""

    __abstract__ = True

    business_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    business_name: Mapped[str] = mapped_column()
    city: Mapped[Annotated[str, PartialAllowed()]] = mapped_column(unique=True)
    address: Mapped[Annotated[str, PartialAllowed()]] = mapped_column(index=True)
    region: Mapped[Annotated[str, PartialAllowed()]] = mapped_column("region_code")
    uuid: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4)
    tags: Mapped[list[Annotated[str, PartialAllowed()]]] = mapped_column(ARRAY(String))


class DraftBase(BusinessBase, PartialTable):
    """Abstract base of the partial tables."""

    __abstract__ = True


class BusinessDraft(DraftBase):
    """Partial business table."""

    __tablename__ = "business_draft"

    reviews: Mapped[list["DraftReview"]] = relationship()


class DraftReview(SQLAlchemyBusinessBase):
    """Review of a business draft."""

    __tablename__ = "draft_review"

    review_id: Mapped[int] = mapped_column(primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("business_draft.business_id"))


class Business(BusinessBase):
    """Complete business table."""

    __tablename__ = "business"


class FranchiseDraft(Business, PartialTable):
    """Partial table joined to the complete business table."""

    __tablename__ = "franchise_draft"

    business_id: Mapped[int] = mapped_column(ForeignKey("business.business_id"), primary_key=True)
    franchisor: Mapped[Annotated[str, PartialAllowed()]] = mapped_column()


class BusinessApplication(Business, PartialTable):
    """Partial model stored in the complete business table."""

    applicant: Mapped[Annotated[str, PartialAllowed()]] = mapped_column()


@SQLAlchemyBusinessBase.registry.mapped
class DecoratedDraft(PartialSQLAlchemyMixin, PartialTable):
    """Partial table mapped by a decorator."""

    __tablename__ = "decorated_draft"

    business_id: Mapped[int] = mapped_column(primary_key=True)
    city: Mapped[Annotated[str, PartialAllowed()]] = mapped_column()
