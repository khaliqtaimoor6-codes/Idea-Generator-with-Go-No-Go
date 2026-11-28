import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { session } from "../src/api";
import { AuthForm, ProfileForm, ValidateForm } from "../src/components/Forms";
import { mockFetch } from "./helpers";

beforeEach(() => {
  session.set(null);
  window.APP_CONFIG = { apiBase: "/api" };
});
afterEach(cleanup);

describe("forms (U1, U5)", () => {
  it("logs in, stores the token and reports success", async () => {
    const calls = mockFetch(() => ({ body: { access_token: "t1" } }));
    const done = vi.fn();
    render(<AuthForm onDone={done} />);
    fireEvent.input(screen.getByLabelText("Email"), { target: { value: "a@x.io" } });
    fireEvent.input(screen.getByLabelText("Password"), { target: { value: "secret123" } });
    fireEvent.submit(screen.getByRole("form", { name: "Log in" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(calls[0].url).toBe("/api/auth/login");
    expect(session.token).toBe("t1");
  });

  it("switches to sign up and shows server errors", async () => {
    mockFetch(() => ({ status: 409, body: { detail: "email already registered" } }));
    render(<AuthForm onDone={() => undefined} />);
    fireEvent.click(screen.getByText("No account? Sign up"));
    fireEvent.submit(screen.getByRole("form", { name: "Sign up" }));
    expect((await screen.findByRole("alert")).textContent).toBe("email already registered");
  });

  it("loads, edits and saves the profile with numeric fields and parsed lists", async () => {
    session.set("t");
    const calls = mockFetch((_, init) => ({ body: init.method === "PUT"
      ? { ...JSON.parse(String(init.body)), version: 2 }
      : { skills: ["python"], interests: [], hours_per_week: 10, weeks_available: 12, team_size: 1,
          compute: "laptop", goal: "portfolio", version: 1 } }));
    render(<ProfileForm />);
    await waitFor(() => expect((screen.getByLabelText(/Skills/) as HTMLInputElement).value).toBe("python"));
    fireEvent.input(screen.getByLabelText("Hours per week"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText(/Skills/), { target: { value: "python, react , " } });
    fireEvent.change(screen.getByLabelText("Goal"), { target: { value: "startup" } });
    fireEvent.submit(screen.getByRole("form", { name: "Profile" }));
    expect((await screen.findByRole("status")).textContent).toBe("Saved (version 2)");
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.body).toMatchObject({ hours_per_week: 20, skills: ["python", "react"], goal: "startup" });
    expect(put.body).not.toHaveProperty("version");
  });

  it("starts a validate run and passes run and idea ids on", async () => {
    session.set("t");
    mockFetch(() => ({ status: 202, body: { run_id: "run_9", idea_id: "idea_9" } }));
    const started = vi.fn();
    render(<ValidateForm onStarted={started} />);
    fireEvent.input(screen.getByLabelText("Title"), { target: { value: "Study buddy" } });
    fireEvent.input(screen.getByLabelText(/Describe the idea/), { target: { value: "Match students by course" } });
    fireEvent.submit(screen.getByRole("form", { name: "Validate an idea" }));
    await waitFor(() => expect(started).toHaveBeenCalledWith("run_9", "idea_9"));
  });
});
