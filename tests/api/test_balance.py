from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient

from tests.conftest import TopUpCall


async def test_unknown_account_has_zero_balance(client: AsyncClient) -> None:
    response = await client.get("/balance", params={"user_id": 17})
    assert response.status_code == 200
    assert response.json() == {"user_id": 17, "balance": 0, "operations": [], "next_cursor": None}


async def test_pages_descend_by_id_and_exclude_other_users(
    client: AsyncClient, top_up: TopUpCall
) -> None:
    ids = []
    for amount in range(1, 6):
        entry = await top_up(user_id=1, amount=amount, payment_id=f"pay-{amount}")
        ids.append(entry["operation_id"])
        await top_up(user_id=2, amount=100)

    params = {"user_id": 1, "limit": 2}
    for offset in (0, 2, 4):
        response = await client.get("/balance", params=params)
        assert response.status_code == 200
        body = response.json()
        assert body["balance"] == 15
        operations = body["operations"]
        assert [op["id"] for op in operations] == list(reversed(ids))[offset : offset + 2]
        for index, operation in enumerate(operations, start=offset):
            amount = 5 - index
            assert operation["kind"] == "topup"
            assert operation["amount"] == amount
            assert operation["balance_after"] == sum(range(1, amount + 1))
            assert operation["reference"] == f"pay-{amount}"
            assert datetime.fromisoformat(operation["created_at"]).utcoffset() == timedelta(0)
        if offset == 4:
            assert body["next_cursor"] is None
        else:
            assert body["next_cursor"] == operations[-1]["id"]
            params["cursor"] = body["next_cursor"]


@pytest.mark.parametrize(
    "query",
    [
        "",
        "user_id=hello",
        "user_id=-1",
        "user_id=0",
        "user_id=9223372036854775808",
        "user_id=1&limit=0",
        "user_id=1&limit=101",
        "user_id=1&cursor=0",
        "user_id=1&cursor=9223372036854775808",
    ],
)
async def test_balance_rejects_invalid_query(client: AsyncClient, query: str) -> None:
    response = await client.get(f"/balance?{query}")
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
