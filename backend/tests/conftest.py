import os
import sys
import tempfile
from pathlib import Path

import pytest

# Isolated vector store for the test run; must be set before `config` is imported.
os.environ["CHROMA_DIR"] = tempfile.mkdtemp(prefix="studygen-chroma-")
os.environ["DOCUMENT_TTL_HOURS"] = "0"
os.environ["STUDY_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="studygen-db-"), "study.db")
# Unless real-API tests were asked for, no test may reach Gemini (and use the
# free quota): a blank key makes any unmocked call fail immediately.
RUN_GEMINI = os.environ.get("RUN_GEMINI_TESTS") == "1"
if not RUN_GEMINI:
    os.environ["GEMINI_API_KEY"] = ""

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_collection_modifyitems(config, items):
    import config as settings

    if RUN_GEMINI and settings.GEMINI_API_KEY:
        return
    skip = pytest.mark.skip(reason="real Gemini API tests: set RUN_GEMINI_TESTS=1 and GEMINI_API_KEY to run them")
    for item in items:
        if "gemini" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _fresh_gemini_limits():
    import gemini_client

    gemini_client.reset_limits()
    yield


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


@pytest.fixture(autouse=True)
def _no_upload_dedup(monkeypatch):
    """Tests upload the same generated PDFs many times and expect each to be
    processed; the deduplication test turns this back on."""
    import config

    monkeypatch.setattr(config, "DEDUPLICATE_UPLOADS", False)
    yield
