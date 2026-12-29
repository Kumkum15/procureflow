"""Cache of supplier and quote reads.

Every key contains a version number, and changing a quote raises it. Old entries are then never
read again and expire by themselves. A slow reader that loaded old data can only write it under the
old version, so it cannot bring stale data back.
"""

import logging
from collections.abc import Awaitable, Callable

from arq.connections import ArqRedis
from pydantic import BaseModel
from redis.exceptions import RedisError

from app.config import get_settings

logger = logging.getLogger(__name__)
VERSION_KEY = "cache:suppliers:version"
# Limits how long data could be stale if Redis was down during an invalidation.
TTL_SECONDS = 300


async def cached_json(redis: ArqRedis, name: str, load: Callable[[], Awaitable[BaseModel]]) -> str:
    """Return the JSON stored under this name, or load it and store it."""
    if not get_settings().cache_enabled:
        return (await load()).model_dump_json()
    try:
        # The version must be read before the database, see the module text.
        version = int(await redis.get(VERSION_KEY) or 0)
        key = f"cache:suppliers:{version}:{name}"
        if (stored := await redis.get(key)) is not None:
            return stored.decode()
    except (RedisError, OSError):
        logger.exception("Cache read failed")
        return (await load()).model_dump_json()

    fresh = (await load()).model_dump_json()
    try:
        await redis.set(key, fresh, ex=TTL_SECONDS)
    except (RedisError, OSError):
        logger.exception("Cache write failed")
    return fresh


async def invalidate_suppliers(redis: ArqRedis) -> None:
    """Call after the change is committed."""
    try:
        await redis.incr(VERSION_KEY)
    except (RedisError, OSError):
        logger.exception("Cache invalidation failed; old data may show for %s s", TTL_SECONDS)
