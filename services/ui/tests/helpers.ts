import { vi } from "vitest";
import type { Verdict } from "../src/types";

export type Route = (url: string, init: RequestInit) => { status?: number; body?: unknown } | undefined;

/** Fake gateway: records calls and answers by route. */
export function mockFetch(route: Route) {
  const calls: { url: string; method: string; body: unknown; auth: string | null }[] = [];
  const fn = vi.fn(async (url: string, init: RequestInit = {}) => {
    const headers = (init.headers ?? {}) as Record<string, string>;
    calls.push({
      url, method: init.method ?? "GET", body: init.body ? JSON.parse(String(init.body)) : undefined,
      auth: headers.Authorization ?? null,
    });
    const r = route(url, init) ?? { status: 404, body: { detail: "not found" } };
    return new Response(JSON.stringify(r.body ?? {}), { status: r.status ?? 200 });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

const dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"];

export function verdict(over: Partial<Verdict> = {}): Verdict {
  return {
    idea_id: "idea_1", version: 1, run_id: "run_1", verdict: "GO", stability: "STABLE", score: 70.5,
    confidence: 0.74, gates: { evidence: "pass", feasibility: "pass", risk: "pass", duplicate: "pass" },
    reasons: [], weights: { demand_pain: 15, competition: 15, differentiation: 15, feasibility: 25, risk: 10, learning: 20 },
    scores: dims.map((d, i) => ({ dimension: d, score: 3 + i * 0.25, confidence: 0.7,
      evidence_ids: [`card_${i}#c0`], reason: `reason ${d}` })),
    weakest_dimension: "competition", what_would_make_go: [], sensitivity: { runs: 14, flipped: 0, flips: [] },
    ...over,
  };
}
