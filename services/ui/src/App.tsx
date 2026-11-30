import { useState } from "preact/hooks";
import { api, session } from "./api";
import { History } from "./components/History";
import { AuthForm, DiscoverForm, ProfileForm, ValidateForm } from "./components/Forms";
import { RunView } from "./components/RunView";
import { VerdictCard } from "./components/VerdictCard";
import type { DiscoverIdea, DimensionScore, Evidence, RunStatus, Verdict } from "./types";

type Tab = "validate" | "discover" | "history" | "profile";

interface Active {
  runId: string;
  ideaId?: string;
}

export function App() {
  const [authed, setAuthed] = useState(Boolean(session.token));
  const [tab, setTab] = useState<Tab>("validate");
  const [active, setActive] = useState<Active | null>(null);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [evidence, setEvidence] = useState<Evidence>({});
  const [ideas, setIdeas] = useState<DiscoverIdea[] | null>(null);

  if (!authed) return <main><h1>Idea Validator</h1><AuthForm onDone={() => setAuthed(true)} /></main>;

  function start(runId: string, ideaId?: string) {
    setVerdict(null);
    setIdeas(null);
    setActive({ runId, ideaId });
  }

  function finished(s: RunStatus) {
    if (s.state !== "done") return;
    setEvidence(s.evidence ?? {});
    if (s.kind === "validate") setVerdict(s.result as Verdict);
    else setIdeas((s.result as { ideas: DiscoverIdea[] }).ideas);
  }

  async function challenge(sc: DimensionScore): Promise<string> {
    if (!active?.ideaId) return "";
    const r = await api.challenge(active.ideaId, active.runId, sc.dimension, sc.reason || sc.dimension, sc.evidence_ids);
    setVerdict(r.verdict);
    return r.outcome === "defended" ? "Defended by evidence" : "Removed: not supported, score lowered";
  }

  async function whatif(change: string) {
    if (!active?.ideaId) return;
    const r = await api.whatif(active.ideaId, active.runId, change);
    start(r.run_id, active.ideaId);
  }

  const tabs: [Tab, string][] = [["validate", "Validate"], ["discover", "Discover"], ["history", "History"], ["profile", "Profile"]];
  return (
    <main>
      <header class="top">
        <h1>Idea Validator</h1>
        <nav>
          {tabs.map(([t, label]) => (
            <button key={t} type="button" class={tab === t ? "tab on" : "tab"} aria-current={tab === t}
              onClick={() => setTab(t)}>{label}</button>
          ))}
          <button type="button" class="link" onClick={() => { session.set(null); setAuthed(false); }}>Log out</button>
        </nav>
      </header>

      {tab === "profile" && <ProfileForm />}
      {tab === "history" && <History />}
      {tab === "validate" && <ValidateForm onStarted={start} />}
      {tab === "discover" && <DiscoverForm onStarted={(id) => start(id)} />}

      {active && (tab === "validate" || tab === "discover") && (
        <RunView key={active.runId} runId={active.runId} onFinished={finished} />
      )}
      {verdict && tab === "validate" && <VerdictCard verdict={verdict} evidence={evidence} onChallenge={challenge} onApplyWhatIf={whatif} />}
      {ideas && tab === "discover" && (
        <section aria-label="Discover results">
          <h2>Ideas for you</h2>
          {ideas.length === 0 && <p class="muted">No idea survived the Skeptic. Try another niche.</p>}
          {ideas.map((i) => (
            <article key={i.idea_id} class="card">
              <h3>{i.title}</h3>
              <p>{i.text}</p>
              {i.verdict ? <VerdictCard verdict={i.verdict} evidence={evidence} /> : <p class="error">Could not be validated.</p>}
            </article>
          ))}
        </section>
      )}
    </main>
  );
}
