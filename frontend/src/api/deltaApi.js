const normalizeBaseUrl = (value) => {
  if (!value) return "";
  return String(value).replace(/\/+$/, "");
};

const API_BASE_URL = normalizeBaseUrl(
  process.env.REACT_APP_API_BASE_URL || process.env.VITE_API_BASE_URL || ""
);

async function httpJson(path, options = {}) {
  const url = `${API_BASE_URL}${path}`;
  const res = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await res.json() : await res.text();

  if (!res.ok) {
    const message =
      (payload && payload.detail) ||
      (typeof payload === "string" ? payload : "Request failed");
    const err = new Error(message);
    err.status = res.status;
    err.payload = payload;
    throw err;
  }

  return payload;
}

export async function getTelemetry() {
  return httpJson("/api/v1/telemetry", { method: "GET" });
}

export async function startSimulation(config) {
  return httpJson("/api/v1/simulation/start", {
    method: "POST",
    body: JSON.stringify(config),
  });
}

export async function stopSimulation() {
  return httpJson("/api/v1/simulation/stop", { method: "POST" });
}

export async function resetSimulation(config) {
  return httpJson("/api/v1/simulation/reset", {
    method: "POST",
    body: JSON.stringify(config),
  });
}

export function getApiBaseUrl() {
  return API_BASE_URL || "(same-origin)";
}

