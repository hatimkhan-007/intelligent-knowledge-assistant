import Logo from "./Logo";
import Markdown from "./Markdown";
import { CopyIcon, DocIcon, RefreshIcon, ThumbDownIcon, ThumbUpIcon } from "./Icons";

const time = (ts) => new Date(ts).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

export function UserMessage({ m, name }) {
  return (
    <div className="rise flex justify-end">
      <div className="max-w-[85%] sm:max-w-[75%]">
        <p className="mb-1.5 text-right text-xs text-faint">
          {name} · {time(m.ts)}
        </p>
        <div className="whitespace-pre-wrap break-words rounded-2xl rounded-tr-md border border-line-strong bg-ink-raised px-4 py-3">{m.content}</div>
      </div>
    </div>
  );
}

export function AssistantMessage({ m, isLast, onCopy, onRegenerate, onFeedback, onOpenSources, onCite }) {
  const sources = m.sources || [];
  return (
    <div className="rise flex gap-3.5">
      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white text-ink">
        <Logo size={18} />
      </span>
      <div className="min-w-0 flex-1">
        <p className="mb-1.5 text-xs text-faint">Assistant · {time(m.ts)}</p>

        {m.error ? (
          <div role="alert" className="rounded-lg border border-bad/40 bg-bad/10 px-4 py-3 text-bad">
            {m.content}
          </div>
        ) : (
          <>
            <Markdown text={m.content} onCite={(n) => onCite(m, n)} />

            {m.usedKnowledgeBase === false && (
              <p className="mt-3 text-sm text-warn">No matching passage was found in your documents, so this reply is not sourced.</p>
            )}

            {sources.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-2">
                {sources.map((s, i) => (
                  <button
                    key={`${s.source}-${s.page}-${i}`}
                    onClick={() => onOpenSources(m, i)}
                    className="flex max-w-full items-center gap-2 rounded-lg border border-line-strong px-3 py-1.5 text-left text-sm transition hover:border-white hover:bg-white/8"
                  >
                    <DocIcon width={15} height={15} className="shrink-0 text-mist" />
                    <span className="truncate">{s.source}</span>
                    {s.page != null && <span className="shrink-0 text-faint">p. {s.page}</span>}
                  </button>
                ))}
              </div>
            )}

            <div className="-ml-2 mt-3 flex flex-wrap items-center gap-0.5 text-sm text-faint">
              <button onClick={() => onCopy(m)} className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 hover:bg-white/8 hover:text-white">
                <CopyIcon width={15} height={15} /> Copy
              </button>
              {isLast && (
                <button onClick={onRegenerate} className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 hover:bg-white/8 hover:text-white">
                  <RefreshIcon width={15} height={15} /> Regenerate
                </button>
              )}
              <button
                onClick={() => onFeedback(m, "up")}
                aria-pressed={m.feedback === "up"}
                className={`rounded-lg p-1.5 hover:bg-white/8 hover:text-white ${m.feedback === "up" ? "text-white" : ""}`}
                aria-label="Helpful"
              >
                <ThumbUpIcon width={15} height={15} fill={m.feedback === "up" ? "currentColor" : "none"} />
              </button>
              <button
                onClick={() => onFeedback(m, "down")}
                aria-pressed={m.feedback === "down"}
                className={`rounded-lg p-1.5 hover:bg-white/8 hover:text-white ${m.feedback === "down" ? "text-white" : ""}`}
                aria-label="Not helpful"
              >
                <ThumbDownIcon width={15} height={15} fill={m.feedback === "down" ? "currentColor" : "none"} />
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export function Thinking() {
  return (
    <div className="rise flex items-center gap-3.5" role="status" aria-label="Assistant is searching your documents">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white text-ink">
        <Logo size={18} mode="thinking" />
      </span>
      <span className="text-sm text-mist">Searching your documents…</span>
    </div>
  );
}
