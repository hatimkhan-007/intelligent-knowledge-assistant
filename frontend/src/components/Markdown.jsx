import { Fragment } from "react";

// Small, safe renderer (no innerHTML): paragraphs, bullet/numbered lists, **bold**, `code`, and [n] citations.
function inline(text, onCite, keyBase) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[\d+\])/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    const k = `${keyBase}-${i++}`;
    if (tok.startsWith("**")) out.push(<strong key={k}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith("`")) out.push(<code key={k}>{tok.slice(1, -1)}</code>);
    else {
      const n = Number(tok.slice(1, -1));
      out.push(
        <button
          key={k}
          type="button"
          onClick={() => onCite?.(n)}
          className="mx-0.5 inline-grid h-[1.15rem] min-w-[1.15rem] -translate-y-px place-items-center rounded bg-white/15 px-1 align-baseline text-[0.7rem] font-semibold leading-none hover:bg-white hover:text-ink"
          aria-label={`Source ${n}`}
        >
          {n}
        </button>,
      );
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export default function Markdown({ text, onCite }) {
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  const blocks = [];
  let para = [];
  let list = null;

  const flushPara = () => {
    if (para.length) blocks.push({ type: "p", text: para.join(" ") });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)/);
    if (!line.trim()) {
      flushPara();
      flushList();
    } else if (bullet || numbered) {
      flushPara();
      const type = bullet ? "ul" : "ol";
      if (!list || list.type !== type) {
        flushList();
        list = { type, items: [] };
      }
      list.items.push((bullet || numbered)[1]);
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara();
  flushList();

  return (
    <div className="prose-answer">
      {blocks.map((b, bi) =>
        b.type === "p" ? (
          <p key={bi}>{inline(b.text, onCite, bi)}</p>
        ) : b.type === "ul" ? (
          <ul key={bi} className="list-disc marker:text-faint">
            {b.items.map((it, ii) => <li key={ii}>{inline(it, onCite, `${bi}-${ii}`)}</li>)}
          </ul>
        ) : (
          <ol key={bi} className="list-decimal marker:text-faint">
            {b.items.map((it, ii) => <li key={ii}>{inline(it, onCite, `${bi}-${ii}`)}</li>)}
          </ol>
        ),
      )}
    </div>
  );
}

export { Fragment };
