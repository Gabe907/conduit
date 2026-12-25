import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from api.security import get_current_user, require_role
from shared.dag import DAGValidationError, validate_dag
from shared.db import AsyncSessionLocal, get_db
from shared.models import (
    PipelineRun,
    RunStatus,
    Task,
    TaskDependency,
    TaskStatus,
    User,
    UserRole,
)
from shared.redis import enqueue_task

router = APIRouter(prefix="/runs", tags=["runs"])


class TaskSpec(BaseModel):
    key: str
    job_type: str
    depends_on: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    input_dataset_id: uuid.UUID | None = None


class CreateRunRequest(BaseModel):
    name: str
    tasks: list[TaskSpec]


class TaskSummary(BaseModel):
    id: uuid.UUID
    node_key: str
    job_type: str
    status: str
    dependencies: list[uuid.UUID] = Field(default_factory=list)
    attempt: int = 0
    max_retries: int = 3
    worker_id: str | None = None
    error_message: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    input_dataset_id: uuid.UUID | None = None
    output_dataset_id: uuid.UUID | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class CreateRunResponse(BaseModel):
    run_id: uuid.UUID
    name: str
    status: str
    tasks: list[TaskSummary]


@router.post("", response_model=CreateRunResponse, status_code=status.HTTP_201_CREATED)
async def create_run(
    body: CreateRunRequest,
    current_user: User = Depends(require_role(UserRole.ADMIN, UserRole.MEMBER)),
    db: AsyncSession = Depends(get_db),
):
    # 1. Validate the DAG before touching the database
    try:
        validate_dag([t.model_dump() for t in body.tasks])
    except DAGValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 2. Create the PipelineRun and Task rows
    run_id = uuid.uuid4()
    run = PipelineRun(
        id=run_id,
        org_id=current_user.org_id,
        created_by=current_user.id,
        name=body.name,
        status=RunStatus.RUNNING,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)

    created_tasks: list[Task] = []
    root_tasks: list[Task] = []
    key_to_task_id: dict[str, uuid.UUID] = {}

    for spec in body.tasks:
        is_root = len(spec.depends_on) == 0
        task_id = uuid.uuid4()
        key_to_task_id[spec.key] = task_id

        task = Task(
            id=task_id,
            run_id=run_id,
            org_id=current_user.org_id,
            node_key=spec.key,
            job_type=spec.job_type,
            params=spec.params,
            input_dataset_id=spec.input_dataset_id,
            status=TaskStatus.QUEUED if is_root else TaskStatus.PENDING,
        )
        db.add(task)
        created_tasks.append(task)
        if is_root:
            root_tasks.append(task)

    # Flush so tasks exist in the transaction before inserting dependency edges
    await db.flush()

    # 3. Insert normalized dependency edges
    for spec in body.tasks:
        child_id = key_to_task_id[spec.key]
        for parent_key in spec.depends_on:
            db.add(
                TaskDependency(
                    task_id=child_id,
                    depends_on_task_id=key_to_task_id[parent_key],
                )
            )

    # 4. Commit to Postgres BEFORE enqueueing to Redis
    await db.commit()

    # 5. Push only root tasks to Redis Streams
    for task in root_tasks:
        await enqueue_task(
            task_id=str(task.id),
            run_id=str(run_id),
            org_id=str(current_user.org_id),
        )

    return CreateRunResponse(
        run_id=run_id,
        name=run.name,
        status=run.status.value,
        tasks=[
            TaskSummary(
                id=t.id,
                node_key=t.node_key,
                job_type=t.job_type,
                status=t.status.value,
            )
            for t in created_tasks
        ],
    )


@router.get("/{run_id}", response_model=CreateRunResponse)
async def get_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PipelineRun).where(
            PipelineRun.id == run_id,
            PipelineRun.org_id == current_user.org_id,
        )
    )
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    tasks_result = await db.execute(
        select(Task).where(
            Task.run_id == run_id,
            Task.org_id == current_user.org_id,
        )
    )
    tasks = tasks_result.scalars().all()
    task_ids = [t.id for t in tasks]

    deps_by_task: dict[uuid.UUID, list[uuid.UUID]] = {t.id: [] for t in tasks}
    if task_ids:
        deps_result = await db.execute(
            select(TaskDependency).where(TaskDependency.task_id.in_(task_ids))
        )
        for dep in deps_result.scalars().all():
            deps_by_task[dep.task_id].append(dep.depends_on_task_id)

    return CreateRunResponse(
        run_id=run.id,
        name=run.name,
        status=run.status.value,
        tasks=[
            TaskSummary(
                id=t.id,
                node_key=t.node_key,
                job_type=t.job_type,
                status=t.status.value,
                dependencies=deps_by_task[t.id],
                attempt=t.attempt,
                max_retries=t.max_retries,
                worker_id=t.worker_id,
                error_message=t.error_message,
                params=t.params or {},
                input_dataset_id=t.input_dataset_id,
                output_dataset_id=t.output_dataset_id,
                started_at=t.started_at,
                finished_at=t.finished_at,
            )
            for t in tasks
        ],
    )

@router.get("/{run_id}/stream")
async def stream_run_status(
    run_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Verify the run exists and belongs to the user's org before opening the stream
    run_result = await db.execute(
        select(PipelineRun).where(
            PipelineRun.id == run_id,
            PipelineRun.org_id == current_user.org_id,
        )
    )
    run = run_result.scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=404, detail="Pipeline run not found")

    async def event_generator():
        last_payload: str | None = None

        while True:
            if await request.is_disconnected():
                break

            async with AsyncSessionLocal() as stream_db:
                res = await stream_db.execute(
                    select(PipelineRun).where(PipelineRun.id == run_id)
                )
                current_run = res.scalar_one_or_none()
                if not current_run:
                    break

                tasks_res = await stream_db.execute(
                    select(Task)
                    .where(Task.run_id == run_id)
                    .order_by(Task.created_at)
                )
                tasks = tasks_res.scalars().all()

                data = {
                    "run_id": str(current_run.id),
                    "name": current_run.name,
                    "status": current_run.status.value,
                    "tasks": [
                        {
                            "id": str(t.id),
                            "node_key": t.node_key,
                            "job_type": t.job_type,
                            "status": t.status.value,
                            "attempt": t.attempt,
                        }
                        for t in tasks
                    ],
                }
                payload = json.dumps(data)

            # Only push an SSE frame when something actually changed
            if payload != last_payload:
                yield f"data: {payload}\n\n"
                last_payload = payload

            if current_run.status in (RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED):
                break

            await asyncio.sleep(1)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )

@router.get("")
async def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PipelineRun)
        .where(PipelineRun.org_id == current_user.org_id)
        .order_by(PipelineRun.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    runs = result.scalars().all()

    return [
        {
            "run_id": str(r.id),
            "name": r.name,
            "status": r.status.value,
            "created_at": r.created_at,
            "finished_at": r.finished_at,
        }
        for r in runs
    ]

@router.post("/{run_id}/cancel")
async def cancel_run(
    run_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PipelineRun).where(
            PipelineRun.id == run_id,
            PipelineRun.org_id == current_user.org_id,
        )
    )
    run = result.scalar_one_or_none()

    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    if run.status in (RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot cancel a run that is already {run.status.value}",
        )

    now = datetime.now(timezone.utc)
    run.status = RunStatus.CANCELLED
    run.finished_at = now

    await db.execute(
        update(Task)
        .where(
            Task.run_id == run.id,
            Task.status.in_([TaskStatus.PENDING, TaskStatus.QUEUED]),
        )
        .values(status=TaskStatus.CANCELLED, finished_at=now)
    )

    await db.commit()

    return {
        "run_id": str(run.id),
        "status": run.status.value,
        "finished_at": run.finished_at,
    }

@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(
    run_id: UUID,
    current_user: User = Depends(require_role(UserRole.ADMIN, UserRole.MEMBER)),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PipelineRun).where(
            PipelineRun.id == run_id,
            PipelineRun.org_id == current_user.org_id,
        )
    )
    run = result.scalar_one_or_none()

    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    if run.status in (RunStatus.PENDING, RunStatus.RUNNING):
        raise HTTPException(status_code=409, detail="Cancel the run before deleting it")

    # Tasks and dependency edges are removed by ON DELETE CASCADE
    await db.execute(delete(PipelineRun).where(PipelineRun.id == run_id))
    await db.commit()
