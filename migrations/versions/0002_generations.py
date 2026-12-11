"""Create generations with consistent completion timestamps."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA generations")
    op.create_table(
        "generations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generations")),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name=op.f("ck_generations_status_valid")
        ),
        sa.CheckConstraint("cost > 0", name=op.f("ck_generations_cost_positive")),
        sa.CheckConstraint(
            "(status = 'pending') = (completed_at IS NULL)",
            name=op.f("ck_generations_completed_at_matches_status"),
        ),
        schema="generations",
    )
    op.create_index(
        op.f("ix_generations_user_id"), "generations", ["user_id"], schema="generations"
    )


def downgrade() -> None:
    op.drop_table("generations", schema="generations")
    op.execute("DROP SCHEMA generations")
