"""Reserve room in each account for refunds on outstanding charges."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A payment or completion must not slip between validation and backfill.
    op.execute("""
        LOCK TABLE generations.generations, billing.accounts, billing.ledger_entries
        IN SHARE ROW EXCLUSIVE MODE
    """)
    op.create_table(
        "refund_reservations",
        sa.Column("charge_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("charge_id", name=op.f("pk_refund_reservations")),
        sa.ForeignKeyConstraint(
            ["charge_id"],
            ["billing.ledger_entries.id"],
            name=op.f("fk_refund_reservations_charge_id_ledger_entries"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["billing.accounts.user_id"],
            name=op.f("fk_refund_reservations_user_id_accounts"),
        ),
        schema="billing",
    )
    op.create_index(
        op.f("ix_refund_reservations_user_id"), "refund_reservations", ["user_id"], schema="billing"
    )
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM generations.generations g
                LEFT JOIN billing.ledger_entries c ON c.kind='charge' AND c.reference=g.id::text
                LEFT JOIN billing.ledger_entries r ON r.kind='refund' AND r.reference=g.id::text
                WHERE g.status='pending' AND (
                    c.id IS NULL OR c.user_id <> g.user_id
                    OR c.amount <> -g.cost OR r.id IS NOT NULL
                )
            ) THEN
                RAISE EXCEPTION 'A pending generation has no matching refundable charge';
            END IF;
        END $$
    """)
    op.execute("""
        INSERT INTO billing.refund_reservations (charge_id, user_id)
        SELECT c.id, c.user_id FROM generations.generations g
        JOIN billing.ledger_entries c ON c.kind='charge' AND c.reference=g.id::text
        WHERE g.status='pending'
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM billing.refund_reservations r
                JOIN billing.ledger_entries c ON c.id=r.charge_id
                JOIN billing.accounts a ON a.user_id=r.user_id
                GROUP BY a.user_id, a.balance
                HAVING a.balance - SUM(c.amount) > 9223372036854775807
            ) THEN
                RAISE EXCEPTION 'Pending refunds exceed account capacity; reconcile before upgrade';
            END IF;
        END $$
    """)


def downgrade() -> None:
    op.drop_table("refund_reservations", schema="billing")
