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

/** POST JSON and receive a file (e.g. a .docx export) as a Blob. */
export async function apiDownload(path, body) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers: withLearner({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
    });
  } catch {
    const err = new Error(`Cannot reach the StudyGen server at ${API_BASE_URL}. Make sure the backend is running.`);
    err.status = 0;
    throw err;
  }
  if (!response.ok) {
    let data = null;
    try {
      data = await response.json();
    } catch {
      /* not JSON */
    }
    const err = new Error(errorMessage(data) || `Server error (HTTP ${response.status}).`);
    err.status = response.status;
    throw err;
  }
  return response.blob();
}

/**
 * POST a form with upload progress (fetch can't report it). onProgress gets
 * the fraction sent, 0 to 1; once everything is sent the server is processing.
 */
export function apiUpload(path, form, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}${path}`);
    xhr.setRequestHeader("X-StudyGen-Learner", learnerId());
    xhr.responseType = "text";
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.upload.onload = () => onProgress?.(1);
    xhr.onerror = () => {
      const err = new Error(`Cannot reach the StudyGen server at ${API_BASE_URL}. Make sure the backend is running.`);
      err.status = 0;
      reject(err);
    };
    xhr.onload = () => {
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* handled below */
      }
      if (xhr.status < 200 || xhr.status >= 300) {
        const err = new Error(errorMessage(data) || `Server error (HTTP ${xhr.status}).`);
        err.status = xhr.status;
        return reject(err);
      }
      if (data === null) return reject(new Error("The server sent an invalid response."));
      resolve(data);
    };
    xhr.send(form);
  });
}

// FastAPI returns { detail: "..." } for HTTPException and
// { detail: [{ msg: "..." }, ...] } for validation errors.
function errorMessage(data) {
  const detail = data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).filter(Boolean).join(" ");
  return null;
}
