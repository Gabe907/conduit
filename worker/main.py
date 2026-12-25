import asyncio
import socket
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update, func
from shared.db import AsyncSessionLocal
from shared.models import Dataset, Task, TaskStatus, PipelineRun, RunStatus, TaskDependency
from shared.redis import TASK_STREAM, WORKER_GROUP, ensure_consumer_group, get_redis, enqueue_task
from shared.storage import download_bytes, upload_bytes
from worker.jobs import execute_job
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    TimeoutError as RedisTimeoutError,
)

WORKER_ID = f"worker-{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
LEASE_SECONDS = 30

async def unlock_downstream_and_check_run(db, completed_task: Task) -> list[Task]:
    """Unlocks child tasks whose parents have all succeeded, and marks the run done if finished."""
    # Lock the run row so sibling completions are handled one at a time. Without
    # this, two parents finishing together each see the other as unfinished.
    run_status = await db.scalar(
        select(PipelineRun.status)
        .where(PipelineRun.id == completed_task.run_id)
        .with_for_update()
    )
    if run_status in (RunStatus.CANCELLED, RunStatus.FAILED):
        return []
    # 1. Find all immediate child task IDs
    children_result = await db.execute(
        select(TaskDependency.task_id).where(
            TaskDependency.depends_on_task_id == completed_task.id
        )
    )
    child_ids = list(children_result.scalars().all())

    newly_queued: list[Task] = []

    for child_id in child_ids:
        # 2. Check if this child still has any unfinished parents
        unfinished_parents_result = await db.execute(
            select(func.count(Task.id))
            .join(TaskDependency, TaskDependency.depends_on_task_id == Task.id)
            .where(
                TaskDependency.task_id == child_id,
                Task.status != TaskStatus.SUCCEEDED,
            )
        )
        unfinished_count = unfinished_parents_result.scalar_one()

        if unfinished_count == 0:
            # 3. Atomically flip PENDING -> QUEUED and pass along the output dataset if none was set
            unlock_stmt = (
                update(Task)
                .where(Task.id == child_id, Task.status == TaskStatus.PENDING)
                .values(
                    status=TaskStatus.QUEUED,
                    input_dataset_id=func.coalesce(
                        Task.input_dataset_id, completed_task.output_dataset_id
                    ),
                )
                .returning(Task)
            )
            unlocked_result = await db.execute(unlock_stmt)
            unlocked_task = unlocked_result.scalar_one_or_none()
            if unlocked_task:
                newly_queued.append(unlocked_task)

    # 4. If no tasks remain unfinished in this run, mark the PipelineRun SUCCEEDED
    remaining_result = await db.execute(
        select(func.count(Task.id)).where(
            Task.run_id == completed_task.run_id,
            Task.status != TaskStatus.SUCCEEDED,
        )
    )
    if remaining_result.scalar_one() == 0:
        await db.execute(
            update(PipelineRun)
            .where(
                PipelineRun.id == completed_task.run_id,
                PipelineRun.status == RunStatus.RUNNING,
            )
            .values(
                status=RunStatus.SUCCEEDED,
                finished_at=datetime.now(timezone.utc),
            )
        )

    return newly_queued

async def process_task(task_id_str: str) -> None:
    try:
        task_id = uuid.UUID(task_id_str)
    except ValueError:
        print(f"[{WORKER_ID}] Dropping malformed task_id: {task_id_str!r}")
        return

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

        fencing_token = task.fencing_token
        # Keep plain copies: rollback() expires the ORM object, and reading it
        # afterwards raises MissingGreenlet in an async session
        run_id, node_key = task.run_id, task.node_key
        print(
            f"[{WORKER_ID}] Claimed task {task.node_key} ({task.job_type}) "
            f"[token={fencing_token}]"
        )

        try:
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

            # 3. Run the compute job in a worker thread
            output_bytes, output_filename = await asyncio.to_thread(
                execute_job, task.job_type, input_bytes, task.params
            )

            # 4. Upload output bytes to MinIO and stage the Dataset row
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

            # 5. Mark task SUCCEEDED only if we still own the fencing token
            complete_stmt = (
                update(Task)
                .where(
                    Task.id == task.id,
                    Task.fencing_token == fencing_token,
                    Task.status == TaskStatus.RUNNING,
                )
                .values(
                    output_dataset_id=output_ds_id,
                    status=TaskStatus.SUCCEEDED,
                    finished_at=datetime.now(timezone.utc),
                )
                .returning(Task)
            )
            completed_result = await db.execute(complete_stmt)
            completed_task = completed_result.scalar_one_or_none()

            if not completed_task:
                await db.rollback()
                print(
                    f"[{WORKER_ID}] Zombie write blocked for {task.node_key} "
                    f"(stale token={fencing_token})"
                )
                return

            newly_queued = await unlock_downstream_and_check_run(db, completed_task)
            await db.commit()

            print(
                f"[{WORKER_ID}] Succeeded task {completed_task.node_key} -> {output_key} "
                f"({len(output_bytes)} bytes)"
            )

            # 6. Enqueue unlocked children AFTER the DB commit
            for child in newly_queued:
                await enqueue_task(
                    task_id=str(child.id),
                    run_id=str(child.run_id),
                    org_id=str(child.org_id),
                )
                print(
                    f"[{WORKER_ID}] Unlocked & queued downstream task {child.node_key}"
                )

        except Exception as e:
            await db.rollback()
            failed_result = await db.execute(
                update(Task)
                .where(
                    Task.id == task_id,
                    Task.fencing_token == fencing_token,
                    Task.status == TaskStatus.RUNNING,
                )
                .values(
                    status=TaskStatus.FAILED,
                    error_message=str(e),
                    finished_at=datetime.now(timezone.utc),
                )
                .returning(Task.id)
            )
            # Fail the run too, unless a stale worker lost the task in the meantime
            if failed_result.scalar_one_or_none():
                await db.execute(
                    update(PipelineRun)
                    .where(
                        PipelineRun.id == run_id,
                        PipelineRun.status == RunStatus.RUNNING,
                    )
                    .values(
                        status=RunStatus.FAILED,
                        finished_at=datetime.now(timezone.utc),
                    )
                )
            await db.commit()
            print(f"[{WORKER_ID}] Failed task {node_key}: {e}")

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