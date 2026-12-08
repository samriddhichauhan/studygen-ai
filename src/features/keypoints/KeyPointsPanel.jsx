import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import CopyButton from "../workspace/CopyButton";
import KeyPointsView from "./KeyPointsView";
import { notesAsText } from "./notes";
import Elapsed from "../../components/Elapsed";
import { keyPointsInProgress, requestKeyPoints, startedAtFor } from "../../lib/documents";
import { displayName, timeAgo } from "../../lib/format";

/** Key points tab: extract revision notes from the whole document, then show them. */
export default function KeyPointsPanel({ doc, onPage }) {
  const toast = useToast();
  const [loading, setLoading] = useState(() => Boolean(keyPointsInProgress(doc.id)));
  const data = doc.keyPoints;

  // Extraction started before the student left this tab: show its progress.
  useEffect(() => {
    const pending = keyPointsInProgress(doc.id);
    if (!pending) return;
    let active = true;
    pending.catch(() => {}).finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [doc.id]);

  function extract(refresh = false) {
    setLoading(true);
    requestKeyPoints(doc.id, { refresh })
      .then((result) => {
        const n = result.sections.length;
        toast.success("Key points ready", `${n} topic${n === 1 ? "" : "s"} from ${displayName(doc)}`);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }

  if (loading) return <Extracting pages={doc.pageCount} since={startedAtFor("keypoints", doc.id)} />;

  if (data?.sections?.length) {
    const definitions = data.sections.reduce((n, s) => n + s.definitions.length, 0);
    const formulas = data.sections.reduce((n, s) => n + s.formulas.length, 0);
    return (
      <div className="px-5 py-6 sm:px-8 sm:py-8">
        <div className="mx-auto mb-6 flex max-w-2xl flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-lg font-semibold">
              <Icon name="bulb" className="text-accent" /> Key points
            </h2>
            <p className="mt-0.5 text-[13px] text-subtle">
              {data.sections.length} topic{data.sections.length === 1 ? "" : "s"}
              {definitions > 0 && ` · ${definitions} definition${definitions === 1 ? "" : "s"}`}
              {formulas > 0 && ` · ${formulas} formula${formulas === 1 ? "" : "s"}`}
              {doc.keyPointsAt && ` · made ${timeAgo(doc.keyPointsAt)}`}
            </p>
          </div>
          <div className="flex gap-1">
            <CopyButton text={notesAsText(data, displayName(doc))} label="Copy notes" />
            {!doc.expired && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => extract(true)} title="Extract the key points again">
                <Icon name="refresh" size={15} /> Redo
              </button>
            )}
          </div>
        </div>
        {doc.keyPointsError && (
          <p role="alert" className="mx-auto mb-4 max-w-2xl rounded-xl border border-danger/25 bg-danger/5 px-4 py-2.5 text-sm text-danger">
            Couldn't redo the key points: {doc.keyPointsError}
          </p>
        )}
        <KeyPointsView data={data} onPage={onPage} />
        <p className="mx-auto mt-6 max-w-2xl text-center text-[12px] text-subtle">
          Only points that match the document's text are kept. Tap a page number to check it in context.
        </p>
      </div>
    );
  }

  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col justify-center px-5 py-10 sm:px-8">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="bulb" size={22} />
      </span>
      <h2 className="mt-5 text-2xl font-semibold">Revision notes in one place</h2>
      <p className="mt-2 leading-7 text-muted">
        StudyGen reads all {doc.pageCount} pages and pulls out the key ideas, definitions, formulas and important facts,
        organised by topic, each with its page number.
      </p>
      <ul className="mt-5 grid gap-2 text-sm sm:grid-cols-2">
        {["Key ideas by topic", "Definitions and keywords", "Formulas from the text", "Facts with page references"].map((b) => (
          <li key={b} className="flex items-center gap-2">
            <Icon name="check" size={15} className="text-accent" strokeWidth={2.2} /> {b}
          </li>
        ))}
      </ul>

      {doc.keyPointsError && (
        <div role="alert" className="mt-6 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
          <p className="font-medium text-danger">Couldn't extract the key points</p>
          <p className="mt-0.5 text-muted">{doc.keyPointsError}</p>
        </div>
      )}

      {doc.expired ? (
        <div className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
          <span className="text-muted">This document expired, so key points can't be extracted.</span>
          <Link to="/upload" className="btn btn-secondary btn-sm">
            <Icon name="upload" size={15} /> Upload again
          </Link>
        </div>
      ) : (
        <div className="mt-8">
          <button type="button" className="btn btn-primary btn-lg" onClick={() => extract(false)}>
            <Icon name="sparkles" /> {doc.keyPointsError ? "Try again" : "Extract key points"}
          </button>
          <p className="mt-3 text-[13px] text-subtle">
            The AI runs on your computer, so this takes a while: about 1–2 minutes per chapter or section, up to six.
          </p>
        </div>
      )}
    </div>
  );
}

function Extracting({ pages, since }) {
  return (
    <div className="mx-auto max-w-2xl px-5 py-8 sm:px-8" aria-busy="true" aria-label="Extracting key points">
      <div className="flex items-center gap-3 rounded-xl bg-accent-soft/70 px-4 py-3 text-sm text-accent">
        <span className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} className="h-1.5 w-1.5 animate-dot-bounce rounded-full bg-current" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </span>
        Reading all {pages} pages and pulling out the key ideas, definitions and formulas…
      </div>
      <div className="mt-6 flex flex-wrap gap-1.5">
        {[64, 88, 52, 96, 70, 58].map((w, i) => (
          <div key={i} className="skeleton h-6 rounded-full" style={{ width: w }} />
        ))}
      </div>
      <div className="mt-6 space-y-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="card space-y-3 p-5">
            <div className="flex items-center gap-3">
              <div className="skeleton h-8 w-8 rounded-lg" />
              <div className="skeleton h-4 w-48" />
            </div>
            <div className="skeleton h-3.5 w-full" />
            <div className="skeleton h-3.5 w-5/6" />
          </div>
        ))}
      </div>
      <p className="mt-6 text-center text-[13px] text-subtle">
        <Elapsed since={since} /> · You can keep reading the PDF meanwhile. Chat answers wait until this finishes, because
        the AI works on one task at a time.
      </p>
    </div>
  );
}
