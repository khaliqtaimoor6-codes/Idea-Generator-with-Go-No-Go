import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../api";
import type { RunEvent, RunStatus } from "../types";

interface Props {
  runId: string;
  onFinished: (status: RunStatus) => void;
  /** injectable for tests */
  openStream?: (url: string) => EventSource;
}

const DONE = ["done", "failed", "cancelled", "rejected"];

function describe(e: RunEvent): string {
  switch (e.type) {
    case "tool_call": return `${e.agent} → ${e.tool}${e.attempt ? ` (retry ${e.attempt})` : ""}`;
    case "step": return `step ${e.name}: ${e.status}`;
    case "state": return `→ ${e.to}`;
    case "waiting_user": return "waiting for you";
    case "verdict": return `verdict: ${e.verdict}`;
    case "debate": return `debate round ${e.round}: ${e.accepted} objections accepted, ${e.dropped} ideas dropped`;
    default: return e.type;
  }
}

/** U3/U4/U5: live agent activity, spend, clarifying question and approval prompt. */
export function RunView({ runId, onFinished, openStream }: Props) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const finished = useRef(false);

  async function refresh() {
    try {
      const s = await api.run(runId);
      setStatus(s);
      if (DONE.includes(s.state) && !finished.current) {
        finished.current = true;
        onFinished(s);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    const es = (openStream ?? ((u) => new EventSource(u)))(api.eventsUrl(runId));
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data) as RunEvent;
      setEvents((xs) => [...xs, ev]);
      if (["waiting_user", "finished", "verdict"].includes(ev.type)) void refresh();
    };
    // If the stream drops, poll until the run is done so the page never sticks on "running".
    let poll: ReturnType<typeof setInterval> | undefined;
    es.onerror = () => {
      es.close();
      void refresh();
      poll ??= setInterval(() => {
        if (finished.current) clearInterval(poll);
        else void refresh();
      }, 5000);
    };
    void refresh();
    return () => {
      es.close();
      if (poll) clearInterval(poll);
    };
  }, [runId]);

  const pending = status?.pending;
  const spend = events.length ? events[events.length - 1].budget?.cost_usd ?? 0 : status?.budget.cost_usd ?? 0;
  const current = [...events].reverse().find((e) => e.type === "tool_call");

  async function send(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section class="card" aria-label="Run progress">
      <header class="row">
        <strong>Run {runId}</strong>
        <span class="badge">{status?.state ?? "starting"}</span>
        <span class="muted" data-testid="spend">spent ${spend.toFixed(4)}</span>
      </header>
      {current && !DONE.includes(status?.state ?? "") && (
        <p data-testid="current">Running: {current.agent} · {current.tool}</p>
      )}

      {pending?.kind === "question" && (
        <form class="prompt" onSubmit={(e) => { e.preventDefault(); void send(() => api.answer(runId, answer)); }}>
          <label>{pending.question}
            <input value={answer} maxLength={2000} required onInput={(e) => setAnswer(e.currentTarget.value)} />
          </label>
          <button type="submit">Send answer</button>
        </form>
      )}

      {pending?.kind === "approval" && (
        <div class="prompt" role="alertdialog" aria-label="Approve spending">
          <p>
            <strong>{pending.action}</strong> would cost about ${pending.estimated_cost_usd?.toFixed(3)} and go
            over your budget of ${status?.budget.max_cost_usd.toFixed(3)}.
          </p>
          <button type="button" onClick={() => send(() => api.approve(runId, true))}>Approve</button>
          <button type="button" class="secondary" onClick={() => send(() => api.approve(runId, false))}>Decline</button>
        </div>
      )}

      {error && <p class="error" role="alert">{error}</p>}
      {status?.error && <p class="error">Run ended: {status.error}</p>}

      <details open={!DONE.includes(status?.state ?? "")}>
        <summary>Agent activity ({events.length})</summary>
        <ol class="log">{events.map((e) => <li key={e.seq}>{describe(e)}</li>)}</ol>
      </details>
    </section>
  );
}
