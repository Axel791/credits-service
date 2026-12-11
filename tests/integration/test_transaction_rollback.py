from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry
from credits_service.modules.billing.infrastructure.repositories import SqlAlchemyAccountRepository
from credits_service.shared_kernel.infrastructure.db_errors import constraint_name_of, sqlstate_of
from credits_service.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork
from tests.conftest import TopUpCall


async def test_duplicate_second_draft_rolls_back_balance_and_first_insert(
    db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(71, 15, "settled")
    account_rows = text("SELECT * FROM billing.accounts ORDER BY user_id")
    ledger_rows = text("SELECT * FROM billing.ledger_entries ORDER BY id")
    async with db_engine.connect() as connection:
        initial_accounts = (await connection.execute(account_rows)).all()
        initial_ledger = (await connection.execute(ledger_rows)).all()

    async with AsyncSession(db_engine) as session:
        with pytest.raises(DuplicateLedgerEntry) as caught:
            await _apply_two_topups(session)
        assert not session.in_transaction()

    cause = caught.value.__cause__
    assert isinstance(cause, IntegrityError)
    assert sqlstate_of(cause) == "23505"
    assert constraint_name_of(cause) == "uq_ledger_entries_kind_reference"
    async with db_engine.connect() as connection:
        assert (await connection.execute(account_rows)).all() == initial_accounts
        assert (await connection.execute(ledger_rows)).all() == initial_ledger


async def _apply_two_topups(session: AsyncSession) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    accounts = SqlAlchemyAccountRepository(session)
    async with SqlAlchemyUnitOfWork(session) as uow:
        account = await accounts.get_for_update(71)
        assert account is not None
        account.top_up(payment_id="fresh", amount=3, now=now)
        account.top_up(payment_id="settled", amount=8, now=now)
        await accounts.save(account)
        await uow.commit()


@pytest.mark.parametrize("ok", [False, True], ids=["refund", "settlement"])
async def test_failed_generation_write_rolls_back_charge_and_refund(
    client: AsyncClient, db_engine: AsyncEngine, top_up: TopUpCall, ok: bool
) -> None:
    await top_up(42, 10)
    initial = await client.get("/balance", params={"user_id": 42})
    assert initial.status_code == 200

    reservations = text("SELECT charge_id, user_id FROM billing.refund_reservations")

    # Introduce a real database failure at the last write of each multi-module operation.
    async with db_engine.begin() as connection:
        await connection.execute(
            text("""
            ALTER TABLE generations.generations ADD CONSTRAINT test_reject_write
            CHECK (prompt IS DISTINCT FROM 'reject' AND status = 'pending')
        """)
        )
    try:
        create_error = await client.post("/generations", json={"user_id": 42, "prompt": "reject"})
        assert create_error.status_code == 500
        assert create_error.json()["code"] == "INTERNAL_ERROR"
        assert (await client.get("/balance", params={"user_id": 42})).json() == initial.json()

        async with db_engine.connect() as connection:
            assert (await connection.execute(reservations)).all() == []

        created = await client.post("/generations", json={"user_id": 42})
        assert created.status_code == 201
        pending = created.json()
        charged = (await client.get("/balance", params={"user_id": 42})).json()
        assert charged["balance"] == 0
        charge_id = charged["operations"][0]["id"]
        path = f"/generations/{pending['id']}/complete"
        complete_error = await client.post(path, json={"ok": ok})
        assert complete_error.status_code == 500
        assert complete_error.json()["code"] == "INTERNAL_ERROR"
        assert (await client.get("/balance", params={"user_id": 42})).json() == charged
        async with db_engine.connect() as connection:
            rows = await connection.execute(
                text("SELECT status, completed_at FROM generations.generations")
            )
            assert rows.all() == [("pending", None)]
            assert (await connection.execute(reservations)).all() == [(charge_id, 42)]
    finally:
        async with db_engine.begin() as connection:
            await connection.execute(
                text("ALTER TABLE generations.generations DROP CONSTRAINT test_reject_write")
            )

    retry = await client.post(path, json={"ok": ok})
    assert retry.status_code == 200
    assert "Idempotent-Replayed" not in retry.headers
    assert retry.json()["status"] == ("done" if ok else "failed")
    assert (await client.get("/balance", params={"user_id": 42})).json()["balance"] == (
        0 if ok else 10
    )
    async with db_engine.connect() as connection:
        assert (await connection.execute(reservations)).all() == []
