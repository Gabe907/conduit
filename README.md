# Conduit

Conduit is a distributed task queue and DAG orchestration engine. It schedules, executes, and monitors multi-stage job pipelines across horizontally scaled worker containers, with a real-time React Flow dashboard for inspecting runs.

## Demo

[Conduit Demo Run](https://github.com/user-attachments/assets/2a1ca139-1e8b-4c5f-999c-1b33f5be17e9)

![Conduit DAG Run](https://github.com/user-attachments/assets/3cf085b0-fa7e-47e7-8671-f5cd8429f222)

*The demo above runs with **2 worker replicas**, executing a 7-node, 4-stage Monte Carlo pipeline with concurrent fan-out and fan-in stages.*

## Architecture & Tech Stack

* **API:** Python, FastAPI, SQLAlchemy (async)
* **Queue & Messaging:** Redis Streams for distributed task dispatch
* **Database:** PostgreSQL with `ON DELETE CASCADE` for run, task, and dependency cleanup
* **Frontend:** React, TypeScript, React Flow, Tailwind CSS
* **Infrastructure:** Docker Compose with horizontal worker scaling

## How It Works

1. The API validates the graph, saves the run and tasks in PostgreSQL, and adds tasks with no dependencies to a Redis Stream.
2. A worker claims a queued task, runs the job, and stores the output in MinIO.
3. When a task succeeds, the worker queues any child whose parents have all succeeded.

**Join race:** if two parents finished at the same moment on different workers, each could see the other as unfinished, leaving the child stuck on `pending`. Workers now lock the run row (`SELECT ... FOR UPDATE`) before checking, so completions within a run are handled one at a time.

## Project Structure

```text
conduit/
├── api/
│   ├── routes/
│   │   └── runs.py              # REST endpoints (submit, list, inspect, cancel, delete)
│   └── security.py              # Auth and role-based access control
├── shared/
│   ├── dag.py                   # DAG cycle detection and validation
│   ├── db.py                    # Async SQLAlchemy engine and session factory
│   ├── models.py                # PipelineRun, Task, TaskDependency, and User models
│   └── redis.py                 # Redis Streams task enqueueing helpers
├── worker/
│   ├── jobs.py                  # Registered job implementations (clean_csv, monte_carlo, aggregate)
│   ├── main.py                  # Consumes Redis Streams, runs tasks, and resolves downstream joins 
│   └── reaper.py                # Reclaims stale tasks from crashed workers
├── frontend/
│   └── src/
│       ├── api/
│       │   └── client.ts        # Centralized API client (apiFetch, run CRUD, cancellation)
│       ├── components/
│       │   ├── Dashboard.tsx    # Run sidebar, live status polling, and controls
│       │   └── TaskNode.tsx     # Custom React Flow node rendering per-task state
│       └── status.ts            # Status styling and duration formatting
└── docker-compose.yml           # Orchestrates API, Postgres, Redis, frontend, and scaled workers
```

## Key Features

* **DAG Dependency Resolution:** Validates acyclic graphs on submission and automatically enqueues downstream tasks as upstream dependencies succeed.
* **Race-Safe Join Handling:** Synchronizes concurrent upstream completions so multi-parent join nodes are never skipped or double-queued.
* **Failure Propagation:** A failed task marks the run as failed and stops new downstream tasks from being queued.
* **Live Observability:** The dashboard refreshes run and task state every 2 seconds, with per-task duration tracking and graph inspection.
* **Run Management:** Cancel active runs or delete finished runs directly from the sidebar.

## Quick Start

Create a `.env` file in the project root (local development values only):

```env
DATABASE_URL=postgresql+asyncpg://conduit:conduit_dev_password@localhost:5433/conduit
REDIS_URL=redis://localhost:6379/0
MINIO_ENDPOINT=http://localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_BUCKET=conduit-datasets
S3_ENDPOINT_URL=http://localhost:9000
S3_ACCESS_KEY=minioadmin
S3_SECRET_KEY=minioadmin
JWT_SECRET_KEY=replace-with-a-long-random-string
```

Start the stack with **2 worker replicas** so parallel branches run concurrently:

```bash
docker compose up --build -d --scale worker=2
```

On first run, create the database tables and the storage bucket:

```bash
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -c "from shared.storage import ensure_bucket_exists as e; e()"
```

Then open http://localhost:5173 and register an account.

To add or reduce workers while the stack is already running without restarting the API or database:

```bash
docker compose up -d --scale worker=2 --no-recreate
```

Verify that all worker containers are up:

```bash
docker compose ps
```

## Pipeline Task Syntax

When submitting a run through the dashboard or `POST /runs`, each task object must match these exact field names:

| Field | Type | Required | Notes |
| :--- | :--- | :--- | :--- |
| `key` | `string` | Yes | Unique task identifier within the run (do not use `node_key`). |
| `job_type` | `string` | Yes | Registered worker job (e.g., `clean_csv`, `monte_carlo`, `aggregate`). |
| `params` | `object` | No | Job parameters, defaults to `{}`. |
| `depends_on` | `string[]` | No | Upstream task `key` values that must succeed first. Defaults to `[]`. |

> **Note:** Use `depends_on` rather than `dependencies`. Because `depends_on` defaults to an empty list, passing an unrecognized key like `dependencies` will be ignored and all tasks will queue in parallel with no edges. Other unrecognized keys, such as `payload`, are also ignored.

### Example Payload (7-Node Monte Carlo DAG)

Paste this into the dashboard's new run modal to reproduce the demo:

```json
[
  {
    "key": "clean",
    "job_type": "clean_csv",
    "params": {},
    "depends_on": []
  },
  {
    "key": "sim_a",
    "job_type": "monte_carlo",
    "params": { "iterations": 400000 },
    "depends_on": ["clean"]
  },
  {
    "key": "sim_b",
    "job_type": "monte_carlo",
    "params": { "iterations": 1200000 },
    "depends_on": ["clean"]
  },
  {
    "key": "sim_c",
    "job_type": "monte_carlo",
    "params": { "iterations": 700000 },
    "depends_on": ["clean"]
  },
  {
    "key": "merge_ab",
    "job_type": "aggregate",
    "params": {},
    "depends_on": ["sim_a", "sim_b"]
  },
  {
    "key": "merge_bc",
    "job_type": "aggregate",
    "params": {},
    "depends_on": ["sim_b", "sim_c"]
  },
  {
    "key": "final_merge",
    "job_type": "aggregate",
    "params": {},
    "depends_on": ["merge_ab", "merge_bc"]
  }
]
```

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/runs` | Validate and submit a new DAG pipeline run. |
| `GET` | `/runs` | List pipeline runs for the current user/organization. |
| `GET` | `/runs/{run_id}` | Fetch run details, tasks, and dependency edges. |
| `POST` | `/runs/{run_id}/cancel` | Cancel an active run. |
| `DELETE` | `/runs/{run_id}` | Delete a finished run and cascade-delete its tasks and dependencies. |

## Known Limitations/Future Additions

* When a run fails, tasks that are already queued or running still finish, and the dashboard stops refreshing that run.
* `clean_csv` uses a built-in sample dataset when no input is attached, and `monte_carlo` ignores its input.
* **Custom Apache Parquet Dataset Uploads:** Add S3-compatible object storage (MinIO) so users can upload their own production Apache Parquet datasets and pass storage URIs in task payloads, letting distributed workers read and write columnar data without pushing raw files through Redis or Postgres.
