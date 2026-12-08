import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import QuizPlayer from "./QuizPlayer";
import { newSession } from "./session";
import Elapsed from "../../components/Elapsed";
import { generateQuiz, quizInProgress, startedAtFor } from "../../lib/documents";
import { loadQuizSession, recordQuizResult, saveQuizSession } from "../../lib/library";
import { recordSession } from "../../lib/study";

const COUNTS = [5, 10, 15];
const LEVELS = [
  { id: "easy", label: "Easy", body: "Facts and definitions stated in the text" },
  { id: "medium", label: "Medium", body: "How ideas relate: causes, effects, comparisons" },
  { id: "hard", label: "Hard", body: "Apply and combine ideas, with tricky options" },
];
const SETTINGS_KEY = "studygen:quiz-settings";

function savedSettings() {
  try {
    const s = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    return { count: COUNTS.includes(s.count) ? s.count : 5, difficulty: LEVELS.some((l) => l.id === s.difficulty) ? s.difficulty : "medium" };
  } catch {
    return { count: 5, difficulty: "medium" };
  }
}

/** Quiz tab: choose settings, generate from the document, play, review. */
export default function QuizPanel({ doc, onPage }) {
  const toast = useToast();
  const [session, setSession] = useState(() => loadQuizSession(doc.id));
  const [settings, setSettings] = useState(savedSettings);
  const [view, setView] = useState(() => (quizInProgress(doc.id) ? "generating" : session ? "play" : "setup"));
  const [error, setError] = useState("");

  // A quiz started before the student left this tab: wait for it here too.
  useEffect(() => {
    const pending = quizInProgress(doc.id);
    if (!pending) return;
    let active = true;
    pending
      .then(() => active && (setSession(loadQuizSession(doc.id)), setView("play")))
      .catch((err) => active && (setError(err.message), setView("setup")));
    return () => {
      active = false;
    };
  }, [doc.id]);

  function change(next) {
    // Count each finished quiz once on the dashboard (reviewing and finishing again doesn't).
    if (next.finished && !next.recorded) {
      const { questions } = next.quiz;
      const score = questions.filter((q, i) => next.submitted[i] && next.selected[i] === q.answer).length;
      recordQuizResult({
        docId: doc.id,
        score,
        total: questions.length,
        difficulty: next.quiz.difficulty,
        practice: Boolean(next.quiz.source),
      });
      // And in the backend's progress tracker (scores, accuracy, weak topics).
      const attempts = questions
        .map((q, i) =>
          next.submitted[i]
            ? { question: q.question.slice(0, 500), topic: (q.topic || "General").slice(0, 80), qtype: "mcq",
                correct: next.selected[i] === q.answer, page: q.page || null }
            : null
        )
        .filter(Boolean);
      if (attempts.length) {
        recordSession(doc.id, "quiz", next.quiz.difficulty || "medium", attempts).catch((err) =>
          toast.error("Couldn't save the quiz to your progress", err.message)
        );
      }
      next = { ...next, recorded: true };
    }
    setSession(next);
    saveQuizSession(doc.id, next);
  }

  function generate() {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    setError("");
    setView("generating");
    generateQuiz(doc.id, settings.count, settings.difficulty)
      .then((quiz) => {
        // Saved even if the student has left the tab, so it's ready when they return.
        const next = newSession(quiz);
        saveQuizSession(doc.id, next);
        setSession(next);
        setView("play");
        if (quiz.questions.length < quiz.requested) {
          toast.info(
            `${quiz.questions.length} of ${quiz.requested} questions ready`,
            "That's all the model could write that match this document."
          );
        } else toast.success("Your quiz is ready", `${quiz.questions.length} ${quiz.difficulty} questions`);
      })
      .catch((err) => {
        setError(err.message);
        setView("setup");
      });
  }

  if (view === "generating") return <Generating count={settings.count} difficulty={settings.difficulty} since={startedAtFor("quiz", doc.id)} />;

  if (view === "play" && session) {
    return (
      <div className="px-5 py-6 sm:px-8 sm:py-8">
        {session.quiz.questions.length < session.quiz.requested && !session.finished && session.index === 0 && (
          <p className="mx-auto mb-5 max-w-2xl rounded-xl border border-line bg-sunken/70 px-4 py-2.5 text-[13px] text-muted">
            The model wrote {session.quiz.questions.length} of the {session.quiz.requested} questions you asked for. Only
            questions that match your document are kept.
          </p>
        )}
        <QuizPlayer session={session} onChange={change} onPage={onPage} onNewQuiz={() => setView("setup")} />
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
      canResume={Boolean(session)}
      onResume={() => setView("play")}
    />
  );
}

function Setup({ doc, settings, onSettings, onGenerate, error, canResume, onResume }) {
  return (
    <div className="mx-auto max-w-xl px-5 py-8 sm:px-8 sm:py-10">
      <span className="grid h-12 w-12 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon name="quiz" size={22} />
      </span>
      <h2 className="mt-5 text-2xl font-semibold">Test yourself on this document</h2>
      <p className="mt-2 leading-7 text-muted">
        StudyGen writes multiple-choice questions from across all {doc.pageCount} pages, and every answer links to the page
        it comes from.
      </p>

      <fieldset className="mt-8">
        <legend className="text-sm font-semibold">Number of questions</legend>
        <div className="mt-2.5 grid grid-cols-3 gap-1 rounded-xl bg-sunken p-1">
          {COUNTS.map((n) => (
            <button
              key={n}
              type="button"
              onClick={() => onSettings({ ...settings, count: n })}
              aria-pressed={settings.count === n}
              className={`btn btn-sm h-9 ${settings.count === n ? "bg-surface text-ink shadow-soft" : "text-muted hover:text-ink"}`}
            >
              {n} questions
            </button>
          ))}
        </div>
      </fieldset>

      <fieldset className="mt-6">
        <legend className="text-sm font-semibold">Difficulty</legend>
        <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
          {LEVELS.map((l, i) => {
            const active = settings.difficulty === l.id;
            return (
              <button
                key={l.id}
                type="button"
                onClick={() => onSettings({ ...settings, difficulty: l.id })}
                aria-pressed={active}
                className={`rounded-xl border p-3.5 text-left transition active:scale-[0.98] ${
                  active ? "border-accent bg-accent-soft/60 ring-2 ring-accent/20" : "border-line bg-surface hover:border-accent/40"
                }`}
              >
                <span className="flex items-center justify-between">
                  <span className="text-sm font-semibold">{l.label}</span>
                  <span className="flex items-end gap-0.5" aria-hidden="true">
                    {[0, 1, 2].map((b) => (
                      <span key={b} className={`w-1 rounded-sm ${b <= i ? "bg-accent" : "bg-line"}`} style={{ height: 6 + b * 3 }} />
                    ))}
                  </span>
                </span>
                <span className="mt-1 block text-[12.5px] leading-5 text-muted">{l.body}</span>
              </button>
            );
          })}
        </div>
      </fieldset>

      {error && (
        <div role="alert" className="mt-6 rounded-xl border border-danger/25 bg-danger/5 px-4 py-3 text-sm">
          <p className="font-medium text-danger">Couldn't create the quiz</p>
          <p className="mt-0.5 text-muted">{error}</p>
        </div>
      )}

      {doc.expired ? (
        <div className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
          <span className="text-muted">This document expired, so new quizzes can't be made.</span>
          <Link to="/upload" className="btn btn-secondary btn-sm">
            <Icon name="upload" size={15} /> Upload again
          </Link>
        </div>
      ) : (
        <div className="mt-8 flex flex-wrap items-center gap-2">
          <button type="button" onClick={onGenerate} className="btn btn-primary btn-lg">
            <Icon name="sparkles" /> {error ? "Try again" : "Generate quiz"}
          </button>
          {canResume && (
            <button type="button" onClick={onResume} className="btn btn-ghost btn-lg">
              Back to current quiz
            </button>
          )}
        </div>
      )}
      <p className="mt-4 text-[13px] text-subtle">
        Usually takes {settings.count === 5 ? "under 30 seconds" : "about a minute"}. Each quiz uses a few requests from the
        free Gemini quota.
      </p>
    </div>
  );
}

function Generating({ count, difficulty, since }) {
  return (
    <div className="mx-auto max-w-2xl px-5 py-8 sm:px-8 sm:py-10" aria-busy="true">
      <div className="flex items-center gap-3 rounded-xl bg-accent-soft/70 px-4 py-3 text-sm text-accent">
        <span className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} className="h-1.5 w-1.5 animate-dot-bounce rounded-full bg-current" style={{ animationDelay: `${i * 0.15}s` }} />
          ))}
        </span>
        <span>
          Writing {count} {difficulty} questions from across your document and checking each one against the text…
        </span>
      </div>
      <div className="mt-8 space-y-4">
        <div className="skeleton h-2 w-full rounded-full" />
        <div className="skeleton h-6 w-4/5" />
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="skeleton h-14 w-full rounded-xl" />
        ))}
      </div>
      <p className="mt-6 text-center text-[13px] text-subtle">
        <Elapsed since={since} /> · You can keep reading or chatting; the quiz will be here when it's ready.
      </p>
    </div>
  );
}
