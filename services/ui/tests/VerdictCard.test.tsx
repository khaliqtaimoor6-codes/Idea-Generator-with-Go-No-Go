import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VerdictCard } from "../src/components/VerdictCard";
import { verdict } from "./helpers";

afterEach(cleanup);

describe("VerdictCard (U6, U7, U8, U10)", () => {
  it("shows verdict, gates, six scores with evidence, weights, confidence and stability", () => {
    render(<VerdictCard verdict={verdict()} />);
    expect(screen.getByTestId("verdict").textContent).toBe("GO");
    expect(screen.getByText("STABLE")).toBeTruthy();
    expect(screen.getByText("70.5")).toBeTruthy();
    expect(screen.getByText("74%")).toBeTruthy();
    for (const d of ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]) {
      expect(screen.getByTestId(`row-${d}`)).toBeTruthy();
    }
    expect(screen.getByText("card_0#c0")).toBeTruthy();
    expect(screen.getByTestId("row-feasibility").textContent).toContain("25");
    expect(screen.getByText("duplicate: pass")).toBeTruthy();
    expect(screen.queryByText(/What would make this GO/)).toBeNull();
  });

  it("explains INSUFFICIENT EVIDENCE without guessing", () => {
    render(<VerdictCard verdict={verdict({
      verdict: "INSUFFICIENT_EVIDENCE", score: null, gates: { evidence: "fail" },
      reasons: ["Evidence gate: 1 sources on 1 platforms; need 3+ sources on 2+ platforms."],
    })} />);
    expect(screen.getByTestId("verdict").textContent).toBe("INSUFFICIENT EVIDENCE");
    expect(screen.getByRole("alert").textContent).toContain("What is missing");
    expect(screen.getByText(/1 sources on 1 platforms/)).toBeTruthy();
    expect(screen.queryByText("STABLE")).toBeNull();
    expect(screen.getByText("evidence: fail")).toBeTruthy();
  });

  it("shows what flips a borderline verdict and applies a what-if as the next version", () => {
    const apply = vi.fn();
    render(<VerdictCard onApplyWhatIf={apply} verdict={verdict({
      stability: "BORDERLINE", sensitivity: { flips: [{ change: "weight feasibility -20%", verdict: "PIVOT" }] },
      what_would_make_go: [{ change: "Raise competition from 2 to 3", dimension: "competition",
        new_score_value: 3, new_score: 73.5, new_verdict: "GO" }],
    })} />);
    expect(screen.getByText(/weight feasibility -20% → PIVOT/)).toBeTruthy();
    fireEvent.click(screen.getByText("Apply as version 2"));
    expect(apply).toHaveBeenCalledWith("Raise competition from 2 to 3");
  });

  it("marks abstained scores and reports the challenge outcome", async () => {
    const v = verdict();
    v.scores[1] = { ...v.scores[1], evidence_ids: [], confidence: 0 };
    const onChallenge = vi.fn(async () => "Removed: not supported, score lowered");
    render(<VerdictCard verdict={v} onChallenge={onChallenge} />);
    expect(screen.getByTestId("row-competition").textContent).toContain("abstained");
    fireEvent.click(screen.getAllByText("Challenge")[0]);
    await waitFor(() => expect(screen.getByText("Removed: not supported, score lowered")).toBeTruthy());
    expect(onChallenge).toHaveBeenCalledWith(expect.objectContaining({ dimension: "demand_pain" }));
  });

  it("links evidence to its source, but never renders an unsafe URL as a link", () => {
    const ev = (url: string) => ({ source: "hackernews", url, quote: "q" });
    render(<VerdictCard verdict={verdict()} evidence={{
      "card_0#c0": ev("https://news.ycombinator.com/item?id=1"), "card_1#c0": ev("javascript:alert(1)") }} />);
    expect(screen.getByText("card_0#c0").closest("a")!.getAttribute("href")).toContain("ycombinator");
    expect(screen.getByText("card_1#c0").closest("a")).toBeNull();
  });

  it("shows unscored dimensions and unchecked gates as such, not as 0 or pass", () => {
    const v = verdict({ verdict: "INSUFFICIENT_EVIDENCE", score: null, gates: { evidence: "pass" } });
    v.scores = v.scores.map((s) => ({ ...s, score: 0, confidence: 0, evidence_ids: [] }));
    render(<VerdictCard verdict={v} onChallenge={async () => ""} />);
    expect(screen.getByText("feasibility: not checked")).toBeTruthy();
    expect(screen.queryByText("0.0")).toBeNull();
    expect(screen.queryByText("Challenge")).toBeNull();
  });
});
