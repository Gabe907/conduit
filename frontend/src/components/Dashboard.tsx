import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  type Edge,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Plus, RefreshCw, X } from "lucide-react";
import {
  cancelRun,
  deleteRun,
  getRun,
  listRuns,
  type RunDetail,
  type RunSummary,
} from "../api/client";
import { CreateRunModal } from "./CreateRunModal";
import { TaskInspector } from "./TaskInspector";
import { TaskNode, type TaskNodeType } from "./TaskNode";
import { formatDuration, getStatusStyle } from "../status";

const TERMINAL_STATUSES = new Set([
  "completed",
  "succeeded",
  "failed",
  "canceled",
  "cancelled",
]);

// Defined outside the component so React Flow gets a stable object
const nodeTypes = { task: TaskNode };

function getRunId(run: RunSummary): string {
  return run.run_id ?? run.id ?? "";
}

function formatStarted(iso?: string): string | null {
  if (!iso) return null;
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function Dashboard() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [loadingRuns, setLoadingRuns] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const selectedTask = useMemo(
    () => runDetail?.tasks.find((t) => t.id === selectedTaskId) ?? null,
    [runDetail, selectedTaskId]
    );

  const fetchRuns = useCallback(async () => {
    try {
      setError(null);
      const data = await listRuns();
      setRuns(data);
      if (data.length > 0 && !selectedRunId) {
        setSelectedRunId(getRunId(data[0]));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load runs");
    } finally {
      setLoadingRuns(false);
    }
  }, [selectedRunId]);

  useEffect(() => {
    if (!error) return;
    const timer = setTimeout(() => setError(null), 5000);
    return () => clearTimeout(timer);
  }, [error]);

  const handleCancel = async () => {
    if (!selectedRunId) return;
    try {
      setCancelling(true);
      setError(null);
      await cancelRun(selectedRunId);
      const [updatedRuns, updatedDetail] = await Promise.all([
        listRuns(),
        getRun(selectedRunId),
      ]);
      setRuns(updatedRuns);
      setRunDetail(updatedDetail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel run");
    } finally {
      setCancelling(false);
    }
  };

  const handleDelete = async (runId: string, name: string) => {
    if (!window.confirm(`Delete "${name}"? This can't be undone.`)) return;
    try {
      setError(null);
      await deleteRun(runId);
      const remaining = runs.filter((r) => getRunId(r) !== runId);
      setRuns(remaining);
      if (runId === selectedRunId) {
        setSelectedTaskId(null);
        setRunDetail(null);
        setSelectedRunId(remaining[0] ? getRunId(remaining[0]) : null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete run");
    }
  };

  useEffect(() => {
    fetchRuns();
  }, [fetchRuns]);

  useEffect(() => {
    if (!selectedRunId) return;

    let active = true;

    async function fetchDetail() {
      try {
        const detail = await getRun(selectedRunId!);
        if (active) {
          setRunDetail(detail);
          setRuns((prev) =>
            prev.map((r) =>
              getRunId(r) === detail.run_id ? { ...r, status: detail.status } : r
            )
          );
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error ? err.message : "Failed to load run details"
          );
        }
      }
    }

    fetchDetail();

    const interval = setInterval(() => {
      if (runDetail && TERMINAL_STATUSES.has(runDetail.status.toLowerCase())) {
        return;
      }
      fetchDetail();
    }, 2000);

    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [selectedRunId, runDetail?.status]);

  const { nodes, edges } = useMemo<{ nodes: TaskNodeType[]; edges: Edge[] }>(() => {
    if (!runDetail) return { nodes: [], edges: [] };

    const taskMap = new Map(runDetail.tasks.map((t) => [t.id, t]));
    const depthCache = new Map<string, number>();

    function getDepth(taskId: string, visiting = new Set<string>()): number {
      if (depthCache.has(taskId)) return depthCache.get(taskId)!;
      if (visiting.has(taskId)) return 0;

      visiting.add(taskId);
      const task = taskMap.get(taskId);
      const deps = task?.dependencies ?? [];
      const depth =
        deps.length === 0
          ? 0
          : 1 + Math.max(...deps.map((depId) => getDepth(depId, visiting)));

      depthCache.set(taskId, depth);
      return depth;
    }

    // The API returns tasks unordered, so sort to stop rows swapping between polls
    const sorted = [...runDetail.tasks].sort((x, y) =>
      x.node_key.localeCompare(y.node_key)
    );

    const columns = new Map<number, typeof runDetail.tasks>();
    for (const task of sorted) {
      const col = getDepth(task.id);
      if (!columns.has(col)) columns.set(col, []);
      columns.get(col)!.push(task);
    }

    const parentIds = new Set(sorted.flatMap((t) => t.dependencies ?? []));
    const tallest = Math.max(0, ...[...columns.values()].map((c) => c.length));

    const computedNodes: TaskNodeType[] = [];
    for (const [col, colTasks] of columns.entries()) {
      colTasks.forEach((task, row) => {
        computedNodes.push({
          id: task.id,
          type: "task",
          // Center shorter columns against the tallest one
          position: {
            x: col * 300,
            y: (row + (tallest - colTasks.length) / 2) * 120,
          },
          selected: task.id === selectedTaskId,
          data: {
            task,
            hasInput: (task.dependencies?.length ?? 0) > 0,
            hasOutput: parentIds.has(task.id),
          },
        });
      });
    }

    const computedEdges: Edge[] = sorted.flatMap((task) =>
      (task.dependencies ?? []).map((depId) => {
        const source = taskMap.get(depId);
        const color = getStatusStyle(source?.status ?? "pending", source?.attempt).edge;
        return {
          id: `${depId}-${task.id}`,
          source: depId,
          target: task.id,
          type: "smoothstep",
          animated: task.status.toLowerCase() === "running",
          markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
          style: { stroke: color, strokeWidth: 1.5 },
        };
      })
    );

    return { nodes: computedNodes, edges: computedEdges };
  }, [runDetail, selectedTaskId]);

  return (
    <div className="flex h-[calc(100vh-55px)]">
      {/* Sidebar: Runs List */}
      <aside className="w-72 border-r border-zinc-800 flex flex-col bg-zinc-950">
        <div className="h-16 px-4 border-b border-zinc-800 flex items-center justify-between shrink-0">
          <h2 className="text-sm font-medium text-zinc-200">Runs</h2>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setShowCreateModal(true)}
              className="flex items-center gap-1 px-2 py-1 text-xs rounded-md bg-zinc-100 text-zinc-950 font-medium hover:bg-white cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              New
            </button>
            <button
              onClick={fetchRuns}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 cursor-pointer"
              title="Refresh runs"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {loadingRuns && (
            <p className="text-xs text-zinc-500 p-3">Loading runs...</p>
          )}
          {!loadingRuns && runs.length === 0 && (
            <p className="text-xs text-zinc-500 p-3">
              No runs yet. Click New to launch a pipeline run.
            </p>
          )}
          {runs.map((run) => {
            const id = getRunId(run);
            const isSelected = id === selectedRunId;
            return (
              <div key={id} className="relative">
              <button
                onClick={() => {
                  setSelectedRunId(id);
                  setSelectedTaskId(null);
                }}
                className={`w-full text-left px-3 py-2.5 rounded-lg border transition-colors cursor-pointer ${
                  isSelected
                    ? "bg-zinc-900 border-zinc-700"
                    : "border-transparent hover:bg-zinc-900/50"
                }`}
              >
                <div className="flex items-center gap-2 pr-7">
                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${getStatusStyle(run.status).dot}`}
                    title={run.status}
                  />
                  <span className="text-sm font-medium truncate text-zinc-100">
                    {run.name}
                  </span>
                </div>
                <div className="flex justify-between gap-2 text-[11px] text-zinc-500 mt-1 pl-4">
                  <span className="font-mono">{id.slice(0, 8)}</span>
                  <span className="tabular-nums">
                    {[formatStarted(run.created_at), formatDuration(run.created_at, run.finished_at)]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </div>
              </button>
              {TERMINAL_STATUSES.has(run.status.toLowerCase()) && (
                <button
                  onClick={() => handleDelete(id, run.name)}
                  className="absolute top-2 right-2 p-0.5 rounded-md border border-zinc-700 text-zinc-400 transition-colors hover:bg-red-600 hover:border-red-600 hover:text-white cursor-pointer"
                  title="Delete run"
                  aria-label={`Delete ${run.name}`}
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
              </div>
            );
          })}
        </div>
      </aside>

      {/* Main Panel: DAG Viewer */}
      <section className="flex-1 flex flex-col bg-zinc-950">
        {error && (
          <div className="mx-6 mt-3 -mb-1.5 text-xs text-red-400 bg-red-950/40 border border-red-900 rounded-lg p-3">
            {error}
          </div>
        )}

        {runDetail ? (
          <>
            <div className="h-16 px-6 border-b border-zinc-800 flex items-center justify-between shrink-0">
              <div>
                <h1 className="text-base font-semibold text-zinc-100 leading-tight">
                  {runDetail.name}
                </h1>
                <p className="text-xs text-zinc-500 mt-0.5">
                  <span className="font-mono" title={runDetail.run_id}>
                    {runDetail.run_id.slice(0, 8)}
                  </span>
                  {" · "}
                  {runDetail.tasks.filter((t) => t.status === "succeeded").length}/
                  {runDetail.tasks.length} tasks succeeded
                </p>
              </div>
              <div className="flex items-center gap-2">
                {!TERMINAL_STATUSES.has(runDetail.status.toLowerCase()) && (
                  <button
                    onClick={handleCancel}
                    disabled={cancelling}
                    className="text-xs px-2.5 py-1 rounded-md border border-red-800 bg-red-950/60 text-red-300 hover:bg-red-900/60 disabled:opacity-50 cursor-pointer"
                  >
                    {cancelling ? "Cancelling..." : "Cancel"}
                  </button>
                )}
                <span
                  className={`text-xs px-2.5 py-1 rounded-md border ${
                    getStatusStyle(runDetail.status).badge
                  }`}
                >
                  {runDetail.status}
                </span>
              </div>
            </div>

            <div className="flex-1 flex min-h-0">
              <div className="flex-1">
                <ReactFlow
                  nodes={nodes}
                  edges={edges}
                  key={runDetail.run_id}
                  nodeTypes={nodeTypes}
                  nodesConnectable={false}
                  onNodeClick={(_, node) => setSelectedTaskId(node.id)}
                  onPaneClick={() => setSelectedTaskId(null)}
                  fitView
                  fitViewOptions={{ padding: 0.15, maxZoom: 1 }}
                  proOptions={{ hideAttribution: true }}
                >
                  <Background color="#27272a" gap={20} />
                  <Controls showInteractive={false} />
                </ReactFlow>
              </div>

              {selectedTask && (
                <TaskInspector
                  task={selectedTask}
                  onClose={() => setSelectedTaskId(null)}
                />
              )}
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-sm text-zinc-500">
            Select a run from the sidebar to inspect its tasks.
          </div>
        )}
      </section>

      {showCreateModal && (
        <CreateRunModal
          onClose={() => setShowCreateModal(false)}
          onCreated={(created) => {
            setShowCreateModal(false);
            setSelectedTaskId(null);
            setSelectedRunId(created.run_id);
            fetchRuns();
          }}
        />
      )}
    </div>
  );
}