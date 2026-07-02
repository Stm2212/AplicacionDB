import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

let realtime;

beforeEach(async () => {
  vi.restoreAllMocks();
  document.body.innerHTML = '<div id="ws-status" class="ws-status"></div>';

  class MockWebSocket {
    constructor(url) {
      this.url = url;
      this.readyState = 0;
      MockWebSocket.instances.push(this);
    }
    close() { this.readyState = 3; if (this.onclose) this.onclose({}); }
    static instances = [];
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSING = 2;
    static CLOSED = 3;
  }
  MockWebSocket.instances = [];

  globalThis.WebSocket = MockWebSocket;

  realtime = await import("./realtime.js");
});

afterEach(() => {
  vi.useRealTimers();
});

function getStatusEl() {
  return document.getElementById("ws-status");
}

describe("startWebSocket", () => {
  it("creates a WebSocket connection", () => {
    const sessionCheck = vi.fn().mockReturnValue(true);
    const onData = vi.fn();

    realtime.startWebSocket(sessionCheck, onData);

    expect(WebSocket.instances.length).toBe(1);
    expect(WebSocket.instances[0].url).toContain("/api/v1/dashboard/ws");
  });

  it("updates status to connecting", () => {
    realtime.startWebSocket(() => true);
    expect(getStatusEl().className).toContain("ws-status-connecting");
  });

  it("does not connect when sessionCheck returns false", () => {
    realtime.startWebSocket(() => false);
    expect(WebSocket.instances.length).toBe(0);
    expect(getStatusEl().className).toContain("ws-status-disconnected");
  });
});

describe("onmessage", () => {
  it("calls onData callback for sensor_data messages", () => {
    const onData = vi.fn();
    realtime.startWebSocket(() => true, onData);

    const ws = WebSocket.instances[0];
    const payload = { sensor_id: "s1", value: 42 };
    ws.onmessage({ data: JSON.stringify({ type: "sensor_data", payload }) });

    expect(onData).toHaveBeenCalledWith(payload);
  });

  it("ignores ping messages", () => {
    const onData = vi.fn();
    realtime.startWebSocket(() => true, onData);

    const ws = WebSocket.instances[0];
    ws.onmessage({ data: JSON.stringify({ type: "ping" }) });

    expect(onData).not.toHaveBeenCalled();
  });
});

describe("disconnectWebSocket", () => {
  it("closes the WebSocket and sets disconnected status", () => {
    realtime.startWebSocket(() => true);
    const ws = WebSocket.instances[0];
    ws.readyState = WebSocket.OPEN;

    realtime.disconnectWebSocket();

    expect(getStatusEl().className).toContain("ws-status-disconnected");
  });

  it("is safe to call when no WebSocket exists", () => {
    expect(() => realtime.disconnectWebSocket()).not.toThrow();
  });
});

describe("reconnectWebSocket", () => {
  it("closes existing and creates a new connection", () => {
    realtime.startWebSocket(() => true);
    const ws1 = WebSocket.instances[0];
    ws1.readyState = WebSocket.OPEN;

    realtime.reconnectWebSocket();

    expect(WebSocket.instances.length).toBe(2);
  });

  it("resets reconnect delay", () => {
    realtime.startWebSocket(() => true);
    realtime.reconnectWebSocket();
  });
});

describe("isWsConnected", () => {
  it("returns false when no WebSocket", () => {
    expect(realtime.isWsConnected()).toBe(false);
  });

  it("returns true when WebSocket is OPEN", () => {
    realtime.startWebSocket(() => true);
    const ws = WebSocket.instances[0];
    ws.readyState = WebSocket.OPEN;

    expect(realtime.isWsConnected()).toBe(true);
  });

  it("returns false when WebSocket is not OPEN", () => {
    realtime.startWebSocket(() => true);
    expect(realtime.isWsConnected()).toBe(false);
  });
});
