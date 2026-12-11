import json

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

TOPUP = {"user_id": 1, "amount": 10, "payment_id": "pay"}


@pytest.mark.parametrize(
    "payload",
    [
        *({**TOPUP, "amount": value} for value in (0, -5, 1.5, 100.0, True, "100", 1_000_001)),
        *({**TOPUP, "user_id": value} for value in (0, -1, 2**63, "1", True)),
        *({**TOPUP, "payment_id": value} for value in ("", "p" * 129, "pay\x00id", "pay id")),
        {"user_id": 1, "payment_id": "pay"},
        {"user_id": 1, "amount": 10},
        {**TOPUP, "unexpected": True},
        [TOPUP],
    ],
)
async def test_topup_rejects_invalid_body(
    client: AsyncClient, db_engine: AsyncEngine, payload: object
) -> None:
    await assert_invalid_topup(client, db_engine, json.dumps(payload).encode())


async def test_topup_rejects_malformed_json(client: AsyncClient, db_engine: AsyncEngine) -> None:
    await assert_invalid_topup(client, db_engine, b"{broken")


async def assert_invalid_topup(client: AsyncClient, db_engine: AsyncEngine, content: bytes) -> None:
    response = await client.post(
        "/topup", content=content, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.headers["Content-Type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["errors"]
    assert all(set(issue) == {"loc", "msg", "type"} for issue in body["errors"])
    async with db_engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT (SELECT count(*) FROM billing.accounts), "
                "(SELECT count(*) FROM billing.ledger_entries)"
            )
        )
        assert rows.one() == (0, 0)
