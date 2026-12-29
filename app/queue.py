import logging

from arq.connections import ArqRedis
from redis.asyncio import ConnectionPool
from redis.exceptions import RedisError

from app.config import get_settings

logger = logging.getLogger(__name__)
ADVANCE_JOB = "advance"


def create_queue() -> ArqRedis:
    """Connects on first use, so the API can start while Redis is down."""
    return ArqRedis(ConnectionPool.from_url(get_settings().redis_url))


async def enqueue_advance(queue: ArqRedis, request_id: int) -> None:
    try:
        await queue.enqueue_job(ADVANCE_JOB, request_id)
    except (RedisError, OSError):
        # The change is already committed. The worker's recovery job will pick it up.
        logger.exception("Could not queue request %s", request_id)
