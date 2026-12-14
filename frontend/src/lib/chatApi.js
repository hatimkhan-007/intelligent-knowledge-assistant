/**
 * Browser client for the Flask backend (see API_CONTRACT.md).
 * Adapted from frontend-integration/chatApi.js; base URL comes from VITE_API_URL.
 */
export class ApiError extends Error {
  constructor({ status = 0, code = "unknown", message = "Request failed", requestId = null, retryAfter = null }) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.retryAfter = retryAfter;
  }
}

export function friendlyMessage(error) {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  switch (error.code) {
    case "empty_message":
    case "validation_error":
    case "document_error":
    case "unsupported_media_type":
    case "payload_too_large":
      return error.message;
    case "network_error":
      return "Can't reach the server. Check your connection and try again.";
    case "timeout":
      return "The assistant took too long to respond. Try again.";
    case "too_many_requests":
    case "rate_limited":
      return error.retryAfter
        ? `You're sending messages too quickly. Wait ${error.retryAfter} seconds.`
        : "You're sending messages too quickly. Wait a moment.";
    case "response_blocked":
      return "The assistant could not answer that. Try rephrasing your question.";
    case "unauthorized":
      return "The admin key is missing or incorrect.";
    default:
      return error.status >= 500
        ? "The assistant is temporarily unavailable. Try again in a moment."
        : error.message || "Something went wrong. Please try again.";
  }
}

/** UI messages -> API history ({role, content}), last N turns, errors skipped. */
export function toHistory(messages = [], maxTurns = 6) {
  return messages
    .filter((m) => m && !m.error && !m.loading)
    .map((m) => ({ role: m.role === "user" ? "user" : "assistant", content: String(m.content ?? "").trim() }))
    .filter((m) => m.content)
    .slice(-maxTurns * 2);
}

export function createChatApi({ baseUrl, adminKey = "", timeoutMs = 60000 } = {}) {
  const root = (baseUrl || "").replace(/\/+$/, "");

  async function request(path, { method = "GET", json, body, admin = false, signal } = {}) {
    if (!root) throw new ApiError({ code: "config_error", message: "VITE_API_URL is not set." });
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs);
    if (signal) {
      if (signal.aborted) controller.abort();
      else signal.addEventListener("abort", () => controller.abort(), { once: true });
    }
    const headers = {};
    if (json !== undefined) headers["Content-Type"] = "application/json";
    if (admin) headers["X-API-Key"] = adminKey;

    let res;
    try {
      res = await fetch(`${root}${path}`, {
        method,
        headers,
        signal: controller.signal,
        body: json !== undefined ? JSON.stringify(json) : body,
      });
    } catch (e) {
      if (signal?.aborted && !timedOut) throw e;
      throw new ApiError({ code: timedOut ? "timeout" : "network_error", message: "Network request failed" });
    } finally {
      clearTimeout(timer);
    }

    let data = null;
    try { data = await res.json(); } catch { /* non-JSON body */ }
    if (!res.ok) {
      const err = data?.error;
      throw new ApiError({
        status: res.status,
        code: err?.code || (data ? "http_error" : "bad_response"),
        message: err?.message || `Request failed (${res.status})`,
        requestId: err?.request_id || res.headers.get("X-Request-ID"),
        retryAfter: Number(res.headers.get("Retry-After")) || null,
      });
    }
    if (data === null) throw new ApiError({ status: res.status, code: "bad_response", message: "Invalid server response" });
    return data;
  }

  return {
    health: (opts) => request("/api/health", opts),
    sendMessage(message, history = [], opts = {}) {
      const text = typeof message === "string" ? message.trim() : "";
      if (!text) return Promise.reject(new ApiError({ code: "empty_message", message: "Type a message first." }));
      return request("/api/chat", { method: "POST", json: { message: text, history }, ...opts });
    },
    listDocuments: (opts) => request("/api/documents", { admin: true, ...opts }),
    uploadDocument(file, opts) {
      const form = new FormData();
      form.append("file", file);
      return request("/api/documents/upload", { method: "POST", body: form, admin: true, ...opts });
    },
    deleteDocument: (id, opts) => request(`/api/documents/${encodeURIComponent(id)}`, { method: "DELETE", admin: true, ...opts }),
    reindex: (opts) => request("/api/documents/reindex", { method: "POST", admin: true, ...opts }),
  };
}

export const API_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";
export const publicApi = createChatApi({ baseUrl: API_URL });
