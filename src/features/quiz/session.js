/** A fresh session (no answers yet) for a quiz from the API. */
export function newSession(quiz) {
  const n = quiz.questions.length;
  return { quiz, selected: Array(n).fill(null), submitted: Array(n).fill(false), index: 0, finished: false };
}

/** Questions answered wrong or skipped in a finished session. */
export function missedQuestions(session) {
  const { quiz, selected, submitted } = session;
  return quiz.questions.filter((q, i) => !submitted[i] || selected[i] !== q.answer);
}

/** A practice round with only the missed questions; `source` keeps the full quiz. */
export function practiceSession(session) {
  const questions = missedQuestions(session);
  const source = session.quiz.source || session.quiz;
  return newSession({ ...session.quiz, questions, requested: questions.length, source });
}
