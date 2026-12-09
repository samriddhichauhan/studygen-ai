import { API_BASE_URL } from "./config";

const LEARNER_KEY = "studygen:learner";
let learner = null;

/**
 * This browser's random learner id, sent with every request. StudyGen has no
 * accounts; the server uses this id to keep each student's documents,
 * flashcards and progress separate. getRandomValues also works on plain http
 * (crypto.randomUUID needs https), e.g. when served on a school network.
 */
export function learnerId() {
  if (learner) return learner;
  try {
    learner = localStorage.getItem(LEARNER_KEY);
  } catch {
    learner = null;
  }
  if (!learner || !/^[A-Za-z0-9_-]{16,64}$/.test(learner)) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    learner = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    try {
      localStorage.setItem(LEARNER_KEY, learner);
    } catch {
      /* private mode: an id for this session only */
    }
  }
  return learner;
}

function withLearner(headers) {
  return { ...(headers || {}), "X-StudyGen-Learner": learnerId() };
}

// Calls the StudyGen backend and returns the parsed JSON body.
// Throws an Error whose message is safe to show to the user.
export async function apiRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers: withLearner(options.headers) });
  } catch {
    const err = new Error(
      `Cannot reach the StudyGen server at ${API_BASE_URL}. Make sure the backend is running.`
    );
    err.status = 0;
    throw err;
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON body; handled below.
  }

  if (!response.ok) {
    const err = new Error(errorMessage(data) || `Server error (HTTP ${response.status}).`);
    err.status = response.status;
    throw err;
  }
  if (data === null) {
    throw new Error("The server sent an invalid response.");
  }
  return data;
}

// FastAPI returns { detail: "..." } for HTTPException and
// { detail: [{ msg: "..." }, ...] } for validation errors.
function errorMessage(data) {
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).filter(Boolean).join(" ");
  return null;
}
