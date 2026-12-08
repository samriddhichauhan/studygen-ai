// A practice session: the questions from POST /documents/{id}/practice and the
// student's answers. answers[i] = null (not answered) or
// { response, correct, verdict?, overridden? }.

export const TYPE_LABEL = { mcq: "Multiple choice", true_false: "True or false", short: "Short answer" };
export const WEAK_ACCURACY = 0.7; // same threshold as the progress page

export function newPracticeSession(practice) {
  return {
    practice,
    answers: Array(practice.questions.length).fill(null),
    index: 0,
    finished: false,
    recorded: false,
  };
}

export function correctAnswerText(q) {
  if (q.type === "mcq") return q.options[q.answer];
  if (q.type === "true_false") return q.answer ? "True" : "False";
  return q.answer;
}

export function answeredCount(session) {
  return session.answers.filter(Boolean).length;
}

export function score(session) {
  return session.answers.filter((a) => a?.correct).length;
}

/** One entry per answered question, for POST /progress/sessions. */
export function attemptsOf(session) {
  return session.practice.questions
    .map((q, i) => {
      const a = session.answers[i];
      if (!a) return null;
      return { question: q.question.slice(0, 500), topic: (q.topic || "General").slice(0, 80), qtype: q.type, correct: a.correct, page: q.page || null };
    })
    .filter(Boolean);
}

function group(session, key) {
  const groups = new Map();
  session.practice.questions.forEach((q, i) => {
    const a = session.answers[i];
    if (!a) return;
    const k = key(q);
    const g = groups.get(k) || { key: k, attempts: 0, correct: 0, missedPages: [] };
    g.attempts += 1;
    if (a.correct) g.correct += 1;
    else if (q.page) g.missedPages.push(q.page);
    groups.set(k, g);
  });
  return [...groups.values()].map((g) => ({
    ...g,
    accuracy: g.correct / g.attempts,
    missedPages: [...new Set(g.missedPages)].sort((a, b) => a - b),
  }));
}

/** Accuracy per topic, weakest first. */
export function topicStats(session) {
  return group(session, (q) => q.topic || "General").sort((a, b) => a.accuracy - b.accuracy || b.attempts - a.attempts);
}

export function typeStats(session) {
  const order = ["mcq", "true_false", "short"];
  return group(session, (q) => q.type).sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key));
}

export function weakTopics(session) {
  return topicStats(session).filter((t) => t.accuracy < WEAK_ACCURACY);
}

export function missedQuestions(session) {
  return session.practice.questions.filter((_, i) => session.answers[i] && !session.answers[i].correct);
}

/** A new round with only the questions answered wrong. */
export function retryMissed(session) {
  const questions = missedQuestions(session);
  return newPracticeSession({ ...session.practice, questions, requested: questions.length, retry: true });
}

export function pagesText(pages) {
  if (!pages.length) return "";
  if (pages.length === 1) return `page ${pages[0]}`;
  return `pages ${pages.join(", ")}`;
}
