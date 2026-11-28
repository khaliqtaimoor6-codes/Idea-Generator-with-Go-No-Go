import { useEffect, useState } from "preact/hooks";
import { api, session } from "../api";
import type { Goal, Profile } from "../types";

function useError(): [string, (e: unknown) => void, () => void] {
  const [msg, setMsg] = useState("");
  return [msg, (e) => setMsg((e as Error).message), () => setMsg("")];
}

/** U1: sign up / log in. */
export function AuthForm({ onDone }: { onDone: () => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr, clear] = useError();

  async function submit(e: Event) {
    e.preventDefault();
    clear();
    try {
      const r = mode === "login" ? await api.login(email, password) : await api.register(email, password);
      session.set(r.access_token);
      onDone();
    } catch (x) {
      setErr(x);
    }
  }

  return (
    <form class="card narrow" onSubmit={submit} aria-label={mode === "login" ? "Log in" : "Sign up"}>
      <h2>{mode === "login" ? "Log in" : "Create an account"}</h2>
      <label>Email<input type="email" required value={email} onInput={(e) => setEmail(e.currentTarget.value)} /></label>
      <label>Password
        <input type="password" required minLength={8} maxLength={128} value={password}
          onInput={(e) => setPassword(e.currentTarget.value)} />
      </label>
      {err && <p class="error" role="alert">{err}</p>}
      <button type="submit">{mode === "login" ? "Log in" : "Sign up"}</button>
      <button type="button" class="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
        {mode === "login" ? "No account? Sign up" : "Have an account? Log in"}
      </button>
    </form>
  );
}

const EMPTY: Profile = {
  skills: [], interests: [], hours_per_week: 10, weeks_available: 12, team_size: 1, compute: "laptop",
  goal: "portfolio",
};

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 30);

/** U1: profile that changes later recommendations. */
export function ProfileForm({ onSaved }: { onSaved?: (p: Profile) => void }) {
  const [p, setP] = useState<Profile>(EMPTY);
  const [saved, setSaved] = useState("");
  const [err, setErr, clear] = useError();

  useEffect(() => {
    api.getProfile().then(setP).catch(() => undefined); // 404 = no profile yet
  }, []);

  const num = (k: keyof Profile) => (e: Event) =>
    setP({ ...p, [k]: Number((e.currentTarget as HTMLInputElement).value) });

  async function submit(e: Event) {
    e.preventDefault();
    clear();
    setSaved("");
    try {
      const out = await api.saveProfile({
        skills: p.skills, interests: p.interests, hours_per_week: p.hours_per_week,
        weeks_available: p.weeks_available, team_size: p.team_size, compute: p.compute, goal: p.goal,
      });
      setP(out);
      setSaved(`Saved (version ${out.version})`);
      onSaved?.(out);
    } catch (x) {
      setErr(x);
    }
  }

  return (
    <form class="card" onSubmit={submit} aria-label="Profile">
      <h2>Your profile</h2>
      <div class="grid">
        <label>Skills (comma separated)
          <input value={p.skills.join(", ")} onChange={(e) => setP({ ...p, skills: list(e.currentTarget.value) })} />
        </label>
        <label>Interests
          <input value={p.interests.join(", ")} onChange={(e) => setP({ ...p, interests: list(e.currentTarget.value) })} />
        </label>
        <label>Hours per week<input type="number" min={0} max={100} required value={p.hours_per_week} onInput={num("hours_per_week")} /></label>
        <label>Weeks available<input type="number" min={0} max={104} required value={p.weeks_available} onInput={num("weeks_available")} /></label>
        <label>Team size<input type="number" min={1} max={10} required value={p.team_size} onInput={num("team_size")} /></label>
        <label>Compute
          <select value={p.compute} onChange={(e) => setP({ ...p, compute: e.currentTarget.value as Profile["compute"] })}>
            <option value="laptop">Laptop</option><option value="free_gpu">Free GPU</option><option value="paid">Paid</option>
          </select>
        </label>
        <label>Goal
          <select value={p.goal} onChange={(e) => setP({ ...p, goal: e.currentTarget.value as Goal })}>
            <option value="startup">Startup</option><option value="portfolio">Portfolio</option>
            <option value="course_project">Course project</option>
          </select>
        </label>
      </div>
      {err && <p class="error" role="alert">{err}</p>}
      {saved && <p class="ok" role="status">{saved}</p>}
      <button type="submit">Save profile</button>
    </form>
  );
}

/** U5: submit an own idea. */
export function ValidateForm({ onStarted }: { onStarted: (runId: string, ideaId: string) => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [err, setErr, clear] = useError();

  async function submit(e: Event) {
    e.preventDefault();
    clear();
    try {
      const r = await api.validate(title, text);
      onStarted(r.run_id, r.idea_id);
    } catch (x) {
      setErr(x);
    }
  }

  return (
    <form class="card" onSubmit={submit} aria-label="Validate an idea">
      <h2>Validate an idea</h2>
      <label>Title<input required minLength={3} maxLength={200} value={title} onInput={(e) => setTitle(e.currentTarget.value)} /></label>
      <label>Describe the idea: who it is for and what problem it solves
        <textarea required minLength={10} maxLength={5000} rows={5} value={text} onInput={(e) => setText(e.currentTarget.value)} />
      </label>
      {err && <p class="error" role="alert">{err}</p>}
      <button type="submit">Validate</button>
    </form>
  );
}

/** U2: ask for ideas. */
export function DiscoverForm({ onStarted }: { onStarted: (runId: string) => void }) {
  const [wish, setWish] = useState("");
  const [err, setErr, clear] = useError();

  async function submit(e: Event) {
    e.preventDefault();
    clear();
    try {
      onStarted((await api.discover(wish)).run_id);
    } catch (x) {
      setErr(x);
    }
  }

  return (
    <form class="card" onSubmit={submit} aria-label="Discover ideas">
      <h2>Discover ideas</h2>
      <label>Niche or theme (optional)<input maxLength={500} value={wish} onInput={(e) => setWish(e.currentTarget.value)} /></label>
      {err && <p class="error" role="alert">{err}</p>}
      <button type="submit">Find ideas for me</button>
    </form>
  );
}
