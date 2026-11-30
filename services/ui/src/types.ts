export type Goal = "startup" | "portfolio" | "course_project";

export interface Profile {
  skills: string[];
  interests: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: "laptop" | "free_gpu" | "paid";
  goal: Goal;
  version?: number;
}

export interface DimensionScore {
  dimension: string;
  score: number;
  confidence: number;
  evidence_ids: string[];
  reason: string;
}

export interface WhatIf {
  change: string;
  dimension: string;
  new_score_value: number;
  new_score: number;
  new_verdict: string;
}

export interface Verdict {
  idea_id: string;
  version: number;
  run_id: string;
  verdict: "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";
  stability: "STABLE" | "BORDERLINE";
  score: number | null;
  confidence: number;
  gates: Record<string, "pass" | "fail">;
  reasons: string[];
  weights: Record<string, number>;
  scores: DimensionScore[];
  weakest_dimension: string | null;
  what_would_make_go: WhatIf[];
  sensitivity: { runs?: number; flipped?: number; flips?: { change: string; verdict: string }[] };
}

export interface Pending {
  kind: "question" | "approval";
  question?: string;
  action?: string;
  estimated_cost_usd?: number;
}

export type Evidence = Record<string, { source: string; url: string; quote: string }>;

export interface RunStatus {
  evidence?: Evidence;
  run_id: string;
  kind: "validate" | "discover";
  state: string;
  pending: Pending | null;
  budget: { cost_usd: number; max_cost_usd: number; steps: number };
  result: unknown;
  error: string | null;
}

export interface RunEvent {
  seq: number;
  type: string;
  agent?: string;
  tool?: string;
  name?: string;
  status?: string;
  to?: string;
  budget?: { cost_usd: number };
  [k: string]: unknown;
}

export interface DiscoverIdea {
  title: string;
  text: string;
  idea_id: string;
  verdict: Verdict | null;
}

export interface Idea {
  id: string;
  title: string;
  source: string;
  latest_version: number;
  latest_verdict: string | null;
}

export const DIMENSION_LABELS: Record<string, string> = {
  demand_pain: "Demand & pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility for you",
  risk: "Risk",
  learning: "Learning & portfolio",
};
