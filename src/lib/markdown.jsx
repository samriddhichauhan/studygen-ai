// A small, safe Markdown renderer for model output. It builds React elements
// (never HTML strings), so nothing the model writes can inject markup.
// Supports paragraphs, bullet and numbered lists (one level of nesting),
// headings, tables, block quotes, **bold**, *italic*, `code`, and turns
// "page 5" / "p. 5" / "pp. 5–6" mentions into page links.
//
// `rich` (study notes) keeps heading levels (## / ### / ####) and gives headings
// ids for the table of contents; without it every heading is a small h4, as
// chat answers and summaries have always shown them.
import { headingId } from "./headingId";

const BULLET = /^(\s*)(?:[-*•])\s+(.*)$/;
const NUMBERED = /^(\s*)(\d+)[.)]\s+(.*)$/;
const HEADING = /^\s*(#{1,6})\s+(.*)$/;
const BOLD_LINE = /^\s*\*\*([^*]+)\*\*:?\s*$/;
const TABLE_DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

export function Markdown({ text, onPage, rich = false, idPrefix = "" }) {
  const blocks = parseBlocks(text || "");
  return <div className={rich ? "prose-study prose-notes" : "prose-study"}>{renderBlocks(blocks, { onPage, rich, idPrefix })}</div>;
}

function renderBlocks(blocks, opts) {
  const { onPage, rich, idPrefix } = opts;
  return blocks.map((b, i) => {
    if (b.type === "ul" || b.type === "ol") return renderList(b, i, onPage);
    if (b.type === "h") {
      if (!rich) return <h4 key={i}>{inline(b.text, onPage)}</h4>;
      const Tag = `h${Math.min(Math.max(b.level, 2), 5)}`;
      return (
        <Tag key={i} id={headingId(idPrefix, b.text)}>
          {inline(b.text, onPage)}
        </Tag>
      );
    }
    if (b.type === "table")
      return (
        <div key={i} className="table-wrap">
          <table>
            <thead>
              <tr>
                {b.head.map((c, j) => (
                  <th key={j}>{inline(c, onPage)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {b.rows.map((row, r) => (
                <tr key={r}>
                  {b.head.map((_, j) => (
                    <td key={j}>{inline(row[j] || "", onPage)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    if (b.type === "quote") {
      // Content that is not (or not reliably) from the PDF gets the amber call-out.
      const ai = /^\s*\*\*(AI explanation|Check against the PDF)/i.test(b.lines.find((l) => l.trim()) || "");
      return (
        <blockquote key={i} className={ai ? "callout callout-ai" : "callout"}>
          {renderBlocks(parseBlocks(b.lines.join("\n")), { ...opts, rich: false })}
        </blockquote>
      );
    }
    return <p key={i}>{inline(b.text, onPage)}</p>;
  });
}

function renderList(b, key, onPage) {
  const items = b.items.map((it, j) => (
    <li key={j}>
      {inline(it.text, onPage)}
      {it.children && renderList(it.children, "c", onPage)}
    </li>
  ));
  return b.type === "ul" ? (
    <ul key={key}>{items}</ul>
  ) : (
    <ol key={key} start={b.start}>
      {items}
    </ol>
  );
}

function cells(line) {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function parseBlocks(text) {
  const blocks = [];
  let para = [];
  let list = null;
  const lines = text.replace(/\r\n?/g, "\n").split("\n");

  const flushPara = () => {
    if (para.length) blocks.push({ type: "p", text: para.join(" ") });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };

  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const line = raw.trimEnd();
    if (!line.trim()) {
      flushPara();
      flushList();
      continue;
    }
    let m;
    if (line.trim().startsWith("|") && i + 1 < lines.length && TABLE_DIVIDER.test(lines[i + 1])) {
      flushPara();
      flushList();
      const head = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]));
      i -= 1;
      blocks.push({ type: "table", head, rows });
    } else if (/^\s*>/.test(line)) {
      flushPara();
      flushList();
      const quote = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      i -= 1;
      blocks.push({ type: "quote", lines: quote });
    } else if ((m = line.match(HEADING))) {
      flushPara();
      flushList();
      blocks.push({ type: "h", level: m[1].length, text: m[2] });
    } else if ((m = line.match(BOLD_LINE))) {
      flushPara();
      flushList();
      blocks.push({ type: "h", level: 5, text: m[1] });
    } else if ((m = line.match(BULLET)) || (m = line.match(NUMBERED))) {
      flushPara();
      const ordered = m.length === 4;
      const indent = m[1].replace(/\t/g, "  ").length;
      const textOf = ordered ? m[3] : m[2];
      const type = ordered ? "ol" : "ul";
      const parent = list?.items[list.items.length - 1];
      if (indent >= 2 && parent) {
        // A nested item (one level deep, e.g. a formula's variables).
        if (!parent.children) parent.children = { type, start: ordered ? Number(m[2]) : undefined, items: [] };
        parent.children.items.push({ text: textOf });
        continue;
      }
      if (list?.type !== type) {
        flushList();
        list = { type, start: ordered ? Number(m[2]) : undefined, items: [] };
      }
      list.items.push({ text: textOf });
    } else if (list && /^\s{2,}/.test(raw)) {
      // Indented continuation of the previous list item: a new line within it.
      const last = list.items[list.items.length - 1];
      const target = last.children ? last.children.items[last.children.items.length - 1] : last;
      target.text += "\n" + line.trim();
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara();
  flushList();
  return blocks;
}

const TOKEN =
  // Emphasis markers touch the text they wrap (as in CommonMark): "k * n * d" is
  // multiplication, not italics, and bold text may contain a single "*".
  /(\*\*(?=[^\s*])(?:[^*\n]|\*(?!\*))*?[^\s*]\*\*|`[^`]+`|\*[^*\s](?:[^*\n]*[^*\s])?\*(?!\*)|\b(?:pages?|pp\.|p\.)\s?\d+(?:\s?(?:[-–,]|and)\s?\d+)*|\n)/gi;
// Italic notes the notes use to label content that is not from the PDF.
const LABEL = /^\(?(AI explanation|AI-written form|answer includes AI|unverified|check the values)/i;

function inline(text, onPage) {
  const out = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t === "\n") out.push(<br key={key++} />);
    else if (t.startsWith("**")) out.push(<strong key={key++}>{inline(t.slice(2, -2), onPage)}</strong>);
    else if (t.startsWith("`")) out.push(<code key={key++}>{t.slice(1, -1)}</code>);
    else if (t.startsWith("*")) {
      const body = t.slice(1, -1);
      out.push(
        LABEL.test(body) ? (
          <span key={key++} className="ai-label">
            {body.replace(/^\(|\)$/g, "")}
          </span>
        ) : (
          <em key={key++}>{body}</em>
        )
      );
    } else if (onPage) {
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
