from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from credits_service.shared_kernel.infrastructure.postgres.orm import Base


class GenerationRow(Base):
    __tablename__ = "generations"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'done', 'failed')", name="status_valid"),
        CheckConstraint("cost > 0", name="cost_positive"),
        CheckConstraint(
            "(status = 'pending') = (completed_at IS NULL)", name="completed_at_matches_status"
        ),
        Index("ix_generations_user_id", "user_id"),
        {"schema": "generations"},
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    cost: Mapped[int] = mapped_column(BigInteger)
    prompt: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
