const apiBase = import.meta.env.VITE_API_BASE_URL ?? "";

function errorFromPayload(payload) {
  const detail = payload?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((entry) => (typeof entry?.msg === "string" ? entry.msg : ""))
      .filter(Boolean);
    if (parts.length > 0) {
      return parts.join(" ");
    }
  }
  if (detail && typeof detail === "object" && typeof detail.message === "string") {
    return detail.message;
  }
  return "İşlem tamamlanamadı. Lütfen tekrar deneyin.";
}

export async function apiRequest(path, { token, method = "GET", body, signal } = {}) {
  const headers = { Authorization: `Bearer ${token}` };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(`${apiBase}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (response.status === 204) {
    if (!response.ok) {
      const error = new Error("İşlem tamamlanamadı. Lütfen tekrar deneyin.");
      error.status = response.status;
      throw error;
    }
    return null;
  }
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(errorFromPayload(payload));
    error.status = response.status;
    throw error;
  }
  return payload;
}

export async function publicRequest(path, { method = "GET", body, token } = {}) {
  const headers = {};
  if (token) {
    headers["X-Csat-Token"] = token;
  }
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(`${apiBase}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(errorFromPayload(payload));
    error.status = response.status;
    throw error;
  }
  return payload;
}

export async function apiBlob(path, { token }) {
  const response = await fetch(`${apiBase}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    const error = new Error(errorFromPayload(payload));
    error.status = response.status;
    throw error;
  }
  return response.blob();
}

export async function apiUpload(path, { token, formData }) {
  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(errorFromPayload(payload));
    error.status = response.status;
    throw error;
  }
  return payload;
}
