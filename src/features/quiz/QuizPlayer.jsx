import Icon from "../../components/Icon";
import { missedQuestions, newSession, practiceSession } from "./session";

const DIFFICULTY = {
  easy: { label: "Easy", bars: 1 },
  medium: { label: "Medium", bars: 2 },
  hard: { label: "Hard", bars: 3 },
};
const LETTERS = "ABCD";

/**
 * Plays a quiz one question at a time. Controlled: `session` holds the quiz
 * and progress, `onChange` receives the next session (so the parent can save it).
 */
export default function QuizPlayer({ session, onChange, onPage, onNewQuiz }) {
  const { quiz, selected, submitted, index, finished } = session;
  const total = quiz.questions.length;
  const update = (patch) => onChange({ ...session, ...patch });

  if (finished) {
    return (
      <QuizResults
        session={session}
        onPage={onPage}
        onRetake={() => onChange(newSession(quiz))}
        onPractice={() => onChange(practiceSession(session))}
        onFullQuiz={quiz.source ? () => onChange(newSession(quiz.source)) : null}
        onNewQuiz={onNewQuiz}
        onReview={(i) => update({ finished: false, index: i })}
      />
    );
  }

  const q = quiz.questions[index];
  const choice = selected[index];
  const revealed = submitted[index];
  const correct = revealed && choice === q.answer;
  const answered = submitted.filter(Boolean).length;
  const diff = DIFFICULTY[q.difficulty] || DIFFICULTY.medium;

  const select = (i) => {
    if (revealed) return;
    const next = [...selected];
    next[index] = i;
    update({ selected: next });
  };
  const submit = () => {
    if (choice === null || revealed) return;
    const next = [...submitted];
    next[index] = true;
    update({ submitted: next });
  };
  const go = (i) => update({ index: Math.max(0, Math.min(total - 1, i)) });
  const nextUnanswered = submitted.findIndex((s, i) => !s && i > index);
  const firstUnanswered = submitted.findIndex((s) => !s);

  return (
    <div className="mx-auto max-w-2xl">
      {/* Progress */}
      <div className="flex items-center justify-between text-sm">
        <span className="font-medium">
          Question {index + 1} <span className="text-subtle">of {total}</span>
        </span>
        <span className="flex items-center gap-3 text-muted">
          <span>{answered} answered</span>
          <span className="flex items-center gap-1.5" title={`Difficulty: ${diff.label}`}>
            <span className="flex items-end gap-0.5" aria-hidden="true">
              {[1, 2, 3].map((b) => (
                <span key={b} className={`w-1 rounded-sm ${b <= diff.bars ? "bg-accent" : "bg-line"}`} style={{ height: 4 + b * 3 }} />
              ))}
            </span>
            {diff.label}
          </span>
        </span>
      </div>
      <nav className="mt-3 flex gap-1" aria-label="Questions">
        {quiz.questions.map((qq, i) => {
          const done = submitted[i];
          const ok = done && selected[i] === qq.answer;
          return (
            <button
              key={i}
              type="button"
              onClick={() => go(i)}
              aria-label={`Question ${i + 1}${done ? (ok ? ", correct" : ", incorrect") : ""}`}
              aria-current={i === index ? "step" : undefined}
              className={`h-2 flex-1 rounded-full transition-all duration-300 hover:opacity-80 ${
                done ? (ok ? "bg-success" : "bg-danger/70") : selected[i] !== null ? "bg-accent/50" : "bg-line"
              } ${i === index ? "ring-2 ring-accent/40 ring-offset-2 ring-offset-bg" : ""}`}
            />
          );
        })}
      </nav>

      {/* Question */}
      <div key={index} className="mt-7 animate-fade-up">
        <h3 className="text-xl font-semibold leading-snug">{q.question}</h3>
        <div className="mt-5 space-y-2.5" role="radiogroup" aria-label="Answer options">
          {q.options.map((opt, i) => {
            const isAnswer = i === q.answer;
            const isChosen = i === choice;
            let tone = "border-line bg-surface hover:border-accent/50 hover:bg-accent-soft/40";
            if (revealed && isAnswer) tone = "border-success/60 bg-success/10";
            else if (revealed && isChosen) tone = "border-danger/50 bg-danger/5";
            else if (revealed) tone = "border-line bg-surface opacity-60";
            else if (isChosen) tone = "border-accent bg-accent-soft/60 ring-2 ring-accent/20";
            return (
              <button
                key={i}
                type="button"
                role="radio"
                aria-checked={isChosen}
                disabled={revealed}
                onClick={() => select(i)}
                className={`flex w-full items-center gap-3.5 rounded-xl border px-4 py-3.5 text-left text-[15px] leading-6 transition active:scale-[0.99] disabled:cursor-default ${tone}`}
              >
                <span
                  className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg border text-[13px] font-semibold transition ${
                    revealed && isAnswer
                      ? "border-success bg-success text-white"
                      : revealed && isChosen
                        ? "border-danger bg-danger text-white"
                        : isChosen
                          ? "border-accent bg-accent text-accent-ink"
                          : "border-line text-muted"
                  }`}
                >
                  {revealed && isAnswer ? (
                    <Icon name="check" size={14} strokeWidth={2.6} />
                  ) : revealed && isChosen ? (
                    <Icon name="x" size={14} strokeWidth={2.6} />
                  ) : (
                    LETTERS[i]
                  )}
                </span>
                {opt}
              </button>
            );
          })}
        </div>

        {revealed && (
          <div
            role="status"
            className={`mt-5 animate-fade-up rounded-2xl border p-5 ${correct ? "border-success/30 bg-success/5" : "border-line bg-sunken/70"}`}
          >
            <p className={`font-semibold ${correct ? "text-success" : "text-ink"}`}>
              {correct ? "Correct, nice work." : `Not quite. The answer is ${LETTERS[q.answer]}: ${q.options[q.answer]}`}
            </p>
            <p className="mt-1.5 text-[15px] leading-6 text-muted">{q.explanation}</p>
            {q.page && onPage && (
              <button type="button" onClick={() => onPage(q.page)} className="chip chip-accent mt-3 transition hover:brightness-95">
                <Icon name="file" size={12} /> Read page {q.page}
              </button>
            )}
          </div>
        )}

        {/* Navigation */}
        <div className="mt-7 flex items-center justify-between gap-2">
          <button type="button" onClick={() => go(index - 1)} disabled={index === 0} className="btn btn-ghost btn-md">
            <Icon name="chevronLeft" size={16} /> Previous
          </button>
          <div className="flex gap-2">
            {!revealed ? (
              <>
                {index < total - 1 && (
                  <button type="button" onClick={() => go(index + 1)} className="btn btn-ghost btn-md">
                    Skip
                  </button>
                )}
                <button type="button" onClick={submit} disabled={choice === null} className="btn btn-primary btn-md">
                  Submit answer
                </button>
              </>
            ) : firstUnanswered === -1 ? (
              <button type="button" onClick={() => update({ finished: true })} className="btn btn-primary btn-md">
                See results <Icon name="trophy" size={16} />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => go(nextUnanswered !== -1 ? nextUnanswered : firstUnanswered)}
                className="btn btn-primary btn-md"
              >
                Next question <Icon name="arrowRight" size={16} />
              </button>
            )}
          </div>
        </div>
        {firstUnanswered !== -1 && answered > 0 && (
          <p className="mt-3 text-right text-[13px] text-subtle">
            {total - answered} left ·{" "}
            <button type="button" className="underline-offset-2 hover:text-ink hover:underline" onClick={() => update({ finished: true })}>
              finish now
            </button>
          </p>
        )}
      </div>
    </div>
  );
}

function QuizResults({ session, onRetake, onPractice, onFullQuiz, onNewQuiz, onReview, onPage }) {
  const { quiz, selected, submitted } = session;
  const total = quiz.questions.length;
  const score = quiz.questions.filter((q, i) => submitted[i] && selected[i] === q.answer).length;
  const pct = Math.round((score / total) * 100);
  const skipped = submitted.filter((s) => !s).length;
  const missed = missedQuestions(session);
  // Pages behind the missed questions: what to re-read before trying again.
  const reread = [...new Set(missed.map((q) => q.page).filter(Boolean))].sort((a, b) => a - b);
  const message =
    pct === 100
      ? "Perfect score. You've mastered this."
      : pct >= 80
        ? "Excellent work. Just a few to review."
        : pct >= 50
          ? "Good progress. Review the explanations below."
          : "A good starting point. Read the explanations and try again.";
  const r = 42;
  const c = 2 * Math.PI * r;

  return (
    <div className="mx-auto max-w-2xl animate-fade-up">
      <div className="card flex flex-col items-center p-8 text-center">
        <div className="relative h-32 w-32">
          <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden="true">
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" className="stroke-sunken" />
            <circle
              cx="50"
              cy="50"
              r={r}
              fill="none"
              strokeWidth="8"
              strokeLinecap="round"
              className={`${pct >= 50 ? "stroke-accent" : "stroke-warn"} transition-[stroke-dashoffset] duration-700`}
              strokeDasharray={c}
              strokeDashoffset={c * (1 - score / total)}
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className="font-display text-3xl font-semibold">{pct}%</span>
            <span className="text-xs text-subtle">
              {score} of {total}
            </span>
          </div>
        </div>
        {quiz.source && <p className="eyebrow mt-5">Practice round</p>}
        <h3 className={`${quiz.source ? "mt-1.5" : "mt-5"} text-xl font-semibold`}>{message}</h3>
        <p className="mt-1 text-muted">
          You got {score} out of {total} right
          {skipped > 0 ? ` and skipped ${skipped}` : ""}.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          {missed.length > 0 ? (
            <button type="button" onClick={onPractice} className="btn btn-primary btn-md">
              <Icon name="target" size={16} /> Practise the {missed.length === 1 ? "one" : missed.length} you missed
            </button>
          ) : null}
          <button
            type="button"
            onClick={onRetake}
            className={`btn btn-md ${missed.length ? "btn-secondary" : "btn-primary"}`}
          >
            <Icon name="refresh" size={16} /> Retake {quiz.source ? "practice" : "quiz"}
          </button>
          {onFullQuiz && (
            <button type="button" onClick={onFullQuiz} className="btn btn-secondary btn-md">
              <Icon name="quiz" size={16} /> Full quiz again
            </button>
          )}
          <button type="button" onClick={onNewQuiz} className="btn btn-ghost btn-md">
            <Icon name="sparkles" size={16} /> New quiz
          </button>
        </div>
      </div>

      {reread.length > 0 && onPage && (
        <div className="mt-6 rounded-2xl border border-line bg-sunken/60 p-5">
          <p className="flex items-center gap-2 font-medium">
            <Icon name="book" size={17} className="text-accent" /> Worth re-reading
          </p>
          <p className="mt-1 text-sm text-muted">The questions you missed come from these pages.</p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {reread.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => onPage(p)}
                className="chip chip-accent transition hover:brightness-95 active:scale-95"
              >
                <Icon name="file" size={12} /> Page {p}
              </button>
            ))}
          </div>
        </div>
      )}

      <h4 className="mb-3 mt-8 text-sm font-semibold text-muted">Review your answers</h4>
      <ol className="space-y-2.5">
        {quiz.questions.map((q, i) => {
          const ok = submitted[i] && selected[i] === q.answer;
          const skippedThis = !submitted[i];
          return (
            <li key={i} className="rounded-xl border border-line bg-surface p-4">
              <div className="flex gap-3">
                <span
                  className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full text-white ${
                    ok ? "bg-success" : skippedThis ? "bg-subtle" : "bg-danger"
                  }`}
                >
                  <Icon name={ok ? "check" : skippedThis ? "chevronRight" : "x"} size={13} strokeWidth={2.6} />
                </span>
                <div className="min-w-0 flex-1 text-sm">
                  <button type="button" onClick={() => onReview(i)} className="text-left font-medium hover:text-accent">
                    {i + 1}. {q.question}
                  </button>
                  {!ok && !skippedThis && (
                    <p className="mt-1 text-muted">
                      Your answer: <span className="text-danger">{q.options[selected[i]]}</span>
                    </p>
                  )}
                  <p className="mt-1 text-muted">
                    Correct answer: <span className="text-ink">{q.options[q.answer]}</span>
                  </p>
                  <p className="mt-1.5 leading-6 text-muted">{q.explanation}</p>
                  {q.page && onPage && (
                    <button type="button" onClick={() => onPage(q.page)} className="mt-1.5 text-xs font-medium text-accent hover:underline">
                      Page {q.page}
                    </button>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
