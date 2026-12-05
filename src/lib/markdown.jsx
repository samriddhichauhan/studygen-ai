// A small, safe Markdown renderer for model output. It builds React elements
// (never HTML strings), so nothing the model writes can inject markup.
// Supports paragraphs, bullet and numbered lists, headings, **bold**,
// *italic*, `code`, and turns "page 5" / "p. 5" mentions into page links.

const BULLET = /^\s*(?:[-*•]|•)\s+(.*)$/;
const NUMBERED = /^\s*(\d+)[.)]\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;
const BOLD_LINE = /^\s*\*\*([^*]+)\*\*:?\s*$/;

export function Markdown({ text, onPage }) {
  const blocks = parseBlocks(text || "");
  return (
    <div className="prose-study">
      {blocks.map((b, i) => {
        if (b.type === "ul")
          return (
            <ul key={i}>
              {b.items.map((it, j) => (
                <li key={j}>{inline(it, onPage)}</li>
              ))}
            </ul>
          );
        if (b.type === "ol")
          return (
            <ol key={i} start={b.start}>
              {b.items.map((it, j) => (
                <li key={j}>{inline(it, onPage)}</li>
              ))}
            </ol>
          );
        if (b.type === "h") return <h4 key={i}>{inline(b.text, onPage)}</h4>;
        return <p key={i}>{inline(b.text, onPage)}</p>;
      })}
    </div>
  );
}

function parseBlocks(text) {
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

  for (const raw of text.replace(/\r\n?/g, "\n").split("\n")) {
    const line = raw.trimEnd();
    if (!line.trim()) {
      flushPara();
      flushList();
      continue;
    }
    let m;
    if ((m = line.match(HEADING)) || (m = line.match(BOLD_LINE))) {
      flushPara();
      flushList();
      blocks.push({ type: "h", text: m[1] });
    } else if ((m = line.match(BULLET))) {
      flushPara();
      if (list?.type !== "ul") {
        flushList();
        list = { type: "ul", items: [] };
      }
      list.items.push(m[1]);
    } else if ((m = line.match(NUMBERED))) {
      flushPara();
      if (list?.type !== "ol") {
        flushList();
        list = { type: "ol", start: Number(m[1]), items: [] };
      }
      list.items.push(m[2]);
    } else if (list && /^\s{2,}/.test(raw)) {
      // Indented continuation of the previous list item.
      list.items[list.items.length - 1] += " " + line.trim();
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara();
  flushList();
  return blocks;
}

const TOKEN = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|\b(?:pages?|p\.)\s?\d+(?:\s?(?:[-–,]|and)\s?\d+)*)/gi;

function inline(text, onPage) {
  const out = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(<strong key={key++}>{t.slice(2, -2)}</strong>);
    else if (t.startsWith("`")) out.push(<code key={key++}>{t.slice(1, -1)}</code>);
    else if (t.startsWith("*")) out.push(<em key={key++}>{t.slice(1, -1)}</em>);
    else if (onPage) {
      const first = Number(t.match(/\d+/)[0]);
      out.push(
        <button
          key={key++}
          type="button"
          onClick={() => onPage(first)}
          className="rounded px-0.5 font-medium text-accent underline decoration-accent/30 underline-offset-2 hover:decoration-accent"
        >
          {t}
        </button>
      );
    } else out.push(t);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}
