import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import Elapsed from "../../components/Elapsed";
import { useToast } from "../../components/toastContext";
import { displayName } from "../../lib/format";
import NotesView from "./NotesView";
import {
  MODES,
  clearFailedJob,
  generateNotes,
  jobFor,
  loadNotes,
  resumeNotes,
  useNotesVersion,
} from "./notesStore";

/**
 * The Notes tab: study notes written from every page of the PDF, detailed or
 * concise, with progress while they are written, then a readable, editable,
 * exportable document.
 */
export default function NotesPanel({ doc, onPage }) {
  useNotesVersion();
  const toast = useToast();
  const [mode, setMode] = useState(() => (!loadNotes(doc.id, "detailed") && loadNotes(doc.id, "concise") ? "concise" : "detailed"));
  const entry = loadNotes(doc.id, mode);
  const job = jobFor(doc.id, mode);
  const running = job?.status === "running";

  // Notes may be being written already (another tab, or before a reload).
  useEffect(() => {
    if (!doc.expired) resumeNotes(doc.id, mode);
  }, [doc.id, doc.expired, mode]);

  function generate(refresh = false) {
    const label = MODES.find((m) => m.id === mode).label.toLowerCase();
    generateNotes(doc.id, mode, { refresh })
      .then((notes) => {
        const failed = notes.sections.filter((s) => s.status !== "ok").length;
        if (failed) toast.info("Notes ready, with gaps", `${failed} section${failed === 1 ? "" : "s"} couldn't be written. Use Retry on them.`);
        else toast.success("Notes ready", `${label} for ${displayName(doc)}`);
      })
      .catch((err) => toast.error("Couldn't write the notes", err.message));
  }

  return (
    <div className="px-4 py-5 sm:px-7 sm:py-7">
      <div className="mx-auto max-w-3xl">
        <ModeSwitch mode={mode} onChange={setMode} docId={doc.id} />

        {running ? (
          <Progress job={job} pages={doc.pageCount} />
        ) : job?.status === "failed" ? (
          <div role="alert" className="mt-5 flex flex-wrap items-start justify-between gap-3 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
            <div>
              <p className="font-medium text-danger">Couldn't write the notes</p>
              <p className="mt-0.5 text-muted">{job.error}</p>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => clearFailedJob(doc.id, mode)}>
              Dismiss
            </button>
          </div>
        ) : null}

        {running && job.notes?.sections?.length > 0 && (
          <NotesView doc={doc} mode={mode} entry={{ notes: job.notes, edits: {} }} onPage={onPage} partial />
        )}

        {!running && entry && (
          <NotesView doc={doc} mode={mode} entry={entry} onPage={onPage} onRegenerateAll={() => generate(true)} />
        )}

        {!running && !entry && <Intro doc={doc} mode={mode} onGenerate={() => generate(false)} failed={job?.status === "failed"} />}
      </div>
    </div>
  );
}

function ModeSwitch({ mode, onChange, docId }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Icon name="book" className="text-accent" /> Study notes
      </h2>
      <div className="flex gap-1 rounded-xl bg-sunken p-1" role="tablist" aria-label="Kind of notes">
        {MODES.map((m) => {
          const has = Boolean(loadNotes(docId, m.id));
          const busy = jobFor(docId, m.id)?.status === "running";
          return (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={mode === m.id}
              onClick={() => onChange(m.id)}
              title={m.blurb}
              className={`btn btn-sm ${mode === m.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
            >
              {m.short}
              {(has || busy) && (
                <span className={`h-1.5 w-1.5 rounded-full ${busy ? "animate-pulse bg-accent" : "bg-success"}`} aria-hidden="true" />
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}

const INCLUDES = {
  detailed: [
    "Every page, chapter by chapter",
    "Explanations in simple language",
    "Step-by-step working and examples",
    "Formulas with every variable",
    "Tables and comparisons",
    "Key takeaways per topic",
    "Exam questions with answers",
    "Page references throughout",
  ],
  concise: [
    "Every topic, in tight bullet points",
    "All definitions and formulas",
    "Key facts, names and numbers",
    "Short-answer revision points",
    "Exam questions with answers",
    "Page references throughout",
  ],
};

function Intro({ doc, mode, onGenerate, failed }) {
  const m = MODES.find((x) => x.id === mode);
  return (
    <div className="mt-8">
      <h3 className="text-2xl font-semibold">{m.label}</h3>
      <p className="mt-2 leading-7 text-muted">
        {m.blurb} StudyGen reads all {doc.pageCount} pages, writes the notes section by section, and checks every statement
        against the PDF: anything the PDF doesn't say is labelled as an AI explanation.
      </p>
      <ul className="mt-5 grid gap-2 text-sm sm:grid-cols-2">
        {INCLUDES[mode].map((b) => (
          <li key={b} className="flex items-center gap-2">
            <Icon name="check" size={15} className="text-accent" strokeWidth={2.2} /> {b}
          </li>
        ))}
      </ul>

      {doc.expired ? (
        <div className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
          <span className="text-muted">This document expired, so notes can't be written.</span>
          <Link to="/upload" className="btn btn-secondary btn-sm">
            <Icon name="upload" size={15} /> Upload again
          </Link>
        </div>
      ) : (
        <div className="mt-8">
          <button type="button" className="btn btn-primary btn-lg" onClick={onGenerate}>
            <Icon name="sparkles" /> {failed ? "Try again" : `Write ${mode} notes`}
          </button>
          <p className="mt-3 text-[13px] text-subtle">
            One AI request per section of the PDF ({mode === "detailed" ? "about 14,000" : "about 30,000"} characters each),
            plus one more for a section whose notes missed something. A 15-page paper takes 1 to 3 minutes; you can keep
            studying meanwhile.
          </p>
        </div>
      )}
    </div>
  );
}

function Progress({ job, pages }) {
  const { done = 0, total = 0, stage = "Starting" } = job.progress || {};
  const fraction = total ? done / total : 0;
  return (
    <div className="mt-5 rounded-2xl border border-accent/20 bg-accent-soft/50 px-4 py-4" aria-live="polite" aria-busy="true">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="flex items-center gap-2 font-medium text-accent">
          <span className="flex gap-1">
            {[0, 1, 2].map((i) => (
              <span key={i} className="h-1.5 w-1.5 animate-dot-bounce rounded-full bg-current" style={{ animationDelay: `${i * 0.15}s` }} />
            ))}
          </span>
          {stage}…
        </span>
        <span className="text-[13px] text-muted">
          {total ? `Section ${Math.min(done + 1, total)} of ${total}` : `Reading ${pages} pages`} · <Elapsed since={job.startedAt} />
        </span>
      </div>
      <div
        className="mt-3 h-2 overflow-hidden rounded-full bg-surface"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total || 1}
        aria-valuenow={done}
        aria-label="Sections written"
      >
        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${Math.max(4, fraction * 100)}%` }} />
      </div>
      <p className="mt-2 text-[12.5px] text-muted">
        Sections appear below as they are written. Each one is checked against the PDF before it is shown.
      </p>
    </div>
  );
}
