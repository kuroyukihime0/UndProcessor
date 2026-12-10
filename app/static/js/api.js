/**
 * API client wrapper for UndProcessor backend.
 */
async function request(url, options = {}) {
  const init = {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  if (init.body && typeof init.body !== "string") {
    init.body = JSON.stringify(init.body);
  }
  const resp = await fetch(url, init);
  const text = await resp.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch (_) {
    data = { detail: text };
  }
  if (!resp.ok) {
    const msg = (data && (data.detail || data.message)) || `请求失败 (${resp.status})`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

export const api = {
  getSystemStatus: () => request("/api/fs/system"),
  browseFs: (path = "") =>
    request(`/api/fs/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`),
  inspectFile: (path) => request(`/api/fs/inspect?path=${encodeURIComponent(path)}`),

  getEmbyStatus: (dbPath = "") =>
    request(`/api/emby/status${dbPath ? `?db_path=${encodeURIComponent(dbPath)}` : ""}`),
  scanEmbyDb: (payload) => request("/api/emby/scan", { method: "POST", body: payload }),

  getSettings: () => request("/api/settings"),
  updateSettings: (payload) => request("/api/settings", { method: "PUT", body: payload }),
  getLanguagePresets: () => request("/api/settings/languages"),
  testOpenAI: (payload) => request("/api/settings/test-openai", { method: "POST", body: payload }),
  fetchOpenAIModels: (payload) => request("/api/settings/models", { method: "POST", body: payload }),

  listFixedRules: () => request("/api/rules/fixed"),
  createFixedRule: (payload) => request("/api/rules/fixed", { method: "POST", body: payload }),
  updateFixedRule: (id, payload) =>
    request(`/api/rules/fixed/${id}`, { method: "PUT", body: payload }),
  deleteFixedRule: (id) => request(`/api/rules/fixed/${id}`, { method: "DELETE" }),
  resetFixedRules: () => request("/api/rules/fixed/reset-defaults", { method: "POST" }),
  testFixedRules: (payload) => request("/api/rules/fixed/test", { method: "POST", body: payload }),

  listProfiles: () => request("/api/rules/profiles"),
  createProfile: (payload) => request("/api/rules/profiles", { method: "POST", body: payload }),
  updateProfile: (id, payload) =>
    request(`/api/rules/profiles/${id}`, { method: "PUT", body: payload }),
  deleteProfile: (id) => request(`/api/rules/profiles/${id}`, { method: "DELETE" }),

  listTasks: () => request("/api/tasks"),
  createTask: (payload) => request("/api/tasks", { method: "POST", body: payload }),
  getTask: (id) => request(`/api/tasks/${id}`),
  deleteTask: (id) => request(`/api/tasks/${id}`, { method: "DELETE" }),
  updateProposal: (id, payload) =>
    request(`/api/tasks/proposals/${id}`, { method: "PATCH", body: payload }),
  batchApprove: (taskId, mode) =>
    request(`/api/tasks/${taskId}/batch-approve`, { method: "POST", body: { mode } }),
  dryRunTask: (taskId, payload = {}) =>
    request(`/api/tasks/${taskId}/dry-run`, { method: "POST", body: payload }),
  applyTask: (taskId, payload = {}) =>
    request(`/api/tasks/${taskId}/apply`, { method: "POST", body: payload }),

  listHistory: () => request("/api/history"),
  rollbackHistory: (id) => request(`/api/history/${id}/rollback`, { method: "POST" }),
};
