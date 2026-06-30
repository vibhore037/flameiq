// Thin API client. Uses relative URLs so Vite's dev proxy forwards them
// to the FastAPI backend (see vite.config.js).

export async function fetchCorrelation({ force = false } = {}) {
  const url = force ? "/api/correlation?force=true" : "/api/correlation";
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* ignore non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchDrivers({ force = false } = {}) {
  const url = force ? "/api/drivers?force=true" : "/api/drivers";
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* ignore non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchAnomaly({ force = false, cachedOnly = false } = {}) {
  const params = [];
  if (force) params.push("force=true");
  if (cachedOnly) params.push("cached_only=true");
  const url = "/api/anomaly" + (params.length ? `?${params.join("&")}` : "");
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* ignore non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchRiskNow({ force = false } = {}) {
  const url = force ? "/api/risk_now?force=true" : "/api/risk_now";
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch { /* ignore */ }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchOperations({ force = false } = {}) {
  const url = force ? "/api/operations?force=true" : "/api/operations";
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* ignore non-JSON error body */
    }
    throw new Error(detail);
  }
  return res.json();
}

export async function fetchMeta() {
  const res = await fetch("/api/meta");
  if (!res.ok) throw new Error(res.statusText);
  return res.json();
}
