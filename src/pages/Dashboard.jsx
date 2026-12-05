import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Dropzone from "../components/Dropzone";
import Icon from "../components/Icon";
import { useToast } from "../components/toastContext";
import { apiRequest } from "../api";
import { deleteDocument } from "../lib/documents";
import { questionTimestamps, updateDocument, useLibrary } from "../lib/library";
import { displayName, plural, timeAgo } from "../lib/format";

function greeting() {
  const h = new Date().getHours();
  if (h < 5) return "Burning the midnight oil";
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

export default function Dashboard() {
  const docs = useLibrary();
  const navigate = useNavigate();
  const backend = useServerCheck(docs);

  const latest = docs.find((d) => !d.expired) || null;
  const summaries = docs.filter((d) => d.summary && !d.expired).sort((a, b) => (b.summaryAt || 0) - (a.summaryAt || 0));

  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-semibold sm:text-3xl">{greeting()}</h1>
          <p className="mt-1 text-muted">
            {docs.length ? "Pick up where you left off, or start something new." : "Let's set up your first study session."}
          </p>
        </div>
        {docs.length > 0 && (
          <button onClick={() => navigate("/upload")} className="btn btn-primary btn-md">
            <Icon name="plus" strokeWidth={2.2} /> New PDF
          </button>
        )}
      </header>

      {backend === "offline" && (
        <div role="alert" className="mt-6 flex items-start gap-3 rounded-xl border border-warn/30 bg-warn/10 px-4 py-3 text-sm">
          <Icon name="alert" className="mt-0.5 text-warn" />
          <p>
            <span className="font-medium">Can't reach the StudyGen server.</span>{" "}
            <span className="text-muted">Start the backend (see the README) to upload, summarise and chat.</span>
          </p>
        </div>
      )}

      {docs.length === 0 ? (
        <FirstRun />
      ) : (
        <div className="mt-8 grid gap-6 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
          <div className="space-y-6">
            {latest ? <ContinueCard doc={latest} /> : <AllExpired />}
            <RecentDocuments docs={docs} />
          </div>
          <div className="space-y-6">
            <section className="card p-5">
              <h2 className="text-[15px] font-semibold">Start a new session</h2>
              <Dropzone size="sm" className="mt-3" />
            </section>
            <RecentSummaries docs={summaries.slice(0, 3)} />
            <Activity docs={docs} />
          </div>
        </div>
      )}
    </div>
  );
}

/** Checks the backend once, and marks documents the server has expired. */
function useServerCheck(docs) {
  const [status, setStatus] = useState("checking");
  const ids = docs.filter((d) => !d.expired).map((d) => d.id).slice(0, 25).join(",");

  useEffect(() => {
    let cancelled = false;
    apiRequest("/")
      .then(async () => {
        if (cancelled) return;
        setStatus("online");
        for (const id of ids ? ids.split(",") : []) {
          try {
            await apiRequest(`/documents/${id}`);
          } catch (err) {
            if (!cancelled && err.status === 404) updateDocument(id, { expired: true });
          }
        }
      })
      .catch(() => !cancelled && setStatus("offline"));
    return () => {
      cancelled = true;
    };
    // Only on first load: re-checking on every library change isn't needed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return status;
}

function FirstRun() {
  return (
    <div className="mt-8 grid gap-6 lg:grid-cols-[1.4fr_1fr]">
      <section className="card p-6 sm:p-8">
        <h2 className="text-xl font-semibold">Upload your first PDF</h2>
        <p className="mt-1 text-muted">Lecture notes, a textbook chapter, a paper: anything with text.</p>
        <Dropzone className="mt-6" />
      </section>
      <section className="card p-6 sm:p-8">
        <h2 className="text-[15px] font-semibold">What you can do with it</h2>
        <ul className="mt-5 space-y-5">
          <Capability icon="sparkles" title="Get the summary" body="A section-by-section overview of the whole document." />
          <Capability icon="chat" title="Ask your tutor" body="Questions answered from your PDF, with page references." />
          <Capability icon="quiz" title="Quiz yourself" body="Practice questions from your material." soon />
          <Capability icon="bulb" title="Revise key points" body="Definitions, formulas and facts in one place." soon />
        </ul>
      </section>
    </div>
  );
}

function Capability({ icon, title, body, soon }) {
  return (
    <li className="flex gap-3.5">
      <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl ${soon ? "bg-sunken text-subtle" : "bg-accent-soft text-accent"}`}>
        <Icon name={icon} size={17} />
      </span>
      <div>
        <p className="flex items-center gap-2 font-medium">
          {title} {soon && <span className="chip chip-soon !py-0 text-[11px]">Soon</span>}
        </p>
        <p className="text-sm text-muted">{body}</p>
      </div>
    </li>
  );
}

function ContinueCard({ doc }) {
  const excerpt = doc.summary ? doc.summary.replace(/[#*`]/g, "").slice(0, 260) : "";
  return (
    <section className="card relative overflow-hidden p-6 sm:p-7">
      <div className="pointer-events-none absolute -right-20 -top-20 h-56 w-56 rounded-full opacity-[0.12] blur-3xl" style={{ backgroundImage: "var(--gradient-accent)" }} />
      <p className="eyebrow">Continue studying</p>
      <div className="mt-4 flex items-start gap-4">
        <span className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-accent-soft text-accent">
          <Icon name="book" size={22} />
        </span>
        <div className="min-w-0">
          <h2 className="truncate text-xl font-semibold">{displayName(doc)}</h2>
          <p className="mt-0.5 text-sm text-muted">
            {plural(doc.pageCount, "page")} · opened {timeAgo(doc.lastOpenedAt)}
          </p>
        </div>
      </div>

      {excerpt ? (
        <p className="mt-5 line-clamp-3 text-[15px] leading-7 text-ink/80">{excerpt}…</p>
      ) : doc.summaryError ? (
        <p className="mt-5 text-[15px] text-muted">The last summary attempt didn't finish. Open the document to try again.</p>
      ) : (
        <p className="mt-5 text-[15px] text-muted">The summary hasn't been generated yet. Open the document to create it.</p>
      )}

      <div className="mt-6 flex flex-wrap gap-2">
        <Link to={`/study/${doc.id}?tab=chat`} className="btn btn-primary btn-md">
          <Icon name="chat" /> Ask a question
        </Link>
        <Link to={`/study/${doc.id}?tab=summary`} className="btn btn-secondary btn-md">
          <Icon name="sparkles" /> {doc.summary ? "Read summary" : "Summarise"}
        </Link>
        <Link to={`/study/${doc.id}?tab=quiz`} className="btn btn-ghost btn-md">
          <Icon name="quiz" /> Quiz <span className="chip chip-soon !py-0 text-[11px]">Soon</span>
        </Link>
        <Link to={`/study/${doc.id}?tab=keypoints`} className="btn btn-ghost btn-md">
          <Icon name="bulb" /> Key points <span className="chip chip-soon !py-0 text-[11px]">Soon</span>
        </Link>
      </div>
    </section>
  );
}

function AllExpired() {
  return (
    <section className="card p-6 sm:p-7">
      <p className="eyebrow">Continue studying</p>
      <h2 className="mt-3 text-lg font-semibold">Your documents have expired</h2>
      <p className="mt-1 text-muted">
        StudyGen clears indexed documents after 24 hours. Upload a PDF again to keep studying.
      </p>
      <Link to="/upload" className="btn btn-primary btn-md mt-5">
        <Icon name="upload" /> Upload a PDF
      </Link>
    </section>
  );
}

function RecentDocuments({ docs }) {
  return (
    <section className="card">
      <div className="flex items-center justify-between px-5 pb-2 pt-5 sm:px-6">
        <h2 className="text-[15px] font-semibold">Your documents</h2>
        <span className="text-sm text-subtle">{plural(docs.length, "document")}</span>
      </div>
      <ul className="divide-y divide-line px-2 pb-2">
        {docs.map((d) => (
          <DocumentRow key={d.id} doc={d} />
        ))}
      </ul>
    </section>
  );
}

function DocumentRow({ doc }) {
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!confirming) return;
    const t = setTimeout(() => setConfirming(false), 3500);
    return () => clearTimeout(t);
  }, [confirming]);

  async function remove() {
    setDeleting(true);
    try {
      await deleteDocument(doc.id);
      toast.success("Document deleted", displayName(doc));
    } catch (err) {
      toast.error("Couldn't delete", err.message);
      setDeleting(false);
      setConfirming(false);
    }
  }

  return (
    <li className="group flex items-center gap-3 rounded-xl px-3 py-3 transition hover:bg-sunken/70 sm:px-4">
      <Link to={`/study/${doc.id}`} className="flex min-w-0 flex-1 items-center gap-3.5">
        <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-line bg-surface ${doc.expired ? "text-subtle" : "text-accent"}`}>
          <Icon name="file" />
        </span>
        <div className="min-w-0">
          <p className={`truncate font-medium ${doc.expired ? "text-muted" : ""}`}>{displayName(doc)}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[13px] text-subtle">
            <span>{plural(doc.pageCount, "page")}</span>
            <span>·</span>
            <span>Uploaded {timeAgo(doc.uploadedAt)}</span>
          </p>
        </div>
      </Link>
      <div className="hidden sm:block">
        {doc.expired ? (
          <span className="chip">Expired</span>
        ) : doc.summary ? (
          <span className="chip chip-accent"><Icon name="check" size={12} strokeWidth={2.4} /> Summary</span>
        ) : null}
      </div>
      {confirming ? (
        <button onClick={remove} disabled={deleting} className="btn btn-sm bg-danger text-white hover:brightness-110">
          {deleting ? "Deleting…" : "Delete?"}
        </button>
      ) : (
        <button
          onClick={() => setConfirming(true)}
          className="btn btn-ghost btn-icon opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"
          aria-label={`Delete ${displayName(doc)}`}
          title="Delete"
        >
          <Icon name="trash" size={16} />
        </button>
      )}
    </li>
  );
}

function RecentSummaries({ docs }) {
  if (!docs.length) return null;
  return (
    <section className="card p-5">
      <h2 className="text-[15px] font-semibold">Recent summaries</h2>
      <ul className="mt-3 space-y-2">
        {docs.map((d) => (
          <li key={d.id}>
            <Link to={`/study/${d.id}?tab=summary`} className="block rounded-xl border border-transparent p-3 transition hover:border-line hover:bg-sunken/60">
              <p className="flex items-center gap-2 text-sm font-medium">
                <Icon name="sparkles" size={14} className="text-accent" />
                <span className="truncate">{displayName(d)}</span>
              </p>
              <p className="mt-1 line-clamp-2 text-[13px] leading-5 text-muted">{d.summary.replace(/[#*`]/g, "")}</p>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Real activity from this browser: uploads and questions over the last 7 days. */
function Activity({ docs }) {
  const days = useMemo(() => {
    const questions = questionTimestamps(docs);
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    return Array.from({ length: 7 }, (_, i) => {
      const from = start.getTime() - (6 - i) * 86400000;
      const to = from + 86400000;
      const inDay = (t) => t >= from && t < to;
      return {
        label: new Date(from).toLocaleDateString(undefined, { weekday: "narrow" }),
        full: new Date(from).toLocaleDateString(undefined, { weekday: "long" }),
        count: docs.filter((d) => inDay(d.uploadedAt)).length + questions.filter(inDay).length,
        today: i === 6,
      };
    });
  }, [docs]);

  const totalQuestions = questionTimestamps(docs).length;
  const max = Math.max(1, ...days.map((d) => d.count));

  return (
    <section className="card p-5">
      <h2 className="text-[15px] font-semibold">This week</h2>
      <div className="mt-4 flex h-20 items-end gap-2" role="img" aria-label={days.map((d) => `${d.full}: ${d.count}`).join(", ")}>
        {days.map((d, i) => (
          <div key={i} className="flex flex-1 flex-col items-center gap-1.5" title={`${d.full}: ${d.count} ${d.count === 1 ? "action" : "actions"}`}>
            <div className="flex h-14 w-full items-end">
              <div
                className={`w-full rounded-md transition-all ${d.count ? "" : "bg-sunken"}`}
                style={{
                  height: d.count ? `${Math.max(14, (d.count / max) * 100)}%` : "6px",
                  backgroundImage: d.count ? "var(--gradient-accent)" : undefined,
                  opacity: d.count ? (d.today ? 1 : 0.55) : 1,
                }}
              />
            </div>
            <span className={`text-[11px] ${d.today ? "font-semibold text-ink" : "text-subtle"}`}>{d.label}</span>
          </div>
        ))}
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-2 border-t border-line pt-4 text-center">
        <div>
          <dt className="text-[12px] text-subtle">Documents</dt>
          <dd className="font-display text-xl font-semibold">{docs.length}</dd>
        </div>
        <div>
          <dt className="text-[12px] text-subtle">Questions asked</dt>
          <dd className="font-display text-xl font-semibold">{totalQuestions}</dd>
        </div>
      </dl>
    </section>
  );
}
