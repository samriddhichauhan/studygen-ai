import { useState } from "react";
import { Link } from "react-router-dom";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";
import { gradeShortAnswer } from "../../lib/study";
import {
  TYPE_LABEL,
  answeredCount,
  correctAnswerText,
  missedQuestions,
  pagesText,
  retryMissed,
  score,
  topicStats,
  typeStats,
  weakTopics,
} from "./practiceSession";

const LETTERS = "ABCD";

/** Plays a practice session one question at a time with instant feedback; ends with a summary. */
export default function PracticePlayer({ session, onChange, onPage, onNew, saving, saveError, onRetrySave }) {
  if (session.finished) {
    return (
      <PracticeSummary
        session={session}
        onPage={onPage}
        onNew={onNew}
        onRetryMissed={() => onChange(retryMissed(session))}
        saving={saving}
        saveError={saveError}
        onRetrySave={onRetrySave}
      />
    );
  }
  return <Question key={session.index} session={session} onChange={onChange} onPage={onPage} />;
}

function Question({ session, onChange, onPage }) {
  const toast = useToast();
  const { practice, answers, index } = session;
  const q = practice.questions[index];
  const total = practice.questions.length;
  const answer = answers[index];
  const [choice, setChoice] = useState(null); // option index, true/false, or text
  const [checking, setChecking] = useState(false);
  const answered = answeredCount(session);

  function record(result) {
    const next = [...answers];
    next[index] = result;
    onChange({ ...session, answers: next });
  }

  async function check() {
    if (answer || checking) return;
    if (q.type === "mcq" && choice !== null) record({ response: choice, correct: choice === q.answer });
    else if (q.type === "true_false" && choice !== null) record({ response: choice, correct: choice === q.answer });
    else if (q.type === "short" && typeof choice === "string" && choice.trim()) {
      setChecking(true);
      try {
        const graded = await gradeShortAnswer(q.answer, choice.trim());
        record({ response: choice.trim(), correct: graded.verdict === "correct", verdict: graded.verdict });
      } catch (err) {
        toast.error("Couldn't check your answer", err.message);
      } finally {
        setChecking(false);
      }
    }
  }

  function override() {
    const next = [...answers];
    next[index] = { ...answer, correct: true, overridden: true };
    onChange({ ...session, answers: next });
  }

  const nextIndex = answers.findIndex((a, i) => !a && i > index);
  const firstOpen = answers.findIndex((a, i) => !a && i !== index);
  const isLast = answer && nextIndex === -1 && firstOpen === -1;
  const go = (i) => onChange({ ...session, index: i });
  const finish = () => onChange({ ...session, finished: true });
  const canCheck = q.type === "short" ? typeof choice === "string" && choice.trim().length > 0 : choice !== null;

  return (
    <div className="mx-auto max-w-2xl">
      {/* Progress and score */}
      <div className="flex items-center justify-between text-sm">
        <span className="font-medium">
          Question {index + 1} <span className="text-subtle">of {total}</span>
        </span>
        <span className="font-medium" aria-live="polite">
          Score <span className="text-accent">{score(session)}</span>
          <span className="text-subtle"> / {answered}</span>
        </span>
      </div>
      <div className="mt-3 flex gap-1" aria-hidden="true">
        {practice.questions.map((_, i) => (
          <span
            key={i}
            className={`h-2 flex-1 rounded-full ${
              answers[i] ? (answers[i].correct ? "bg-success" : "bg-danger/70") : i === index ? "bg-accent/50" : "bg-line"
            }`}
          />
        ))}
      </div>

      <div className="mt-7 animate-fade-up">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="chip chip-accent">{TYPE_LABEL[q.type]}</span>
          <span className="chip">{q.topic}</span>
          <span className="chip capitalize">{q.difficulty}</span>
        </div>
        <h3 className="mt-3 text-xl font-semibold leading-snug">
          {q.type === "true_false" && <span className="text-muted">True or false: </span>}
          {q.question}
        </h3>

        {q.type === "mcq" && (
          <div className="mt-5 space-y-2.5" role="radiogroup" aria-label="Answer options">
            {q.options.map((opt, i) => (
              <Option
                key={i}
                label={LETTERS[i]}
                text={opt}
                chosen={(answer ? answer.response : choice) === i}
                state={answer ? (i === q.answer ? "right" : answer.response === i ? "wrong" : "off") : null}
                onClick={() => !answer && setChoice(i)}
              />
            ))}
          </div>
        )}

        {q.type === "true_false" && (
          <div className="mt-5 grid grid-cols-2 gap-2.5" role="radiogroup" aria-label="True or false">
            {[true, false].map((v) => (
              <Option
                key={String(v)}
                label={v ? "T" : "F"}
                text={v ? "True" : "False"}
                chosen={(answer ? answer.response : choice) === v}
                state={answer ? (v === q.answer ? "right" : answer.response === v ? "wrong" : "off") : null}
                onClick={() => !answer && setChoice(v)}
              />
            ))}
          </div>
        )}

        {q.type === "short" && (
          <div className="mt-5">
            <textarea
              value={answer ? answer.response : choice || ""}
              onChange={(e) => setChoice(e.target.value.slice(0, 1000))}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  check();
                }
              }}
              disabled={Boolean(answer) || checking}
              rows={3}
              placeholder="Type your answer in a few words…"
              aria-label="Your answer"
              className="input py-3 leading-6 disabled:opacity-80"
            />
            <p className="mt-1.5 text-[12px] text-subtle">Checked on the server against the expected answer: wording can differ.</p>
          </div>
        )}

        {answer && <Feedback q={q} answer={answer} onPage={onPage} onOverride={override} />}

        <div className="mt-7 flex flex-wrap items-center justify-between gap-2">
          <button type="button" onClick={() => go(Math.max(0, index - 1))} disabled={index === 0} className="btn btn-ghost btn-md">
            <Icon name="chevronLeft" size={16} /> Previous
          </button>
          <div className="flex gap-2">
            {!answer ? (
              <>
                {total > 1 && (
                  <button type="button" onClick={() => go(nextIndex !== -1 ? nextIndex : firstOpen !== -1 ? firstOpen : index)} className="btn btn-ghost btn-md" disabled={firstOpen === -1 && nextIndex === -1}>
                    Skip
                  </button>
                )}
                <button type="button" onClick={check} disabled={!canCheck || checking} className="btn btn-primary btn-md">
                  {checking ? "Checking…" : "Check answer"}
                </button>
              </>
            ) : isLast ? (
              <button type="button" onClick={finish} className="btn btn-primary btn-md">
                See summary <Icon name="trophy" size={16} />
              </button>
            ) : (
              <button type="button" onClick={() => go(nextIndex !== -1 ? nextIndex : firstOpen)} className="btn btn-primary btn-md">
                Next question <Icon name="arrowRight" size={16} />
              </button>
            )}
          </div>
        </div>
        {answered > 0 && !isLast && (
          <p className="mt-3 text-right text-[13px] text-subtle">
            {total - answered} left ·{" "}
            <button type="button" onClick={finish} className="underline-offset-2 hover:text-ink hover:underline">
              end session
            </button>
          </p>
        )}
      </div>
    </div>
  );
}

function Option({ label, text, chosen, state, onClick }) {
  let tone = "border-line bg-surface hover:border-accent/50 hover:bg-accent-soft/40";
  if (state === "right") tone = "border-success/60 bg-success/10";
  else if (state === "wrong") tone = "border-danger/50 bg-danger/5";
  else if (state === "off") tone = "border-line bg-surface opacity-60";
  else if (chosen) tone = "border-accent bg-accent-soft/60 ring-2 ring-accent/20";
  return (
    <button
      type="button"
      role="radio"
      aria-checked={chosen}
      disabled={Boolean(state)}
      onClick={onClick}
      className={`flex w-full items-center gap-3.5 rounded-xl border px-4 py-3.5 text-left text-[15px] leading-6 transition active:scale-[0.99] disabled:cursor-default ${tone}`}
    >
      <span
        className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg border text-[13px] font-semibold ${
          state === "right"
            ? "border-success bg-success text-white"
            : state === "wrong"
              ? "border-danger bg-danger text-white"
              : chosen
                ? "border-accent bg-accent text-accent-ink"
                : "border-line text-muted"
        }`}
      >
        {state === "right" ? <Icon name="check" size={14} strokeWidth={2.6} /> : state === "wrong" ? <Icon name="x" size={14} strokeWidth={2.6} /> : label}
      </span>
      {text}
    </button>
  );
}

function Feedback({ q, answer, onPage, onOverride }) {
  const partial = answer.verdict === "partial" && !answer.correct;
  const title = answer.correct
    ? answer.overridden
      ? "Counted as correct."
      : "Correct, well done."
    : partial
      ? "Partly right."
      : "Not quite.";
  return (
    <div
      role="status"
      className={`mt-5 animate-fade-up rounded-2xl border p-5 ${
        answer.correct ? "border-success/30 bg-success/5" : partial ? "border-warn/30 bg-warn/10" : "border-danger/25 bg-danger/5"
      }`}
    >
      <p className={`flex items-center gap-2 font-semibold ${answer.correct ? "text-success" : partial ? "text-ink" : "text-danger"}`}>
        <Icon name={answer.correct ? "check" : partial ? "info" : "x"} size={17} strokeWidth={2.4} /> {title}
      </p>
      {(!answer.correct || q.type === "short") && (
        <p className="mt-2 text-[15px]">
          <span className="text-muted">{q.type === "short" ? "Expected answer: " : "Correct answer: "}</span>
          <span className="font-medium">{correctAnswerText(q)}</span>
        </p>
      )}
      <p className="mt-2 text-[15px] leading-6 text-muted">
        <span className="font-medium text-ink">Why: </span>
        {q.explanation}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {q.page && onPage && (
          <button type="button" onClick={() => onPage(q.page)} className="chip chip-accent transition hover:brightness-95">
            <Icon name="file" size={12} /> Read page {q.page}
          </button>
        )}
        {q.type === "short" && !answer.correct && (
          <button type="button" onClick={onOverride} className="btn btn-ghost h-7 rounded-md px-2 text-xs">
            My answer means the same: count it as correct
          </button>
        )}
      </div>
    </div>
  );
}

function Bar({ value, tone = "accent" }) {
  return (
    <span className="block h-1.5 w-full overflow-hidden rounded-full bg-sunken">
      <span
        className={`block h-full rounded-full ${tone === "warn" ? "bg-warn" : "bg-accent"}`}
        style={{ width: `${Math.max(3, value * 100)}%` }}
      />
    </span>
  );
}

function PracticeSummary({ session, onPage, onNew, onRetryMissed, saving, saveError, onRetrySave }) {
  const total = answeredCount(session);
  const right = score(session);
  const pct = total ? Math.round((right / total) * 100) : 0;
  const types = typeStats(session);
  const topics = topicStats(session);
  const weak = weakTopics(session);
  const missed = missedQuestions(session);
  const r = 42;
  const c = 2 * Math.PI * r;
  const message = !total
    ? "No questions answered"
    : pct === 100
      ? "Perfect. You know this material."
      : pct >= 80
        ? "Strong result. A few things to tidy up."
        : pct >= 50
          ? "Good progress. Focus on the topics below."
          : "A good start. Revise the topics below and try again.";

  return (
    <div className="mx-auto max-w-2xl animate-fade-up">
      <div className="card flex flex-col items-center p-8 text-center">
        <div className="relative h-32 w-32">
          <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden="true">
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" className="stroke-sunken" />
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" strokeLinecap="round"
              className={`${pct >= 50 ? "stroke-accent" : "stroke-warn"} transition-[stroke-dashoffset] duration-700`}
              strokeDasharray={c} strokeDashoffset={c * (1 - (total ? right / total : 0))} />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className="font-display text-3xl font-semibold">{pct}%</span>
            <span className="text-xs text-subtle">{right} of {total}</span>
          </div>
        </div>
        {session.practice.retry && <p className="eyebrow mt-5">Retry round</p>}
        <h3 className={`${session.practice.retry ? "mt-1.5" : "mt-5"} text-xl font-semibold`}>{message}</h3>
        <p className="mt-1 text-muted">
          {right} of {total} answered correctly
          {session.practice.questions.length > total ? ` · ${session.practice.questions.length - total} not answered` : ""}
        </p>
        <p className="mt-2 text-[12px] text-subtle" aria-live="polite">
          {saving ? "Saving to your progress…" : saveError ? "" : session.recorded ? "Saved to your progress." : ""}
          {!saving && !saveError && !session.recorded && total > 0 && (
            <button type="button" onClick={onRetrySave} className="font-medium text-accent underline">
              Save to your progress
            </button>
          )}
        </p>
        {saveError && (
          <p role="alert" className="mt-1 text-[13px] text-danger">
            Couldn't save to your progress: {saveError}{" "}
            <button type="button" onClick={onRetrySave} className="font-medium underline">Try again</button>
          </p>
        )}
        <div className="mt-5 flex flex-wrap justify-center gap-2">
          {missed.length > 0 && (
            <button type="button" onClick={onRetryMissed} className="btn btn-primary btn-md">
              <Icon name="target" size={16} /> Retry the {missed.length === 1 ? "one" : missed.length} I missed
            </button>
          )}
          <button type="button" onClick={onNew} className={`btn btn-md ${missed.length ? "btn-secondary" : "btn-primary"}`}>
            <Icon name="sparkles" size={16} /> New practice
          </button>
          <Link to="/progress" className="btn btn-ghost btn-md">
            <Icon name="chart" size={16} /> View progress
          </Link>
        </div>
      </div>

      {weak.length > 0 && (
        <section className="mt-6 rounded-2xl border border-warn/30 bg-warn/10 p-5">
          <h4 className="flex items-center gap-2 font-semibold">
            <Icon name="alert" size={17} className="text-warn" /> What to revise
          </h4>
          <ul className="mt-3 space-y-3">
            {weak.map((t) => (
              <li key={t.key} className="text-sm">
                <p className="font-medium">
                  {t.key} <span className="font-normal text-muted">· {t.correct} of {t.attempts} right</span>
                </p>
                <p className="mt-0.5 text-muted">
                  {t.missedPages.length ? `Re-read ${pagesText(t.missedPages)}, then practise this topic again.` : "Review its key points, then practise it again."}
                </p>
                {t.missedPages.length > 0 && onPage && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {t.missedPages.map((p) => (
                      <button key={p} type="button" onClick={() => onPage(p)} className="chip chip-accent transition hover:brightness-95">
                        <Icon name="file" size={12} /> Page {p}
                      </button>
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {total > 0 && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          <section className="card p-5">
            <h4 className="text-sm font-semibold">By question type</h4>
            <ul className="mt-3 space-y-3">
              {types.map((t) => (
                <li key={t.key} className="text-sm">
                  <span className="flex justify-between">
                    <span>{TYPE_LABEL[t.key]}</span>
                    <span className="tabular-nums text-muted">{t.correct}/{t.attempts}</span>
                  </span>
                  <span className="mt-1.5 block"><Bar value={t.accuracy} tone={t.accuracy < 0.7 ? "warn" : "accent"} /></span>
                </li>
              ))}
            </ul>
          </section>
          <section className="card p-5">
            <h4 className="text-sm font-semibold">By topic</h4>
            <ul className="mt-3 space-y-3">
              {topics.map((t) => (
                <li key={t.key} className="text-sm">
                  <span className="flex justify-between gap-2">
                    <span className="truncate">{t.key}</span>
                    <span className="shrink-0 tabular-nums text-muted">{t.correct}/{t.attempts}</span>
                  </span>
                  <span className="mt-1.5 block"><Bar value={t.accuracy} tone={t.accuracy < 0.7 ? "warn" : "accent"} /></span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {missed.length > 0 && (
        <>
          <h4 className="mb-3 mt-8 text-sm font-semibold text-muted">Questions to review</h4>
          <ol className="space-y-2.5">
            {missed.map((q) => {
              const a = session.answers[session.practice.questions.indexOf(q)];
              const yours = q.type === "mcq" ? q.options[a.response] : q.type === "true_false" ? (a.response ? "True" : "False") : a.response;
              return (
                <li key={q.id} className="rounded-xl border border-line bg-surface p-4 text-sm">
                  <p className="font-medium">{q.question}</p>
                  <p className="mt-1 text-muted">Your answer: <span className="text-danger">{yours}</span></p>
                  <p className="mt-0.5 text-muted">Correct answer: <span className="text-ink">{correctAnswerText(q)}</span></p>
                  <p className="mt-1.5 leading-6 text-muted">{q.explanation}</p>
                  {q.page && onPage && (
                    <button type="button" onClick={() => onPage(q.page)} className="mt-1.5 text-xs font-medium text-accent hover:underline">
                      Page {q.page}
                    </button>
                  )}
                </li>
              );
            })}
          </ol>
        </>
      )}
    </div>
  );
}
