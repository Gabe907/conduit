// Conduit palette: gray, yellow, blue, green, orange, red
const STYLES = {
  pending: {
    dot: "bg-zinc-500",
    text: "text-zinc-400",
    badge: "bg-zinc-900 text-zinc-300 border-zinc-700",
    edge: "#71717a",
  },
  queued: {
    dot: "bg-yellow-400",
    text: "text-yellow-400",
    badge: "bg-yellow-950 text-yellow-300 border-yellow-700",
    edge: "#facc15",
  },
  running: {
    dot: "bg-blue-500",
    text: "text-blue-400",
    badge: "bg-blue-950 text-blue-300 border-blue-700",
    edge: "#3b82f6",
  },
  succeeded: {
    dot: "bg-emerald-500",
    text: "text-emerald-400",
    badge: "bg-emerald-950 text-emerald-300 border-emerald-700",
    edge: "#10b981",
  },
  // A queued task that has already been attempted (re-queued by the reaper)
  retrying: {
    dot: "bg-orange-500",
    text: "text-orange-400",
    badge: "bg-orange-950 text-orange-300 border-orange-700",
    edge: "#f97316",
  },
  cancelled: {
    dot: "bg-orange-500",
    text: "text-orange-400",
    badge: "bg-orange-950 text-orange-300 border-orange-700",
    edge: "#f97316",
  },
  failed: {
    dot: "bg-red-500",
    text: "text-red-400",
    badge: "bg-red-950 text-red-300 border-red-700",
    edge: "#ef4444",
  },
} as const;

export type StatusKey = keyof typeof STYLES;

export function getStatusKey(status: string, attempt = 0): StatusKey {
  const key = status.toLowerCase();
  if (key === "queued" && attempt > 0) return "retrying";
  return key in STYLES ? (key as StatusKey) : "pending";
}

export function getStatusStyle(status: string, attempt = 0) {
  return STYLES[getStatusKey(status, attempt)];
}

export function formatDuration(
  start?: string | null,
  end?: string | null
): string | null {
  if (!start || !end) return null;
  const ms = new Date(end).getTime() - new Date(start).getTime();
  if (Number.isNaN(ms) || ms < 0) return null;

  if (ms < 1000) return `${Math.round(ms)}ms`;

  const totalSeconds = Math.floor(ms / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;

  const totalMinutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  if (totalMinutes < 60) return `${totalMinutes}m ${seconds}s`;

  const totalHours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (totalHours < 24) return `${totalHours}h ${minutes}m`;

  const days = Math.floor(totalHours / 24);
  const hours = totalHours % 24;
  return `${days}d ${hours}h`;
}