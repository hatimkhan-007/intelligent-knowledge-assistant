/**
 * Browser client for the FYP chatbot backend (Flask). Plain ES module, no dependencies,
 * works with React, Vue, Svelte or vanilla JS.
 *
 *   import { createChatApi } from "./chatApi";
 *   const api = createChatApi({ baseUrl: "http://localhost:5000" });   // value comes from YOUR env var
 *   const { answer, sources } = await api.sendMessage("When is support open?", history);
 *
 * Security: the Gemini key lives only on the server. Never put ADMIN_API_KEY into a public
 * website's code - the admin methods below are for a protected admin page or testing only.
 */

export class ApiError extends Error {
  constructor({ status = 0, code = "unknown", message = "Request failed", requestId = null, retryAfter = null }) {
    super(message);
    this.name = "ApiError";
    this.status = status;       // HTTP status, 0 if the server could not be reached
    this.code = code;           // machine-readable: validation_error, too_many_requests, network_error ...
    this.requestId = requestId; // quote this when reporting a problem; it matches a server log line
    this.retryAfter = retryAfter;
  }
}

/** Text that is safe to show to end users (never raw server details). */
export function friendlyMessage(error) {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  switch (error.code) {
    case "empty_message":
    case "validation_error":
      return error.message;                       // our own, user-readable validation text
    case "network_error":
      return "Can't reach the server. Check your connection and try again.";
    case "timeout":
      return "The assistant took too long to respond. Please try again.";
    case "too_many_requests":
    case "rate_limited":
      return error.retryAfter
        ? `You're sending messages too quickly. Please wait ${error.retryAfter} seconds.`
        : "You're sending messages too quickly. Please wait a moment.";
    case "unauthorized":
      return "You are not authorised to do that.";
    default:
      return error.status >= 500
        ? "The assistant is temporarily unavailable. Please try again in a moment."
        : error.message || "Something went wrong. Please try again.";
  }
}

/**
 * Convert your UI's message list to the API's `history` format.
 * Accepts {role|sender: "user"|"assistant"|"bot"|"ai", content|text}. Skips errors and empty items.
 */
export function toHistory(messages = [], maxTurns = 6) {
  return messages
    .filter((m) => m && !m.error && !m.isError && !m.loading)
    .map((m) => {
      const who = String(m.role ?? m.sender ?? "").toLowerCase();
      const role = who === "user" ? "user" : ["assistant", "bot", "ai", "model"].includes(who) ? "assistant" : null;
      const content = String(m.content ?? m.text ?? "").trim();
      return role && content ? { role, content } : null;
    })
    .filter(Boolean)
    .slice(-maxTurns * 2);
}

export function createChatApi({ baseUrl, adminKey = "", timeoutMs = 60000, fetchImpl } = {}) {
  if (!baseUrl) throw new Error("createChatApi: baseUrl is required (set your frontend API URL env var)");
  const root = baseUrl.replace(/\/+$/, "");
  const doFetch = fetchImpl || ((...args) => globalThis.fetch(...args));

  async function request(path, { method = "GET", json, body, admin = false, signal } = {}) {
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
      res = await doFetch(`${root}${path}`, {
        method, headers, signal: controller.signal,
        body: json !== undefined ? JSON.stringify(json) : body,
      });
    } catch (e) {
      if (signal?.aborted && !timedOut) throw e;                     // caller cancelled: let AbortError through
      throw new ApiError({ code: timedOut ? "timeout" : "network_error", message: "Network request failed" });
    } finally {
      clearTimeout(timer);
    }

    let data = null;
    try { data = await res.json(); } catch { /* non-JSON body, e.g. a proxy error page */ }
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
    /** GET /api/health -> { status, ready, indexed_chunks, ... } */
    health: (opts) => request("/api/health", opts),

    /**
     * POST /api/chat -> { answer, sources: [{source, page, score, snippet}], used_knowledge_base }
     * Empty messages are rejected locally without calling the server.
     */
    sendMessage(message, history = [], opts = {}) {
      const text = typeof message === "string" ? message.trim() : "";
      if (!text) return Promise.reject(new ApiError({ code: "empty_message", message: "Please type a message first." }));
      return request("/api/chat", { method: "POST", json: { message: text, history }, ...opts });
    },

    /* ---- admin (needs adminKey; for a protected admin page / testing, not a public site) ---- */
    listDocuments: (opts) => request("/api/documents", { admin: true, ...opts }),
    uploadDocument(file, opts) {
      const form = new FormData();
      form.append("file", file);
      return request("/api/documents/upload", { method: "POST", body: form, admin: true, ...opts });
    },
    deleteDocument: (documentId, opts) =>
      request(`/api/documents/${encodeURIComponent(documentId)}`, { method: "DELETE", admin: true, ...opts }),
  };
}
