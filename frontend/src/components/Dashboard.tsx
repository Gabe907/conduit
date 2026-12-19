import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MarkerType,
  Position,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Plus, RefreshCw } from "lucide-react";
import {
  cancelRun,
  getRun,
  listRuns,
  type RunDetail,
  type RunSummary,
} from "../api/client";
import { CreateRunModal } from "./CreateRunModal";
import { TaskInspector } from "./TaskInspector";

const TERMINAL_STATUSES = new Set([
  "completed",
  "succeeded",
  "failed",
  "canceled",
  "cancelled",
]);

function getStatusClasses(status: string): string {
  switch (status.toLowerCase()) {
    case "completed":
    case "succeeded":
      return "bg-emerald-950 text-emerald-300 border-emerald-700";
    case "running":
      return "bg-blue-950 text-blue-300 border-blue-700";
    case "failed":
      return "bg-red-950 text-red-300 border-red-700";
    default:
      return "bg-zinc-900 text-zinc-300 border-zinc-700";
  }
}

function getRunId(run: RunSummary): string {
  return run.run_id ?? run.id ?? "";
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

  const { nodes, edges } = useMemo<{ nodes: Node[]; edges: Edge[] }>(() => {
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

    const columns = new Map<number, typeof runDetail.tasks>();
    for (const task of runDetail.tasks) {
      const col = getDepth(task.id);
      if (!columns.has(col)) columns.set(col, []);
      columns.get(col)!.push(task);
    }

    const computedNodes: Node[] = [];
    for (const [col, colTasks] of columns.entries()) {
      colTasks.forEach((task, row) => {
        const isSelected = task.id === selectedTaskId;
        computedNodes.push({
          id: task.id,
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
          position: { x: col * 280 + 40, y: row * 140 + 40 },
          data: {
            label: (
              <div className="text-left">
                <div className="font-semibold text-xs text-zinc-100">
                  {task.node_key}
                </div>
                <div className="text-[11px] text-zinc-400 mt-0.5">
                  {task.job_type}
                </div>
                <div className="text-[10px] uppercase tracking-wider mt-1.5 opacity-80">
                  {task.status}
                </div>
              </div>
            ),
          },
          className: `rounded-lg border px-3 py-2 w-48 shadow-sm transition-all ${getStatusClasses(
            task.status
          )} ${isSelected ? "ring-2 ring-zinc-100 ring-offset-2 ring-offset-zinc-950" : ""}`,
        });
      });
    }

    const computedEdges: Edge[] = runDetail.tasks.flatMap((task) =>
      (task.dependencies ?? []).map((depId) => ({
        id: `${depId}-${task.id}`,
        source: depId,
        target: task.id,
        animated: task.status.toLowerCase() === "running",
        markerEnd: { type: MarkerType.ArrowClosed, color: "#71717a" },
        style: { stroke: "#71717a", strokeWidth: 2 },
      }))
    );

    return { nodes: computedNodes, edges: computedEdges };
  }, [runDetail, selectedTaskId]);

  return (
    <div className="flex h-[calc(100vh-53px)]">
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
              <button
                key={id}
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
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium truncate text-zinc-100">
                    {run.name}
                  </span>
                  <span
                    className={`text-[10px] px-1.5 py-0.5 rounded border ${getStatusClasses(
                      run.status
                    )}`}
                  >
                    {run.status}
                  </span>
                </div>
                <div className="text-[11px] text-zinc-500 font-mono truncate mt-1">
                  {id}
                </div>
              </button>
            );
          })}
        </div>
      </aside>

      {/* Main Panel: DAG Viewer */}
      <section className="flex-1 flex flex-col bg-zinc-950">
        {error && (
          <div className="m-4 text-xs text-red-400 bg-red-950/40 border border-red-900 rounded-lg p-3">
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
                <p className="text-xs text-zinc-500 font-mono mt-0.5">
                  {runDetail.run_id}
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
                  className={`text-xs px-2.5 py-1 rounded-md border ${getStatusClasses(
                    runDetail.status
                  )}`}
                >
                  {runDetail.status}
                </span>
              </div>
            </div>

            {error && (
              <div className="mx-6 mt-3 text-xs text-red-400 bg-red-950/40 border border-red-900 rounded-lg px-3 py-2">
                {error}
              </div>
            )}

            <div className="flex-1 flex min-h-0">
              <div className="flex-1">
                <ReactFlow
                  nodes={nodes}
                  edges={edges}
                  onNodeClick={(_, node) => setSelectedTaskId(node.id)}
                  onPaneClick={() => setSelectedTaskId(null)}
                  fitView
                  fitViewOptions={{ padding: 0.2 }}
                  proOptions={{ hideAttribution: true }}
                >
                  <Background color="#27272a" gap={20} />
                  <Controls className="[&>button]:bg-zinc-900 [&>button]:border-zinc-800 [&>button]:text-zinc-300 [&>button:hover]:bg-zinc-800" />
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