"""HTTP endpoints, with Ollama replaced by a fake so results are deterministic."""
import pytest
from fastapi.testclient import TestClient

import main
import rag
from ollama_client import OllamaError
from pdf_factory import NEEDLES, QUESTIONS, make_pdf, study_guide_pdf

prompts: list[str] = []


@pytest.fixture
def fake_ollama(monkeypatch):
    prompts.clear()

    def fake(prompt, **kwargs):
        prompts.append(prompt)
        return "- fake model output"

    monkeypatch.setattr(rag, "call_ollama", fake)
    return prompts


@pytest.fixture
def ollama_down(monkeypatch):
    def down(prompt, **kwargs):
        raise OllamaError("The AI service (Ollama) is not reachable.", 503)

    monkeypatch.setattr(rag, "call_ollama", down)


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


def upload(client, data, name="guide.pdf"):
    return client.post("/upload-pdf", files={"file": (name, data, "application/pdf")})


def test_upload_indexes_the_whole_pdf(client, fake_ollama):
    r = upload(client, study_guide_pdf(30))
    assert r.status_code == 200
    body = r.json()
    assert len(body["document_id"]) == 32
    assert body["page_count"] == 30
    assert body["pages_with_text"] == 30
    assert body["chunk_count"] >= 30
    assert body["metadata"]["title"] == "Earth Science Study Guide"
    assert body["summary"] == "- fake model output"
    assert body["summary_error"] is None
    assert body["text_truncated"] is True
    # Fields the existing frontend relies on are still present.
    assert {"filename", "extracted_text", "summary", "summary_error"} <= body.keys()


def test_summary_covers_the_whole_document(client, fake_ollama):
    upload(client, study_guide_pdf(30))
    section_prompts = [p for p in prompts if "Summarize this part" in p]
    assert len(section_prompts) >= 2, "a long PDF is summarised in sections"
    assert "pages 1-" in section_prompts[0]
    assert "-30)" in section_prompts[-1], "the last section reaches the last page"
    assert "Combine these notes" in prompts[-1]


def test_upload_without_summary_then_summary_endpoint(client, fake_ollama):
    r = client.post(
        "/upload-pdf?summarize=false",
        files={"file": ("guide.pdf", study_guide_pdf(30), "application/pdf")},
    )
    body = r.json()
    assert body["document_id"] and body["summary"] is None and body["summary_error"] is None
    assert prompts == [], "no model calls during a fast upload"

    r = client.post(f"/documents/{body['document_id']}/summary")
    assert r.status_code == 200 and r.json()["summary"] == "- fake model output"
    calls = len(prompts)
    client.post(f"/documents/{body['document_id']}/summary")
    assert len(prompts) == calls, "the summary is cached"

    assert client.post(f"/documents/{'e' * 32}/summary").status_code == 404


def test_summary_endpoint_reports_ollama_errors(client, monkeypatch):
    doc_id = client.post(
        "/upload-pdf?summarize=false",
        files={"file": ("g.pdf", study_guide_pdf(3, needles={}), "application/pdf")},
    ).json()["document_id"]

    def down(prompt, **kwargs):
        raise OllamaError("The AI model took too long to respond.", 504)

    monkeypatch.setattr(rag, "call_ollama", down)
    r = client.post(f"/documents/{doc_id}/summary")
    assert r.status_code == 504
    assert "summary" not in r.json()


@pytest.mark.parametrize("position", ["beginning", "middle", "end"])
def test_ask_returns_answer_with_page_references(client, fake_ollama, position):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    question, page, expected = QUESTIONS[position]
    prompts.clear()

    r = client.post("/ask", json={"document_id": doc_id, "question": question})
    assert r.status_code == 200
    body = r.json()
    assert body["answer"] == "- fake model output"
    assert page in body["pages"]
    assert body["sources"][0]["page"] == page
    assert expected in body["sources"][0]["excerpt"]
    # The model was given the right page's text.
    assert NEEDLES[page].split(",")[0] in prompts[0]


def test_unanswerable_question_says_not_found(client, fake_ollama):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    prompts.clear()
    r = client.post("/ask", json={"document_id": doc_id, "question": "Who painted the Mona Lisa?"})
    assert r.status_code == 200
    assert r.json() == {"answer": rag.NOT_FOUND_ANSWER, "sources": [], "pages": []}
    assert prompts == []


def test_unfinished_answer_is_retried_once(client, monkeypatch):
    doc_id = upload(client, study_guide_pdf(30)).json()["document_id"]
    replies = iter(["The Velmora salt flat gets an average of only", "It gets 23 millimetres a year (page 29)."])
    calls = []

    def flaky(prompt, **kwargs):
        calls.append(kwargs)
        return next(replies)

    monkeypatch.setattr(rag, "call_ollama", flaky)
    question = QUESTIONS["end"][0]
    r = client.post("/ask", json={"document_id": doc_id, "question": question})
    assert r.json()["answer"] == "It gets 23 millimetres a year (page 29)."
    assert len(calls) == 2
    assert "User:" in calls[0]["stop"], "the model's own stop words are kept"


def test_unknown_document_is_404(client):
    r = client.post("/ask", json={"document_id": "f" * 32, "question": "hello"})
    assert r.status_code == 404
    r = client.post("/ask", json={"document_id": "../../etc", "question": "hello"})
    assert r.status_code == 404


def test_legacy_context_requests_still_work(client, fake_ollama):
    r = client.post("/ask", json={"context": "Plants make glucose.", "question": "What do plants make?"})
    assert r.status_code == 200
    assert r.json()["answer"] == "- fake model output"
    assert "Plants make glucose." in prompts[-1]


def test_ask_validation(client):
    assert client.post("/ask", json={"question": "  ", "document_id": "a" * 32}).status_code == 400
    assert client.post("/ask", json={"question": "hi"}).status_code == 400
    assert client.post("/ask", json={"document_id": "a" * 32}).status_code == 422


def test_blank_or_scanned_pdf(client, fake_ollama):
    r = upload(client, make_pdf([None, None]), "scan.pdf")
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"] is None
    assert body["summary"] is None
    assert "scanned" in body["summary_error"]
    assert prompts == []


def test_partly_scanned_pdf_warns_about_missing_pages(client, fake_ollama):
    text = "Volcanoes form where magma reaches the surface of the Earth."
    r = upload(client, make_pdf([text, None, text, None, None]))
    body = r.json()
    assert body["document_id"]
    assert body["pages_without_text"] == [2, 4, 5]
    assert "page 2, 4, 5" in body["warnings"][0]


def test_upload_works_while_ollama_is_down(client, ollama_down):
    r = upload(client, study_guide_pdf(5, needles={}))
    assert r.status_code == 200
    body = r.json()
    assert body["document_id"], "the document is still indexed for later questions"
    assert body["summary"] is None
    assert "not reachable" in body["summary_error"]

    r = client.post("/ask", json={"document_id": body["document_id"], "question": "What are glaciers?"})
    assert r.status_code == 503
    assert "answer" not in r.json()


def test_document_info_and_delete(client, fake_ollama):
    doc_id = upload(client, study_guide_pdf(3, needles={})).json()["document_id"]
    info = client.get(f"/documents/{doc_id}").json()
    assert info["page_count"] == 3 and info["filename"] == "guide.pdf"
    assert client.delete(f"/documents/{doc_id}").status_code == 200
    assert client.get(f"/documents/{doc_id}").status_code == 404
    assert client.post("/ask", json={"document_id": doc_id, "question": "glaciers"}).status_code == 404


def test_upload_rejections(client):
    assert upload(client, b"hello", "notes.txt").status_code == 400
    assert upload(client, b"not a pdf", "fake.pdf").status_code == 400
    assert upload(client, b"", "empty.pdf").status_code == 400
    assert upload(client, b"%PDF-1.4\ngarbage", "bad.pdf").status_code == 400
    r = upload(client, study_guide_pdf(1, needles={}), "../../evil.pdf")
    assert r.json()["filename"] == "evil.pdf"
