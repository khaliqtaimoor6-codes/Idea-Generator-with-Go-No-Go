import { useState } from "preact/hooks";
import type { DimensionScore, Evidence, Verdict } from "../types";
import { DIMENSION_LABELS } from "../types";

interface Props {
  verdict: Verdict;
  evidence?: Evidence;
  onChallenge?: (s: DimensionScore) => Promise<string>;
  onApplyWhatIf?: (change: string) => void;
}

const LABEL: Record<Verdict["verdict"], string> = {
  GO: "GO", PIVOT: "PIVOT", "NO-GO": "NO-GO", INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
};

/** Evidence text and URLs come from the internet: only http(s) links are ever rendered as links. */
function EvidenceLink({ id, evidence }: { id: string; evidence?: Evidence }) {
  const e = evidence?.[id];
  if (!e || !/^https?:\/\//i.test(e.url)) return <code>{id}</code>;
  return <a href={e.url} target="_blank" rel="noopener noreferrer" title={`${e.source}: ${e.quote}`}><code>{id}</code></a>;
}

export function VerdictCard({ verdict: v, evidence, onChallenge, onApplyWhatIf }: Props) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const insufficient = v.verdict === "INSUFFICIENT_EVIDENCE";

  async function challenge(s: DimensionScore) {
    if (!onChallenge) return;
    const outcome = await onChallenge(s);
    setNotes((n) => ({ ...n, [s.dimension]: outcome }));
  }

  return (
    <section class={`card verdict v-${v.verdict.toLowerCase()}`} aria-label="Verdict card">
      <header class="verdict-head">
        <span class="badge" data-testid="verdict">{LABEL[v.verdict]}</span>
        {!insufficient && <span class={`badge ${v.stability === "BORDERLINE" ? "warn" : ""}`}>{v.stability}</span>}
        <span class="muted">version {v.version}</span>
      </header>

      <dl class="kpis">
        <div><dt>Score</dt><dd>{v.score === null ? "—" : v.score.toFixed(1)}</dd></div>
        <div><dt>Confidence</dt><dd>{Math.round(v.confidence * 100)}%</dd></div>
        <div><dt>Weakest</dt><dd>{v.weakest_dimension && v.score !== null ? DIMENSION_LABELS[v.weakest_dimension] : "—"}</dd></div>
      </dl>

      {v.reasons.length > 0 && (
        <div class={insufficient ? "callout" : ""} role={insufficient ? "alert" : undefined}>
          {insufficient && <strong>What is missing: </strong>}
          <ul>{v.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          {insufficient && <p class="muted">The system does not guess when the evidence is too thin.</p>}
        </div>
      )}

      <h3>Gates</h3>
      <ul class="gates">
        {["evidence", "feasibility", "risk", "duplicate"].map((g) => (
          <li key={g} class={v.gates[g] ?? "muted"}>{g}: {v.gates[g] ?? "not checked"}</li>
        ))}
      </ul>

      <h3>Six dimensions</h3>
      <table>
        <thead><tr><th>Dimension</th><th>Score</th><th>Weight</th><th>Conf.</th><th>Evidence</th><th /></tr></thead>
        <tbody>
          {v.scores.map((s) => (
            <tr key={s.dimension} data-testid={`row-${s.dimension}`}>
              <td title={s.reason}>{DIMENSION_LABELS[s.dimension] ?? s.dimension}</td>
              <td>{s.evidence_ids.length === 0 && s.confidence === 0 ? "—" : s.score.toFixed(1)}</td>
              <td>{v.weights[s.dimension] ?? "—"}</td>
              <td>{Math.round(s.confidence * 100)}%</td>
              <td>
                {s.evidence_ids.length === 0 ? <span class="muted">abstained</span> :
                  s.evidence_ids.map((id) => <EvidenceLink key={id} id={id} evidence={evidence} />)}
              </td>
              <td>
                {onChallenge && s.evidence_ids.length > 0 && (
                  <button type="button" class="link" onClick={() => challenge(s)}>Challenge</button>
                )}
                {notes[s.dimension] && <span class="note">{notes[s.dimension]}</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {v.stability === "BORDERLINE" && v.sensitivity.flips && (
        <p class="muted">Flips when: {v.sensitivity.flips.map((f) => `${f.change} → ${f.verdict}`).join("; ")}</p>
      )}

      {v.what_would_make_go.length > 0 && (
        <>
          <h3>What would make this GO?</h3>
          <ul class="whatif">
            {v.what_would_make_go.map((w) => (
              <li key={w.change}>
                {w.change} → {w.new_score.toFixed(1)} ({w.new_verdict})
                {onApplyWhatIf && (
                  <button type="button" onClick={() => onApplyWhatIf(w.change)}>Apply as version {v.version + 1}</button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
