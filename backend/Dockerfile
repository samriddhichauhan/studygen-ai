# StudyGen API: FastAPI + local embeddings (CPU) + ChromaDB + SQLite.
#   docker build -t studygen-api backend
#   docker run -p 8000:8000 --env-file backend/.env -v studygen-data:/app/data studygen-api
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/data/hf-cache \
    CHROMA_DIR=/app/data/chroma \
    STUDY_DB_PATH=/app/data/studygen.db

WORKDIR /app

# The CPU build of torch is much smaller than the default CUDA one.
COPY requirements.txt .
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

COPY *.py ./

# Run as an unprivileged user; /app/data holds the vector store, the study
# database and the embedding model cache (mount a volume there to keep them).
RUN useradd --create-home --uid 10001 studygen \
    && mkdir -p /app/data \
    && chown -R studygen /app/data
USER studygen
VOLUME ["/app/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"

# One worker: the embedding model, caches and Gemini rate limiting live in the process.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
