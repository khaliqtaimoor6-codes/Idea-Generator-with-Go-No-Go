// The only module that talks to the backend. Everything goes through the gateway (M1).
import type { Idea, Profile, RunStatus, Verdict } from "./types";

declare global {
  interface Window {
    APP_CONFIG?: { apiBase?: string };
  }
}

export function apiBase(): string {
  return (window.APP_CONFIG?.apiBase ?? "/api").replace(/\/$/, "");
}

const TOKEN_KEY = "iv.token";

export const session = {
  get token(): string | null {
    try {
      return sessionStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  },
  set(token: string | null) {
    try {
      if (token) sessionStorage.setItem(TOKEN_KEY, token);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch {
      /* storage blocked: the user simply logs in again */
    }
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  const res = await fetch(apiBase() + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401) session.set(null);
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    const msg = Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : detail;
    throw new ApiError(res.status, msg || `Request failed (${res.status})`);
  }
  return data as T;
}

export const api = {
  register: (email: string, password: string) =>
    call<{ access_token: string }>("POST", "/auth/register", { email, password }),
  login: (email: string, password: string) =>
    call<{ access_token: string }>("POST", "/auth/login", { email, password }),
  getProfile: () => call<Profile>("GET", "/profile"),
  saveProfile: (p: Profile) => call<Profile>("PUT", "/profile", p),
  validate: (title: string, idea_text: string) =>
    call<{ run_id: string; idea_id: string }>("POST", "/validate", { title, idea_text }),
  discover: (wish: string) => call<{ run_id: string }>("POST", "/discover", { wish }),
  run: (id: string) => call<RunStatus>("GET", `/runs/${id}`),
  answer: (id: string, text: string) => call("POST", `/runs/${id}/answer`, { text }),
  approve: (id: string, approved: boolean) => call("POST", `/runs/${id}/approve`, { approved }),
  challenge: (ideaId: string, runId: string, dimension: string, claim: string, evidence_ids: string[]) =>
    call<{ outcome: "defended" | "removed"; verdict: Verdict }>("POST", `/ideas/${ideaId}/challenge`, {
      run_id: runId, dimension, claim, evidence_ids,
    }),
  whatif: (ideaId: string, runId: string, change: string) =>
    call<{ run_id: string; version: number }>("POST", `/ideas/${ideaId}/whatif`, { run_id: runId, change }),
  ideas: () => call<Idea[]>("GET", "/ideas"),
  versions: (ideaId: string) => call<{ version: number; text: string; change: string | null }[]>(
    "GET", `/ideas/${ideaId}/versions`),
  compare: (a: string, b: string) =>
    call<Record<string, { verdict: string; score: number | null; scores: Record<string, number> }>>(
      "GET", `/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
  eventsUrl: (id: string) => `${apiBase()}/runs/${id}/events?token=${encodeURIComponent(session.token ?? "")}`,
};
