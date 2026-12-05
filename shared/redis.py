import redis.asyncio as aioredis
from redis.exceptions import ResponseError

from shared.config import settings

TASK_STREAM = "conduit:tasks"
WORKER_GROUP = "conduit-workers"

_redis_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
        )
    return _redis_client


async def ensure_consumer_group() -> None:
    client = get_redis()
    try:
        await client.xgroup_create(
            name=TASK_STREAM,
            groupname=WORKER_GROUP,
            id="0",
            mkstream=True,
        )
    except ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise


async def enqueue_task(task_id: str, run_id: str, org_id: str) -> str:
    client = get_redis()
    message_id = await client.xadd(
        TASK_STREAM,
        {
            "task_id": task_id,
            "run_id": run_id,
            "org_id": org_id,
        },
    )
    return message_id