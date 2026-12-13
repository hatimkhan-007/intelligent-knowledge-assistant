// Runs the browser client against a LIVE backend over real HTTP.  Usage: node smoke.mjs <baseUrl> <origin> <adminKey>
import { createChatApi, ApiError, friendlyMessage, toHistory } from "./chatApi.js";

const [baseUrl, origin, adminKey] = process.argv.slice(2);
const api = createChatApi({ baseUrl, adminKey, timeoutMs: 10000 });
let failures = 0;
const ok = (cond, label, extra = "") => { console.log(`${cond ? "PASS" : "FAIL"}  ${label}${extra ? "  -> " + extra : ""}`); if (!cond) failures++; };
const rejects = async (p) => { try { await p; return null; } catch (e) { return e; } };

// 1. CORS preflight exactly as a browser would send it
const pre = await fetch(`${baseUrl}/api/chat`, { method: "OPTIONS", headers: {
  Origin: origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type" } });
ok(pre.status < 300 && pre.headers.get("access-control-allow-origin") === origin, "CORS preflight allows the frontend origin", `${pre.status}`);
const evil = await fetch(`${baseUrl}/api/chat`, { method: "OPTIONS", headers: {
  Origin: "http://evil.example", "Access-Control-Request-Method": "POST" } });
ok(!evil.headers.get("access-control-allow-origin"), "CORS preflight refuses other origins");

// 2. health
const health = await api.health();
ok(health.status === "ok" && health.indexed_chunks > 0, "GET /api/health", `chunks=${health.indexed_chunks} ready=${health.ready}`);

// 3. chat -> RAG answer + sources
const first = await api.sendMessage("When is the support team available?");
ok(/Monday to Friday/.test(first.answer) && first.used_knowledge_base, "POST /api/chat returns a grounded answer", first.answer.slice(0, 60));
ok(first.sources[0]?.source === "support_policy.txt", "sources are returned", JSON.stringify(first.sources[0]?.source));
const pdf = await api.sendMessage("What is the maximum upload size for assignments?");
ok(pdf.sources[0]?.source === "handbook.pdf" && pdf.sources[0]?.page === 2, "PDF page number is returned", `page ${pdf.sources[0]?.page}`);

// 4. history from UI-shaped messages
const uiMessages = [
  { sender: "user", text: "When is the support team available?" },
  { sender: "bot", text: first.answer },
  { sender: "bot", text: "boom", error: true },
];
const history = toHistory(uiMessages);
ok(history.length === 2 && history[1].role === "assistant", "toHistory maps UI messages and drops errors");
const follow = await api.sendMessage("Is that the same for them?", history);
ok(follow.sources[0]?.source === "support_policy.txt", "follow-up with history resolves", follow.sources[0]?.source);

// 5. unrelated question -> honest refusal, no sources
const off = await api.sendMessage("What is the capital of France?");
ok(!off.used_knowledge_base && off.sources.length === 0, "unrelated question has no sources");

// 6. errors are typed and user-friendly
const empty = await rejects(api.sendMessage("   "));
ok(empty instanceof ApiError && empty.code === "empty_message", "empty message rejected locally", friendlyMessage(empty));
const tooLong = await rejects(api.sendMessage("x".repeat(5000)));
ok(tooLong?.status === 400 && tooLong.code === "validation_error" && !!tooLong.requestId, "server validation error mapped", friendlyMessage(tooLong));
const down = await rejects(createChatApi({ baseUrl: "http://127.0.0.1:9", timeoutMs: 3000 }).health());
ok(down?.code === "network_error", "unreachable server -> network_error", friendlyMessage(down));
const noKey = await rejects(createChatApi({ baseUrl, adminKey: "wrong" }).listDocuments());
ok(noKey?.status === 401 && noKey.code === "unauthorized", "wrong admin key -> 401", friendlyMessage(noKey));

// 7. admin: upload -> list -> chat finds it -> delete
const form = new Blob(["The campus gym opens at six in the morning."], { type: "text/plain" });
const up = await api.uploadDocument(new File([form], "gym.txt"));
ok(up.status === "indexed" && up.document_id?.length === 16, "POST /api/documents/upload", up.document_id);
const gym = await api.sendMessage("When does the campus gym open?");
ok(gym.sources[0]?.source === "gym.txt", "uploaded document is immediately searchable");
const list = await api.listDocuments();
ok(list.documents.some((d) => d.document_id === up.document_id), "GET /api/documents lists it", `${list.total_documents} documents`);
const bad = await rejects(api.uploadDocument(new File(["MZ"], "virus.exe")));
ok(bad?.status === 415, "unsupported file type -> 415", friendlyMessage(bad));
const del = await api.deleteDocument(up.document_id);
ok(del.deleted === true, "DELETE /api/documents/{id}");
const gone = await api.sendMessage("When does the campus gym open?");
ok(!gone.used_knowledge_base, "deleted document is no longer used");
const missing = await rejects(api.deleteDocument(up.document_id));
ok(missing?.status === 404, "deleting again -> 404");

console.log(failures ? `\n${failures} check(s) FAILED` : "\nAll frontend-client checks passed");
process.exit(failures ? 1 : 0);
