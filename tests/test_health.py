from httpx import AsyncClient


async def test_health_reports_dependencies(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"database": "ok", "redis": "ok"}
