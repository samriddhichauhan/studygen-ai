"""Runtime settings. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
# Secrets such as GEMINI_API_KEY live in backend/.env (git-ignored), never in code.
# Real environment variables take precedence over the file.
load_dotenv(BASE_DIR / ".env", override=False)


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# ---- Google Gemini (free tier) ----
# Read only on the server; never sent to the browser.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# One model, always: StudyGen never switches to another model on errors.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_API_URL = os.getenv("GEMINI_API_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
GEMINI_CONNECT_TIMEOUT = _float("GEMINI_CONNECT_TIMEOUT", 10)
GEMINI_READ_TIMEOUT = _float("GEMINI_READ_TIMEOUT", 90)
# Retries for network errors and Google server errors (not for quota or key errors).
GEMINI_MAX_RETRIES = _int("GEMINI_MAX_RETRIES", 2)
# Stay under the free tier's per-minute limit instead of hitting it.
GEMINI_REQUESTS_PER_MINUTE = _int("GEMINI_REQUESTS_PER_MINUTE", 8)
# Extra safety net: StudyGen stops calling Gemini after this many requests
# in a day (0 = no local cap; Google's own free-tier limit still applies).
GEMINI_DAILY_REQUEST_LIMIT = _int("GEMINI_DAILY_REQUEST_LIMIT", 200)
# After Google reports the quota is used up, no requests are sent for this
# long (unless Google says when to retry).
GEMINI_QUOTA_COOLDOWN = _float("GEMINI_QUOTA_COOLDOWN", 3600)
# How much the model "thinks" before answering (Gemini 3: minimal, low,
# medium, high). StudyGen's tasks are reading tasks: minimal is faster and
# keeps thinking tokens from eating the output limit. Empty = don't send.
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "minimal").strip()

# ---- Uploads ----
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 20)
MAX_CONCURRENT_UPLOADS = _int("MAX_CONCURRENT_UPLOADS", 2)   # PDFs processed at the same time (memory)
UPLOAD_QUEUE_SECONDS = _float("UPLOAD_QUEUE_SECONDS", 120)   # wait for a free slot before answering 503
MAX_PAGES = _int("MAX_PAGES", 1000)

# ---- Chunking ----
CHUNK_SIZE = _int("CHUNK_SIZE", 800)          # target characters per chunk
CHUNK_OVERLAP = _int("CHUNK_OVERLAP", 150)    # characters repeated between neighbours

# ---- Embeddings / vector store ----
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", str(BASE_DIR / "data" / "chroma")))
DOCUMENT_TTL_HOURS = _float("DOCUMENT_TTL_HOURS", 24)   # 0 = keep forever
# Flashcards, practice results and progress (SQLite). Kept when a document
# expires from the vector store; removed when the student deletes it.
STUDY_DB_PATH = Path(os.getenv("STUDY_DB_PATH", str(BASE_DIR / "data" / "studygen.db")))

# ---- Retrieval ----
RETRIEVAL_TOP_K = _int("RETRIEVAL_TOP_K", 4)
# Cosine similarity below this is treated as "not about the question".
MIN_RELEVANCE = _float("MIN_RELEVANCE", 0.2)
# Budget for retrieved text in the prompt.
MAX_CONTEXT_CHARS = _int("MAX_CONTEXT_CHARS", 8000)

# ---- Summary ----
SUMMARY_MAX_SECTIONS = _int("SUMMARY_MAX_SECTIONS", 4)
SUMMARY_SECTION_CHARS = _int("SUMMARY_SECTION_CHARS", 12000)

# Quiz questions and key points are long structured outputs, so they get
# their own, longer limit.
STUDY_READ_TIMEOUT = _float("STUDY_READ_TIMEOUT", 180)

# ---- Quiz ----
QUIZ_PASSAGE_CHARS = _int("QUIZ_PASSAGE_CHARS", 6000)      # study text per generation call
QUIZ_QUESTIONS_PER_CALL = _int("QUIZ_QUESTIONS_PER_CALL", 5)
# Check each batch of questions by having the model answer them from the
# passage (one extra call per batch; drops questions whose answer is wrong).
QUIZ_ANSWER_CHECK = os.getenv("QUIZ_ANSWER_CHECK", "1") not in ("0", "false", "no")

# ---- Flashcards ----
FLASHCARD_COUNTS = (10, 20, 30)
FLASHCARDS_MAX_SECTIONS = _int("FLASHCARDS_MAX_SECTIONS", 5)   # one Gemini request per section

# ---- Practice ----
PRACTICE_MIN_QUESTIONS = 3
PRACTICE_MAX_QUESTIONS = _int("PRACTICE_MAX_QUESTIONS", 20)

# ---- Key points ----
KEYPOINTS_MAX_SECTIONS = _int("KEYPOINTS_MAX_SECTIONS", 6)
KEYPOINTS_SECTION_CHARS = _int("KEYPOINTS_SECTION_CHARS", 8000)

# A generated statement is kept only if it is this similar (cosine) to some
# chunk of the document, so general-knowledge filler is dropped.
STUDY_MIN_SUPPORT = _float("STUDY_MIN_SUPPORT", 0.35)

# ---- CORS ----
FRONTEND_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]

# Interactive API docs at /docs. Turn off in production (API_DOCS=0).
API_DOCS = os.getenv("API_DOCS", "1").strip().lower() not in ("0", "false", "no", "off")

# Reuse the index when the same learner uploads an identical PDF again (by SHA-256).
DEDUPLICATE_UPLOADS = os.getenv("DEDUPLICATE_UPLOADS", "1").strip().lower() not in ("0", "false", "no", "off")
