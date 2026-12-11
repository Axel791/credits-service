import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.infrastructure.db_errors import constraint_name_of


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
