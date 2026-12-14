import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Logo from "../components/Logo";
import Sidebar from "../components/Sidebar";
import SourcesPanel from "../components/SourcesPanel";
import { AssistantMessage, Thinking, UserMessage } from "../components/Message";
import { MenuIcon, SendIcon, StopIcon } from "../components/Icons";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { friendlyMessage, publicApi, toHistory } from "../lib/chatApi";
import { loadConversations, newId, saveConversations, titleFrom } from "../lib/store";

const MAX_CHARS = 2000;
const SUGGESTIONS = [
  "What should I do to keep my account secure?",
  "What is the maximum file size for assignment uploads?",
  "What plans are available and how does billing work?",
  "When is customer support open?",
];

function useHealth() {
  const [state, setState] = useState({ label: "Checking…", tone: "warn" });
  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const h = await publicApi.health();
        if (!alive) return;
        if (h.indexing) setState({ label: "Indexing documents", tone: "warn" });
        else if (!h.ready) setState({ label: "No documents indexed", tone: "warn" });
        else setState({ label: "System ready", tone: "ok" });
      } catch {
        if (alive) setState({ label: "Server offline", tone: "bad" });
      }
    };
    check();
    const t = setInterval(check, 30000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return state;
}

export default function Chat() {
  const { user } = useAuth();
  const toast = useToast();
  const health = useHealth();
  const name = user?.displayName?.split(" ")[0] || "You";

  const [conversations, setConversations] = useState(() => loadConversations(user.uid));
  const [activeId, setActiveId] = useState(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [panel, setPanel] = useState(null); // { sources, focus }
  const abortRef = useRef(null);
  const scrollRef = useRef(null);
  const textareaRef = useRef(null);

  const active = useMemo(() => conversations.find((c) => c.id === activeId) || null, [conversations, activeId]);
  const messages = active?.messages || [];

  useEffect(() => saveConversations(user.uid, conversations), [conversations, user.uid]);

  useEffect(() => {
    if (messages.length === 0) return;
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending]);

  // grow the textarea with its content
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  const patchConversation = useCallback((id, fn) => {
    setConversations((list) => list.map((c) => (c.id === id ? { ...fn(c), updatedAt: Date.now() } : c)).sort((a, b) => b.updatedAt - a.updatedAt));
  }, []);

  async function ask(text, convoId, priorMessages) {
    const controller = new AbortController();
    abortRef.current = controller;
    setSending(true);
    try {
      const res = await publicApi.sendMessage(text, toHistory(priorMessages), { signal: controller.signal });
      const reply = { id: newId(), role: "assistant", content: res.answer, sources: res.sources || [], usedKnowledgeBase: res.used_knowledge_base, ts: Date.now() };
      patchConversation(convoId, (c) => ({ ...c, messages: [...c.messages, reply] }));
    } catch (e) {
      if (e?.name === "AbortError") return;
      const reply = { id: newId(), role: "assistant", content: friendlyMessage(e), error: true, ts: Date.now() };
      patchConversation(convoId, (c) => ({ ...c, messages: [...c.messages, reply] }));
    } finally {
      setSending(false);
      abortRef.current = null;
    }
  }

  function send(textArg) {
    const text = (textArg ?? input).trim();
    if (!text || sending) return;
    if (text.length > MAX_CHARS) return toast(`Messages can be up to ${MAX_CHARS} characters.`, "error");

    const userMsg = { id: newId(), role: "user", content: text, ts: Date.now() };
    let convoId = activeId;
    let prior = messages;
    if (!convoId) {
      convoId = newId();
      prior = [];
      const convo = { id: convoId, title: titleFrom(text), messages: [userMsg], updatedAt: Date.now() };
      setConversations((list) => [convo, ...list]);
      setActiveId(convoId);
    } else {
      patchConversation(convoId, (c) => ({ ...c, messages: [...c.messages, userMsg] }));
    }
    setInput("");
    setPanel(null);
    ask(text, convoId, prior);
  }

  function regenerate() {
    if (sending || !active) return;
    const msgs = [...active.messages];
    while (msgs.length && msgs[msgs.length - 1].role === "assistant") msgs.pop();
    const lastUser = msgs[msgs.length - 1];
    if (!lastUser) return;
    patchConversation(active.id, (c) => ({ ...c, messages: msgs }));
    ask(lastUser.content, active.id, msgs.slice(0, -1));
  }

  function stop() {
    abortRef.current?.abort();
    setSending(false);
  }

  const newChat = () => { stop(); setActiveId(null); setPanel(null); setInput(""); textareaRef.current?.focus(); };
  const select = (id) => { stop(); setActiveId(id); setPanel(null); };
  const remove = (id) => {
    setConversations((list) => list.filter((c) => c.id !== id));
    if (id === activeId) setActiveId(null);
  };

  const copy = async (m) => {
    try { await navigator.clipboard.writeText(m.content); toast("Answer copied."); }
    catch { toast("Copy is blocked by your browser.", "error"); }
  };
  const feedback = (m, value) =>
    patchConversation(active.id, (c) => ({ ...c, messages: c.messages.map((x) => (x.id === m.id ? { ...x, feedback: x.feedback === value ? null : value } : x)) }));
  const openSources = (m, focus = 0) => setPanel({ sources: m.sources || [], focus });
  const cite = (m, n) => (m.sources?.length ? openSources(m, Math.min(n - 1, m.sources.length - 1)) : null);

  const onKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  };

  const lastAssistantIdx = messages.map((m) => m.role).lastIndexOf("assistant");
  const tone = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad" }[health.tone];

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar conversations={conversations} activeId={activeId} onSelect={select} onNew={newChat} onDelete={remove} open={menuOpen} onClose={() => setMenuOpen(false)} />

      <div className="flex min-w-0 flex-1">
        <section className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center gap-3 border-b border-line px-4 py-3.5 sm:px-6">
            <button className="rounded-lg p-2 text-mist hover:bg-white/8 lg:hidden" onClick={() => setMenuOpen(true)} aria-label="Open menu">
              <MenuIcon />
            </button>
            <div className="min-w-0 flex-1">
              <h1 className="truncate font-display text-lg font-semibold">{active?.title || "Knowledge chat"}</h1>
              <p className="hidden truncate text-sm text-faint sm:block">Ask questions across your uploaded documents</p>
            </div>
            <span className="flex items-center gap-2 rounded-full border border-line-strong px-3 py-1.5 text-xs font-medium text-mist">
              <span className={`h-2 w-2 rounded-full ${tone}`} /> {health.label}
            </span>
          </header>

          <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 sm:px-6">
            <div className="mx-auto w-full max-w-3xl space-y-8 py-8">
              {messages.length === 0 ? (
                <div className="pt-2 sm:pt-14">
                  <Logo size={56} mode="assemble" />
                  <h2 className="mt-5 font-display text-3xl font-semibold leading-tight sm:mt-6 sm:text-5xl">
                    Hello, {name}.
                    <br />
                    What do you need to find?
                  </h2>
                  <p className="mt-3 max-w-xl text-base text-mist sm:mt-4 sm:text-lg">Answers come only from your indexed documents, with the file and page shown beside each one.</p>
                  <div className="mt-8 grid gap-2.5 sm:mt-10 sm:grid-cols-2 sm:gap-3">
                    {SUGGESTIONS.map((s) => (
                      <button key={s} onClick={() => send(s)} className="rounded-xl border border-line-strong px-4 py-3 text-left text-sm transition sm:p-4 sm:text-base hover:border-white hover:bg-white/8">
                        {s}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m, i) =>
                  m.role === "user" ? (
                    <UserMessage key={m.id} m={m} name={name} />
                  ) : (
                    <AssistantMessage key={m.id} m={m} isLast={i === lastAssistantIdx && !sending} onCopy={copy} onRegenerate={regenerate} onFeedback={feedback} onOpenSources={openSources} onCite={cite} />
                  ),
                )
              )}
              {sending && <Thinking />}
            </div>
          </div>

          <div className="px-4 pb-4 sm:px-6">
            <div className="mx-auto max-w-3xl">
              <div className="flex items-end gap-2 rounded-2xl border border-line-strong bg-ink-raised p-2.5 transition focus-within:border-white">
                <textarea
                  ref={textareaRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={onKeyDown}
                  rows={1}
                  maxLength={MAX_CHARS + 200}
                  placeholder="Ask a question about your documents…"
                  aria-label="Message"
                  className="max-h-44 min-h-[2.5rem] flex-1 resize-none bg-transparent px-2.5 py-2 text-white placeholder:text-faint focus:outline-none"
                />
                {sending ? (
                  <button onClick={stop} className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-line-strong hover:bg-white/10" aria-label="Stop generating">
                    <StopIcon />
                  </button>
                ) : (
                  <button
                    onClick={() => send()}
                    disabled={!input.trim()}
                    className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white text-ink transition hover:bg-white/90 disabled:opacity-35"
                    aria-label="Send message"
                  >
                    <SendIcon />
                  </button>
                )}
              </div>
              <div className="mt-2 flex justify-between gap-4 px-1 text-xs text-faint">
                <span>AI answers can be wrong. Check important details in the cited documents.</span>
                <span className={input.length > MAX_CHARS ? "text-bad" : ""}>{input.length > 0 ? `${input.length}/${MAX_CHARS}` : <span className="hidden sm:inline">Shift + Enter for a new line</span>}</span>
              </div>
            </div>
          </div>
        </section>

        {panel && <SourcesPanel sources={panel.sources} focus={panel.focus} onClose={() => setPanel(null)} />}
      </div>
    </div>
  );
}
