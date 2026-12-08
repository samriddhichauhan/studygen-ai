import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import Elapsed from "../../components/Elapsed";
import { useToast } from "../../components/toastContext";
import PracticePlayer from "./PracticePlayer";
import { TYPE_LABEL, attemptsOf, newPracticeSession } from "./practiceSession";
import { generatePractice, inProgress, recordSession, startedAt } from "../../lib/study";

const KEY = "studygen:practice:";
const SETTINGS_KEY = "studygen:practice-settings";
const TYPES = [
  { id: "mcq", body: "Pick the right answer from four" },
  { id: "true_false", body: "Decide if a statement is right" },
  { id: "short", body: "Write the answer in your own words" },
];
const LEVELS = [
  { id: "easy", label: "Easy", body: "Facts stated directly" },
  { id: "medium", label: "Medium", body: "How ideas relate" },
  { id: "hard", label: "Hard", body: "Apply and combine ideas" },
];
const QUICK_COUNTS = [5, 10, 15, 20];
const MIN = 3;
const MAX = 20;

function loadSettings() {
  try {
    const s = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    const types = Array.isArray(s.types) ? s.types.filter((t) => TYPES.some((x) => x.id === t)) : [];
    return {
      count: Number.isInteger(s.count) && s.count >= MIN && s.count <= MAX ? s.count : 10,
      difficulty: LEVELS.some((l) => l.id === s.difficulty) ? s.difficulty : "medium",
      types: types.length ? types : TYPES.map((t) => t.id),
    };
  } catch {
    return { count: 10, difficulty: "medium", types: TYPES.map((t) => t.id) };
  }
}

function loadSession(docId) {
  try {
    const s = JSON.parse(localStorage.getItem(KEY + docId) || "null");
    return s?.practice?.questions?.length ? s : null;
  } catch {
    return null;
  }
}

function storeSession(docId, session) {
  try {
    if (session) localStorage.setItem(KEY + docId, JSON.stringify(session));
    else localStorage.removeItem(KEY + docId);
  } catch {
    /* storage full: the session still works until the page is closed */
  }
}

/** Practice tab: mixed question types with instant feedback; results go to the progress tracker. */
export default function PracticePanel({ doc, onPage }) {
  const toast = useToast();
  const [session, setSession] = useState(() => loadSession(doc.id));
  const [settings, setSettings] = useState(loadSettings);
  const [view, setView] = useState(() => (inProgress("practice", doc.id) ? "generating" : loadSession(doc.id) ? "play" : "setup"));
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const savingRef = useRef(false);

  const store = useCallback(
    (next) => {
      setSession(next);
      storeSession(doc.id, next);
    },
    [doc.id]
  );

  // A finished session is recorded once in the backend's progress tracker.
  const save = useCallback(
    (current) => {
      const attempts = attemptsOf(current);
      if (!attempts.length || current.recorded || savingRef.current) return;
      savingRef.current = true;
      setSaving(true);
      setSaveError("");
      recordSession(doc.id, "practice", current.practice.difficulty, attempts)
        .then(() => store({ ...current, recorded: true }))
        .catch((err) => setSaveError(err.message))
        .finally(() => {
          savingRef.current = false;
          setSaving(false);
        });
    },
    [doc.id, store]
  );

  const change = useCallback(
    (next) => {
      store(next);
      if (next.finished && !next.recorded) save(next);
    },
    [store, save]
  );

  useEffect(() => {
    const pending = inProgress("practice", doc.id);
    if (!pending) return;
    let active = true;
    pending
      .then((p) => active && (change(newPracticeSession(p)), setView("play")))
      .catch((err) => active && (setError(err.message), setView("setup")));
    return () => {
      active = false;
    };
  }, [doc.id, change]);

  function generate() {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    setError("");
    setView("generating");
    generatePractice(doc.id, settings)
      .then((p) => {
        change(newPracticeSession(p));
        setSaveError("");
        setView("play");
        if (p.questions.length < p.requested) {
          toast.info(`${p.questions.length} of ${p.requested} questions ready`, "Only questions that match the document are kept.");
        } else toast.success("Practice ready", `${p.questions.length} ${p.difficulty} questions`);
      })
      .catch((err) => {
        setError(err.message);
        setView("setup");
      });
  }

  if (view === "generating") {
    return (
      <div className="mx-auto max-w-2xl px-5 py-8 sm:px-8 sm:py-10" aria-busy="true">
        <div className="flex items-center gap-3 rounded-xl bg-accent-soft/70 px-4 py-3 text-sm text-accent">
          <span className="flex gap-1">
            {[0, 1, 2].map((i) => (
              <span key={i} className="h-1.5 w-1.5 animate-dot-bounce rounded-full bg-current" style={{ animationDelay: `${i * 0.15}s` }} />
            ))}
          </span>
          <span>Writing {settings.count} {settings.difficulty} practice questions and checking each one against the text…</span>
        </div>
        <div className="mt-8 space-y-4">
          <div className="skeleton h-2 w-full rounded-full" />
          <div className="skeleton h-6 w-4/5" />
          {[0, 1, 2].map((i) => (
            <div key={i} className="skeleton h-14 w-full rounded-xl" />
          ))}
        </div>
        <p className="mt-6 text-center text-[13px] text-subtle">
          <Elapsed since={startedAt("practice", doc.id)} /> · You can keep reading or chatting.
        </p>
      </div>
    );
  }

  if (view === "play" && session) {
    return (
      <div className="px-5 py-6 sm:px-8 sm:py-8">
        <PracticePlayer
          session={session}
          onChange={change}
          onPage={onPage}
          onNew={() => setView("setup")}
          saving={saving}
          saveError={saveError}
          onRetrySave={() => save(session)}
        />
      </div>
    );
  }

  return (
    <Setup
      doc={doc}
      settings={settings}
      onSettings={setSettings}
      onGenerate={generate}
      error={error}
      canResume={Boolean(session && !session.finished)}
      onResume={() => setView("play")}
    />
  );
}

function Setup({ doc, settings, onSettings, onGenerate, error, canResume, onResume }) {
  const toggleType = (id) => {
    const has = settings.types.includes(id);
    if (has && settings.types.length === 1) return; // at least one type
    const types = has ? settings.types.filter((t) => t !== id) : TYPES.map((t) => t.id).filter((t) => t === id || settings.types.includes(t));
    onSettings({ ...settings, types });
  };
  const requests = Math.ceil(settings.count / 5) * 2;

  return (
    <div className="mx-auto max-w-xl px-5 py-8 sm:px-8 sm:py-10">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="pencil" size={22} />
      </span>
      <h2 className="mt-5 text-2xl font-semibold">Practice mode</h2>
      <p className="mt-2 leading-7 text-muted">
        Answer questions one at a time and see straight away whether you're right, why, and which page to read.
      </p>

      <fieldset className="mt-8">
        <legend className="text-sm font-semibold">Question types</legend>
        <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
          {TYPES.map((t) => {
            const on = settings.types.includes(t.id);
            return (
              <button
                key={t.id}
                type="button"
                role="checkbox"
                aria-checked={on}
                onClick={() => toggleType(t.id)}
                className={`rounded-xl border p-3.5 text-left transition active:scale-[0.98] ${
                  on ? "border-accent bg-accent-soft/60 ring-2 ring-accent/20" : "border-line bg-surface hover:border-accent/40"
                }`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold">{TYPE_LABEL[t.id]}</span>
                  <span className={`grid h-4 w-4 place-items-center rounded border ${on ? "border-accent bg-accent text-accent-ink" : "border-line"}`}>
                    {on && <Icon name="check" size={11} strokeWidth={3} />}
                  </span>
                </span>
                <span className="mt-1 block text-[12.5px] leading-5 text-muted">{t.body}</span>
              </button>
            );
          })}
        </div>
      </fieldset>

      <fieldset className="mt-6">
        <legend className="text-sm font-semibold">Difficulty</legend>
        <div className="mt-2.5 grid grid-cols-3 gap-1 rounded-xl bg-sunken p-1">
          {LEVELS.map((l) => (
            <button
              key={l.id}
              type="button"
              aria-pressed={settings.difficulty === l.id}
              title={l.body}
              onClick={() => onSettings({ ...settings, difficulty: l.id })}
              className={`btn btn-sm h-9 ${settings.difficulty === l.id ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
            >
              {l.label}
            </button>
          ))}
        </div>
        <p className="mt-1.5 text-[12.5px] text-muted">{LEVELS.find((l) => l.id === settings.difficulty).body}.</p>
      </fieldset>

      <fieldset className="mt-6">
        <legend className="text-sm font-semibold">Number of questions</legend>
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          {QUICK_COUNTS.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={settings.count === n}
              onClick={() => onSettings({ ...settings, count: n })}
              className={`btn btn-sm h-9 min-w-[48px] border ${settings.count === n ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-ink hover:border-accent/40"}`}
            >
              {n}
            </button>
          ))}
          <label className="flex items-center gap-2 text-sm text-muted">
            or
            <input
              type="number"
              min={MIN}
              max={MAX}
              value={settings.count}
              onChange={(e) => {
                const n = Math.round(Number(e.target.value));
                if (Number.isFinite(n)) onSettings({ ...settings, count: Math.min(MAX, Math.max(MIN, n)) });
              }}
              className="input h-9 w-20 px-2 text-center"
              aria-label={`Custom number of questions, ${MIN} to ${MAX}`}
            />
          </label>
        </div>
      </fieldset>

      {error && (
        <div role="alert" className="mt-6 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
          <p className="font-medium text-danger">Couldn't create the practice questions</p>
          <p className="mt-0.5 text-muted">{error}</p>
        </div>
      )}

      {doc.expired ? (
        <div className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
          <span className="text-muted">This document expired, so new questions can't be made.</span>
          <Link to="/upload" className="btn btn-secondary btn-sm">
            <Icon name="upload" size={15} /> Upload again
          </Link>
        </div>
      ) : (
        <div className="mt-8 flex flex-wrap items-center gap-2">
          <button type="button" onClick={onGenerate} className="btn btn-primary btn-lg">
            <Icon name="sparkles" /> {error ? "Try again" : `Start ${settings.count} questions`}
          </button>
          {canResume && (
            <button type="button" onClick={onResume} className="btn btn-ghost btn-lg">
              Continue current session
            </button>
          )}
        </div>
      )}
      <p className="mt-4 text-[13px] text-subtle">
        Uses about {requests} requests from the free Gemini quota. Short answers are checked on the server without using
        quota.
      </p>
    </div>
  );
}
