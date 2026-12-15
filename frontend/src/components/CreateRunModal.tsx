import { useState, type SyntheticEvent } from "react";
import { X } from "lucide-react";
import { createRun, type CreateRunTaskInput, type RunDetail } from "../api/client";

interface CreateRunModalProps {
  onClose: () => void;
  onCreated: (run: RunDetail) => void;
}

const DIAMOND_PRESET: CreateRunTaskInput[] = [
  { key: "clean", job_type: "clean_csv", depends_on: [], params: {} },
  { key: "sim_a", job_type: "monte_carlo", depends_on: ["clean"], params: { iterations: 1000 } },
  { key: "sim_b", job_type: "monte_carlo", depends_on: ["clean"], params: { iterations: 1000 } },
  { key: "merge", job_type: "aggregate", depends_on: ["sim_a", "sim_b"], params: {} },
];

export function CreateRunModal({ onClose, onCreated }: CreateRunModalProps) {
  const [name, setName] = useState("diamond-dag-demo");
  const [tasksJson, setTasksJson] = useState(JSON.stringify(DIAMOND_PRESET, null, 2));
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  function loadPreset() {
    setName("diamond-dag-demo");
    setTasksJson(JSON.stringify(DIAMOND_PRESET, null, 2));
    setError(null);
  }

  async function handleSubmit(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);

    let parsedTasks: CreateRunTaskInput[];
    try {
      parsedTasks = JSON.parse(tasksJson);
      if (!Array.isArray(parsedTasks) || parsedTasks.length === 0) {
        throw new Error("Tasks must be a non-empty JSON array.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid JSON");
      return;
    }

    setSubmitting(true);
    try {
      const created = await createRun({ name: name.trim(), tasks: parsedTasks });
      onCreated(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create run");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
      <div className="w-full max-w-xl bg-zinc-900 border border-zinc-800 rounded-xl shadow-xl">
        <div className="px-5 py-4 border-b border-zinc-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-zinc-100">Submit Pipeline Run</h2>
          <button
            onClick={onClose}
            className="text-zinc-400 hover:text-zinc-100 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-zinc-400 mb-1">
              Run Name
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-lg bg-zinc-950 border border-zinc-800 px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-zinc-500"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-medium text-zinc-400">
                Tasks (JSON)
              </label>
              <button
                type="button"
                onClick={loadPreset}
                className="text-xs text-zinc-300 hover:text-white underline cursor-pointer"
              >
                Load Diamond Preset
              </button>
            </div>
            <textarea
              rows={12}
              value={tasksJson}
              onChange={(e) => setTasksJson(e.target.value)}
              spellCheck={false}
              className="w-full rounded-lg bg-zinc-950 border border-zinc-800 p-3 text-xs font-mono text-zinc-200 focus:outline-none focus:border-zinc-500"
            />
          </div>

          {error && (
            <div className="text-xs text-red-400 bg-red-950/40 border border-red-900 rounded-lg p-2.5">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-2 text-xs rounded-lg border border-zinc-700 text-zinc-300 hover:bg-zinc-800 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 text-xs font-medium rounded-lg bg-zinc-100 text-zinc-950 hover:bg-white disabled:opacity-50 cursor-pointer"
            >
              {submitting ? "Submitting..." : "Launch Run"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}