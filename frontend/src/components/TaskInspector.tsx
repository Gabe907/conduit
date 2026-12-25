import { X } from "lucide-react";
import type { Task } from "../api/client";
import { getStatusKey, getStatusStyle } from "../status";

interface TaskInspectorProps {
  task: Task;
  onClose: () => void;
}

function formatTime(iso?: string | null): string {
  if (!iso) return "-";
  return new Date(iso).toLocaleTimeString();
}

export function TaskInspector({ task, onClose }: TaskInspectorProps) {
  return (
    <aside className="w-80 border-l border-zinc-800 bg-zinc-950 flex flex-col overflow-y-auto">
      <div className="px-4 py-3 border-b border-zinc-800 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-zinc-100">{task.node_key}</h3>
          <p className="text-xs text-zinc-400">{task.job_type}</p>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="p-4 space-y-4 text-xs">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <span className="text-zinc-500 block">Status</span>
            <span
              className={`font-medium ${getStatusStyle(task.status, task.attempt).text}`}
            >
              {getStatusKey(task.status, task.attempt)}
            </span>
          </div>
          <div>
            <span className="text-zinc-500 block">Attempts</span>
            <span className="text-zinc-100">
              {task.attempt ?? 0} / {task.max_retries ?? 3}
            </span>
          </div>
          <div>
            <span className="text-zinc-500 block">Started</span>
            <span className="text-zinc-200">{formatTime(task.started_at)}</span>
          </div>
          <div>
            <span className="text-zinc-500 block">Finished</span>
            <span className="text-zinc-200">{formatTime(task.finished_at)}</span>
          </div>
        </div>

        <div>
          <span className="text-zinc-500 block mb-1">Task ID</span>
          <code className="block bg-zinc-900 border border-zinc-800 rounded p-2 font-mono text-[11px] text-zinc-300 break-all">
            {task.id}
          </code>
        </div>

        {task.worker_id && (
          <div>
            <span className="text-zinc-500 block mb-1">Worker ID</span>
            <code className="block bg-zinc-900 border border-zinc-800 rounded p-2 font-mono text-[11px] text-zinc-300 break-all">
              {task.worker_id}
            </code>
          </div>
        )}

        {(task.input_dataset_id || task.output_dataset_id) && (
          <div className="space-y-2">
            {task.input_dataset_id && (
              <div>
                <span className="text-zinc-500 block mb-1">Input Dataset</span>
                <code className="block bg-zinc-900 border border-zinc-800 rounded p-2 font-mono text-[11px] text-zinc-300 break-all">
                  {task.input_dataset_id}
                </code>
              </div>
            )}
            {task.output_dataset_id && (
              <div>
                <span className="text-zinc-500 block mb-1">Output Dataset</span>
                <code className="block bg-zinc-900 border border-zinc-800 rounded p-2 font-mono text-[11px] text-zinc-300 break-all">
                  {task.output_dataset_id}
                </code>
              </div>
            )}
          </div>
        )}

        {task.error_message && (
          <div>
            <span className="text-red-400 block mb-1 font-medium">Error</span>
            <pre className="bg-red-950/40 border border-red-900 rounded p-2.5 text-[11px] text-red-300 whitespace-pre-wrap break-words font-mono">
              {task.error_message}
            </pre>
          </div>
        )}

        <div>
          <span className="text-zinc-500 block mb-1">Params</span>
          <pre className="bg-zinc-900 border border-zinc-800 rounded p-2.5 text-[11px] text-zinc-300 overflow-x-auto font-mono">
            {JSON.stringify(task.params ?? {}, null, 2)}
          </pre>
        </div>
      </div>
    </aside>
  );
}