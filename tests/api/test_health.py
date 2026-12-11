import pytest
from httpx import AsyncClient

from tests.conftest import MakeClient


@pytest.mark.parametrize("endpoint", ["/health/live", "/health/ready"])
async def test_health_returns_ok(client: AsyncClient, endpoint: str) -> None:
    response = await client.get(endpoint)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_live_and_ready_when_database_is_unreachable(
    make_client: MakeClient, unused_tcp_port: int
) -> None:
    url = f"postgresql+asyncpg://credits:credits@127.0.0.1:{unused_tcp_port}/credits_test"
    async with make_client(database_url=url) as client:
        assert (await client.get("/health/live")).json() == {"status": "ok"}
        ready = await client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.headers["Content-Type"] == "application/problem+json"
    assert ready.json()["code"] == "DATABASE_UNAVAILABLE"
