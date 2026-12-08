"""Runtime settings. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


# ---- Ollama ----
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "phi")
OLLAMA_CONNECT_TIMEOUT = _float("OLLAMA_CONNECT_TIMEOUT", 5)
OLLAMA_READ_TIMEOUT = _float("OLLAMA_READ_TIMEOUT", 120)
# Model calls sent to Ollama at the same time. 1 suits CPUs and low-memory
# machines; raise it only if Ollama runs with OLLAMA_NUM_PARALLEL > 1.
OLLAMA_MAX_CONCURRENT = _int("OLLAMA_MAX_CONCURRENT", 1)

# ---- Uploads ----
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 20)
MAX_PAGES = _int("MAX_PAGES", 1000)

# ---- Chunking ----
CHUNK_SIZE = _int("CHUNK_SIZE", 800)          # target characters per chunk
CHUNK_OVERLAP = _int("CHUNK_OVERLAP", 150)    # characters repeated between neighbours

# ---- Embeddings / vector store ----
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", str(BASE_DIR / "data" / "chroma")))
DOCUMENT_TTL_HOURS = _float("DOCUMENT_TTL_HOURS", 24)   # 0 = keep forever

# ---- Retrieval ----
RETRIEVAL_TOP_K = _int("RETRIEVAL_TOP_K", 4)
# Cosine similarity below this is treated as "not about the question".
MIN_RELEVANCE = _float("MIN_RELEVANCE", 0.2)
# Budget for retrieved text in the prompt. phi has a 2,048-token window.
MAX_CONTEXT_CHARS = _int("MAX_CONTEXT_CHARS", 3500)

# ---- Summary ----
SUMMARY_MAX_SECTIONS = _int("SUMMARY_MAX_SECTIONS", 4)
SUMMARY_SECTION_CHARS = _int("SUMMARY_SECTION_CHARS", 3000)

# Quiz questions and key points are long structured outputs; on a slow CPU
# one call can take minutes, so they get their own, longer limit.
STUDY_READ_TIMEOUT = _float("STUDY_READ_TIMEOUT", 300)

# ---- Quiz ----
QUIZ_PASSAGE_CHARS = _int("QUIZ_PASSAGE_CHARS", 1600)      # study text per generation call
QUIZ_QUESTIONS_PER_CALL = _int("QUIZ_QUESTIONS_PER_CALL", 3)
# Check each question by having the model answer it from the passage
# (one short extra call per question; drops questions whose answer is wrong).
QUIZ_ANSWER_CHECK = os.getenv("QUIZ_ANSWER_CHECK", "1") not in ("0", "false", "no")

# ---- Key points ----
KEYPOINTS_MAX_SECTIONS = _int("KEYPOINTS_MAX_SECTIONS", 6)
KEYPOINTS_SECTION_CHARS = _int("KEYPOINTS_SECTION_CHARS", 2500)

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
