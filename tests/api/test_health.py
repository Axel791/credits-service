import pytest
from httpx import AsyncClient


@pytest.mark.parametrize("endpoint", ["/health/live", "/health/ready"])
async def test_health_returns_ok(client: AsyncClient, endpoint: str) -> None:
    response = await client.get(endpoint)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
