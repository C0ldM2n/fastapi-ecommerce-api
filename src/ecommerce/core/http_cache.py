from fastapi import Response

from ecommerce.config.settings import settings


def public_cache(response: Response) -> None:
    """Router dependency: lets clients and proxies reuse a successful read for a while."""
    response.headers["Cache-Control"] = (
        f"public, max-age={settings.catalog.cache_max_age}"
    )
