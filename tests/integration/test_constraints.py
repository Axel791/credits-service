from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.infrastructure.postgres.db_errors import constraint_name_of


@pytest.mark.parametrize(
    ("user_id", "kind", "amount", "balance_after", "reference", "constraint"),
    [
        (1, "unknown", 1, 1, "x", "ck_ledger_entries_kind_valid"),
        (1, "topup", 0, 1, "x", "ck_ledger_entries_amount_sign"),
        (1, "refund", -1, 1, "x", "ck_ledger_entries_amount_sign"),
        (1, "charge", 1, 1, "x", "ck_ledger_entries_amount_sign"),
        (1, "charge", -1, -1, "x", "ck_ledger_entries_balance_after_non_negative"),
        (1, "topup", 1, 2, "a", "uq_ledger_entries_kind_reference"),
        (2, "topup", 1, 1, "x", "fk_ledger_entries_user_id_accounts"),
    ],
)
async def test_ledger_constraints(
    *,
    db_engine: AsyncEngine,
    user_id: int,
    kind: str,
    amount: int,
    balance_after: int,
    reference: str,
    constraint: str,
) -> None:
    async with db_engine.connect() as conn:
        await conn.execute(text("INSERT INTO billing.accounts (user_id, balance) VALUES (1, 1)"))
        insert_entry = text(
            "INSERT INTO billing.ledger_entries (user_id, kind, amount, balance_after, reference) "
            "VALUES (:user_id, :kind, :amount, :balance_after, :reference)"
        )
        await conn.execute(
            insert_entry,
            {"user_id": 1, "kind": "topup", "amount": 1, "balance_after": 1, "reference": "a"},
        )
        with pytest.raises(IntegrityError) as error:
            await conn.execute(
                insert_entry,
                {
                    "user_id": user_id,
                    "kind": kind,
                    "amount": amount,
                    "balance_after": balance_after,
                    "reference": reference,
                },
            )
        assert constraint_name_of(error.value) == constraint


async def test_account_rejects_negative_balance(db_engine: AsyncEngine) -> None:
    async with db_engine.connect() as conn:
        with pytest.raises(IntegrityError) as error:
            await conn.execute(
                text("INSERT INTO billing.accounts (user_id, balance) VALUES (1,-1)")
            )
        assert constraint_name_of(error.value) == "ck_accounts_balance_non_negative"


@pytest.mark.parametrize(
    ("status", "cost", "with_completion", "constraint"),
    [
        ("other", 10, True, "ck_generations_status_valid"),
        ("pending", 0, False, "ck_generations_cost_positive"),
        ("pending", -1, False, "ck_generations_cost_positive"),
        ("pending", 10, True, "ck_generations_completed_at_matches_status"),
        ("done", 10, False, "ck_generations_completed_at_matches_status"),
        ("failed", 10, False, "ck_generations_completed_at_matches_status"),
    ],
)
async def test_generation_constraints(
    db_engine: AsyncEngine, status: str, cost: int, with_completion: bool, constraint: str
) -> None:
    async with db_engine.connect() as conn:
        with pytest.raises(IntegrityError) as error:
            await conn.execute(
                text(
                    "INSERT INTO generations.generations "
                    "(id, user_id, status, cost, created_at, completed_at) "
                    "VALUES (:id, 1, :status, :cost, now(), :completed_at)"
                ),
                {
                    "id": uuid4(),
                    "status": status,
                    "cost": cost,
                    "completed_at": datetime.now(UTC) if with_completion else None,
                },
            )
        assert constraint_name_of(error.value) == constraint
