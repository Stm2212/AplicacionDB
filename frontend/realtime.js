import { showToast } from "./utils.js";

let ws = null;
let _reconnectDelay = 1000;
const _RECONNECT_MAX = 30000;
let _onDataCallback = null;
let _sessionCheck = null;

function updateWSStatus(state) {
  const el = document.getElementById("ws-status");
  if (!el) return;
  el.className = "ws-status ws-status-" + state;
  el.title = state === "connected"
    ? "Tiempo real conectado"
    : state === "disconnected"
      ? "Tiempo real desconectado"
      : "Conectando...";
}

function conectarWebSocket() {
  if (!_sessionCheck || !_sessionCheck()) {
    updateWSStatus("disconnected");
    return;
  }
  const wsProto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(wsProto + "//" + location.host + "/api/v1/dashboard/ws");

  ws.onopen = function () {
    console.log("WebSocket conectado a dashboard/ws");
    updateWSStatus("connected");
    _reconnectDelay = 1000;
  };

  ws.onmessage = function (event) {
    try {
      const msg = JSON.parse(event.data);
      if (msg.type === "ping") return;
      if (msg.type === "sensor_data" && msg.payload && _onDataCallback) {
        _onDataCallback(msg.payload);
      }
    } catch (e) {
      console.error("Error procesando WebSocket:", e);
      showToast("Error al procesar dato en tiempo real", "error");
    }
  };

  ws.onclose = function () {
    updateWSStatus("disconnected");
    const delay = _reconnectDelay + Math.random() * 500;
    _reconnectDelay = Math.min(_reconnectDelay * 2, _RECONNECT_MAX);
    console.log("WebSocket desconectado. Reconectando en " + Math.round(delay) + "ms...");
    setTimeout(conectarWebSocket, delay);
  };

  ws.onerror = function () {
    showToast("Error en conexión de tiempo real", "error");
    updateWSStatus("disconnected");
  };
}

export function startWebSocket(sessionCheck, onData) {
  _sessionCheck = sessionCheck;
  _onDataCallback = onData;
  updateWSStatus("connecting");
  conectarWebSocket();
}

export function reconnectWebSocket() {
  if (ws) {
    ws.onclose = null;
    ws.close();
    ws = null;
  }
  _reconnectDelay = 1000;
  conectarWebSocket();
}

export function disconnectWebSocket() {
  if (ws) {
    ws.onclose = null;
    ws.close();
    ws = null;
  }
  updateWSStatus("disconnected");
}

export function isWsConnected() {
  return ws !== null && ws.readyState === WebSocket.OPEN;
}
