import { useEffect, useRef, useState } from "react";
import Icon from "../../components/Icon";
import CopyButton from "../workspace/CopyButton";
import SaveButton from "../saved/SaveButton";
import { Markdown } from "../../lib/markdown";
import { explainPassage } from "../../lib/study";
import { updateDocument } from "../../lib/library";

const STYLES = [
  { id: "simple", label: "Simple language", short: "Simple", icon: "chat" },
  { id: "detailed", label: "Detailed", short: "Detailed", icon: "book" },
  { id: "examples", label: "Real-world examples", short: "Examples", icon: "target" },
  { id: "steps", label: "Step by step", short: "Steps", icon: "quiz" },
];
const STYLE_NAME = Object.fromEntries(STYLES.map((s) => [s.id, s.label]));
const KEY = "studygen:explain:";
const STYLE_KEY = "studygen:explain-style";

let nextId = 1;
const newId = () => `${Date.now()}-${nextId++}`;

function load(docId) {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY + docId) || "null");
    return saved?.selection?.text ? { ...saved, items: saved.items.filter((m) => !m.pending) } : null;
  } catch {
    return null;
  }
}

/**
 * AI Explain: the passage the student selected in the PDF (or pasted),
 * explained in one of four styles, with follow-up questions. The last
 * explanation thread for each document is kept in this browser.
 */
export default function ExplainPanel({ doc, request, onPage }) {
  const [thread, setThread] = useState(() => load(doc.id)); // { selection: { text, page }, items: [...] }
  const [style, setStyle] = useState(() => localStorage.getItem(STYLE_KEY) || "simple");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const [paste, setPaste] = useState("");
  const handled = useRef(null);
  const threadRef = useRef(thread);
  const bottom = useRef(null);

  useEffect(() => {
    threadRef.current = thread;
    try {
      if (thread) localStorage.setItem(KEY + doc.id, JSON.stringify({ ...thread, items: thread.items.filter((m) => !m.pending) }));
      else localStorage.removeItem(KEY + doc.id);
    } catch {
      /* storage full: keep it for this session */
    }
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [thread, doc.id]);

  async function run(selection, { style: s, question }) {
    const id = newId();
    const prior = threadRef.current?.selection?.text === selection.text ? threadRef.current.items : [];
    const history = [];
    for (const m of prior) {
      if (m.error || m.pending) continue;
      history.push({ role: m.role, text: m.role === "user" ? m.text : m.text.slice(0, 1500) });
    }
    const userText = question || `Explain this (${STYLE_NAME[s]})`;
    setThread({
      selection,
      items: [...prior, { id: newId(), role: "user", text: userText, style: s, question: Boolean(question) }, { id, role: "assistant", pending: true, style: s }],
    });
    setBusy(true);
    try {
      const data = await explainPassage(doc.id, { text: selection.text, style: s, page: selection.page, question, history: history.slice(-6) });
      patch(id, { pending: false, text: data.explanation, pages: data.pages || [] });
    } catch (err) {
      if (err.status === 404) updateDocument(doc.id, { expired: true });
      patch(id, { pending: false, error: err.message, retry: { style: s, question } });
    } finally {
      setBusy(false);
    }
  }

  function patch(id, changes) {
    setThread((t) => (t ? { ...t, items: t.items.map((m) => (m.id === id ? { ...m, ...changes } : m)) } : t));
  }

  // A new selection from the PDF: explain it in the student's usual style.
  useEffect(() => {
    if (!request || handled.current === request.id) return;
    handled.current = request.id;
    run({ text: request.text, page: request.page || null }, { style });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request]);

  function chooseStyle(s) {
    setStyle(s);
    localStorage.setItem(STYLE_KEY, s);
    if (thread?.selection && !busy) run(thread.selection, { style: s });
  }

  function retry(msg) {
    setThread((t) => {
      const i = t.items.findIndex((m) => m.id === msg.id);
      return { ...t, items: t.items.filter((_, j) => j !== i && j !== i - 1) };
    });
    setTimeout(() => run(threadRef.current.selection, msg.retry), 0);
  }

  const selection = thread?.selection;
  const answered = thread?.items.some((m) => m.role === "assistant" && m.text);

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl px-5 py-6 sm:px-8">
          <div className="flex items-center justify-between gap-3">
            <h2 className="flex items-center gap-2 text-lg font-semibold">
              <Icon name="wand" className="text-accent" /> AI Explain
            </h2>
            {selection && (
              <button type="button" disabled={busy} onClick={() => setThread(null)} className="btn btn-ghost btn-sm">
                <Icon name="x" size={15} /> New passage
              </button>
            )}
          </div>

          {!selection ? (
            <EmptyExplain
              doc={doc}
              paste={paste}
              setPaste={setPaste}
              onExplain={() => paste.trim().length >= 3 && run({ text: paste.trim(), page: null }, { style })}
              style={style}
              setStyle={(s) => (setStyle(s), localStorage.setItem(STYLE_KEY, s))}
            />
          ) : (
            <>
              <Selection selection={selection} onPage={onPage} />
              <StylePicker value={style} onChange={chooseStyle} disabled={busy || doc.expired} />
              <div className="mt-6 space-y-5">
                {thread.items.map((m) =>
                  m.role === "user" ? (
                    // Style requests are shown by the explanation label; follow-up questions as bubbles.
                    m.question ? <UserLine key={m.id} text={m.text} /> : null
                  ) : (
                    <Explanation key={m.id} msg={m} doc={doc} selection={selection} onPage={onPage} onRetry={() => retry(m)} />
                  )
                )}
              </div>
            </>
          )}
          <div ref={bottom} />
        </div>
      </div>

      {selection && (
        <div className="border-t border-line bg-bg/80 px-4 pb-4 pt-3 backdrop-blur sm:px-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const q = draft.trim();
              if (!q || busy) return;
              setDraft("");
              run(selection, { style, question: q });
            }}
            className="mx-auto flex max-w-2xl items-center gap-2 rounded-2xl border border-line bg-surface p-2 shadow-soft transition focus-within:border-accent/50 focus-within:ring-4 focus-within:ring-accent/10"
          >
            <input
              value={draft}
              maxLength={1000}
              onChange={(e) => setDraft(e.target.value)}
              disabled={!answered || doc.expired}
              placeholder={answered ? "Ask a follow-up question about this passage…" : "Ask a follow-up once the explanation is ready"}
              aria-label="Follow-up question"
              className="h-10 min-w-0 flex-1 bg-transparent px-2.5 text-[15px] placeholder:text-subtle focus:outline-none"
            />
            <button type="submit" disabled={!draft.trim() || busy} className="btn btn-primary h-10 w-10 shrink-0 rounded-xl p-0" aria-label="Ask">
              <Icon name="send" strokeWidth={2.2} />
            </button>
          </form>
        </div>
      )}
    </div>
  );
}

function StylePicker({ value, onChange, disabled }) {
  return (
    <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Explanation style">
      {STYLES.map((s) => (
        <button
          key={s.id}
          type="button"
          role="radio"
          aria-checked={value === s.id}
          disabled={disabled}
          onClick={() => onChange(s.id)}
          className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-[13px] font-medium transition active:scale-[0.98] disabled:opacity-60 ${
            value === s.id ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-ink hover:border-accent/40"
          }`}
        >
          <Icon name={s.icon} size={15} /> {s.label}
        </button>
      ))}
    </div>
  );
}

function Selection({ selection, onPage }) {
  const [open, setOpen] = useState(false);
  const long = selection.text.length > 320;
  return (
    <figure className="mt-4 rounded-2xl border-l-4 border-accent/60 bg-sunken/70 px-4 py-3">
      <figcaption className="mb-1.5 flex items-center justify-between text-[12px] text-subtle">
        <span className="font-semibold uppercase tracking-[0.08em]">Selected passage</span>
        {selection.page && (
          <button type="button" onClick={() => onPage(selection.page)} className="font-medium text-accent hover:underline">
            Page {selection.page}
          </button>
        )}
      </figcaption>
      <blockquote className={`text-[14px] leading-6 text-ink/85 ${open || !long ? "" : "line-clamp-4"}`}>{selection.text}</blockquote>
      {long && (
        <button type="button" onClick={() => setOpen((o) => !o)} className="mt-1 text-[12px] font-medium text-accent hover:underline">
          {open ? "Show less" : "Show all"}
        </button>
      )}
    </figure>
  );
}

function UserLine({ text }) {
  return (
    <div className="flex animate-fade-up justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-[15px] leading-6 text-accent-ink">{text}</div>
    </div>
  );
}

function Explanation({ msg, doc, selection, onPage, onRetry }) {
  const label = msg.style ? STYLE_NAME[msg.style] : "Explanation";
  return (
    <div className="animate-fade-up">
      <p className="mb-1.5 flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.08em] text-accent">
        <Icon name="wand" size={13} /> {label}
      </p>
      {msg.pending ? (
        <div className="card space-y-2.5 p-4" aria-live="polite" aria-busy="true">
          <p className="text-sm text-muted">Explaining with the document's context…</p>
          <div className="skeleton h-3.5 w-full" />
          <div className="skeleton h-3.5 w-11/12" />
          <div className="skeleton h-3.5 w-4/6" />
        </div>
      ) : msg.error ? (
        <div role="alert" className="rounded-2xl border border-danger/25 bg-danger/5 px-4 py-3">
          <p className="text-sm font-medium text-danger">Couldn't explain that</p>
          <p className="mt-1 text-sm text-muted">{msg.error}</p>
          {!doc.expired && (
            <button type="button" onClick={onRetry} className="btn btn-secondary btn-sm mt-3">
              <Icon name="refresh" size={14} /> Try again
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="card px-4 py-3.5">
            <Markdown text={msg.text} onPage={onPage} />
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {(msg.pages || []).map((p) => (
              <button key={p} type="button" onClick={() => onPage(p)} className="chip chip-accent transition hover:brightness-95 active:scale-95">
                <Icon name="file" size={12} /> Page {p}
              </button>
            ))}
            <span className="ml-auto flex items-center gap-0.5">
              <SaveButton
                docId={doc.id}
                item={{ id: `explain-${msg.id}`, kind: "explanation", question: selection.text.slice(0, 160), text: msg.text, pages: msg.pages || [] }}
              />
              <CopyButton text={msg.text} label="Copy" compact />
            </span>
          </div>
        </>
      )}
    </div>
  );
}

function EmptyExplain({ doc, paste, setPaste, onExplain, style, setStyle }) {
  return (
    <div className="mt-4">
      <div className="card p-5 sm:p-6">
        <ol className="space-y-4">
          {[
            ["Select text in the PDF", "Use the “Select text” view, then highlight any sentence or paragraph."],
            ["Tap “Explain with AI”", "The button appears next to your selection."],
            ["Pick a style and ask follow-ups", "Simple, detailed, real-world examples or step by step."],
          ].map(([title, body], i) => (
            <li key={title} className="flex gap-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-accent-soft text-[13px] font-semibold text-accent">
                {i + 1}
              </span>
              <div>
                <p className="font-medium">{title}</p>
                <p className="text-sm text-muted">{body}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
      <p className="mt-6 text-sm font-semibold">Or paste a passage</p>
      <textarea
        value={paste}
        onChange={(e) => setPaste(e.target.value.slice(0, 4000))}
        rows={4}
        placeholder="Paste a sentence or paragraph from the document…"
        className="input mt-2 py-3 leading-6"
        aria-label="Passage to explain"
      />
      <StylePicker value={style} onChange={setStyle} disabled={false} />
      <button type="button" onClick={onExplain} disabled={paste.trim().length < 3 || doc.expired} className="btn btn-primary btn-md mt-4">
        <Icon name="wand" size={16} /> Explain
      </button>
      {doc.expired && <p className="mt-2 text-[13px] text-muted">This document expired from the server. Upload it again to use AI Explain.</p>}
    </div>
  );
}
