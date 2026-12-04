import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

# Isolated vector store for the test run; must be set before `config` is imported.
os.environ["CHROMA_DIR"] = tempfile.mkdtemp(prefix="studygen-chroma-")
os.environ["DOCUMENT_TTL_HOURS"] = "0"

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _ollama_running() -> bool:
    try:
        with socket.create_connection(("localhost", 11434), timeout=1):
            return True
    except OSError:
        return False


def pytest_collection_modifyitems(config, items):
    if _ollama_running():
        return
    skip = pytest.mark.skip(reason="Ollama is not running on localhost:11434")
    for item in items:
        if "ollama" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def study_guide_id():
    """The 30-page study guide, ingested once for the whole test session."""
    import rag
    from pdf_factory import study_guide_pdf

    info, _ = rag.ingest_pdf(study_guide_pdf(), "study-guide.pdf")
    return info["document_id"]


@pytest.fixture(scope="session")
def cooking_id():
    import rag
    from pdf_factory import COOKING_PAGES, make_pdf

    info, _ = rag.ingest_pdf(make_pdf(COOKING_PAGES, title="Recipes"), "recipes.pdf")
    return info["document_id"]
