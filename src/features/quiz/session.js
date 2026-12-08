/** A fresh session (no answers yet) for a quiz from the API. */
export function newSession(quiz) {
  const n = quiz.questions.length;
  return { quiz, selected: Array(n).fill(null), submitted: Array(n).fill(false), index: 0, finished: false };
}
