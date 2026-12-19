from collections.abc import AsyncIterator
from unittest.mock import Mock

from httpx import ASGITransport, AsyncClient
import pytest

from ecommerce import main
from ecommerce.config.settings import settings

HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}


async def test_responses_carry_security_headers(client: AsyncClient) -> None:
    for path in ("/health/live", "/api/v1/brands", "/api/v1/no-such-route"):
        response = await client.get(path)
        for name, value in HEADERS.items():
            assert response.headers[name] == value, (path, name)


@pytest.fixture
async def restricted_app(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[ASGITransport]:
    # The hosts are read when the app is built, so build a throwaway one; building it
    # must not reconfigure the process-wide logging the telemetry tests inspect.
    monkeypatch.setattr(settings.http, "allowed_hosts", ["api.example.com"])
    monkeypatch.setattr(main, "setup_logging", Mock())
    yield ASGITransport(app=main.create_app())


async def get_live(transport: ASGITransport, host: str) -> int:
    async with AsyncClient(transport=transport, base_url=f"https://{host}") as c:
        return (await c.get("/health/live")).status_code


async def test_only_allowed_hosts_are_served(restricted_app: ASGITransport) -> None:
    assert await get_live(restricted_app, "api.example.com") == 200
    # The port is not part of the match: the Host header of a plain `docker run` has one.
    assert await get_live(restricted_app, "api.example.com:8000") == 200
    assert await get_live(restricted_app, "evil.test") == 400


async def test_a_rejected_host_still_gets_security_headers(
    restricted_app: ASGITransport,
) -> None:
    async with AsyncClient(transport=restricted_app, base_url="https://evil.test") as c:
        response = await c.get("/health/live")
    assert response.status_code == 400
    assert response.headers["x-content-type-options"] == "nosniff"
