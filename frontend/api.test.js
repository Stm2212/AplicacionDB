import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

const SESSION_KEY = "session_active";

function setupApi() {
  vi.resetModules();
  return import("./api.js");
}

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("hasSession / markSessionActive / clearSession", () => {
  it("returns false when no session", async () => {
    const api = await setupApi();
    expect(api.hasSession()).toBe(false);
  });

  it("returns true after markSessionActive", async () => {
    const api = await setupApi();
    api.markSessionActive();
    expect(api.hasSession()).toBe(true);
    expect(localStorage.getItem(SESSION_KEY)).toBe("1");
  });

  it("returns false after clearSession", async () => {
    const api = await setupApi();
    api.markSessionActive();
    api.clearSession();
    expect(api.hasSession()).toBe(false);
    expect(localStorage.getItem(SESSION_KEY)).toBeNull();
  });
});

describe("fetchWithAuth", () => {
  it("passes through on success", async () => {
    const api = await setupApi();
    const okResponse = new Response(null, { status: 200 });
    globalThis.fetch = vi.fn().mockResolvedValue(okResponse);

    const res = await api.fetchWithAuth("/api/v1/data");
    expect(res.status).toBe(200);
    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/data",
      expect.objectContaining({
        headers: { "Content-Type": "application/json" },
      }),
    );
  });

  it("refreshes token on 401 and retries", async () => {
    const api = await setupApi();
    api.markSessionActive();

    const failResponse = new Response(null, { status: 401 });
    const okResponse = new Response(null, { status: 200 });
    const refreshOk = new Response(null, { status: 200 });

    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(failResponse)
      .mockResolvedValueOnce(refreshOk)
      .mockResolvedValueOnce(okResponse);

    const res = await api.fetchWithAuth("/api/v1/data");
    expect(res.status).toBe(200);
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("calls authFailureHandler when refresh fails", async () => {
    const api = await setupApi();
    api.markSessionActive();

    const failResponse = new Response(null, { status: 401 });
    const refreshFail = new Response(null, { status: 401 });

    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(failResponse)
      .mockResolvedValueOnce(refreshFail);

    const handler = vi.fn();
    api.setAuthFailureHandler(handler);

    await api.fetchWithAuth("/api/v1/data");
    expect(handler).toHaveBeenCalled();
    expect(api.hasSession()).toBe(false);
  });

  it("retains original body on retry", async () => {
    const api = await setupApi();
    api.markSessionActive();

    const failResponse = new Response(null, { status: 401 });
    const refreshOk = new Response(null, { status: 200 });
    const okResponse = new Response(null, { status: 200 });

    const body = JSON.stringify({ test: true });
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce(failResponse)
      .mockResolvedValueOnce(refreshOk)
      .mockResolvedValueOnce(okResponse);

    await api.fetchWithAuth("/api/v1/data", { method: "POST", body });
    const retryCall = fetch.mock.calls[2];
    expect(retryCall[1].body).toBe(body);
  });
});

describe("logoutSession", () => {
  it("clears session and calls logout endpoint", async () => {
    const api = await setupApi();
    api.markSessionActive();

    globalThis.fetch = vi.fn().mockResolvedValue(new Response(null, { status: 200 }));

    await api.logoutSession();
    expect(api.hasSession()).toBe(false);
    expect(fetch).toHaveBeenCalledWith("/api/v1/auth/logout", { method: "POST" });
  });

  it("clears session even if logout fetch fails", async () => {
    const api = await setupApi();
    api.markSessionActive();

    globalThis.fetch = vi.fn().mockRejectedValue(new Error("Network error"));

    await api.logoutSession();
    expect(api.hasSession()).toBe(false);
  });
});

describe("setAuthFailureHandler", () => {
  it("defaults to noop when non-function passed", async () => {
    const api = await setupApi();
    api.setAuthFailureHandler("not a function");
    expect(() => api.setAuthFailureHandler(123)).not.toThrow();
  });
});
