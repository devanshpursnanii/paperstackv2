import type { ChatResponse, EvalRow, LlmMetricRow, PaperResult, RagConfig, SearchMode } from "@/types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export class APIError extends Error {
  status: number;
  details?: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.name = "APIError";
    this.status = status;
    this.details = details;
  }
}

async function request<T>(
  path: string,
  token: string,
  options: RequestInit = {},
  timeoutMs = 120000,
): Promise<T> {
  if (!token?.trim()) {
    throw new APIError(401, "Missing Authorization bearer token");
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
      signal: controller.signal,
    });

    const text = await response.text();
    const data = text ? (() => {
      try {
        return JSON.parse(text);
      } catch {
        return text;
      }
    })() : null;

    if (!response.ok) {
      const message =
        typeof data === "object" && data && "message" in data
          ? String((data as Record<string, unknown>).message)
          : response.statusText || "Request failed";
      throw new APIError(response.status, message, data);
    }

    return data as T;
  } finally {
    clearTimeout(timeout);
  }
}

export async function health() {
  const response = await fetch(`${API_BASE_URL}/health`);
  return response.json();
}

export async function searchPapers(
  token: string,
  query: string,
  searchMode: SearchMode = "all",
): Promise<PaperResult[]> {
  return request<PaperResult[]>("/search", token, {
    method: "POST",
    body: JSON.stringify({ query, search_mode: searchMode }),
  });
}

export async function ingestPapers(
  token: string,
  payload: {
    pdf_urls: string[];
    rag_config: RagConfig;
    query: string;
    papers: PaperResult[];
  },
): Promise<{ job_id: string; status: string; session_id: string }> {
  return request("/ingest", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function enqueueChat(
  token: string,
  payload: { session_id: string; query: string; message_history: Array<{ role: string; content: string }> },
): Promise<{ job_id: string; status: string }> {
  return request("/chat", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getJobStatus(
  token: string,
  jobId: string,
  sessionId?: string,
): Promise<{ status: string; result?: unknown }> {
  const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request(`/job/${jobId}${qs}`, token, { method: "GET" }, 30000);
}

export async function getMetrics(token: string, sessionId: string): Promise<LlmMetricRow[]> {
  const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request(`/metrics${qs}`, token, { method: "GET" });
}

export async function getEvals(token: string, sessionId: string): Promise<EvalRow[]> {
  return request(`/evals/${sessionId}`, token, { method: "GET" });
}
