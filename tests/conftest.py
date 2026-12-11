import os
import subprocess
import sys
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from credits_service.bootstrap.settings import Settings
from credits_service.main import create_app
from credits_service.shared_kernel.infrastructure.db import create_engine

ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL_FILE = Path("/run/secrets/TEST_DATABASE_URL")


class TopUpCall(Protocol):
    async def __call__(
        self, user_id: int, amount: int, payment_id: str | None = None
    ) -> dict[str, Any]: ...


type BalanceOf = Callable[[int], Coroutine[Any, Any, int]]
type CreateGenerationCall = Callable[[int], Coroutine[Any, Any, Response]]


class MakeClient(Protocol):
    def __call__(self, **overrides: object) -> AbstractAsyncContextManager[AsyncClient]: ...


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    session_loop = pytest.mark.asyncio(loop_scope="session")
    for item in items:
        if pytest_asyncio.is_async_test(item):
            item.add_marker(session_loop, append=False)


def get_test_database_url() -> SecretStr:
    value = os.environ.get("TEST_DATABASE_URL")
    if value is None:
        try:
            value = TEST_DATABASE_URL_FILE.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            value = None
    if not value:
        raise pytest.UsageError(
            "Set TEST_DATABASE_URL or mount /run/secrets/TEST_DATABASE_URL to run database tests."
        )
    return SecretStr(value)


def make_test_settings(**overrides: object) -> Settings:
    return Settings.model_validate(
        {
            "database_url": get_test_database_url(),
            "db_pool_size": 30,
            "db_max_overflow": 10,
            "db_lock_timeout_ms": 3000,
            "generation_cost": 10,
            **overrides,
        }
    )


def run_alembic(*args: str) -> str:
    result = subprocess.run(  # noqa: S603 -- fixed executable and project-owned migration commands.
        [sys.executable, "-m", "alembic", *args],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": get_test_database_url().get_secret_value()},
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    return output


@pytest.fixture(scope="session")
def migrated_database() -> None:
    run_alembic("upgrade", "head")


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def app(migrated_database: None) -> AsyncIterator[FastAPI]:
    application = create_app(make_test_settings())
    async with LifespanManager(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
def make_client(migrated_database: None) -> MakeClient:
    @asynccontextmanager
    async def open_client(**overrides: object) -> AsyncIterator[AsyncClient]:
        application = create_app(make_test_settings(**overrides))
        async with (
            LifespanManager(application),
            AsyncClient(transport=ASGITransport(app=application), base_url="http://test") as http,
        ):
            yield http

    return open_client


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_engine(migrated_database: None) -> AsyncIterator[AsyncEngine]:
    settings = make_test_settings()
    engine = create_engine(
        url=settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout_s=settings.db_pool_timeout_s,
        lock_timeout_ms=settings.db_lock_timeout_ms,
        statement_timeout_ms=settings.db_statement_timeout_ms,
    )
    try:
        yield engine
    finally:
        await engine.dispose()


_TRUNCATE = text(
    "TRUNCATE billing.refund_reservations, billing.ledger_entries, billing.accounts, "
    "generations.generations "
    "RESTART IDENTITY CASCADE"
)
_BALANCE_MISMATCH = text("""
    SELECT a.user_id, a.balance, COALESCE(SUM(e.amount), 0) AS ledger_balance
    FROM billing.accounts a
    LEFT JOIN billing.ledger_entries e ON e.user_id = a.user_id
    GROUP BY a.user_id, a.balance HAVING a.balance <> COALESCE(SUM(e.amount), 0)
""")

_LEDGER_BALANCE_MISMATCH = text("""
    SELECT id, user_id, balance_after, expected_balance FROM (
        SELECT id, user_id, balance_after,
               SUM(amount) OVER (
                   PARTITION BY user_id ORDER BY id ROWS UNBOUNDED PRECEDING
               ) AS expected_balance
        FROM billing.ledger_entries
    ) history
    WHERE balance_after <> expected_balance
""")
_GENERATION_MISMATCH = text("""
    SELECT g.id, g.status FROM generations.generations g
    LEFT JOIN billing.ledger_entries c ON c.kind = 'charge' AND c.reference = g.id::text
    LEFT JOIN billing.ledger_entries r ON r.kind = 'refund' AND r.reference = g.id::text
    WHERE c.id IS NULL OR c.amount <> -g.cost OR c.user_id <> g.user_id
       OR (g.status = 'failed') <> (r.id IS NOT NULL)
       OR (r.id IS NOT NULL AND (r.amount <> g.cost OR r.user_id <> g.user_id))
""")


_ORPHAN_GENERATION_OPERATION = text("""
    SELECT entry.id, entry.kind, entry.reference
    FROM billing.ledger_entries entry
    WHERE entry.kind IN ('charge', 'refund') AND NOT EXISTS (
        SELECT 1 FROM generations.generations g
        WHERE g.id::text = entry.reference AND g.user_id = entry.user_id
    )
""")

_RESERVATION_MISMATCH = text("""
    WITH expected AS (
        SELECT charge.id AS charge_id, g.user_id
        FROM generations.generations g
        JOIN billing.ledger_entries charge
          ON charge.kind = 'charge' AND charge.reference = g.id::text
        WHERE g.status = 'pending'
    )
    SELECT charge_id, expected.user_id AS expected_owner, actual.user_id AS actual_owner
    FROM expected FULL JOIN billing.refund_reservations actual USING (charge_id)
    WHERE expected.user_id IS DISTINCT FROM actual.user_id
""")


@pytest.fixture
def require_generation_references() -> bool:
    return True


async def assert_database_invariants(
    connection: AsyncConnection, *, require_generation_references: bool
) -> None:
    assert (await connection.execute(_BALANCE_MISMATCH)).all() == []
    assert (await connection.execute(_GENERATION_MISMATCH)).all() == []
    balances = (await connection.execute(_LEDGER_BALANCE_MISMATCH)).all()
    assert not balances, f"Ledger running balance mismatch: {balances}"
    if require_generation_references:
        orphans = (await connection.execute(_ORPHAN_GENERATION_OPERATION)).all()
        assert not orphans, f"Ledger operation without generation: {orphans}"
        reservations = (await connection.execute(_RESERVATION_MISMATCH)).all()
        assert not reservations, f"Pending generation reservation mismatch: {reservations}"


async def isolated_database(
    db_engine: AsyncEngine, require_generation_references: bool
) -> AsyncIterator[None]:
    async with db_engine.begin() as connection:
        await connection.execute(_TRUNCATE)
    try:
        yield
        async with db_engine.connect() as connection:
            await assert_database_invariants(
                connection, require_generation_references=require_generation_references
            )
    finally:
        async with db_engine.begin() as connection:
            await connection.execute(_TRUNCATE)


@pytest.fixture
def top_up(client: AsyncClient) -> TopUpCall:
    async def request(user_id: int, amount: int, payment_id: str | None = None) -> dict[str, Any]:
        response = await client.post(
            "/topup",
            json={"user_id": user_id, "amount": amount, "payment_id": payment_id or str(uuid4())},
        )
        assert response.status_code == 200, response.text
        payload: dict[str, Any] = response.json()
        return payload

    return request


@pytest.fixture
def balance_of(client: AsyncClient) -> BalanceOf:
    async def request(user_id: int) -> int:
        response = await client.get("/balance", params={"user_id": user_id})
        assert response.status_code == 200, response.text
        balance = response.json()["balance"]
        assert isinstance(balance, int)
        return balance

    return request


@pytest.fixture
def create_generation(client: AsyncClient) -> CreateGenerationCall:
    async def request(user_id: int) -> Response:
        return await client.post("/generations", json={"user_id": user_id})

    return request
