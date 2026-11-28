import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { session } from "../src/api";
import { RunView } from "../src/components/RunView";
import { mockFetch } from "./helpers";

class FakeStream {
  onmessage: ((m: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {}
  push(data: object) {
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent);
  }
  close() {
    this.closed = true;
  }
}

let state: Record<string, unknown>;
let stream: FakeStream;
const open = (url: string) => (stream = new FakeStream(url)) as unknown as EventSource;

beforeEach(() => {
  session.set("tok");
  window.APP_CONFIG = { apiBase: "/api" };
  state = { run_id: "run_1", kind: "validate", state: "running", pending: null, result: null, error: null,
    budget: { cost_usd: 0, max_cost_usd: 0.05, steps: 1 } };
});
afterEach(cleanup);

describe("RunView (U3, U4, U5)", () => {
  it("shows the running agent, its tool call and the spend as events arrive", async () => {
    const calls = mockFetch((url) => (url.endsWith("/runs/run_1") ? { body: state } : undefined));
    render(<RunView runId="run_1" onFinished={() => undefined} openStream={open} />);
    expect(stream.url).toBe("/api/runs/run_1/events?token=tok");
    stream.push({ seq: 0, type: "tool_call", agent: "risk_scorer", tool: "score", budget: { cost_usd: 0.0012 } });
    await waitFor(() => expect(screen.getByTestId("current").textContent).toContain("risk_scorer · score"));
    expect(screen.getByTestId("spend").textContent).toBe("spent $0.0012");
    expect(calls.length).toBeGreaterThan(0);
  });

  it("states the cost and waits for approval before going over budget", async () => {
    state = { ...state, state: "waiting_user",
      pending: { kind: "approval", action: "deep_search", estimated_cost_usd: 0.02 } };
    const calls = mockFetch((url) => (url.endsWith("/approve") ? { body: { ok: true } } : { body: state }));
    render(<RunView runId="run_1" onFinished={() => undefined} openStream={open} />);
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog.textContent).toContain("deep_search would cost about $0.020");
    fireEvent.click(screen.getByText("Decline"));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/approve"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/approve"))!.body).toEqual({ approved: false });
  });

  it("asks the clarifying question and sends the answer", async () => {
    state = { ...state, state: "waiting_user", pending: { kind: "question", question: "Who is the target user?" } };
    const calls = mockFetch((url) => (url.endsWith("/answer") ? { body: { ok: true } } : { body: state }));
    render(<RunView runId="run_1" onFinished={() => undefined} openStream={open} />);
    const input = await screen.findByLabelText(/Who is the target user/);
    fireEvent.input(input, { target: { value: "first-year students" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/answer"))?.body).toEqual({ text: "first-year students" }));
  });

  it("reports the finished run once and closes the stream on unmount", async () => {
    state = { ...state, state: "done", result: { verdict: "GO" } };
    mockFetch(() => ({ body: state }));
    const done = vi.fn();
    const { unmount } = render(<RunView runId="run_1" onFinished={done} openStream={open} />);
    stream.push({ seq: 0, type: "finished" });
    await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    unmount();
    expect(stream.closed).toBe(true);
  });
});
