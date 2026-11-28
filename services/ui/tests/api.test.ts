import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { api, apiBase, ApiError, session } from "../src/api";
import { mockFetch } from "./helpers";

describe("api", () => {
  beforeEach(() => {
    session.set(null);
    window.APP_CONFIG = { apiBase: "/api" };
  });
  afterEach(() => {
    delete window.APP_CONFIG;
  });

  it("reads the API address at runtime from config.js", async () => {
    window.APP_CONFIG = { apiBase: "https://gw.example.test/api/" };
    expect(apiBase()).toBe("https://gw.example.test/api");
    const calls = mockFetch(() => ({ body: [] }));
    await api.ideas();
    expect(calls[0].url).toBe("https://gw.example.test/api/ideas");
  });

  it("falls back to /api when no runtime config is present", () => {
    delete window.APP_CONFIG;
    expect(apiBase()).toBe("/api");
  });

  it("sends the bearer token and never puts it in a URL except the event stream", async () => {
    session.set("tok123");
    const calls = mockFetch(() => ({ body: {} }));
    await api.getProfile();
    expect(calls[0].auth).toBe("Bearer tok123");
    expect(calls[0].url).not.toContain("tok123");
    expect(api.eventsUrl("run_1")).toBe("/api/runs/run_1/events?token=tok123");
  });

  it("turns error details into readable errors and drops the token on 401", async () => {
    session.set("old");
    mockFetch(() => ({ status: 401, body: { detail: "invalid or expired token" } }));
    await expect(api.getProfile()).rejects.toThrow("invalid or expired token");
    expect(session.token).toBeNull();
    mockFetch(() => ({ status: 422, body: { detail: [{ msg: "too short" }, { msg: "bad goal" }] } }));
    await expect(api.saveProfile({} as never)).rejects.toEqual(new ApiError(422, "too short; bad goal"));
  });
});
