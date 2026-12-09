import { useState } from "react";
import Icon from "../../components/Icon";
import CopyButton from "../workspace/CopyButton";
import { Markdown } from "../../lib/markdown";
import { timeAgo } from "../../lib/format";
import { clearSaved, unsaveItem, useSaved } from "../../lib/saved";

const KIND = {
  answer: { label: "Answer", icon: "chat" },
  explanation: { label: "Explanation", icon: "wand" },
  point: { label: "Key idea", icon: "bulb" },
  definition: { label: "Definition", icon: "book" },
  formula: { label: "Formula", icon: "sigma" },
  fact: { label: "Fact", icon: "tag" },
};

// Chat answers and AI explanations are listed together as "Answers".
const isAnswer = (x) => x.kind === "answer" || x.kind === "explanation";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "answers", label: "Answers" },
  { id: "keypoints", label: "From notes" },
];

/** Answers the student saved from the chat and key points they bookmarked. */
export default function SavedPanel({ doc, onPage, onOpenTab }) {
  const items = useSaved(doc.id);
  const [filter, setFilter] = useState("all");
  const [confirmClear, setConfirmClear] = useState(false);

  const answers = items.filter((x) => isAnswer(x));
  const points = items.filter((x) => !isAnswer(x));
  const visible = filter === "answers" ? answers : filter === "keypoints" ? points : items;

  if (!items.length) return <EmptySaved onOpenTab={onOpenTab} />;

  return (
    <div className="mx-auto max-w-2xl px-5 py-6 sm:px-8 sm:py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="bookmark" className="text-accent" /> Saved
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            {answers.length} {answers.length === 1 ? "answer" : "answers"} · {points.length}{" "}
            {points.length === 1 ? "key point" : "key points"}
          </p>
        </div>
        <div className="flex items-center gap-1">
          <CopyButton text={asText(visible)} label="Copy all" />
          {confirmClear ? (
            <button
              type="button"
              onClick={() => {
                clearSaved(doc.id);
                setConfirmClear(false);
              }}
              onBlur={() => setConfirmClear(false)}
              className="btn btn-sm bg-danger text-white hover:brightness-110"
            >
              Remove all?
            </button>
          ) : (
            <button type="button" onClick={() => setConfirmClear(true)} className="btn btn-ghost btn-sm">
              <Icon name="trash" size={15} /> Clear
            </button>
          )}
        </div>
      </div>

      <div className="scrollbar-none mt-5 flex w-fit max-w-full gap-1 overflow-x-auto rounded-xl bg-sunken p-1" role="tablist" aria-label="Show">
        {FILTERS.map((f) => {
          const count = f.id === "answers" ? answers.length : f.id === "keypoints" ? points.length : items.length;
          return (
            <button
              key={f.id}
              type="button"
              role="tab"
              aria-selected={filter === f.id}
              onClick={() => setFilter(f.id)}
              className={`btn btn-sm shrink-0 ${filter === f.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
            >
              {f.label} <span className="text-subtle">{count}</span>
            </button>
          );
        })}
      </div>

      {visible.length === 0 ? (
        <p className="mt-8 text-center text-sm text-muted">
          {filter === "answers"
            ? "No saved answers yet. Tap Save under any answer in the chat."
            : "No bookmarked key points yet. Tap the bookmark next to any key point."}
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {visible.map((item) => (
            <SavedCard key={item.id} item={item} onPage={onPage} onRemove={() => unsaveItem(doc.id, item.id)} />
          ))}
        </ul>
      )}
    </div>
  );
}

function SavedCard({ item, onPage, onRemove }) {
  const kind = KIND[item.kind] || KIND.point;
  const pages = item.pages?.length ? item.pages : item.page ? [item.page] : [];
  const heading = isAnswer(item) ? item.question : item.title;

  return (
    <li className="card animate-fade-up p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">
          <Icon name={kind.icon} size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-x-2 text-[12px] text-subtle">
            <span className="font-semibold uppercase tracking-[0.08em] text-accent">{kind.label}</span>
            <span>·</span>
            <span>saved {timeAgo(item.at)}</span>
          </p>
          {heading && <p className="mt-1 font-medium leading-snug">{heading}</p>}
          <div className="mt-2 text-[15px] leading-6">
            {isAnswer(item) ? (
              <Markdown text={item.text} onPage={onPage} />
            ) : item.kind === "formula" ? (
              <>
                <p className="w-fit max-w-full overflow-x-auto rounded-lg border border-line bg-sunken px-3 py-1.5 font-mono text-[14px]">
                  {item.formula}
                </p>
                <p className="mt-1 text-[14px] text-muted">{item.text.slice(item.formula.length + 2)}</p>
              </>
            ) : item.kind === "definition" ? (
              <p>
                <span className="font-semibold">{item.term}</span>
                <span className="text-muted">{item.text.slice(item.term.length)}</span>
              </p>
            ) : (
              <p>{item.text}</p>
            )}
          </div>
          {pages.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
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
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={onRemove}
          className="btn btn-ghost btn-icon -mr-1 -mt-1 shrink-0"
          aria-label="Remove from Saved"
          title="Remove from Saved"
        >
          <Icon name="x" size={16} />
        </button>
      </div>
    </li>
  );
}

function EmptySaved({ onOpenTab }) {
  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col items-center justify-center px-6 py-12 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="bookmark" size={24} />
      </span>
      <h2 className="mt-5 text-xl font-semibold">Nothing saved yet</h2>
      <p className="mt-2 text-muted">
        Save answers from the chat and bookmark definitions and formulas from your notes. They'll be collected here, with the pages
        they come from.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <button type="button" onClick={() => onOpenTab("chat")} className="btn btn-secondary btn-md">
          <Icon name="chat" size={16} /> Ask a question
        </button>
        <button type="button" onClick={() => onOpenTab("keypoints")} className="btn btn-ghost btn-md">
          <Icon name="book" size={16} /> Study notes
        </button>
      </div>
    </div>
  );
}

function asText(items) {
  return items
    .map((x) => {
      const pages = x.pages?.length ? x.pages : x.page ? [x.page] : [];
      const ref = pages.length ? ` (p.${pages.join(", ")})` : "";
      return isAnswer(x) ? `Q: ${x.question}\nA: ${x.text}${ref}` : `- ${x.text}${ref}`;
    })
    .join("\n\n");
}
