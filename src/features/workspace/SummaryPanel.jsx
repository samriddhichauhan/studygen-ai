import Icon from "../../components/Icon";
import CopyButton from "./CopyButton";
import { Markdown } from "../../lib/markdown";
import { plural } from "../../lib/format";

export default function SummaryPanel({ doc, loading, onRetry, onPage, onAsk }) {
  return (
    <div className="mx-auto max-w-2xl px-5 py-6 sm:px-8 sm:py-8">
      <DocumentFacts doc={doc} />

      {doc.warnings?.map((w) => (
        <div key={w} className="mt-4 flex items-start gap-2.5 rounded-xl border border-warn/30 bg-warn/10 px-4 py-3 text-sm">
          <Icon name="alert" size={16} className="mt-0.5 text-warn" />
          <p>{w}</p>
        </div>
      ))}

      <section className="mt-8">
        <div className="flex items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="sparkles" className="text-accent" /> Summary
          </h2>
          {doc.summary && <CopyButton text={doc.summary} label="Copy summary" />}
        </div>

        <div className="mt-4">
          {loading ? (
            <SummarySkeleton />
          ) : doc.summary ? (
            <>
              <Markdown text={doc.summary} onPage={onPage} />
              <div className="mt-8 rounded-2xl border border-line bg-sunken/60 p-5">
                <p className="font-medium">Something not clear?</p>
                <p className="mt-1 text-sm text-muted">Ask your tutor to explain any part of it in more detail.</p>
                <button className="btn btn-secondary btn-sm mt-4" onClick={onAsk}>
                  <Icon name="chat" size={16} /> Ask a question
                </button>
              </div>
            </>
          ) : doc.summaryError ? (
            <div role="alert" className="rounded-2xl border border-danger/25 bg-danger/5 p-5">
              <p className="flex items-center gap-2 font-medium text-danger">
                <Icon name="alert" size={17} /> Couldn't create the summary
              </p>
              <p className="mt-1.5 text-sm text-muted">{doc.summaryError}</p>
              {!doc.expired && (
                <button className="btn btn-secondary btn-sm mt-4" onClick={onRetry}>
                  <Icon name="refresh" size={15} /> Try again
                </button>
              )}
            </div>
          ) : doc.expired ? (
            <p className="text-muted">This document has expired, so a summary can't be created. Upload it again.</p>
          ) : (
            <button className="btn btn-primary btn-md" onClick={onRetry}>
              <Icon name="sparkles" /> Summarise this document
            </button>
          )}
        </div>
      </section>
    </div>
  );
}

function DocumentFacts({ doc }) {
  const facts = [
    { icon: "layers", label: "Pages", value: doc.pageCount },
    { icon: "hash", label: "Sections", value: doc.chunkCount || "—" },
    {
      icon: "eye",
      label: "With text",
      value: doc.pagesWithText ? `${doc.pagesWithText} of ${doc.pageCount}` : "—",
    },
  ];
  return (
    <section>
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
        {doc.author && <span>By {doc.author}</span>}
        {doc.author && <span>·</span>}
        <span className="truncate">{doc.filename}</span>
      </div>
      <dl className="mt-4 grid grid-cols-3 gap-2 sm:gap-3">
        {facts.map((f) => (
          <div key={f.label} className="rounded-xl border border-line bg-surface px-3 py-3 sm:px-4">
            <dt className="flex items-center gap-1.5 text-[12px] text-subtle">
              <Icon name={f.icon} size={13} /> <span className="truncate">{f.label}</span>
            </dt>
            <dd className="mt-1 font-display text-lg font-semibold">{f.value}</dd>
          </div>
        ))}
      </dl>
      {doc.pagesWithoutText?.length > 0 && !doc.warnings?.length && (
        <p className="mt-3 text-[13px] text-subtle">
          {plural(doc.pagesWithoutText.length, "page")} had no readable text and can't be searched.
        </p>
      )}
    </section>
  );
}

function SummarySkeleton() {
  return (
    <div aria-busy="true" aria-label="Generating summary">
      <div className="mb-5 flex items-center gap-3 rounded-xl bg-accent-soft/70 px-4 py-3 text-sm text-accent">
        <span className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} className="h-1.5 w-1.5 animate-dot-bounce rounded-full bg-current" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </span>
        Reading the whole document and writing your summary. This can take a few minutes.
      </div>
      <div className="space-y-3">
        {[100, 96, 88, 100, 72].map((w, i) => (
          <div key={i} className="skeleton h-3.5" style={{ width: `${w}%` }} />
        ))}
        <div className="h-3" />
        {[94, 100, 64].map((w, i) => (
          <div key={i} className="skeleton h-3.5" style={{ width: `${w}%` }} />
        ))}
      </div>
    </div>
  );
}
