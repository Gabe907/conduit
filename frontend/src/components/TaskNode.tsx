import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import type { Task } from "../api/client";
import { formatDuration, getStatusKey, getStatusStyle } from "../status";

export type TaskNodeType = Node<
  { task: Task; hasInput: boolean; hasOutput: boolean },
  "task"
>;

export function TaskNode({ data, selected }: NodeProps<TaskNodeType>) {
  const { task, hasInput, hasOutput } = data;
  const style = getStatusStyle(task.status, task.attempt);
  const duration = formatDuration(task.started_at, task.finished_at);

  return (
    <div
      className={`relative w-56 rounded-lg border bg-zinc-900 py-2.5 pl-4 pr-3 text-left ${
        selected ? "border-zinc-300" : "border-zinc-800"
      }`}
    >
      <span className={`absolute inset-y-0 left-0 w-1 rounded-l-lg ${style.dot}`} />
      {hasInput && (
        <Handle type="target" position={Position.Left} className="!opacity-0" />
      )}
      <div className="flex justify-between gap-2 text-sm">
        <span className="truncate font-medium text-zinc-100">{task.node_key}</span>
        <span className="shrink-0 tabular-nums text-xs text-zinc-500">
          {duration ?? "–"}
        </span>
      </div>
      <div className="mt-1 flex justify-between gap-2 text-xs">
        <span className="truncate font-mono text-zinc-500">{task.job_type}</span>
        <span className={`shrink-0 ${style.text}`}>
          {getStatusKey(task.status, task.attempt)}
          {(task.attempt ?? 0) > 1 && ` · try ${task.attempt}`}
        </span>
      </div>
      {hasOutput && (
        <Handle type="source" position={Position.Right} className="!opacity-0" />
      )}
    </div>
  );
}
