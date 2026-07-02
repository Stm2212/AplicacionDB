import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

beforeEach(() => {
  document.body.innerHTML = '<div id="toast-container"></div>';
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("escHtml", () => {
  it("escapes HTML special characters", async () => {
    const { escHtml } = await import("./utils.js");
    expect(escHtml('<script>alert("xss")</script>')).toBe(
      '&lt;script&gt;alert("xss")&lt;/script&gt;',
    );
  });

  it("returns empty string for empty input", async () => {
    const { escHtml } = await import("./utils.js");
    expect(escHtml("")).toBe("");
  });

  it("passes through safe strings", async () => {
    const { escHtml } = await import("./utils.js");
    expect(escHtml("hello world")).toBe("hello world");
  });
});

describe("formatFecha", () => {
  it("returns 'Sin fecha' for null/undefined", async () => {
    const { formatFecha } = await import("./utils.js");
    expect(formatFecha(null)).toBe("Sin fecha");
    expect(formatFecha(undefined)).toBe("Sin fecha");
  });

  it("formats a valid ISO date string", async () => {
    const { formatFecha } = await import("./utils.js");
    const result = formatFecha("2026-06-23T12:30:00Z");
    expect(result).toContain("2026");
    expect(result).toContain("6");
  });
});

describe("showToast", () => {
  it("adds toast to container", async () => {
    const { showToast } = await import("./utils.js");
    showToast("Test message", "success");

    const container = document.getElementById("toast-container");
    expect(container.children.length).toBe(1);

    const toast = container.children[0];
    expect(toast.className).toContain("toast-success");
    expect(toast.textContent).toBe("Test message");
  });

  it("defaults to info type", async () => {
    const { showToast } = await import("./utils.js");
    showToast("Info message");

    const toast = document.getElementById("toast-container").children[0];
    expect(toast.className).toContain("toast-info");
  });

  it("removes toast after timeout", async () => {
    const { showToast } = await import("./utils.js");
    showToast("Auto remove");

    vi.advanceTimersByTime(3800);
    expect(document.getElementById("toast-container").children.length).toBe(0);
  });
});
