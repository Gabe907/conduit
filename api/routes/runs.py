import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.security import get_current_user, require_role
from shared.dag import DAGValidationError, validate_dag
from shared.db import get_db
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
            )
            for t in tasks
        ],
    )