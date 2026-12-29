"""Fixed one-minute windows counted in Redis, so the limit holds across several API servers."""

import hashlib
import logging

from arq.connections import ArqRedis
from fastapi import Request
from redis.exceptions import RedisError

from app.config import get_settings
from app.errors import TooManyRequests

logger = logging.getLogger(__name__)
WINDOW_SECONDS = 60


async def limit_login(redis: ArqRedis, request: Request, email: str) -> None:
    """Limit by address and by account, so neither one IP nor many IPs can guess quickly."""
    limit = get_settings().login_limit_per_minute
    address = request.client.host if request.client else "unknown"
    # Hashed, so Redis does not hold a list of email addresses.
    account = hashlib.sha256(email.encode()).hexdigest()
    await _check(redis, f"login:address:{address}", limit)
    await _check(redis, f"login:account:{account}", limit)


async def limit_ai(redis: ArqRedis, user_id: int) -> None:
    await _check(redis, f"ai:user:{user_id}", get_settings().ai_limit_per_minute)


async def _check(redis: ArqRedis, name: str, limit: int) -> None:
    key = f"rate:{name}"
    try:
        # One transaction, so a crash cannot leave a counter that never expires.
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, WINDOW_SECONDS, nx=True)
            pipe.ttl(key)
            count, _, seconds_left = await pipe.execute()
    except (RedisError, OSError):
        # A Redis outage should not stop everyone from logging in.
        logger.exception("Rate limit skipped because Redis is unavailable")
        return
    if count > limit:
        raise TooManyRequests(max(seconds_left, 1))
