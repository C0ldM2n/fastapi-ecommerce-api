from compression import zstd
import json

from httpx import AsyncClient
import pytest

from ecommerce.config.settings import Rate, settings
from ecommerce.core import rate_limit

OPENAPI = "/openapi.json"
BRANDS = "/api/v1/brands"


async def identity_json(client: AsyncClient, path: str) -> object:
    response = await client.get(path, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in response.headers
    return response.json()


async def test_large_json_is_gzipped(client: AsyncClient) -> None:
    response = await client.get(OPENAPI, headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in response.headers["vary"]
    assert response.json() == await identity_json(client, OPENAPI)


async def test_zstd_is_preferred_when_offered(client: AsyncClient) -> None:
    response = await client.get(OPENAPI, headers={"Accept-Encoding": "zstd, br, gzip"})
    assert response.headers["content-encoding"] == "zstd"
    # httpx does not decode zstd without the zstandard package, so this is raw.
    assert json.loads(zstd.decompress(response.content)) == await identity_json(
        client, OPENAPI
    )


async def test_brotli_when_zstd_is_not_offered(client: AsyncClient) -> None:
    response = await client.get(OPENAPI, headers={"Accept-Encoding": "br, gzip"})
    assert response.headers["content-encoding"] == "br"
    assert response.json() == await identity_json(client, OPENAPI)


async def test_small_response_is_not_compressed(client: AsyncClient) -> None:
    response = await client.get(
        "/health/live", headers={"Accept-Encoding": "zstd, br, gzip"}
    )
    assert "content-encoding" not in response.headers


async def test_metrics_scrape_with_gzip_decodes(client: AsyncClient) -> None:
    response = await client.get("/metrics", headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    assert "http_requests_total" in response.text


async def test_rate_limited_response_keeps_retry_after(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings.rate_limit, "enabled", True)
    monkeypatch.setattr(settings.rate_limit, "default", Rate(1, 60))
    # Mid-window, so the two requests never straddle a window boundary.
    monkeypatch.setattr(rate_limit, "_now", lambda: 60 * 1000 + 30)
    headers = {"Accept-Encoding": "gzip"}
    await client.get(BRANDS, headers=headers)
    limited = await client.get(BRANDS, headers=headers)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) >= 1
    assert limited.json()["status"] == 429
