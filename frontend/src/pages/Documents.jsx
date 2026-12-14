import { useCallback, useEffect, useRef, useState } from "react";
import AppShell from "../components/AppShell";
import { Alert, Button, Field } from "../components/ui";
import { DocIcon, RefreshIcon, TrashIcon, UploadIcon } from "../components/Icons";
import { useToast } from "../context/ToastContext";
import { API_URL, createChatApi, friendlyMessage } from "../lib/chatApi";

const KEY = "lohanis:adminKey"; // sessionStorage only: cleared when the tab closes

const fmtSize = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
const fmtDate = (s) => (s ? new Date(s).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "");

export default function Documents() {
  const toast = useToast();
  const [adminKey, setAdminKey] = useState(() => sessionStorage.getItem(KEY) || "");
  const [keyInput, setKeyInput] = useState("");
  const [docs, setDocs] = useState(null);
  const [totals, setTotals] = useState({ documents: 0, chunks: 0 });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [confirmId, setConfirmId] = useState(null);
  const fileRef = useRef(null);

  const api = useCallback(() => createChatApi({ baseUrl: API_URL, adminKey }), [adminKey]);

  const load = useCallback(async () => {
    if (!adminKey) return;
    setError("");
    try {
      const r = await api().listDocuments();
      setDocs(r.documents);
      setTotals({ documents: r.total_documents, chunks: r.total_chunks });
    } catch (e) {
      setDocs(null);
      setError(friendlyMessage(e));
      if (e.code === "unauthorized") { sessionStorage.removeItem(KEY); setAdminKey(""); }
    }
  }, [adminKey, api]);

  useEffect(() => { load(); }, [load]);

  async function upload(files) {
    const list = [...files];
    if (!list.length) return;
    setBusy(true);
    for (const f of list) {
      if (!/\.(pdf|txt)$/i.test(f.name)) { toast(`${f.name}: only PDF and TXT files are supported.`, "error"); continue; }
      try {
        const r = await api().uploadDocument(f);
        const msg = { indexed: "indexed", updated: "updated", unchanged: "is already indexed", duplicate: "duplicates an existing file" }[r.status] || r.status;
        toast(`${f.name} ${msg}.`);
      } catch (e) {
        toast(`${f.name}: ${friendlyMessage(e)}`, "error");
      }
    }
    setBusy(false);
    if (fileRef.current) fileRef.current.value = "";
    load();
  }

  async function remove(d) {
    setConfirmId(null);
    try {
      await api().deleteDocument(d.document_id);
      toast(`${d.filename} deleted.`);
      load();
    } catch (e) { toast(friendlyMessage(e), "error"); }
  }

  async function reindex() {
    setBusy(true);
    try {
      const r = await api().reindex();
      toast(`Re-index finished. ${r.total_chunks} passages indexed.`);
      load();
    } catch (e) { toast(friendlyMessage(e), "error"); }
    setBusy(false);
  }

  const saveKey = (e) => {
    e.preventDefault();
    if (!keyInput.trim()) return;
    sessionStorage.setItem(KEY, keyInput.trim());
    setAdminKey(keyInput.trim());
    setKeyInput("");
  };

  return (
    <AppShell title="Documents" subtitle="Manage the files the assistant answers from">
      {!adminKey ? (
        <form onSubmit={saveKey} className="max-w-md space-y-5">
          <p className="text-mist">Managing documents needs the admin key set as <code className="rounded bg-ink-raised px-1.5 py-0.5 text-white">ADMIN_API_KEY</code> on the server. It is kept only for this browser tab.</p>
          {error && <Alert>{error}</Alert>}
          <Field label="Admin key" type="password" autoComplete="off" value={keyInput} onChange={(e) => setKeyInput(e.target.value)} />
          <Button type="submit">Unlock</Button>
        </form>
      ) : (
        <div className="space-y-6">
          {error && <Alert>{error}</Alert>}

          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
            className={`flex flex-col items-center gap-3 rounded-2xl border border-dashed p-8 text-center transition ${drag ? "border-white bg-white/8" : "border-line-strong"}`}
          >
            <UploadIcon width={26} height={26} />
            <p>
              Drop PDF or TXT files here, or{" "}
              <button onClick={() => fileRef.current?.click()} className="font-semibold underline underline-offset-4">choose files</button>
            </p>
            <p className="text-sm text-faint">Files up to 10 MB. Scanned PDFs without text can't be indexed.</p>
            <input ref={fileRef} type="file" accept=".pdf,.txt" multiple hidden onChange={(e) => upload(e.target.files)} />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-mist">
              {totals.documents} {totals.documents === 1 ? "document" : "documents"} · {totals.chunks} passages
            </p>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={reindex} loading={busy} title="Sync the index with the server's knowledge_docs folder"><RefreshIcon width={16} height={16} /> Re-index</Button>
              <Button variant="quiet" onClick={() => { sessionStorage.removeItem(KEY); setAdminKey(""); setDocs(null); }}>Lock</Button>
            </div>
          </div>

          {docs === null && !error ? (
            <div className="grid place-items-center py-10"><span className="h-5 w-5 animate-spin rounded-full border-2 border-white border-t-transparent" /></div>
          ) : docs?.length === 0 ? (
            <p className="rounded-xl border border-line p-6 text-center text-mist">No documents yet. Upload one to start asking questions.</p>
          ) : (
            <ul className="divide-y divide-line rounded-xl border border-line">
              {docs?.map((d) => (
                <li key={d.document_id} className="flex items-center gap-4 px-4 py-3.5">
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-white/10"><DocIcon /></span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-semibold">{d.title && d.title !== d.filename ? d.title : d.filename}</p>
                    <p className="truncate text-sm text-faint">
                      {d.filename} · {d.chunks} passages{d.page_count ? ` · ${d.page_count} pages` : ""} · {fmtSize(d.size_bytes)} · {fmtDate(d.indexed_at)}
                    </p>
                  </div>
                  {confirmId === d.document_id ? (
                    <div className="flex items-center gap-1">
                      <Button variant="danger" className="!px-3 !py-1.5" onClick={() => remove(d)}>Delete</Button>
                      <Button variant="quiet" className="!px-3 !py-1.5" onClick={() => setConfirmId(null)}>Cancel</Button>
                    </div>
                  ) : (
                    <button onClick={() => setConfirmId(d.document_id)} className="rounded-lg p-2 text-faint hover:bg-white/8 hover:text-bad" aria-label={`Delete ${d.filename}`}>
                      <TrashIcon />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </AppShell>
  );
}
