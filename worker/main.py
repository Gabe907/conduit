import asyncio
import socket
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from shared.db import AsyncSessionLocal
from shared.models import Dataset, Task, TaskStatus
from shared.redis import TASK_STREAM, WORKER_GROUP, ensure_consumer_group, get_redis
from shared.storage import download_bytes, upload_bytes
from worker.jobs import execute_job
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    TimeoutError as RedisTimeoutError,
)

WORKER_ID = f"worker-{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
LEASE_SECONDS = 30


async def process_task(task_id_str: str) -> None:
    try:
        task_id = uuid.UUID(task_id_str)
    except ValueError:
        print(f"[{WORKER_ID}] Dropping malformed task_id: {task_id_str!r}")
        return


    task_id = uuid.UUID(task_id_str)
    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        # 1. Atomically claim the task only if it is currently QUEUED
        claim_stmt = (
            update(Task)
            .where(Task.id == task_id, Task.status == TaskStatus.QUEUED)
            .values(
                status=TaskStatus.RUNNING,
                worker_id=WORKER_ID,
                fencing_token=Task.fencing_token + 1,
                attempt=Task.attempt + 1,
                started_at=now,
                lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
            )
            .returning(Task)
        )
        result = await db.execute(claim_stmt)
        task = result.scalar_one_or_none()
        await db.commit()

        if not task:
            print(f"[{WORKER_ID}] Skipping task {task_id} (already claimed or finished)")
            return

        print(
            f"[{WORKER_ID}] Claimed task {task.node_key} ({task.job_type}) "
            f"[token={task.fencing_token}]"
        )

        # 2. Download input dataset from MinIO if one is attached
        input_bytes: bytes | None = None
        if task.input_dataset_id:
            ds_result = await db.execute(
                select(Dataset).where(Dataset.id == task.input_dataset_id)
            )
            input_ds = ds_result.scalar_one_or_none()
            if input_ds:
                input_bytes = await asyncio.to_thread(
                    download_bytes, input_ds.object_key
                )

        # 3. Run the compute job in a worker thread so we don't block the event loop
        try:
            output_bytes, output_filename = await asyncio.to_thread(
                execute_job, task.job_type, input_bytes, task.params
            )

            # 4. Upload output bytes to MinIO and record the new Dataset row
            output_ds_id = uuid.uuid4()
            output_key = (
                f"orgs/{task.org_id}/outputs/{task.run_id}/{task.id}/{output_filename}"
            )
            await asyncio.to_thread(upload_bytes, output_key, output_bytes)

            output_ds = Dataset(
                id=output_ds_id,
                org_id=task.org_id,
                name=output_filename,
                object_key=output_key,
                size_bytes=len(output_bytes),
            )
            db.add(output_ds)
            await db.flush()

            # 5. Mark task SUCCEEDED
            task.output_dataset_id = output_ds_id
            task.status = TaskStatus.SUCCEEDED
            task.finished_at = datetime.now(timezone.utc)
            await db.commit()

            print(
                f"[{WORKER_ID}] Succeeded task {task.node_key} -> {output_key} "
                f"({len(output_bytes)} bytes)"
            )

        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error_message = str(e)
            task.finished_at = datetime.now(timezone.utc)
            await db.commit()
            print(f"[{WORKER_ID}] Failed task {task.node_key}: {e}")


async def run_worker() -> None:
    await ensure_consumer_group()
    redis = get_redis()
    print(f"[{WORKER_ID}] Listening on stream '{TASK_STREAM}'...")

    while True:
        try:
            messages = await redis.xreadgroup(
                groupname=WORKER_GROUP,
                consumername=WORKER_ID,
                streams={TASK_STREAM: ">"},
                count=1,
                block=5000,
            )
        except (RedisTimeoutError, TimeoutError):
            continue
        except RedisConnectionError as e:
            print(f"[{WORKER_ID}] Redis connection lost: {e}. Retrying in 2s...")
            await asyncio.sleep(2)
            continue

        if not messages:
            continue

        for _stream_name, entries in messages:
            for msg_id, fields in entries:
                task_id = fields.get("task_id")
                if task_id:
                    await process_task(task_id)
                await redis.xack(TASK_STREAM, WORKER_GROUP, msg_id)


if __name__ == "__main__":
    asyncio.run(run_worker())