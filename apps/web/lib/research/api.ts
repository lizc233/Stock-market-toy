const API_BASE = process.env.NEXT_PUBLIC_RESEARCH_API_URL ?? "http://127.0.0.1:8420";

export class ResearchApiError extends Error {
  constructor(message: string, public status: number, public code?: string, public runId?: string) { super(message); }
}

export async function researchApi<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}/api/research${path}`, { ...options, cache: "no-store", signal: options.signal ?? AbortSignal.timeout(30000) });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    const message = typeof detail === "string" ? detail : detail?.message ?? `请求失败：${response.status}`;
    const attempts = Array.isArray(detail?.attempts)
      ? detail.attempts.map((attempt: { source: string; status: string; error?: string }) => `${attempt.source}: ${attempt.error ?? attempt.status}`).join("；") : "";
    throw new ResearchApiError(`${message}${attempts ? `；${attempts}` : ""}`, response.status, detail?.code, detail?.run_id);
  }
  return payload as T;
}
