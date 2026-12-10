import asyncio
from datetime import datetime, timezone

from sqlalchemy import select, update

from shared.db import AsyncSessionLocal
from shared.models import PipelineRun, RunStatus, Task, TaskStatus
from shared.redis import enqueue_task

REAP_INTERVAL_SECONDS = 5
MAX_ATTEMPTS = 3


async def reap_expired_tasks() -> None:
    now = datetime.now(timezone.utc)
    tasks_to_requeue: list[Task] = []

    async with AsyncSessionLocal() as db:
        # Lock expired RUNNING tasks; skip any already locked by another reaper
        stmt = (
            select(Task)
            .where(
                Task.status == TaskStatus.RUNNING,
                Task.lease_expires_at < now,
            )
            .with_for_update(skip_locked=True)
        )
        result = await db.execute(stmt)
        expired_tasks = list(result.scalars().all())

        if not expired_tasks:
            return

        for task in expired_tasks:
            if task.attempt < MAX_ATTEMPTS:
                # Re-queue and bump fencing_token so the old worker is fenced out
                task.status = TaskStatus.QUEUED
                task.worker_id = None
                task.lease_expires_at = None
                task.fencing_token += 1
                tasks_to_requeue.append(task)
                print(
                    f"[reaper] Re-queuing expired task {task.node_key} "
                    f"(attempt {task.attempt}/{MAX_ATTEMPTS}, new token={task.fencing_token})"
                )
            else:
                # Exhausted retries: fail the task and its parent pipeline run
                task.status = TaskStatus.FAILED
                task.error_message = (
                    f"Task lease expired after {MAX_ATTEMPTS} attempts"
                )
                task.finished_at = now
                task.fencing_token += 1

                await db.execute(
                    update(PipelineRun)
                    .where(
                        PipelineRun.id == task.run_id,
                        PipelineRun.status == RunStatus.RUNNING,
                    )
                    .values(
                        status=RunStatus.FAILED,
                        finished_at=now,
                    )
                )
                print(
                    f"[reaper] Failed task {task.node_key} and run {task.run_id} "
                    f"(max attempts reached)"
                )

        # Commit to Postgres BEFORE pushing tickets back to Redis
        await db.commit()

    for task in tasks_to_requeue:
        await enqueue_task(
            task_id=str(task.id),
            run_id=str(task.run_id),
            org_id=str(task.org_id),
        )


async def run_reaper() -> None:
    print(f"[reaper] Watching for expired leases every {REAP_INTERVAL_SECONDS}s...")
    while True:
        try:
            await reap_expired_tasks()
        except Exception as e:
            print(f"[reaper] Error during reap cycle: {e}")
        await asyncio.sleep(REAP_INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(run_reaper())