// Backend base URL. Set VITE_API_URL in a .env file (see .env.example) to
// change it; this is the only place the frontend decides where the API lives.
export const API_BASE_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");
