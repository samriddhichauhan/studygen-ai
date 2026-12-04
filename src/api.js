import { API_BASE_URL } from "./config";

// Calls the StudyGen backend and returns the parsed JSON body.
// Throws an Error whose message is safe to show to the user.
export async function apiRequest(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
  } catch {
    throw new Error(
      `Cannot reach the StudyGen server at ${API_BASE_URL}. Make sure the backend is running.`
    );
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON body; handled below.
  }

  if (!response.ok) {
    throw new Error(errorMessage(data) || `Server error (HTTP ${response.status}).`);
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
