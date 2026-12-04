"""Local sentence embeddings with Sentence Transformers.

The model (~90 MB) is downloaded from Hugging Face on first use and cached;
after that it runs fully offline on the CPU.
"""
import threading

import config

_model = None
_lock = threading.Lock()


def get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer  # slow import

                _model = SentenceTransformer(config.EMBEDDING_MODEL, device="cpu")
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Unit-length vectors, so cosine similarity = dot product."""
    if not texts:
        return []
    vectors = get_model().encode(
        texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False
    )
    return vectors.tolist()


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]
