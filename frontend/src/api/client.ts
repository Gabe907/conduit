const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const TOKEN_KEY = "conduit_access_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface User {
  id: string;
  email: string;
  org_id?: string;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  // Only set JSON content-type if we aren't sending form data
  if (
    options.body &&
    !(options.body instanceof URLSearchParams) &&
    !(options.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    if (response.status === 401) {
      clearToken();
    }
    let message = `Request failed (${response.status})`;
    try {
      const errorData = await response.json();
      if (typeof errorData.detail === "string") {
        message = errorData.detail;
      }
    } catch {
      // Response body wasn't JSON
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export async function login(email: string, password: string): Promise<TokenResponse> {
  // FastAPI's OAuth2PasswordRequestForm expects form-encoded data with "username"
  const formData = new URLSearchParams();
  formData.append("username", email);
  formData.append("password", password);

  const data = await apiFetch<TokenResponse>("/auth/login", {
    method: "POST",
    body: formData,
  });

  setToken(data.access_token);
  return data;
}

export async function getMe(): Promise<User> {
  return apiFetch<User>("/auth/me");
}

export async function register(
  email: string,
  password: string,
  orgName: string
): Promise<User> {
  return apiFetch<User>("/auth/register", {
    method: "POST",
    body: JSON.stringify({
      email,
      password,
      org_name: orgName,
    }),
  });
}

export interface Task {
  id: string;
  node_key: string;
  job_type: string;
  status: string;
  dependencies?: string[];
  attempt?: number;
  max_retries?: number;
  worker_id?: string | null;
  error_message?: string | null;
  params?: Record<string, unknown>;
  input_dataset_id?: string | null;
  output_dataset_id?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface RunDetail {
  run_id: string;
  name: string;
  status: string;
  tasks: Task[];
}

export interface RunSummary {
  run_id?: string;
  id?: string;
  name: string;
  status: string;
  created_at?: string;
  finished_at?: string | null;
}

export interface CreateRunTaskInput {
  key: string;
  job_type: string;
  depends_on: string[];
  params?: Record<string, unknown>;
  input_dataset_id?: string | null;
}

export interface CreateRunRequest {
  name: string;
  tasks: CreateRunTaskInput[];
}

export async function createRun(payload: CreateRunRequest): Promise<RunDetail> {
  return apiFetch<RunDetail>("/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function listRuns(): Promise<RunSummary[]> {
  return apiFetch<RunSummary[]>("/runs");
}

export async function getRun(runId: string): Promise<RunDetail> {
  return apiFetch<RunDetail>(`/runs/${runId}`);
}

export async function cancelRun(runId: string): Promise<{
  run_id: string;
  status: string;
  finished_at: string;
}> {
  return apiFetch(`/runs/${runId}/cancel`, {
    method: "POST",
  });
}

export async function deleteRun(runId: string): Promise<void> {
  return apiFetch(`/runs/${runId}`, {
    method: "DELETE",
  });
}