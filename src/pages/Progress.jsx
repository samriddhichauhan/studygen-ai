import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon";
import { fetchProgress } from "../lib/study";
import { useLibrary } from "../lib/library";
import { displayName, timeAgo } from "../lib/format";

const pct = (v) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);
const dayLabel = (iso, opts = { weekday: "short" }) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, opts);
const ACTIVITY_ICON = { quiz: "quiz", practice: "pencil", explain: "wand", flashcards_generated: "cards", review: "flip" };

/** Progress tracking: everything comes from the backend's study database. */
export default function Progress() {
  const docs = useLibrary();
  const [docId, setDocId] = useState("");
  const [attempt, setAttempt] = useState(0);
  // The last response: { key, data } or { key, error }. Loading = no response for the current key yet.
  const [result, setResult] = useState({ key: null, data: null, error: "" });
  const key = `${docId}#${attempt}`;

  useEffect(() => {
    let active = true;
    fetchProgress(docId)
      .then((data) => active && setResult({ key, data, error: "" }))
      .catch((err) => active && setResult((r) => ({ key, data: r.data, error: err.message })));
    return () => {
      active = false;
    };
  }, [docId, key]);

  const loading = result.key !== key;
  const data = result.data;
  const error = loading ? "" : result.error;
  const load = useCallback(() => setAttempt((n) => n + 1), []);

  // Documents to filter by: those in this browser plus any the server has progress for.
  const options = new Map(docs.map((d) => [d.id, displayName(d)]));
  for (const d of data?.by_document || []) if (!options.has(d.document_id)) options.set(d.document_id, d.name);

  const o = data?.overall;
  const empty = o && !o.questions_attempted && !o.flashcard_reviews && !o.flashcards_total && !o.explanations;

  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 sm:py-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Progress</p>
          <h1 className="mt-1 text-3xl font-semibold">How your studying is going</h1>
          <p className="mt-1.5 text-muted">Flashcards, quizzes and practice, saved on the StudyGen server.</p>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted">Document</span>
          <select value={docId} onChange={(e) => setDocId(e.target.value)} className="input h-10 w-56 max-w-[60vw] py-0">
            <option value="">All documents</option>
            {[...options].map(([id, name]) => (
              <option key={id} value={id}>{name}</option>
            ))}
          </select>
        </label>
      </div>

      {error ? (
        <div role="alert" className="mt-8 rounded-2xl border border-danger/25 bg-danger/5 p-5">
          <p className="font-medium text-danger">Couldn't load your progress</p>
          <p className="mt-1 text-sm text-muted">{error}</p>
          <button type="button" onClick={load} className="btn btn-secondary btn-sm mt-3">
            <Icon name="refresh" size={14} /> Try again
          </button>
        </div>
      ) : loading && !data ? (
        <Skeleton />
      ) : empty ? (
        <Empty filtered={Boolean(docId)} />
      ) : (
        <div className={`transition-opacity ${loading ? "opacity-60" : ""}`} aria-busy={loading}>
          <Overview overall={o} />
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <DailyChart daily={data.daily} />
            <SessionsChart sessions={data.recent_sessions} />
          </div>
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[1.2fr_1fr]">
            <WeakTopics topics={data.weak_topics} showDoc={!docId} />
            <RecentActivity events={data.recent_activity} showDoc={!docId} />
          </div>
          {!docId && data.by_document.length > 0 && <ByDocument rows={data.by_document} onPick={setDocId} />}
        </div>
      )}
    </div>
  );
}

function Overview({ overall: o }) {
  const r = 42;
  const c = 2 * Math.PI * r;
  const value = o.learning_progress ?? 0;
  const tiles = [
    { icon: "flip", label: "Flashcards reviewed", value: `${o.flashcards_reviewed}`, note: `of ${o.flashcards_total} · ${o.flashcards_known} known` },
    { icon: "bookmark", label: "Cards bookmarked", value: o.flashcards_bookmarked, note: "in revision mode", to: "/revise" },
    { icon: "quiz", label: "Quizzes", value: o.quizzes, note: o.quiz_accuracy === null ? "none yet" : `${pct(o.quiz_accuracy)} accuracy` },
    { icon: "pencil", label: "Practice sessions", value: o.practice_sessions, note: o.practice_accuracy === null ? "none yet" : `${pct(o.practice_accuracy)} accuracy` },
    { icon: "target", label: "Questions attempted", value: o.questions_attempted, note: `${o.questions_correct} correct · ${pct(o.accuracy)}` },
    { icon: "wand", label: "Passages explained", value: o.explanations, note: "with AI Explain" },
  ];
  return (
    <div className="mt-8 grid grid-cols-1 gap-6 lg:grid-cols-[280px_1fr]">
      <section className="card flex flex-col items-center p-6 text-center">
        <h2 className="text-sm font-semibold">Overall progress</h2>
        <div className="relative mt-4 h-36 w-36">
          <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" role="img" aria-label={`Overall progress ${pct(o.learning_progress)}`}>
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" className="stroke-sunken" />
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" strokeLinecap="round" className="stroke-accent transition-[stroke-dashoffset] duration-700"
              strokeDasharray={c} strokeDashoffset={c * (1 - value)} />
          </svg>
          <span className="absolute inset-0 grid place-items-center font-display text-3xl font-semibold">{pct(o.learning_progress)}</span>
        </div>
        <p className="mt-4 text-[12.5px] leading-5 text-muted">
          The average of your question accuracy and the share of flashcards you know.
        </p>
      </section>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Study statistics">
        {tiles.map((t) => {
          const body = (
            <>
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                <Icon name={t.icon} size={17} />
              </span>
              <div className="min-w-0">
                <p className="text-[12px] leading-4 text-subtle">{t.label}</p>
                <p className="font-display text-2xl font-semibold leading-tight">{t.value}</p>
                <p className="mt-0.5 text-[12px] leading-4 text-muted">{t.note}</p>
              </div>
            </>
          );
          return (
            <li key={t.label}>
              {t.to ? (
                <Link to={t.to} className="card flex h-full items-start gap-3 p-4 transition hover:border-accent/40">{body}</Link>
              ) : (
                <div className="card flex h-full items-start gap-3 p-4">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** A single-series bar chart with a hover/focus tooltip on every bar, and a table view. */
function BarChart({ bars, max, label, yFormat = (v) => v, height = 160 }) {
  const [hover, setHover] = useState(null);
  const W = 560;
  const H = height;
  const pad = { l: 30, r: 6, t: 10, b: 24 };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const slot = plotW / bars.length;
  const barW = Math.max(6, Math.min(26, slot - 6));
  const top = max || Math.max(1, ...bars.map((b) => b.value));
  const ticks = [0, top / 2, top];
  const every = bars.length > 10 ? 2 : 1;

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img" aria-label={label}>
        {ticks.map((t) => {
          const y = pad.t + plotH - (t / top) * plotH;
          return (
            <g key={t}>
              <line x1={pad.l} x2={W - pad.r} y1={y} y2={y} className="stroke-line" strokeWidth="1" strokeDasharray={t ? "3 4" : undefined} />
              <text x={pad.l - 6} y={y + 3.5} textAnchor="end" className="fill-subtle text-[10px]">{yFormat(Math.round(t * 100) / 100)}</text>
            </g>
          );
        })}
        {bars.map((b, i) => {
          const h = b.value > 0 ? Math.max(3, (b.value / top) * plotH) : 0;
          const x = pad.l + i * slot + (slot - barW) / 2;
          const y = pad.t + plotH - h;
          const r = Math.min(4, barW / 2, h);
          return (
            <g key={b.key}>
              {h > 0 && (
                <path
                  d={`M${x},${pad.t + plotH} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${pad.t + plotH} Z`}
                  className={`transition-opacity ${b.muted ? "fill-accent/45" : "fill-accent"} ${hover !== null && hover !== i ? "opacity-50" : ""}`}
                />
              )}
              {/* Label every other bar when crowded, always including the latest. */}
              {(bars.length - 1 - i) % every === 0 && (
                <text x={pad.l + i * slot + slot / 2} y={H - 6} textAnchor="middle" className="fill-subtle text-[10px]">{b.short}</text>
              )}
              {/* Hit area larger than the bar */}
              <rect
                x={pad.l + i * slot}
                y={pad.t}
                width={slot}
                height={plotH}
                fill="transparent"
                tabIndex={0}
                aria-label={`${b.label}: ${b.tip.join(", ")}`}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                className="cursor-default outline-none"
              />
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div
          className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-[12px] shadow-lift"
          style={{ left: `${((pad.l + hover * slot + slot / 2) / W) * 100}%` }}
          role="status"
        >
          <p className="font-semibold">{bars[hover].label}</p>
          {bars[hover].tip.map((t) => (
            <p key={t} className="whitespace-nowrap text-muted">{t}</p>
          ))}
        </div>
      )}
    </div>
  );
}

function DataTable({ head, rows }) {
  return (
    <details className="mt-3 text-[13px]">
      <summary className="cursor-pointer text-muted hover:text-ink">Show as a table</summary>
      <div className="mt-2 max-h-56 overflow-auto rounded-lg border border-line">
        <table className="w-full text-left">
          <thead className="bg-sunken text-[12px] text-subtle">
            <tr>{head.map((h) => <th key={h} className="px-3 py-1.5 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className="border-t border-line">
                {r.map((c, j) => <td key={j} className="px-3 py-1.5 tabular-nums">{c}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function DailyChart({ daily }) {
  const total = daily.reduce((n, d) => n + d.questions + d.reviews, 0);
  const bars = daily.map((d) => ({
    key: d.date,
    value: d.questions + d.reviews,
    short: dayLabel(d.date, { day: "numeric" }),
    label: dayLabel(d.date, { weekday: "long", month: "short", day: "numeric" }),
    tip: [`${d.questions} question${d.questions === 1 ? "" : "s"} (${d.correct} right)`, `${d.reviews} card review${d.reviews === 1 ? "" : "s"}`],
  }));
  return (
    <section className="card p-5">
      <h2 className="text-sm font-semibold">Study activity · last 14 days</h2>
      <p className="mt-0.5 text-[12.5px] text-muted">Questions answered plus flashcards reviewed each day · {total} in total</p>
      <div className="mt-4">
        <BarChart bars={bars} label="Study actions per day over the last 14 days" />
      </div>
      <DataTable head={["Day", "Questions", "Correct", "Card reviews"]} rows={daily.map((d) => [d.date, d.questions, d.correct, d.reviews])} />
    </section>
  );
}

function SessionsChart({ sessions }) {
  if (!sessions.length) {
    return (
      <section className="card flex flex-col p-5">
        <h2 className="text-sm font-semibold">Recent scores</h2>
        <div className="grid flex-1 place-items-center py-10 text-center text-sm text-muted">
          Finish a quiz or practice session to see your scores here.
        </div>
      </section>
    );
  }
  const bars = sessions.map((s, i) => ({
    key: s.id,
    value: s.score,
    muted: s.mode === "quiz",
    short: `${i + 1}`,
    label: `${s.mode === "quiz" ? "Quiz" : "Practice"} · ${new Date(s.created_at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`,
    tip: [`${s.correct} of ${s.total} right (${pct(s.score)})`, `${s.difficulty} · ${s.name}`],
  }));
  return (
    <section className="card p-5">
      <h2 className="text-sm font-semibold">Recent scores</h2>
      <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-[12.5px] text-muted">
        Your last {sessions.length} sessions, oldest first
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-accent" /> Practice</span>
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm bg-accent/45" /> Quiz</span>
      </p>
      <div className="mt-4">
        <BarChart bars={bars} max={1} yFormat={(v) => `${Math.round(v * 100)}%`} label="Score of each recent quiz and practice session" />
      </div>
      <DataTable
        head={["#", "Type", "Score", "Difficulty", "Document"]}
        rows={sessions.map((s, i) => [i + 1, s.mode === "quiz" ? "Quiz" : "Practice", `${s.correct}/${s.total}`, s.difficulty, s.name])}
      />
    </section>
  );
}

function WeakTopics({ topics, showDoc }) {
  const docs = useLibrary();
  const names = Object.fromEntries(docs.map((d) => [d.id, displayName(d)]));
  const known = new Set(docs.map((d) => d.id));
  return (
    <section className="card p-5">
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Icon name="target" size={16} className="text-accent" /> Weak topics and what to revise
      </h2>
      {!topics.length ? (
        <p className="mt-4 text-sm text-muted">
          No weak topics yet. Topics show up here when you get under 70% of their questions right, or mark their flashcards as still learning.
        </p>
      ) : (
        <ul className="mt-4 divide-y divide-line">
          {topics.map((t) => (
            <li key={`${t.document_id}-${t.topic}`} className="py-3 first:pt-0 last:pb-0">
              <div className="flex items-baseline justify-between gap-3">
                <p className="min-w-0 font-medium">
                  {t.topic}
                  {t.improving && (
                    <span className="chip ml-2 align-middle text-[11px] text-success" title="Better than your earlier answers on this topic">
                      <Icon name="arrowRight" size={11} className="-rotate-45" /> Improving
                    </span>
                  )}
                </p>
                <span className="shrink-0 text-[12.5px] tabular-nums text-muted">
                  {t.attempts ? `${t.correct}/${t.attempts} right${t.total_attempts > t.attempts ? " lately" : ""}` : `${t.learning_cards} card${t.learning_cards === 1 ? "" : "s"} to learn`}
                </span>
              </div>
              {t.accuracy !== null && (
                <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-sunken">
                  <span className="block h-full rounded-full bg-warn" style={{ width: `${Math.max(3, t.accuracy * 100)}%` }} />
                </span>
              )}
              {showDoc && <p className="mt-1 truncate text-[12px] text-subtle">{names[t.document_id] || "Document not in this browser"}</p>}
              <p className="mt-1 text-[13px] text-muted">{t.suggestion}</p>
              {known.has(t.document_id) && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {t.pages.slice(0, 6).map((p) => (
                    <Link key={p} to={`/study/${t.document_id}?page=${p}`} className="chip chip-accent transition hover:brightness-95">
                      <Icon name="file" size={12} /> Page {p}
                    </Link>
                  ))}
                  <Link to={`/study/${t.document_id}?tab=practice`} className="chip transition hover:text-ink">
                    <Icon name="pencil" size={12} /> Practise
                  </Link>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function RecentActivity({ events, showDoc }) {
  return (
    <section className="card p-5">
      <h2 className="text-sm font-semibold">Recent activity</h2>
      {!events.length ? (
        <p className="mt-4 text-sm text-muted">Nothing yet.</p>
      ) : (
        <ol className="mt-4 space-y-3">
          {events.map((e, i) => (
            <li key={i} className="flex gap-3 text-sm">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-sunken text-muted">
                <Icon name={ACTIVITY_ICON[e.kind] || "sparkles"} size={15} />
              </span>
              <div className="min-w-0">
                <p className="leading-5">{e.text}</p>
                <p className="truncate text-[12px] text-subtle">
                  {timeAgo(e.at * 1000)}
                  {showDoc ? ` · ${e.name}` : ""}
                </p>
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function ByDocument({ rows, onPick }) {
  return (
    <section className="mt-6">
      <h2 className="text-sm font-semibold">By document</h2>
      <ul className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map((d) => (
          <li key={d.document_id}>
            <button type="button" onClick={() => onPick(d.document_id)} className="card w-full p-4 text-left transition hover:border-accent/40">
              <div className="flex items-start justify-between gap-3">
                <p className="min-w-0 truncate font-medium">{d.name}</p>
                <span className="shrink-0 font-display text-lg font-semibold">{pct(d.progress)}</span>
              </div>
              <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-sunken">
                <span className="block h-full rounded-full bg-accent" style={{ width: `${(d.progress || 0) * 100}%` }} />
              </span>
              <p className="mt-2 text-[12.5px] text-muted">
                {d.reviewed}/{d.flashcards} cards reviewed · {d.sessions} session{d.sessions === 1 ? "" : "s"} · {pct(d.accuracy)} accuracy
              </p>
              <p className="mt-0.5 text-[12px] text-subtle">{d.last_activity ? `Last studied ${timeAgo(d.last_activity * 1000)}` : ""}</p>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Skeleton() {
  return (
    <div className="mt-8 space-y-6" aria-busy="true" aria-label="Loading progress">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[280px_1fr]">
        <div className="skeleton h-64 rounded-2xl" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton h-24 rounded-2xl" />)}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="skeleton h-64 rounded-2xl" />
        <div className="skeleton h-64 rounded-2xl" />
      </div>
    </div>
  );
}

function Empty({ filtered }) {
  return (
    <div className="card mt-8 flex flex-col items-center p-10 text-center">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="chart" size={22} />
      </span>
      <h2 className="mt-4 text-lg font-semibold">{filtered ? "No progress for this document yet" : "No progress yet"}</h2>
      <p className="mt-1 max-w-md text-muted">
        Review flashcards, take a quiz or start a practice session from a document's study tools. Your results will appear here.
      </p>
      <Link to="/dashboard" className="btn btn-primary btn-md mt-5">
        <Icon name="grid" size={16} /> Go to your documents
      </Link>
    </div>
  );
}
