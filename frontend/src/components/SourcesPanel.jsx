import { CloseIcon, DocIcon } from "./Icons";

export default function SourcesPanel({ sources = [], focus = 0, onClose }) {
  return (
    <aside className="fixed inset-y-0 right-0 z-40 flex w-full max-w-sm flex-col border-l border-line bg-ink-deep shadow-2xl xl:static xl:z-auto xl:shadow-none" aria-label="Sources">
      <div className="flex items-center justify-between border-b border-line px-5 py-4">
        <h2 className="font-display text-lg font-semibold">Sources</h2>
        <button onClick={onClose} className="rounded-lg p-2 text-mist hover:bg-white/8 hover:text-white" aria-label="Close sources">
          <CloseIcon />
        </button>
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {sources.length === 0 && <p className="text-sm text-mist">Select an answer's source chip to see the passage it used.</p>}
        {sources.map((s, i) => {
          const pct = Math.max(0, Math.min(1, Number(s.score) || 0));
          return (
            <article
              key={i}
              className={`rounded-xl border p-4 ${i === focus ? "border-white bg-ink-raised" : "border-line bg-ink"}`}
            >
              <div className="flex items-start gap-3">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/10">
                  <DocIcon width={17} height={17} />
                </span>
                <div className="min-w-0">
                  <h3 className="truncate font-sans text-sm font-semibold tracking-normal">{s.source}</h3>
                  <p className="text-xs text-faint">{s.page != null ? `Page ${s.page}` : "Text file"}</p>
                </div>
              </div>
              {s.snippet && <p className="mt-3 border-l-2 border-line-strong pl-3 text-sm leading-relaxed text-mist">{s.snippet}</p>}
              <div className="mt-3 flex items-center gap-3 text-xs text-faint">
                <span>Match</span>
                <span className="h-1 flex-1 overflow-hidden rounded-full bg-line-strong">
                  <span className="block h-full rounded-full bg-white" style={{ width: `${pct * 100}%` }} />
                </span>
                <span className="tabular-nums text-mist">{pct.toFixed(2)}</span>
              </div>
            </article>
          );
        })}
      </div>
    </aside>
  );
}
