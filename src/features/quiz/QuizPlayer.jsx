import { useState } from "react";
import Icon from "../../components/Icon";

const DIFFICULTY = {
  easy: { label: "Easy", bars: 1 },
  medium: { label: "Medium", bars: 2 },
  hard: { label: "Hard", bars: 3 },
};

/**
 * Plays a multiple-choice quiz.
 * quiz = { title, questions: [{ question, options: [4], answer: index, explanation, difficulty, page? }] }
 */
export default function QuizPlayer({ quiz, onPage }) {
  const [index, setIndex] = useState(0);
  const [selected, setSelected] = useState(null);
  const [answers, setAnswers] = useState([]); // chosen option per question
  const [finished, setFinished] = useState(false);

  const total = quiz.questions.length;
  const q = quiz.questions[index];
  const revealed = selected !== null;

  function choose(i) {
    if (revealed) return;
    setSelected(i);
    setAnswers((a) => {
      const next = [...a];
      next[index] = i;
      return next;
    });
  }

  function next() {
    if (index + 1 >= total) setFinished(true);
    else {
      setIndex(index + 1);
      setSelected(null);
    }
  }

  function retake() {
    setIndex(0);
    setSelected(null);
    setAnswers([]);
    setFinished(false);
  }

  if (finished) return <QuizResults quiz={quiz} answers={answers} onRetake={retake} />;

  const diff = DIFFICULTY[q.difficulty] || DIFFICULTY.medium;
  const correct = selected === q.answer;

  return (
    <div className="mx-auto max-w-2xl">
      {/* Progress */}
      <div className="flex items-center justify-between text-sm">
        <span className="font-medium">
          Question {index + 1} <span className="text-subtle">of {total}</span>
        </span>
        <span className="flex items-center gap-2 text-muted" title={`Difficulty: ${diff.label}`}>
          <span className="flex items-end gap-0.5" aria-hidden="true">
            {[1, 2, 3].map((b) => (
              <span key={b} className={`w-1 rounded-sm ${b <= diff.bars ? "bg-accent" : "bg-line"}`} style={{ height: 4 + b * 3 }} />
            ))}
          </span>
          {diff.label}
        </span>
      </div>
      <div className="mt-3 flex gap-1.5" aria-hidden="true">
        {quiz.questions.map((_, i) => (
          <span
            key={i}
            className={`h-1.5 flex-1 rounded-full transition-colors duration-300 ${
              i < index || (i === index && revealed)
                ? answers[i] === quiz.questions[i].answer
                  ? "bg-success"
                  : "bg-danger/70"
                : i === index
                  ? "bg-accent/40"
                  : "bg-line"
            }`}
          />
        ))}
      </div>

      {/* Question */}
      <div key={index} className="mt-6 animate-fade-up">
        <h3 className="text-xl font-semibold leading-snug">{q.question}</h3>
        <div className="mt-5 space-y-2.5" role="radiogroup" aria-label="Answer options">
          {q.options.map((opt, i) => {
            const isAnswer = i === q.answer;
            const isChosen = i === selected;
            let tone = "border-line bg-surface hover:border-accent/50 hover:bg-accent-soft/40";
            if (revealed && isAnswer) tone = "border-success/60 bg-success/10";
            else if (revealed && isChosen) tone = "border-danger/50 bg-danger/5";
            else if (revealed) tone = "border-line bg-surface opacity-60";
            return (
              <button
                key={i}
                type="button"
                role="radio"
                aria-checked={isChosen}
                disabled={revealed}
                onClick={() => choose(i)}
                className={`flex w-full items-center gap-3.5 rounded-xl border px-4 py-3.5 text-left text-[15px] transition active:scale-[0.99] disabled:cursor-default ${tone}`}
              >
                <span
                  className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg border text-[13px] font-semibold ${
                    revealed && isAnswer
                      ? "border-success bg-success text-white"
                      : revealed && isChosen
                        ? "border-danger bg-danger text-white"
                        : "border-line text-muted"
                  }`}
                >
                  {revealed && isAnswer ? <Icon name="check" size={14} strokeWidth={2.6} /> : revealed && isChosen ? <Icon name="x" size={14} strokeWidth={2.6} /> : "ABCD"[i]}
                </span>
                {opt}
              </button>
            );
          })}
        </div>

        {revealed && (
          <div className={`mt-5 animate-fade-up rounded-2xl border p-5 ${correct ? "border-success/30 bg-success/5" : "border-line bg-sunken/70"}`}>
            <p className={`font-semibold ${correct ? "text-success" : "text-ink"}`}>
              {correct ? "Correct, nice work." : `Not quite. The answer is ${"ABCD"[q.answer]}.`}
            </p>
            <p className="mt-1.5 text-[15px] leading-6 text-muted">{q.explanation}</p>
            {q.page && onPage && (
              <button type="button" onClick={() => onPage(q.page)} className="chip chip-accent mt-3">
                <Icon name="file" size={12} /> See page {q.page}
              </button>
            )}
          </div>
        )}

        <div className="mt-6 flex justify-end">
          <button type="button" onClick={next} disabled={!revealed} className="btn btn-primary btn-md">
            {index + 1 >= total ? "See results" : "Next question"} <Icon name="arrowRight" size={16} />
          </button>
        </div>
      </div>
    </div>
  );
}

function QuizResults({ quiz, answers, onRetake }) {
  const total = quiz.questions.length;
  const score = quiz.questions.filter((q, i) => answers[i] === q.answer).length;
  const pct = Math.round((score / total) * 100);
  const message =
    pct === 100 ? "Perfect score. You've got this." : pct >= 70 ? "Strong work. Review the ones you missed." : "Good start. Go over the explanations and try again.";
  const r = 42;
  const c = 2 * Math.PI * r;

  return (
    <div className="mx-auto max-w-2xl animate-fade-up">
      <div className="card flex flex-col items-center p-8 text-center">
        <div className="relative h-28 w-28">
          <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90">
            <circle cx="50" cy="50" r={r} fill="none" strokeWidth="8" className="stroke-sunken" />
            <circle
              cx="50"
              cy="50"
              r={r}
              fill="none"
              strokeWidth="8"
              strokeLinecap="round"
              className="stroke-accent transition-[stroke-dashoffset] duration-700"
              strokeDasharray={c}
              strokeDashoffset={c * (1 - score / total)}
            />
          </svg>
          <div className="absolute inset-0 grid place-items-center">
            <span className="font-display text-2xl font-semibold">
              {score}/{total}
            </span>
          </div>
        </div>
        <h3 className="mt-5 text-xl font-semibold">{message}</h3>
        <p className="mt-1 text-muted">You scored {pct}%.</p>
        <button type="button" onClick={onRetake} className="btn btn-primary btn-md mt-6">
          <Icon name="refresh" size={16} /> Retake quiz
        </button>
      </div>

      <h4 className="mb-3 mt-8 text-sm font-semibold text-muted">Review</h4>
      <ol className="space-y-2.5">
        {quiz.questions.map((q, i) => {
          const ok = answers[i] === q.answer;
          return (
            <li key={i} className="flex gap-3 rounded-xl border border-line bg-surface p-4">
              <span className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full text-white ${ok ? "bg-success" : "bg-danger"}`}>
                <Icon name={ok ? "check" : "x"} size={13} strokeWidth={2.6} />
              </span>
              <div className="min-w-0 text-sm">
                <p className="font-medium">{q.question}</p>
                <p className="mt-1 text-muted">
                  Answer: <span className="text-ink">{q.options[q.answer]}</span>
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
