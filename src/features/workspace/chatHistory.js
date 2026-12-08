// How many earlier messages go with a question (the server uses at most 6).
const HISTORY_MESSAGES = 6;

/**
 * The recent conversation sent with a question, so follow-ups ("explain that
 * more simply") make sense. Only answered question/answer pairs are included:
 * failed or still-pending questions are left out.
 */
export function chatHistory(messages) {
  const turns = [];
  for (let i = 0; i < messages.length - 1; i++) {
    const q = messages[i];
    const a = messages[i + 1];
    if (q.role === "user" && a.role === "assistant" && a.text && !a.pending && !a.error) {
      turns.push({ role: "user", text: q.text }, { role: "assistant", text: a.text });
    }
  }
  return turns.slice(-HISTORY_MESSAGES);
}
