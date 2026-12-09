import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import CopyButton from "./CopyButton";
import SaveButton from "../saved/SaveButton";
import { apiRequest } from "../../api";
import { loadChat, saveChat, updateDocument } from "../../lib/library";
import { Markdown } from "../../lib/markdown";
import { chatHistory } from "./chatHistory";

const SUGGESTIONS = [
  "Explain the main ideas in simple words",
  "What are the key terms I should know?",
  "Give me an example of the hardest concept",
  "What would be likely exam questions?",
];

// Shown under the latest answer; they only make sense with the conversation.
const FOLLOW_UPS = ["Explain that more simply", "Give me an example", "Why is that important?"];

let nextId = 1;
const newId = () => `${Date.now()}-${nextId++}`;

/** Conversational tutor grounded in one document (POST /ask with document_id). */
export default function ChatPanel({ doc, onPage }) {
  const [messages, setMessages] = useState(() => loadChat(doc.id));
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const scroller = useRef(null);
  const textarea = useRef(null);
  // The latest messages, for questions asked from a timer (retry).
  const messagesRef = useRef(messages);

  useEffect(() => {
    messagesRef.current = messages;
    saveChat(doc.id, messages);
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [doc.id, messages]);

  // Grow the input with its content, up to a limit.
  useEffect(() => {
    const el = textarea.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  async function ask(question) {
    const q = question.trim();
    if (!q || busy || doc.expired) return;
    const history = chatHistory(messagesRef.current);
    setInput("");
    setBusy(true);
    const pendingId = newId();
    setMessages((m) => [
      ...m,
      { id: newId(), role: "user", text: q, at: Date.now() },
      { id: pendingId, role: "assistant", pending: true },
    ]);

    try {
      const data = await apiRequest("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_id: doc.id, question: q, history }),
      });
      setMessages((m) =>
        m.map((x) =>
          x.id === pendingId
            ? { id: pendingId, role: "assistant", text: data.answer, sources: data.sources || [], at: Date.now() }
            : x
        )
      );
    } catch (err) {
      if (err.status === 404) updateDocument(doc.id, { expired: true });
      setMessages((m) =>
        m.map((x) => (x.id === pendingId ? { id: pendingId, role: "assistant", error: err.message, question: q } : x))
      );
    } finally {
      setBusy(false);
      textarea.current?.focus();
    }
  }

  function retry(msg) {
    setMessages((m) => {
      // Drop the failed answer and the question it belonged to; ask() re-adds it.
      const i = m.findIndex((x) => x.id === msg.id);
      return m.filter((_, j) => j !== i && j !== i - 1);
    });
    setTimeout(() => ask(msg.question), 0);
  }

  function clear() {
    setMessages([]);
  }

  const empty = messages.length === 0;
  const last = messages[messages.length - 1];
  const canFollowUp =
    !busy && !doc.expired && last?.role === "assistant" && last.text && !last.error && last.sources?.length > 0;

  return (
    <div className="flex h-full flex-col">
      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
        {empty ? (
          <Welcome doc={doc} onPick={ask} />
        ) : (
          <div className="mx-auto max-w-2xl space-y-6 px-4 py-6 sm:px-6">
            {messages.map((m, i) =>
              m.role === "user" ? (
                <UserBubble key={m.id} text={m.text} />
              ) : (
                <TutorMessage
                  key={m.id}
                  msg={m}
                  docId={doc.id}
                  question={messages[i - 1]?.role === "user" ? messages[i - 1].text : ""}
                  onPage={onPage}
                  onRetry={() => retry(m)}
                />
              )
            )}
            {canFollowUp && (
              <div className="flex animate-fade-in flex-wrap gap-1.5 pl-11" aria-label="Follow-up questions">
                {FOLLOW_UPS.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => ask(f)}
                    className="rounded-full border border-line bg-surface px-3 py-1.5 text-[13px] text-muted transition hover:border-accent/40 hover:text-accent active:scale-95"
                  >
                    {f}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="border-t border-line bg-bg/80 px-4 pb-4 pt-3 backdrop-blur sm:px-6">
        <div className="mx-auto max-w-2xl">
          {doc.expired ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
              <span className="text-muted">This document expired from the server, so it can't answer new questions.</span>
              <Link to="/upload" className="btn btn-secondary btn-sm">
                <Icon name="upload" size={15} /> Upload again
              </Link>
            </div>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                ask(input);
              }}
              className="flex items-end gap-2 rounded-2xl border border-line bg-surface p-2 shadow-soft transition focus-within:border-accent/50 focus-within:ring-4 focus-within:ring-accent/10"
            >
              <textarea
                ref={textarea}
                rows={1}
                value={input}
                maxLength={2000}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    ask(input);
                  }
                }}
                placeholder="Ask anything about this document…"
                aria-label="Your question"
                className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent px-2.5 py-2 text-[15px] leading-6 placeholder:text-subtle focus:outline-none"
              />
              <button
                type="submit"
                disabled={!input.trim() || busy}
                className="btn btn-primary h-10 w-10 shrink-0 rounded-xl p-0"
                aria-label="Send"
              >
                <Icon name="send" strokeWidth={2.2} />
              </button>
            </form>
          )}
          <div className="mt-2 flex items-center justify-between px-1 text-[12px] text-subtle">
            <span>
              Answers come only from this PDF. Follow-up questions remember your last few questions.
            </span>
            {!empty && <ClearChat onClear={clear} disabled={busy} />}
          </div>
        </div>
      </div>
    </div>
  );
}

function Welcome({ doc, onPick }) {
  return (
    <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center px-5 py-10 sm:px-8">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="sparkles" size={22} />
      </span>
      <h2 className="mt-5 text-2xl font-semibold">What would you like to understand?</h2>
      <p className="mt-2 text-muted">
        I've read all {doc.pageCount} pages. Ask me anything and I'll answer from the document and show you where it
        says so.
      </p>
      {!doc.expired && (
        <div className="mt-7 grid gap-2 sm:grid-cols-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onPick(s)}
              className="group flex items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-left text-sm transition hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-soft active:scale-[0.99]"
            >
              {s}
              <Icon name="arrowRight" size={15} className="text-subtle transition group-hover:translate-x-0.5 group-hover:text-accent" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function UserBubble({ text }) {
  return (
    <div className="flex animate-fade-up justify-end">
      <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-accent px-4 py-2.5 text-[15px] leading-6 text-accent-ink">
        {text}
      </div>
    </div>
  );
}

function TutorMessage({ msg, docId, question, onPage, onRetry }) {
  const [showExcerpts, setShowExcerpts] = useState(false);
  const pages = [...new Set((msg.sources || []).map((s) => s.page))].sort((a, b) => a - b);

  return (
    <div className="flex animate-fade-up gap-3">
      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent-soft text-accent">
        <Icon name="sparkles" size={15} />
      </span>
      <div className="min-w-0 flex-1">
        {msg.pending ? (
          <div className="flex items-center gap-3 py-1.5 text-sm text-muted" aria-live="polite">
            <span className="flex gap-1">
              {[0, 1, 2].map((i) => (
                <span key={i} className="h-2 w-2 animate-dot-bounce rounded-full bg-accent" style={{ animationDelay: `${i * 0.15}s` }} />
              ))}
            </span>
            Searching your document…
          </div>
        ) : msg.error ? (
          <div role="alert" className="rounded-2xl rounded-tl-md border border-danger/25 bg-danger/5 px-4 py-3">
            <p className="text-sm font-medium text-danger">I couldn't answer that</p>
            <p className="mt-1 text-sm text-muted">{msg.error}</p>
            <button type="button" onClick={onRetry} className="btn btn-secondary btn-sm mt-3">
              <Icon name="refresh" size={14} /> Try again
            </button>
          </div>
        ) : (
          <>
            <div className="rounded-2xl rounded-tl-md border border-line bg-surface px-4 py-3 shadow-soft">
              <Markdown text={msg.text} onPage={onPage} />
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {pages.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => onPage(p)}
                  className="chip chip-accent transition hover:brightness-95 active:scale-95"
                  title={`Show page ${p}`}
                >
                  <Icon name="file" size={12} /> Page {p}
                </button>
              ))}
              {pages.length > 0 && (
                <button
                  type="button"
                  onClick={() => setShowExcerpts((s) => !s)}
                  className="btn btn-ghost h-7 rounded-md px-2 text-xs"
                  aria-expanded={showExcerpts}
                >
                  {showExcerpts ? "Hide" : "Show"} sources
                  <Icon name="chevronDown" size={13} className={`transition ${showExcerpts ? "rotate-180" : ""}`} />
                </button>
              )}
              <span className="ml-auto flex items-center gap-0.5">
                <SaveButton
                  docId={docId}
                  item={{ id: `answer-${msg.id}`, kind: "answer", question, text: msg.text, pages }}
                />
                <CopyButton text={msg.text} label="Copy answer" compact />
              </span>
            </div>
            {showExcerpts && (
              <ul className="mt-2 animate-fade-in space-y-2">
                {msg.sources.map((s, i) => (
                  <li key={i} className="rounded-xl border-l-2 border-accent/50 bg-sunken/70 px-3.5 py-2.5 text-[13px] leading-5 text-muted">
                    <button type="button" onClick={() => onPage(s.page)} className="mb-1 font-medium text-accent hover:underline">
                      Page {s.page}
                    </button>
                    <p className="line-clamp-4">{s.excerpt}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** Two clicks to clear: the conversation can't be brought back. */
function ClearChat({ onClear, disabled }) {
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    if (!confirming) return;
    const t = setTimeout(() => setConfirming(false), 3500);
    return () => clearTimeout(t);
  }, [confirming]);
  return confirming ? (
    <button
      type="button"
      onClick={() => {
        setConfirming(false);
        onClear();
      }}
      className="rounded px-1 font-medium text-danger hover:underline"
    >
      Clear the whole chat?
    </button>
  ) : (
    <button type="button" onClick={() => setConfirming(true)} disabled={disabled} className="rounded px-1 hover:text-ink">
      Clear chat
    </button>
  );
}
