from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from credits_service.shared_kernel.infrastructure.orm import Base


class AccountRow(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("balance >= 0", name="balance_non_negative"),
        {"schema": "billing"},
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    balance: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LedgerEntryRow(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("kind IN ('topup', 'charge', 'refund')", name="kind_valid"),
        CheckConstraint(
            "(kind = 'charge' AND amount < 0) OR (kind <> 'charge' AND amount > 0)",
            name="amount_sign",
        ),
        CheckConstraint("balance_after >= 0", name="balance_after_non_negative"),
        UniqueConstraint("kind", "reference", name="uq_ledger_entries_kind_reference"),
        Index("ix_ledger_entries_user_id_id", "user_id", "id"),
        {"schema": "billing"},
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("billing.accounts.user_id"))
    kind: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(BigInteger)
    balance_after: Mapped[int] = mapped_column(BigInteger)
    reference: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefundReservationRow(Base):
    __tablename__ = "refund_reservations"
    __table_args__ = (
        Index("ix_refund_reservations_user_id", "user_id"),
        {"schema": "billing"},
    )

    charge_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("billing.ledger_entries.id"), primary_key=True, autoincrement=False
    )
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("billing.accounts.user_id"))
