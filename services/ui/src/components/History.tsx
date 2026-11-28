import { useEffect, useState } from "preact/hooks";
import { api } from "../api";
import type { Idea } from "../types";
import { DIMENSION_LABELS } from "../types";

type Compared = Awaited<ReturnType<typeof api.compare>>;

/** U9: past ideas, versions and a side-by-side comparison on all six dimensions. */
export function History() {
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [cmp, setCmp] = useState<Compared | null>(null);
  const [versions, setVersions] = useState<Record<string, { version: number; change: string | null }[]>>({});
  const [err, setErr] = useState("");

  useEffect(() => {
    api.ideas().then(setIdeas).catch((e) => setErr(e.message));
  }, []);

  function toggle(id: string) {
    setCmp(null);
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)));
  }

  async function showVersions(id: string) {
    const v = await api.versions(id);
    setVersions((s) => ({ ...s, [id]: v }));
  }

  async function compare() {
    setErr("");
    try {
      setCmp(await api.compare(picked[0], picked[1]));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const dims = Object.keys(DIMENSION_LABELS);
  return (
    <section class="card" aria-label="History">
      <h2>Your ideas</h2>
      {ideas.length === 0 && <p class="muted">No ideas yet.</p>}
      <ul class="ideas">
        {ideas.map((i) => (
          <li key={i.id}>
            <label>
              <input type="checkbox" checked={picked.includes(i.id)} onChange={() => toggle(i.id)} />
              {i.title} <span class="muted">v{i.latest_version} · {i.latest_verdict ?? "no verdict"} · {i.source}</span>
            </label>
            <button type="button" class="link" onClick={() => showVersions(i.id)}>versions</button>
            {versions[i.id] && (
              <ol>{versions[i.id].map((v) => <li key={v.version}>v{v.version}{v.change ? `: ${v.change}` : ""}</li>)}</ol>
            )}
          </li>
        ))}
      </ul>
      <button type="button" disabled={picked.length !== 2} onClick={compare}>Compare two ideas</button>
      {err && <p class="error" role="alert">{err}</p>}
      {cmp && (
        <table aria-label="Comparison">
          <thead><tr><th>Dimension</th>{picked.map((id) => <th key={id}>{ideas.find((i) => i.id === id)?.title}</th>)}</tr></thead>
          <tbody>
            <tr><td>Verdict</td>{picked.map((id) => <td key={id}>{cmp[id]?.verdict}</td>)}</tr>
            {dims.map((d) => (
              <tr key={d}><td>{DIMENSION_LABELS[d]}</td>{picked.map((id) => <td key={id}>{cmp[id]?.scores[d] ?? "—"}</td>)}</tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
