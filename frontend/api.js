const SESSION_KEY = "session_active";

let authFailureHandler = () => {};

export function setAuthFailureHandler(handler) {
  authFailureHandler = typeof handler === "function" ? handler : () => {};
}

export function hasSession() {
  return localStorage.getItem(SESSION_KEY) === "1";
}

export function markSessionActive() {
  localStorage.setItem(SESSION_KEY, "1");
}

export function clearSession() {
  localStorage.removeItem(SESSION_KEY);
}

function getAuthHeaders(extra = {}) {
  return { "Content-Type": "application/json", ...extra };
}

async function tryRefreshToken() {
  if (!hasSession()) return false;
  try {
    const response = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    if (response.ok) {
      markSessionActive();
      return true;
    }
  } catch {
    console.warn("tryRefreshToken: falló la petición de refresh");
  }
  return false;
}

export async function fetchWithAuth(url, options = {}) {
  const savedBody = options.body;
  options.headers = getAuthHeaders(options.headers);
  let response = await fetch(url, options);
  if (response.status === 401 && hasSession()) {
    const refreshed = await tryRefreshToken();
    if (refreshed) {
      options.headers = getAuthHeaders(options.headers);
      options.body = savedBody;
      response = await fetch(url, options);
    } else {
      clearSession();
      authFailureHandler();
    }
  }
  return response;
}

export async function logoutSession() {
  try {
    await fetch("/api/v1/auth/logout", { method: "POST" });
  } catch {
    console.warn("logoutSession: falló la petición de logout");
  }
  clearSession();
}
